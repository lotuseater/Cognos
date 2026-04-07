#include "memory/knowledge_base.h"
#include "common/text_utils.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cctype>
#include <fstream>
#include <iostream>
#include <limits>
#include <set>
#include <sstream>

namespace cognos {
namespace fs = std::filesystem;

namespace {

constexpr std::uint32_t kModelMagic = 0x43474E53; // CGNS
constexpr std::uint32_t kModelVersion = 3;
constexpr std::size_t kEmbeddingDim = 256;
constexpr std::int64_t kRecencyHorizonSeconds = 60LL * 60LL * 24LL * 30LL;

void write_string(std::ofstream& out, const std::string& value) {
    const std::uint64_t size = static_cast<std::uint64_t>(value.size());
    out.write(reinterpret_cast<const char*>(&size), sizeof(size));
    if (!value.empty()) {
        out.write(value.data(), static_cast<std::streamsize>(size));
    }
}

bool read_string(std::ifstream& in, std::string& value) {
    std::uint64_t size = 0;
    if (!in.read(reinterpret_cast<char*>(&size), sizeof(size))) {
        return false;
    }
    value.resize(static_cast<std::size_t>(size));
    if (value.empty()) {
        return true;
    }
    return static_cast<bool>(in.read(value.data(), static_cast<std::streamsize>(size)));
}

void write_vector(std::ofstream& out, const std::vector<float>& values) {
    const std::uint64_t size = static_cast<std::uint64_t>(values.size());
    out.write(reinterpret_cast<const char*>(&size), sizeof(size));
    if (!values.empty()) {
        out.write(reinterpret_cast<const char*>(values.data()),
                  static_cast<std::streamsize>(values.size() * sizeof(float)));
    }
}

bool read_vector(std::ifstream& in, std::vector<float>& values) {
    std::uint64_t size = 0;
    if (!in.read(reinterpret_cast<char*>(&size), sizeof(size))) {
        return false;
    }
    values.resize(static_cast<std::size_t>(size));
    if (values.empty()) {
        return true;
    }
    return static_cast<bool>(in.read(reinterpret_cast<char*>(values.data()),
                                     static_cast<std::streamsize>(values.size() * sizeof(float))));
}

template <typename T>
bool read_scalar(std::ifstream& in, T& value) {
    return static_cast<bool>(in.read(reinterpret_cast<char*>(&value), sizeof(value)));
}

template <typename T>
void write_scalar(std::ofstream& out, const T& value) {
    out.write(reinterpret_cast<const char*>(&value), sizeof(value));
}

float clamp_unit(float value) {
    return std::max(0.0F, std::min(1.0F, value));
}

double clamp_unit_double(double value) {
    return std::max(0.0, std::min(1.0, value));
}

std::string join_top_reasons(const std::vector<std::pair<float, std::string>>& weighted_reasons) {
    std::vector<std::pair<float, std::string>> sorted = weighted_reasons;
    std::sort(sorted.begin(), sorted.end(), [](const auto& lhs, const auto& rhs) {
        return lhs.first > rhs.first;
    });

    std::ostringstream oss;
    bool first = true;
    for (const auto& [weight, text] : sorted) {
        if (weight <= 0.0F || text.empty()) {
            continue;
        }
        if (!first) {
            oss << ", ";
        }
        oss << text;
        first = false;
        if (oss.tellp() > 96) {
            break;
        }
    }
    return oss.str();
}

} // namespace

std::string to_string(MemoryKind kind) {
    switch (kind) {
        case MemoryKind::Working: return "working";
        case MemoryKind::Episodic: return "episodic";
        case MemoryKind::Semantic: return "semantic";
        case MemoryKind::Procedural: return "procedural";
        case MemoryKind::Visual: return "visual";
        case MemoryKind::Unknown: break;
    }
    return "unknown";
}

MemoryKind memory_kind_from_string(const std::string& value) {
    const std::string lowered = normalize_text(value);
    if (lowered == "working") {
        return MemoryKind::Working;
    }
    if (lowered == "episodic") {
        return MemoryKind::Episodic;
    }
    if (lowered == "semantic") {
        return MemoryKind::Semantic;
    }
    if (lowered == "procedural") {
        return MemoryKind::Procedural;
    }
    if (lowered == "visual") {
        return MemoryKind::Visual;
    }
    return MemoryKind::Unknown;
}

KnowledgeBase::KnowledgeBase()
    : stop_words_{"the", "a", "an", "is", "at", "to", "of", "and", "in", "it", "who",
                  "are", "you", "what", "was", "for", "on", "with", "this", "that", "from",
                  "your", "my", "our", "their", "be", "or", "as", "by", "i", "we"} {}

void KnowledgeBase::clear() {
    nodes_.clear();
    edges_.clear();
    fingerprint_to_id_.clear();
    term_frequency_.clear();
    adjacency_.clear();
    next_id_counter_ = 0;
}

bool KnowledgeBase::add_node(const MemoryNode& node) {
    const std::string fingerprint = make_fingerprint(node.prompt, node.content);
    if (const auto it = fingerprint_to_id_.find(fingerprint); it != fingerprint_to_id_.end()) {
        auto existing = nodes_.find(it->second);
        if (existing != nodes_.end()) {
            existing->second.use_count = std::max(existing->second.use_count, node.use_count);
            existing->second.confidence_db = std::max(existing->second.confidence_db, node.confidence_db);
            existing->second.salience = std::max(existing->second.salience, node.salience);
            existing->second.source_trust = std::max(existing->second.source_trust, node.source_trust);
            if (existing->second.visual_features.empty() && !node.visual_features.empty()) {
                existing->second.visual_features = node.visual_features;
            }
            if (existing->second.fact_key.empty() && !node.fact_key.empty()) {
                existing->second.fact_key = node.fact_key;
            }
        }
        return false;
    }

    nodes_.emplace(node.id, node);
    fingerprint_to_id_[fingerprint] = node.id;
    for (const auto& token : tokenize(node.fact_key + " " + node.prompt + " " + node.content + " " +
                                       node.author + " " + node.title + " " + node.topic + " " + node.subtopic)) {
        ++term_frequency_[token];
    }
    return true;
}

void KnowledgeBase::add_edge(const MemoryEdge& edge) {
    const std::size_t idx = edges_.size();
    edges_.push_back(edge);
    adjacency_[edge.source_id].push_back(idx);
    adjacency_[edge.target_id].push_back(idx);
}

bool KnowledgeBase::assert_fact(const std::string& fact,
                                const std::vector<float>& visual,
                                double confidence_db) {
    MemoryMetadata metadata;
    metadata.fact_key = normalize(fact);
    metadata.source_type = visual.empty() ? "inline_fact" : "visual_fact";
    metadata.source_trust = visual.empty() ? 0.75 : 0.82;
    metadata.salience = visual.empty() ? 0.6 : 0.72;
    return assert_structured_fact(metadata.fact_key,
                                  fact,
                                  visual.empty() ? MemoryKind::Semantic : MemoryKind::Visual,
                                  metadata,
                                  visual,
                                  confidence_db);
}

bool KnowledgeBase::assert_structured_fact(const std::string& fact_key,
                                           const std::string& fact,
                                           MemoryKind kind,
                                           const MemoryMetadata& metadata,
                                           const std::vector<float>& visual,
                                           double confidence_db) {
    MemoryNode node;
    node.id = next_id();
    node.kind = kind;
    node.type = visual.empty() ? "fact" : "multi_modal_fact";
    node.fact_key = normalize(fact_key.empty() ? fact : fact_key);
    node.prompt.clear();
    node.content = fact;
    node.embedding = compute_embedding(fact_key + "\n" + fact);
    node.visual_features = visual;
    node.confidence_db = confidence_db;
    node.use_count = 1;
    node.is_known = true;
    node.decay_rate = (kind == MemoryKind::Visual) ? 0.015 : 0.008;
    node.salience = clamp_unit_double(metadata.salience);
    node.source_trust = clamp_unit_double(metadata.source_trust);
    node.created_at = metadata.created_at > 0 ? metadata.created_at : now_ts();
    node.last_accessed_at = node.created_at;
    node.source_id = metadata.source_id;
    node.source_type = metadata.source_type;
    node.source_path = metadata.source_path;
    node.author = metadata.author;
    node.title = metadata.title;
    node.topic = metadata.topic;
    node.subtopic = metadata.subtopic;
    node.language = metadata.language;
    node.truth_status = metadata.truth_status.empty() ? "active" : metadata.truth_status;

    for (auto& [id, existing] : nodes_) {
        (void)id;
        if (existing.fact_key.empty() || existing.fact_key != node.fact_key) {
            continue;
        }
        if (normalize(existing.content) == normalize(node.content)) {
            existing.use_count += 1;
            existing.last_accessed_at = now_ts();
            existing.confidence_db = std::max(existing.confidence_db, node.confidence_db);
            existing.salience = std::max(existing.salience, node.salience);
            return false;
        }
        if (existing.truth_status == "active" || existing.truth_status == "uncertain") {
            existing.truth_status = "superseded";
            node.supersedes_id = existing.id;
            add_edge({node.id, existing.id, "supersedes", 1.0});
        }
    }

    return add_node(node);
}

bool KnowledgeBase::remember_example(const std::string& instruction,
                                     const std::string& output,
                                     const std::vector<float>& visual,
                                     double confidence_db,
                                     const MemoryMetadata& metadata) {
    MemoryNode node;
    node.id = next_id();
    node.kind = MemoryKind::Procedural;
    node.type = visual.empty() ? "training_example" : "multi_modal_example";
    node.fact_key = normalize(metadata.fact_key.empty() ? instruction : metadata.fact_key);
    node.prompt = instruction;
    node.content = output;
    node.embedding = compute_embedding(instruction + "\n" + output + "\n" + metadata.topic + "\n" + metadata.author);
    node.visual_features = visual;
    node.confidence_db = confidence_db;
    node.use_count = 1;
    node.is_known = false;
    node.decay_rate = 0.015;
    node.salience = clamp_unit_double(metadata.salience);
    node.source_trust = clamp_unit_double(metadata.source_trust);
    node.created_at = metadata.created_at > 0 ? metadata.created_at : now_ts();
    node.last_accessed_at = node.created_at;
    node.source_id = metadata.source_id;
    node.source_type = metadata.source_type.empty() ? "dataset" : metadata.source_type;
    node.source_path = metadata.source_path;
    node.author = metadata.author;
    node.title = metadata.title;
    node.topic = metadata.topic;
    node.subtopic = metadata.subtopic;
    node.language = metadata.language;
    node.truth_status = metadata.truth_status.empty() ? "active" : metadata.truth_status;
    return add_node(node);
}

bool KnowledgeBase::remember_episode(const std::string& summary,
                                     const MemoryMetadata& metadata,
                                     double confidence_db) {
    MemoryNode node;
    node.id = next_id();
    node.kind = MemoryKind::Episodic;
    node.type = "episode";
    node.fact_key = normalize(metadata.fact_key.empty() ? summary.substr(0, std::min<std::size_t>(summary.size(), 48)) : metadata.fact_key);
    node.content = summary;
    node.embedding = compute_embedding(summary + "\n" + metadata.topic);
    node.confidence_db = confidence_db;
    node.use_count = 1;
    node.is_known = true;
    node.decay_rate = 0.02;
    node.salience = clamp_unit_double(metadata.salience);
    node.source_trust = clamp_unit_double(metadata.source_trust);
    node.created_at = metadata.created_at > 0 ? metadata.created_at : now_ts();
    node.last_accessed_at = node.created_at;
    node.source_id = metadata.source_id;
    node.source_type = metadata.source_type.empty() ? "episode" : metadata.source_type;
    node.source_path = metadata.source_path;
    node.author = metadata.author;
    node.title = metadata.title;
    node.topic = metadata.topic;
    node.subtopic = metadata.subtopic;
    node.language = metadata.language;
    node.truth_status = metadata.truth_status.empty() ? "active" : metadata.truth_status;
    return add_node(node);
}

bool KnowledgeBase::has_fact(const std::string& fact) const {
    const std::string needle = normalize(fact);
    for (const auto& [id, node] : nodes_) {
        (void)id;
        if (node.truth_status == "superseded" || node.truth_status == "contradicted") {
            continue;
        }
        const std::string haystack = normalize(node.prompt + " " + node.content + " " + node.fact_key);
        if (haystack.find(needle) != std::string::npos) {
            return true;
        }
    }
    return false;
}

std::vector<MemoryNode> KnowledgeBase::retrieve_relevant(
    const std::string& query,
    const std::vector<float>& query_visual,
    int limit) const {

    std::vector<MemoryNode> result;
    const auto detailed = retrieve_relevant_detailed(query, query_visual, limit);
    result.reserve(detailed.size());
    for (const auto& item : detailed) {
        result.push_back(item.node);
    }
    return result;
}

std::vector<RetrievedMemory> KnowledgeBase::retrieve_relevant_detailed(
    const std::string& query,
    const std::vector<float>& query_visual,
    int limit,
    const RetrievalFilters& filters) const {

    if (limit <= 0) {
        return {};
    }

    const auto query_tokens = tokenize(query);
    const auto query_embedding = compute_embedding(query);
    const std::int64_t current_time = now_ts();

    std::vector<RetrievedMemory> scored;
    scored.reserve(nodes_.size());

    for (const auto& [id, node] : nodes_) {
        (void)id;
        if (!matches_filters(node, filters)) {
            continue;
        }

        const auto combined_text = node.fact_key + " " + node.prompt + " " + node.content + " " +
            node.author + " " + node.title + " " + node.topic + " " + node.subtopic + " " + node.source_path;
        const auto node_tokens = tokenize(combined_text);
        const std::set<std::string> node_token_set(node_tokens.begin(), node_tokens.end());

        float lexical_score = 0.0F;
        for (const auto& token : query_tokens) {
            if (node_token_set.contains(token)) {
                lexical_score += 1.0F;
                const auto freq_it = term_frequency_.find(token);
                if (freq_it != term_frequency_.end() && freq_it->second > 0) {
                    lexical_score += 1.0F / static_cast<float>(freq_it->second);
                }
            }
        }
        if (!query_tokens.empty()) {
            lexical_score /= static_cast<float>(query_tokens.size());
        }
        lexical_score = clamp_unit(lexical_score);

        const float dense_score = clamp_unit(vector_similarity(query_embedding, node.embedding));
        float visual_score = 0.0F;
        if (!query_visual.empty() && !node.visual_features.empty()) {
            visual_score = clamp_unit(vector_similarity(query_visual, node.visual_features));
        }

        const std::int64_t age_seconds = std::max<std::int64_t>(0, current_time - std::max<std::int64_t>(1, node.last_accessed_at));
        const float recency_score = clamp_unit(static_cast<float>(std::exp(-static_cast<double>(age_seconds) /
                                                        static_cast<double>(kRecencyHorizonSeconds))));

        const float source_trust_score = clamp_unit(static_cast<float>(node.source_trust));
        const float graph_score = graph_proximity_score(node, query_tokens);
        const float usage_score = clamp_unit(static_cast<float>(std::log1p(std::max(0, node.use_count)) / std::log(8.0)));
        const float confidence_score = clamp_unit(static_cast<float>(node.confidence_db / 30.0));

        const float age_days = static_cast<float>(age_seconds) / (60.0F * 60.0F * 24.0F);
        float forgetting_penalty = clamp_unit(age_days * static_cast<float>(node.decay_rate) * (1.0F - usage_score));
        if (node.truth_status == "superseded") {
            forgetting_penalty = std::max(forgetting_penalty, 0.25F);
        } else if (node.truth_status == "contradicted") {
            forgetting_penalty = std::max(forgetting_penalty, 0.45F);
        }

        float total_score =
            0.28F * lexical_score +
            0.28F * dense_score +
            0.12F * recency_score +
            0.08F * source_trust_score +
            0.08F * graph_score +
            0.04F * usage_score +
            0.07F * confidence_score +
            0.05F * visual_score -
            0.15F * forgetting_penalty;

        if (!node.prompt.empty() && normalize(query) == normalize(node.prompt)) {
            total_score += 0.35F;
        }
        if (!filters.kind.has_value() && node.kind == MemoryKind::Episodic && lexical_score > 0.0F) {
            total_score += 0.03F;
        }
        if (node.truth_status == "superseded") {
            total_score *= 0.75F;
        } else if (node.truth_status == "contradicted") {
            total_score *= 0.55F;
        }

        if (total_score <= 0.05F) {
            continue;
        }

        RetrievalScoreBreakdown breakdown;
        breakdown.lexical = lexical_score;
        breakdown.dense = dense_score;
        breakdown.recency = recency_score;
        breakdown.source_trust = source_trust_score;
        breakdown.graph_proximity = graph_score;
        breakdown.usage = usage_score;
        breakdown.confidence = confidence_score;
        breakdown.visual = visual_score;
        breakdown.forgetting_penalty = forgetting_penalty;
        breakdown.total = total_score;

        const std::string reason = explain_retrieval({node, breakdown, {}});
        scored.push_back({node, breakdown, reason});
    }

    std::sort(scored.begin(), scored.end(), [](const RetrievedMemory& lhs, const RetrievedMemory& rhs) {
        if (lhs.score.total == rhs.score.total) {
            return lhs.node.content.size() < rhs.node.content.size();
        }
        return lhs.score.total > rhs.score.total;
    });

    if (scored.size() > static_cast<std::size_t>(limit)) {
        scored.resize(static_cast<std::size_t>(limit));
    }
    return scored;
}

std::string KnowledgeBase::explain_retrieval(const RetrievedMemory& item) const {
    std::vector<std::pair<float, std::string>> reasons;
    reasons.push_back({item.score.lexical, "keyword overlap"});
    reasons.push_back({item.score.dense, "semantic similarity"});
    reasons.push_back({item.score.recency, "recent access"});
    reasons.push_back({item.score.source_trust, "trusted source"});
    reasons.push_back({item.score.graph_proximity, "graph proximity"});
    reasons.push_back({item.score.usage, "frequent reuse"});
    reasons.push_back({item.score.visual, "visual match"});

    std::ostringstream oss;
    oss << "selected via " << join_top_reasons(reasons);
    if (!item.node.author.empty()) {
        oss << "; author=" << item.node.author;
    }
    if (!item.node.topic.empty()) {
        oss << "; topic=" << item.node.topic;
    }
    if (!item.node.source_path.empty()) {
        oss << "; source=" << item.node.source_path;
    }
    if (item.node.truth_status != "active") {
        oss << "; status=" << item.node.truth_status;
    }
    return oss.str();
}

void KnowledgeBase::note_memory_access(const std::string& node_id) {
    if (auto it = nodes_.find(node_id); it != nodes_.end()) {
        it->second.use_count += 1;
        it->second.last_accessed_at = now_ts();
        it->second.salience = std::min(1.0, it->second.salience + 0.04);
        it->second.confidence_db = std::min(40.0, it->second.confidence_db + 0.15);
    }
}

void KnowledgeBase::note_memory_access(const std::vector<std::string>& node_ids) {
    for (const auto& node_id : node_ids) {
        note_memory_access(node_id);
    }
}

void KnowledgeBase::decay_memories() {
    const std::int64_t current_time = now_ts();
    for (auto& [id, node] : nodes_) {
        (void)id;
        const std::int64_t age_seconds = std::max<std::int64_t>(0, current_time - std::max<std::int64_t>(1, node.last_accessed_at));
        const double age_days = static_cast<double>(age_seconds) / (60.0 * 60.0 * 24.0);
        const double retention = std::exp(-(age_days * node.decay_rate) / (1.0 + std::log1p(std::max(0, node.use_count))));
        node.salience = std::clamp(node.salience * retention, 0.05, 1.0);
    }
}

std::size_t KnowledgeBase::node_count() const {
    return nodes_.size();
}

std::size_t KnowledgeBase::edge_count() const {
    return edges_.size();
}

bool KnowledgeBase::save_model(const fs::path& filepath) const {
    std::error_code ec;
    fs::create_directories(filepath.parent_path(), ec);

    std::ofstream out(filepath, std::ios::binary);
    if (!out.is_open()) {
        return false;
    }

    write_scalar(out, kModelMagic);
    write_scalar(out, kModelVersion);

    const std::uint64_t node_count = static_cast<std::uint64_t>(nodes_.size());
    write_scalar(out, node_count);

    for (const auto& [id, node] : nodes_) {
        (void)id;
        write_string(out, node.id);
        write_string(out, to_string(node.kind));
        write_string(out, node.type);
        write_string(out, node.fact_key);
        write_string(out, node.prompt);
        write_string(out, node.content);
        write_vector(out, node.embedding);
        write_vector(out, node.visual_features);
        write_scalar(out, node.confidence_db);
        write_scalar(out, node.use_count);
        write_scalar(out, node.is_known);
        write_scalar(out, node.decay_rate);
        write_scalar(out, node.salience);
        write_scalar(out, node.source_trust);
        write_scalar(out, node.created_at);
        write_scalar(out, node.last_accessed_at);
        write_string(out, node.source_id);
        write_string(out, node.source_type);
        write_string(out, node.source_path);
        write_string(out, node.author);
        write_string(out, node.title);
        write_string(out, node.topic);
        write_string(out, node.subtopic);
        write_string(out, node.language);
        write_string(out, node.truth_status);
        write_string(out, node.supersedes_id);
    }

    const std::uint64_t edge_count = static_cast<std::uint64_t>(edges_.size());
    write_scalar(out, edge_count);
    for (const auto& edge : edges_) {
        write_string(out, edge.source_id);
        write_string(out, edge.target_id);
        write_string(out, edge.relation);
        write_scalar(out, edge.weight);
    }

    return static_cast<bool>(out);
}

bool KnowledgeBase::load_model(const fs::path& filepath) {
    std::ifstream binary(filepath, std::ios::binary);
    if (!binary.is_open()) {
        return false;
    }

    std::uint32_t magic = 0;
    if (!read_scalar(binary, magic)) {
        return false;
    }
    if (magic != kModelMagic) {
        return load_legacy_model(filepath);
    }

    std::uint32_t version = 0;
    if (!read_scalar(binary, version)) {
        return false;
    }
    if (version > kModelVersion) {
        std::cerr << "[KnowledgeBase] Unsupported model version: " << version << '\n';
        return false;
    }

    clear();

    std::uint64_t node_count = 0;
    if (!read_scalar(binary, node_count)) {
        clear();
        return false;
    }

    for (std::uint64_t index = 0; index < node_count; ++index) {
        MemoryNode node;
        std::string kind_string;
        if (!read_string(binary, node.id)) {
            clear();
            return false;
        }

        if (version >= 3) {
            if (!read_string(binary, kind_string) || !read_string(binary, node.type) || !read_string(binary, node.fact_key)) {
                clear();
                return false;
            }
            node.kind = memory_kind_from_string(kind_string);
        } else {
            node.kind = MemoryKind::Unknown;
            if (!read_string(binary, node.type)) {
                clear();
                return false;
            }
        }

        if (!read_string(binary, node.prompt) || !read_string(binary, node.content) ||
            !read_vector(binary, node.embedding) || !read_vector(binary, node.visual_features) ||
            !read_scalar(binary, node.confidence_db) || !read_scalar(binary, node.use_count) ||
            !read_scalar(binary, node.is_known) || !read_scalar(binary, node.decay_rate)) {
            clear();
            return false;
        }

        if (version >= 3) {
            if (!read_scalar(binary, node.salience) || !read_scalar(binary, node.source_trust) ||
                !read_scalar(binary, node.created_at) || !read_scalar(binary, node.last_accessed_at) ||
                !read_string(binary, node.source_id) || !read_string(binary, node.source_type) ||
                !read_string(binary, node.source_path) || !read_string(binary, node.author) ||
                !read_string(binary, node.title) || !read_string(binary, node.topic) ||
                !read_string(binary, node.subtopic) || !read_string(binary, node.language) ||
                !read_string(binary, node.truth_status) || !read_string(binary, node.supersedes_id)) {
                clear();
                return false;
            }
        } else {
            node.salience = 0.6;
            node.source_trust = 0.6;
            node.created_at = now_ts();
            node.last_accessed_at = node.created_at;
            node.truth_status = "active";
            node.fact_key = normalize(node.prompt.empty() ? node.content : node.prompt);
        }

        nodes_.emplace(node.id, node);
    }

    std::uint64_t edge_count = 0;
    if (!read_scalar(binary, edge_count)) {
        rebuild_indexes();
        return true;
    }

    for (std::uint64_t index = 0; index < edge_count; ++index) {
        MemoryEdge edge;
        if (!read_string(binary, edge.source_id) || !read_string(binary, edge.target_id) ||
            !read_string(binary, edge.relation) || !read_scalar(binary, edge.weight)) {
            clear();
            return false;
        }
        edges_.push_back(edge);
    }

    rebuild_indexes();
    return true;
}

std::string KnowledgeBase::next_id() {
    return "mem_" + std::to_string(++next_id_counter_);
}

std::string KnowledgeBase::normalize(const std::string& text) {
    return normalize_text(text);
}

std::vector<std::string> KnowledgeBase::tokenize(const std::string& text) const {
    std::istringstream iss(normalize(text));
    std::vector<std::string> raw_tokens;
    std::vector<std::string> filtered_tokens;
    std::string token;
    while (iss >> token) {
        if (token.size() <= 1) {
            continue;
        }
        raw_tokens.push_back(token);
        if (!stop_words_.contains(token)) {
            filtered_tokens.push_back(token);
        }
    }
    return filtered_tokens.empty() ? raw_tokens : filtered_tokens;
}

std::vector<float> KnowledgeBase::compute_embedding(const std::string& text) const {
    std::vector<float> embedding(kEmbeddingDim, 0.0F);
    const auto tokens = tokenize(text);
    if (tokens.empty()) {
        return embedding;
    }

    for (const auto& token : tokens) {
        // Hash the whole token for exact-match signal
        embedding[std::hash<std::string>{}(token) % kEmbeddingDim] += 1.0F;

        // Character trigrams for fuzzy/morphological similarity
        const std::string padded = "#" + token + "#";
        for (std::size_t i = 0; i + 3 <= padded.size(); ++i) {
            const std::string trigram = padded.substr(i, 3);
            embedding[std::hash<std::string>{}(trigram) % kEmbeddingDim] += 0.5F;
        }
    }

    float norm = 0.0F;
    for (const float value : embedding) {
        norm += value * value;
    }
    norm = std::sqrt(norm);
    if (norm > std::numeric_limits<float>::epsilon()) {
        for (float& value : embedding) {
            value /= norm;
        }
    }
    return embedding;
}

float KnowledgeBase::vector_similarity(const std::vector<float>& a, const std::vector<float>& b) {
    if (a.size() != b.size() || a.empty()) {
        return 0.0F;
    }
    float dot = 0.0F;
    for (std::size_t index = 0; index < a.size(); ++index) {
        dot += a[index] * b[index];
    }
    return dot;
}

std::string KnowledgeBase::make_fingerprint(const std::string& prompt, const std::string& content) const {
    return normalize(prompt) + "\n" + normalize(content);
}

std::int64_t KnowledgeBase::now_ts() {
    const auto now = std::chrono::time_point_cast<std::chrono::seconds>(std::chrono::system_clock::now());
    return now.time_since_epoch().count();
}

bool KnowledgeBase::matches_filters(const MemoryNode& node, const RetrievalFilters& filters) {
    if (filters.kind.has_value() && node.kind != *filters.kind) {
        return false;
    }
    if (!filters.source_path.empty() && normalize(node.source_path) != normalize(filters.source_path)) {
        return false;
    }
    if (!filters.author.empty() && normalize(node.author) != normalize(filters.author)) {
        return false;
    }
    if (!filters.title.empty() && normalize(node.title) != normalize(filters.title)) {
        return false;
    }
    if (!filters.topic.empty() && normalize(node.topic) != normalize(filters.topic)) {
        return false;
    }
    if (!filters.subtopic.empty() && normalize(node.subtopic) != normalize(filters.subtopic)) {
        return false;
    }
    if (!filters.language.empty() && normalize(node.language) != normalize(filters.language)) {
        return false;
    }
    return true;
}

float KnowledgeBase::graph_proximity_score(const MemoryNode& node,
                                           const std::vector<std::string>& query_tokens) const {
    const auto adj_it = adjacency_.find(node.id);
    if (adj_it == adjacency_.end()) {
        return 0.0F;
    }

    int incident = 0;
    float neighbor_overlap = 0.0F;
    int matched_neighbors = 0;

    for (const std::size_t edge_idx : adj_it->second) {
        const auto& edge = edges_[edge_idx];
        const std::string& neighbor_id = (edge.source_id == node.id) ? edge.target_id : edge.source_id;
        ++incident;
        if (const auto it = nodes_.find(neighbor_id); it != nodes_.end()) {
            const auto neighbor_tokens = tokenize(it->second.fact_key + " " + it->second.content + " " + it->second.topic);
            std::set<std::string> neighbor_token_set(neighbor_tokens.begin(), neighbor_tokens.end());
            float overlap = 0.0F;
            for (const auto& token : query_tokens) {
                if (neighbor_token_set.contains(token)) {
                    overlap += 1.0F;
                }
            }
            if (!query_tokens.empty()) {
                overlap /= static_cast<float>(query_tokens.size());
            }
            neighbor_overlap += overlap;
            ++matched_neighbors;
        }
    }

    const float degree_score = clamp_unit(static_cast<float>(incident) / 6.0F);
    const float neighbor_score = matched_neighbors > 0 ? clamp_unit(neighbor_overlap / static_cast<float>(matched_neighbors)) : 0.0F;
    return clamp_unit(0.45F * degree_score + 0.55F * neighbor_score);
}

void KnowledgeBase::rebuild_indexes() {
    fingerprint_to_id_.clear();
    term_frequency_.clear();
    adjacency_.clear();
    next_id_counter_ = 0;
    for (const auto& [id, node] : nodes_) {
        fingerprint_to_id_[make_fingerprint(node.prompt, node.content)] = id;
        for (const auto& token : tokenize(node.fact_key + " " + node.prompt + " " + node.content + " " +
                                          node.author + " " + node.title + " " + node.topic + " " + node.subtopic)) {
            ++term_frequency_[token];
        }
        if (id.starts_with("mem_")) {
            try {
                const auto num = std::stoull(id.substr(4));
                next_id_counter_ = std::max(next_id_counter_, num);
            } catch (...) {}
        }
    }
    for (std::size_t idx = 0; idx < edges_.size(); ++idx) {
        adjacency_[edges_[idx].source_id].push_back(idx);
        adjacency_[edges_[idx].target_id].push_back(idx);
    }
}

bool KnowledgeBase::load_legacy_model(const fs::path& filepath) {
    std::ifstream in(filepath, std::ios::binary);
    if (!in.is_open()) {
        return false;
    }
    clear();
    return false;
}

} // namespace cognos
