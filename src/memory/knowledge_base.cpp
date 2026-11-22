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
#include <string_view>

namespace cognos {
namespace fs = std::filesystem;

namespace {

constexpr std::uint32_t kModelMagic = 0x43474E53; // CGNS
constexpr std::uint32_t kModelVersion = 6;
constexpr std::size_t kEmbeddingDim = 256;
constexpr std::int64_t kRecencyHorizonSeconds = 60LL * 60LL * 24LL * 30LL;
constexpr float kAutoLinkMinOverlap = 0.22F;
constexpr double kSalienceFloor = 0.05;
// Linear scan of every node on each insert is O(N) per add; skip auto-linking
// once the KB grows past this size so the hot path stays affordable on large
// persisted graphs (60k+ nodes). Retrieval, graph proximity, and manual edges
// still work; we only stop *automatically* wiring new facts.
constexpr std::size_t kAutoLinkMaxKbSize = 4000;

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

template <typename T>
void append_unique(std::vector<T>& values, const T& value) {
    if (value != T{} &&
        std::find(values.begin(), values.end(), value) == values.end()) {
        values.push_back(value);
    }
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

bool contains_any_phrase(const std::string& haystack,
                         std::initializer_list<std::string_view> phrases) {
    return std::any_of(phrases.begin(), phrases.end(), [&](std::string_view phrase) {
        return haystack.find(phrase) != std::string::npos;
    });
}

bool query_requests_history_context(const std::vector<std::string>& tokens) {
    static const std::unordered_set<std::string> history_terms = {
        "answered", "asked", "before", "chat", "conversation", "earlier",
        "history", "last", "previous", "recent", "recently", "response", "trace"
    };
    return std::any_of(tokens.begin(), tokens.end(), [](const std::string& token) {
        return history_terms.contains(token);
    });
}

struct RelationSchemaIntent {
    bool prefer_schema = false;
    std::string preferred_relation;
};

RelationSchemaIntent detect_relation_schema_intent(const std::string& query) {
    const std::string normalized = normalize_text(query);
    if (normalized.empty()) {
        return {};
    }

    RelationSchemaIntent intent;
    const auto contains_any = [&](std::initializer_list<std::string_view> phrases) {
        return std::any_of(phrases.begin(), phrases.end(), [&](std::string_view phrase) {
            return normalized.find(phrase) != std::string::npos;
        });
    };

    if (contains_any({"depends on", "depend on", "requires", "relies on",
                      "prerequisite", "prerequisites", "required before",
                      "must exist before", "needs before"})) {
        intent.preferred_relation = "depends_on";
    } else if (contains_any({"enablement", "enables", "allows", "permits", "possible"})) {
        intent.preferred_relation = "enables";
    } else if (contains_any({"part of", "component of", "parts of"})) {
        intent.preferred_relation = "part_of";
    } else if (contains_any({"composed of", "consists of", "made of"})) {
        intent.preferred_relation = "composed_of";
    } else if (contains_any({"instance of", "type of", "kind of", "category of"})) {
        intent.preferred_relation = "instance_of";
    } else if (contains_any({"located in", "found in", "where is", "where are"})) {
        intent.preferred_relation = "located_in";
    } else if (contains_any({"uses", "used by", "used for", "usage relation"})) {
        intent.preferred_relation = "uses";
    } else if (contains_any({"produces", "generates", "yields", "production relation"})) {
        intent.preferred_relation = "produces";
    } else if (contains_any({"consumes", "uses up", "consumption relation"})) {
        intent.preferred_relation = "consumes";
    } else if (contains_any({"explains", "explanatory relation", "because", "reason relation"})) {
        intent.preferred_relation = "explains";
    } else if (contains_any({"causal support", "causes", "cause relation"})) {
        intent.preferred_relation = "causal_support";
    } else if (contains_any({"procedural support", "works by", "step by step"})) {
        intent.preferred_relation = "procedural_support";
    } else if (contains_any({"similarity relation", "similar", "in common"})) {
        intent.preferred_relation = "related_to";
    } else if (contains_any({"contrast relation", "contrasts with", "difference between"})) {
        intent.preferred_relation = "contrasts_with";
    }

    const bool asks_general_meaning =
        contains_any({"what does", "what is", "what kind of", "what type of", "meaning of",
                      "mean when", "mean if", "how does", "in general", "generally"}) &&
        contains_any({" mean", " relation", "pattern", "schema", "depends on", "prerequisite",
                      "required before", "must exist before", "enables",
                      "part of", "composed of", "instance of", "uses", "produces",
                      "consumes", "located in", "explains", "causes"});

    const bool asks_relation_definition =
        contains_any({"relation", "schema", "pattern"}) && !intent.preferred_relation.empty();

    intent.prefer_schema = asks_general_meaning || asks_relation_definition;
    return intent;
}

float transient_trace_multiplier(const MemoryNode& node, bool history_query) {
    if (history_query) {
        if (node.source_type == "mission_impasse" ||
            node.source_type == "mission_success" ||
            node.source_type == "conversation" ||
            node.source_type == "episode") {
            return 1.08F;
        }
        if (node.kind == MemoryKind::Episodic) {
            return 1.04F;
        }
        return 1.0F;
    }

    if (node.source_type == "mission_impasse") {
        return 0.12F;
    }
    if (node.source_type == "mission_success") {
        return 0.46F;
    }
    if (node.source_type == "conversation" || node.source_type == "episode") {
        return 0.34F;
    }
    if (node.source_type == "working_memory") {
        return 0.18F;
    }
    if (node.kind == MemoryKind::Working) {
        return 0.24F;
    }
    if (node.kind == MemoryKind::Episodic) {
        return 0.42F;
    }
    return 1.0F;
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
    document_frequency_.clear();
    adjacency_.clear();
    relation_schemas_.clear();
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

    auto [inserted_it, _] = nodes_.emplace(node.id, node);
    if (inserted_it->second.last_decayed_at == 0) {
        inserted_it->second.last_decayed_at = inserted_it->second.created_at > 0 ? inserted_it->second.created_at : now_ts();
    }
    fingerprint_to_id_[fingerprint] = node.id;
    for (const auto& token : tokenize(indexable_text(node))) {
        ++term_frequency_[token];
    }
    update_document_frequency(node, +1);
    if (!bulk_ingest_mode_) {
        (void)auto_link_related(node.id, 5);
    }
    return true;
}

void KnowledgeBase::set_bulk_ingest_mode(bool enabled) {
    bulk_ingest_mode_ = enabled;
}

bool KnowledgeBase::bulk_ingest_mode() const {
    return bulk_ingest_mode_;
}

void KnowledgeBase::add_edge(const MemoryEdge& edge) {
    if (edge.source_id.empty() || edge.target_id.empty() || edge.source_id == edge.target_id) {
        return;
    }
    if (const auto adj_it = adjacency_.find(edge.source_id); adj_it != adjacency_.end()) {
        for (const std::size_t edge_idx : adj_it->second) {
            auto& existing = edges_[edge_idx];
            const bool same_pair =
                (existing.source_id == edge.source_id && existing.target_id == edge.target_id) ||
                (existing.source_id == edge.target_id && existing.target_id == edge.source_id);
            if (same_pair && existing.relation == edge.relation) {
                existing.weight = std::max(existing.weight, edge.weight);
                return;
            }
        }
    }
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
    node.last_decayed_at = node.created_at;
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
            add_edge({existing.id, node.id, "contradicts", 0.9});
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
    node.last_decayed_at = node.created_at;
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

bool KnowledgeBase::remember_working(const std::string& summary,
                                     const MemoryMetadata& metadata,
                                     double confidence_db) {
    MemoryMetadata working_meta = metadata;
    if (working_meta.source_type.empty()) {
        working_meta.source_type = "working_memory";
    }
    working_meta.salience = std::max(working_meta.salience, 0.45);
    return assert_structured_fact(working_meta.fact_key.empty() ? summary : working_meta.fact_key,
                                  summary,
                                  MemoryKind::Working,
                                  working_meta,
                                  {},
                                  confidence_db);
}

bool KnowledgeBase::remember_semantic(const std::string& fact_key,
                                      const std::string& fact,
                                      const MemoryMetadata& metadata,
                                      double confidence_db) {
    MemoryMetadata semantic_meta = metadata;
    if (semantic_meta.source_type.empty()) {
        semantic_meta.source_type = "semantic_memory";
    }
    semantic_meta.salience = std::max(semantic_meta.salience, 0.55);
    return assert_structured_fact(fact_key,
                                  fact,
                                  MemoryKind::Semantic,
                                  semantic_meta,
                                  {},
                                  confidence_db);
}

bool KnowledgeBase::remember_procedural(const std::string& instruction,
                                        const std::string& output,
                                        const MemoryMetadata& metadata,
                                        double confidence_db) {
    MemoryMetadata procedural_meta = metadata;
    if (procedural_meta.source_type.empty()) {
        procedural_meta.source_type = "procedural_memory";
    }
    procedural_meta.salience = std::max(procedural_meta.salience, 0.52);
    return remember_example(instruction, output, {}, confidence_db, procedural_meta);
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
    node.last_decayed_at = node.created_at;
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

bool KnowledgeBase::upsert_relation_schema(const RelationSchema& schema) {
    const std::string fact_key = normalize(schema.fact_key);
    if (fact_key.empty()) {
        return false;
    }

    RelationSchema normalized = schema;
    normalized.fact_key = fact_key;
    normalized.relation_name = normalize(schema.relation_name);
    if (normalized.relation_name.empty() && fact_key.rfind("schema/", 0) == 0) {
        normalized.relation_name = fact_key.substr(7);
    }

    for (auto& role : normalized.role_labels) {
        role = normalize(role);
    }
    normalized.role_labels.erase(
        std::remove_if(normalized.role_labels.begin(),
                       normalized.role_labels.end(),
                       [](const std::string& role) { return role.empty(); }),
        normalized.role_labels.end());

    for (auto& hint : normalized.compatibility_hints) {
        hint = normalize(hint);
    }
    normalized.compatibility_hints.erase(
        std::remove_if(normalized.compatibility_hints.begin(),
                       normalized.compatibility_hints.end(),
                       [](const std::string& hint) { return hint.empty(); }),
        normalized.compatibility_hints.end());

    normalized.example_node_ids.erase(
        std::remove_if(normalized.example_node_ids.begin(),
                       normalized.example_node_ids.end(),
                       [](const std::string& id) { return id.empty(); }),
        normalized.example_node_ids.end());
    std::sort(normalized.example_node_ids.begin(), normalized.example_node_ids.end());
    normalized.example_node_ids.erase(
        std::unique(normalized.example_node_ids.begin(), normalized.example_node_ids.end()),
        normalized.example_node_ids.end());
    normalized.negative_example_node_ids.erase(
        std::remove_if(normalized.negative_example_node_ids.begin(),
                       normalized.negative_example_node_ids.end(),
                       [](const std::string& id) { return id.empty(); }),
        normalized.negative_example_node_ids.end());
    std::sort(normalized.negative_example_node_ids.begin(), normalized.negative_example_node_ids.end());
    normalized.negative_example_node_ids.erase(
        std::unique(normalized.negative_example_node_ids.begin(),
                    normalized.negative_example_node_ids.end()),
        normalized.negative_example_node_ids.end());

    auto [it, inserted] = relation_schemas_.emplace(fact_key, normalized);
    if (inserted) {
        return true;
    }

    RelationSchema& existing = it->second;
    if (existing.schema_node_id.empty()) {
        existing.schema_node_id = normalized.schema_node_id;
    }
    if (existing.relation_name.empty()) {
        existing.relation_name = normalized.relation_name;
    }
    if (existing.canonical_pattern.empty()) {
        existing.canonical_pattern = normalized.canonical_pattern;
    }
    for (const auto& role : normalized.role_labels) {
        append_unique(existing.role_labels, role);
    }
    for (const auto& hint : normalized.compatibility_hints) {
        append_unique(existing.compatibility_hints, hint);
    }
    for (const auto& example_id : normalized.example_node_ids) {
        append_unique(existing.example_node_ids, example_id);
    }
    for (const auto& example_id : normalized.negative_example_node_ids) {
        append_unique(existing.negative_example_node_ids, example_id);
    }
    existing.transfer_attempts = std::max(existing.transfer_attempts, normalized.transfer_attempts);
    existing.transfer_successes = std::max(existing.transfer_successes, normalized.transfer_successes);
    existing.transfer_failures = std::max(existing.transfer_failures, normalized.transfer_failures);
    return false;
}

std::optional<RelationSchema> KnowledgeBase::get_relation_schema(const std::string& fact_key) const {
    const auto it = relation_schemas_.find(normalize(fact_key));
    if (it == relation_schemas_.end()) {
        return std::nullopt;
    }
    return it->second;
}

std::vector<MemoryNode> KnowledgeBase::relation_schema_examples(const std::string& fact_key,
                                                                std::size_t limit) const {
    if (limit == 0) {
        return {};
    }
    const auto schema_it = relation_schemas_.find(normalize(fact_key));
    if (schema_it == relation_schemas_.end()) {
        return {};
    }

    std::vector<MemoryNode> examples;
    for (const auto& node_id : schema_it->second.example_node_ids) {
        const auto node_it = nodes_.find(node_id);
        if (node_it == nodes_.end()) {
            continue;
        }
        examples.push_back(node_it->second);
        if (examples.size() >= limit) {
            break;
        }
    }
    return examples;
}

bool KnowledgeBase::note_relation_schema_outcome(const std::string& fact_key,
                                                 bool success,
                                                 const std::vector<std::string>& supporting_example_ids) {
    const auto it = relation_schemas_.find(normalize(fact_key));
    if (it == relation_schemas_.end()) {
        return false;
    }

    RelationSchema& schema = it->second;
    ++schema.transfer_attempts;
    if (success) {
        ++schema.transfer_successes;
        for (const auto& example_id : supporting_example_ids) {
            append_unique(schema.example_node_ids, example_id);
        }
    } else {
        ++schema.transfer_failures;
        for (const auto& example_id : supporting_example_ids) {
            append_unique(schema.negative_example_node_ids, example_id);
        }
    }
    return true;
}

std::vector<SchemaAnalogyMatch> KnowledgeBase::lookup_relation_analogies(
    const std::string& query,
    std::size_t limit,
    std::size_t examples_per_schema) const {
    if (limit == 0 || examples_per_schema == 0 || relation_schemas_.empty()) {
        return {};
    }

    const RelationSchemaIntent intent = detect_relation_schema_intent(query);
    const std::vector<std::string> query_tokens = tokenize(query);
    const std::unordered_set<std::string> query_token_set(query_tokens.begin(), query_tokens.end());

    std::vector<SchemaAnalogyMatch> matches;
    matches.reserve(relation_schemas_.size());
    for (const auto& [fact_key, schema] : relation_schemas_) {
        float score = 0.0F;
        std::vector<std::pair<float, std::string>> reasons;

        if (!intent.preferred_relation.empty() && schema.relation_name == intent.preferred_relation) {
            score += intent.prefer_schema ? 0.48F : 0.38F;
            reasons.push_back({0.48F, "matched relation pattern"});
        } else if (!intent.preferred_relation.empty()) {
            continue;
        }

        std::size_t role_overlap = 0;
        for (const auto& role : schema.role_labels) {
            if (query_token_set.contains(role)) {
                ++role_overlap;
            }
        }
        if (!schema.role_labels.empty()) {
            const float overlap_score =
                static_cast<float>(role_overlap) / static_cast<float>(schema.role_labels.size());
            if (overlap_score > 0.0F) {
                score += 0.16F * overlap_score;
                reasons.push_back({0.16F * overlap_score, "role compatibility"});
            }
        }

        const std::vector<float> query_embedding = compute_embedding(query);
        std::vector<float> schema_embedding = compute_embedding(
            schema.fact_key + "\n" + schema.relation_name + "\n" + schema.canonical_pattern);
        const float schema_dense = cosine_similarity(query_embedding, schema_embedding);
        if (schema_dense > 0.0F) {
            score += 0.18F * schema_dense;
            reasons.push_back({0.18F * schema_dense, "schema similarity"});
        }

        const auto examples = relation_schema_examples(fact_key, examples_per_schema);
        float example_fit = 0.0F;
        float example_trust = 0.0F;
        for (const auto& example : examples) {
            example_fit = std::max(example_fit,
                                   cosine_similarity(query_embedding, example.embedding));
            example_trust = std::max(example_trust,
                                     clamp_unit(static_cast<float>(example.source_trust)));
        }
        if (!examples.empty()) {
            score += 0.14F * example_fit + 0.10F * example_trust;
            reasons.push_back({0.14F * example_fit, "grounded example fit"});
        }

        const float success_rate = schema.transfer_attempts == 0
            ? 0.5F
            : static_cast<float>(schema.transfer_successes) /
                  static_cast<float>(std::max<std::uint32_t>(1, schema.transfer_attempts));
        const float failure_rate = schema.transfer_attempts == 0
            ? 0.0F
            : static_cast<float>(schema.transfer_failures) /
                  static_cast<float>(std::max<std::uint32_t>(1, schema.transfer_attempts));
        score += 0.12F * success_rate;
        score -= 0.18F * failure_rate;
        if (schema.transfer_attempts > 0) {
            reasons.push_back({0.12F * success_rate, "transfer track record"});
        }
        if (!schema.negative_example_node_ids.empty()) {
            score -= 0.03F * clamp_unit(static_cast<float>(schema.negative_example_node_ids.size()) / 3.0F);
        }

        if (intent.prefer_schema) {
            score += 0.06F;
            reasons.push_back({0.06F, "abstract schema query"});
        }

        score = clamp_unit(score);
        if (score < 0.20F) {
            continue;
        }

        SchemaAnalogyMatch match;
        match.schema = schema;
        match.examples = examples;
        match.score = score;
        match.rationale = join_top_reasons(reasons);
        matches.push_back(std::move(match));
    }

    std::sort(matches.begin(), matches.end(), [](const SchemaAnalogyMatch& lhs,
                                                 const SchemaAnalogyMatch& rhs) {
        if (lhs.score == rhs.score) {
            return lhs.schema.fact_key < rhs.schema.fact_key;
        }
        return lhs.score > rhs.score;
    });
    if (matches.size() > limit) {
        matches.resize(limit);
    }
    return matches;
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

std::optional<std::string> KnowledgeBase::find_node_id_by_fact_key(const std::string& fact_key) const {
    const std::string needle = normalize(fact_key);
    if (needle.empty()) {
        return std::nullopt;
    }
    for (const auto& [id, node] : nodes_) {
        if (node.fact_key == needle) {
            return id;
        }
    }
    return std::nullopt;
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
    const bool history_query = query_requests_history_context(query_tokens);
    const RelationSchemaIntent relation_schema_intent = detect_relation_schema_intent(query);
    auto focus_tokens = query_tokens;
    focus_tokens.erase(std::remove_if(focus_tokens.begin(),
                                      focus_tokens.end(),
                                      [](const std::string& token) {
                                          static const std::unordered_set<std::string> low_signal_terms = {
                                              "about", "briefly", "compare", "describe", "difference",
                                              "explain", "general", "grounded", "lesson", "tell",
                                              "using", "works"
                                          };
                                          return low_signal_terms.contains(token);
                                      }),
                       focus_tokens.end());
    if (focus_tokens.empty()) {
        focus_tokens = query_tokens;
    }
    const auto query_embedding = compute_embedding(query);
    const std::int64_t current_time = now_ts();

    float max_query_idf = 0.0F;
    for (const auto& token : focus_tokens) {
        max_query_idf = std::max(max_query_idf, idf(token));
    }
    if (max_query_idf <= std::numeric_limits<float>::epsilon()) {
        max_query_idf = 1.0F;
    }

    std::vector<std::pair<std::string, std::string>> query_bigrams;
    query_bigrams.reserve(focus_tokens.size());
    for (std::size_t i = 1; i < focus_tokens.size(); ++i) {
        query_bigrams.emplace_back(focus_tokens[i - 1], focus_tokens[i]);
    }

    std::vector<RetrievedMemory> scored;
    scored.reserve(nodes_.size());

    for (const auto& [id, node] : nodes_) {
        (void)id;
        if (!matches_filters(node, filters)) {
            continue;
        }

        const auto combined_text = indexable_text(node);
        const auto node_tokens = tokenize(combined_text);
        const std::unordered_set<std::string> node_token_set(node_tokens.begin(), node_tokens.end());
        const auto metadata_tokens =
            tokenize(node.fact_key + " " + node.prompt + " " + node.author + " " + node.title + " " +
                     node.topic + " " + node.subtopic + " " + node.source_path);
        const auto content_tokens = tokenize(node.content);
        const std::unordered_set<std::string> metadata_token_set(metadata_tokens.begin(), metadata_tokens.end());
        const std::unordered_set<std::string> content_token_set(content_tokens.begin(), content_tokens.end());

        float lexical_idf_sum = 0.0F;
        float query_total_idf = 0.0F;
        float metadata_idf_sum = 0.0F;
        float content_idf_sum = 0.0F;
        for (const auto& token : focus_tokens) {
            const float token_idf = idf(token);
            query_total_idf += token_idf;
            if (node_token_set.contains(token)) {
                lexical_idf_sum += token_idf;
            }
            if (metadata_token_set.contains(token)) {
                metadata_idf_sum += token_idf;
            }
            if (content_token_set.contains(token)) {
                content_idf_sum += token_idf;
            }
        }
        float lexical_score = query_total_idf > 0.0F ? (lexical_idf_sum / query_total_idf) : 0.0F;
        lexical_score = clamp_unit(lexical_score);
        float metadata_focus_score = query_total_idf > 0.0F ? (metadata_idf_sum / query_total_idf) : 0.0F;
        float content_focus_score = query_total_idf > 0.0F ? (content_idf_sum / query_total_idf) : 0.0F;
        float focus_score = clamp_unit(0.65F * metadata_focus_score + 0.35F * content_focus_score);
        if (!node.prompt.empty() && normalize(query) == normalize(node.prompt)) {
            focus_score = std::max(focus_score, 0.98F);
        }
        if (!node.title.empty()) {
            const std::string normalized_query = normalize(query);
            const std::string normalized_title = normalize(node.title);
            if (!normalized_title.empty() &&
                (normalized_query == normalized_title ||
                 normalized_query.find(normalized_title) != std::string::npos)) {
                focus_score = std::max(focus_score, 0.92F);
            }
        }

        float phrase_score = 0.0F;
        if (!query_bigrams.empty()) {
            std::size_t phrase_hits = 0;
            for (std::size_t i = 1; i < node_tokens.size(); ++i) {
                for (const auto& [a, b] : query_bigrams) {
                    if (node_tokens[i - 1] == a && node_tokens[i] == b) {
                        ++phrase_hits;
                        break;
                    }
                }
            }
            phrase_score = clamp_unit(static_cast<float>(phrase_hits) /
                                      static_cast<float>(query_bigrams.size()));
        }

        const float dense_score = clamp_unit(dot_product(query_embedding, node.embedding));
        float visual_score = 0.0F;
        if (!query_visual.empty() && !node.visual_features.empty()) {
            visual_score = clamp_unit(cosine_similarity(query_visual, node.visual_features));
        }

        const std::int64_t age_seconds = std::max<std::int64_t>(0, current_time - std::max<std::int64_t>(1, node.last_accessed_at));
        const float recency_score = clamp_unit(static_cast<float>(std::exp(-static_cast<double>(age_seconds) /
                                                        static_cast<double>(kRecencyHorizonSeconds))));

        const float source_trust_score = clamp_unit(static_cast<float>(node.source_trust));
        float curated_source_bonus = 0.0F;
        if (node.source_type == "reliable_knowledge_fact") {
            curated_source_bonus = 0.12F;
        } else if (node.source_type == "self_knowledge_fact") {
            curated_source_bonus = 0.10F;
        } else if (node.source_type == "self_knowledge_doc") {
            curated_source_bonus = 0.08F;
        } else if (node.source_type == "command_catalog") {
            curated_source_bonus = 0.08F;
        }
        const float graph_score = graph_proximity_score(node, focus_tokens);
        const float usage_score = clamp_unit(static_cast<float>(std::log1p(std::max(0, node.use_count)) / std::log(8.0)));
        const float confidence_score = clamp_unit(static_cast<float>(node.confidence_db / 30.0));
        const float salience_floor = clamp_unit(static_cast<float>(node.salience));

        const float age_days = static_cast<float>(age_seconds) / (60.0F * 60.0F * 24.0F);
        float forgetting_penalty = clamp_unit(age_days * static_cast<float>(node.decay_rate) * (1.0F - usage_score));
        forgetting_penalty = std::max(0.0F, forgetting_penalty - 0.5F * salience_floor);
        if (node.truth_status == "superseded") {
            forgetting_penalty = std::max(forgetting_penalty, 0.25F);
        } else if (node.truth_status == "contradicted") {
            forgetting_penalty = std::max(forgetting_penalty, 0.45F);
        }

        float total_score =
            0.20F * lexical_score +
            0.21F * dense_score +
            0.12F * focus_score +
            0.09F * phrase_score +
            0.08F * recency_score +
            0.06F * source_trust_score +
            0.07F * graph_score +
            0.04F * usage_score +
            0.08F * confidence_score +
            0.05F * visual_score -
            0.14F * forgetting_penalty;
        total_score += curated_source_bonus;

        if (node.source_type == "relation_schema") {
            if (relation_schema_intent.prefer_schema) {
                total_score += 0.18F;
                if (!relation_schema_intent.preferred_relation.empty() &&
                    node.fact_key == "schema/" + relation_schema_intent.preferred_relation) {
                    total_score += 0.32F;
                    focus_score = std::max(focus_score, 0.84F);
                }
            } else if (focus_score < 0.45F) {
                total_score *= 0.92F;
            }
        } else if (relation_schema_intent.prefer_schema &&
                   (node.source_type == "corpus_relation" || node.source_type == "semantic_memory")) {
            total_score *= 0.94F;
        }

        if (!node.prompt.empty() && normalize(query) == normalize(node.prompt)) {
            total_score += 0.40F;
        }
        if (!filters.kind.has_value() && node.kind == MemoryKind::Episodic && lexical_score > 0.0F) {
            total_score += 0.03F;
        }
        if (node.truth_status == "superseded") {
            total_score *= 0.70F;
        } else if (node.truth_status == "contradicted") {
            total_score *= 0.50F;
        }
        total_score *= transient_trace_multiplier(node, history_query);

        if (total_score <= 0.05F) {
            continue;
        }

        RetrievalScoreBreakdown breakdown;
        breakdown.lexical = lexical_score;
        breakdown.dense = dense_score;
        breakdown.recency = recency_score;
        breakdown.source_trust = source_trust_score;
        breakdown.graph_proximity = graph_score;
        breakdown.focus_coverage = focus_score;
        breakdown.neighbor_support = 0.0F;
        breakdown.usage = usage_score;
        breakdown.confidence = confidence_score;
        breakdown.visual = visual_score;
        breakdown.phrase = phrase_score;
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

    const std::size_t refinement_count =
        std::min(scored.size(), std::max<std::size_t>(static_cast<std::size_t>(limit) * 4, 20));
    for (std::size_t index = 0; index < refinement_count; ++index) {
        auto& item = scored[index];
        const float neighbor_support = neighbor_focus_support_score(item.node, focus_tokens, 2);
        item.score.neighbor_support = neighbor_support;
        item.score.total += 0.08F * neighbor_support;
        if (item.score.focus_coverage < 0.55F &&
            item.score.graph_proximity > 0.18F &&
            neighbor_support > 0.45F) {
            item.score.total += 0.04F;
        }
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

std::vector<RelatedMemory> KnowledgeBase::related_memories(const std::string& node_id,
                                                           const std::string& query,
                                                           int limit) const {
    return related_memories_filtered(node_id, query, limit, {});
}

std::vector<RelatedMemory> KnowledgeBase::best_relation_chain(const std::string& node_id,
                                                              const std::string& query,
                                                              int max_depth,
                                                              int beam_width) const {
    if (max_depth <= 0 || beam_width <= 0) {
        return {};
    }

    const auto first_hops = related_memories_filtered(node_id, query, beam_width, {});
    if (first_hops.empty()) {
        return {};
    }

    auto chain_compatibility_bonus = [&](std::string_view parent_relation, std::string_view child_relation) {
        const std::string normalized_query = normalize(query);
        const bool wants_dependency = normalized_query.find("depend") != std::string::npos ||
                                      normalized_query.find("requires") != std::string::npos ||
                                      normalized_query.find("relies") != std::string::npos;
        const bool wants_how =
            (normalized_query.find("how") != std::string::npos &&
             normalized_query.find("how many") == std::string::npos &&
             normalized_query.find("how much") == std::string::npos &&
             normalized_query.find("how long") == std::string::npos) ||
            normalized_query.find("works") != std::string::npos ||
            normalized_query.find("process") != std::string::npos ||
            normalized_query.find("mechanism") != std::string::npos;
        const bool wants_why = normalized_query.find("why") != std::string::npos ||
                               normalized_query.find("because") != std::string::npos ||
                               normalized_query.find("cause") != std::string::npos ||
                               normalized_query.find("reason") != std::string::npos;
        const bool wants_enablement = normalized_query.find("enable") != std::string::npos ||
                                      normalized_query.find("allows") != std::string::npos ||
                                      normalized_query.find("permits") != std::string::npos ||
                                      normalized_query.find("possible") != std::string::npos;
        const bool wants_structure = normalized_query.find("part of") != std::string::npos ||
                                     normalized_query.find("parts of") != std::string::npos ||
                                     normalized_query.find("component") != std::string::npos ||
                                     normalized_query.find("composed of") != std::string::npos ||
                                     normalized_query.find("consists of") != std::string::npos ||
                                     normalized_query.find("made of") != std::string::npos ||
                                     normalized_query.find("belongs to") != std::string::npos;
        const bool wants_usage = ((normalized_query.find("what does") != std::string::npos &&
                                   normalized_query.find(" use") != std::string::npos) ||
                                  normalized_query.find("what uses") != std::string::npos ||
                                  normalized_query.find("used for") != std::string::npos ||
                                  normalized_query.find("used by") != std::string::npos) &&
                                 normalized_query.find("how do i use") == std::string::npos &&
                                 normalized_query.find("how to use") == std::string::npos;
        const bool wants_production = normalized_query.find("what produces") != std::string::npos ||
                                      normalized_query.find("what does") != std::string::npos &&
                                          normalized_query.find(" produce") != std::string::npos ||
                                      normalized_query.find("generated by") != std::string::npos;
        const bool wants_consumption = normalized_query.find("what consumes") != std::string::npos ||
                                       normalized_query.find("what does") != std::string::npos &&
                                           normalized_query.find(" consume") != std::string::npos ||
                                       normalized_query.find("uses up") != std::string::npos;
        const bool wants_location = normalized_query.find("where is") != std::string::npos ||
                                    normalized_query.find("where are") != std::string::npos ||
                                    normalized_query.find("located in") != std::string::npos ||
                                    normalized_query.find("found in") != std::string::npos ||
                                    normalized_query.find("lives in") != std::string::npos;
        const bool wants_instance = normalized_query.find("what type of") != std::string::npos ||
                                    normalized_query.find("what kind of") != std::string::npos ||
                                    normalized_query.find("what category of") != std::string::npos ||
                                    normalized_query.find("example of") != std::string::npos;
        const bool wants_similarity = normalized_query.find("similar") != std::string::npos ||
                                      normalized_query.find("in common") != std::string::npos ||
                                      normalized_query.find(" alike") != std::string::npos ||
                                      normalized_query.find(" like ") != std::string::npos;

        if (parent_relation == child_relation) {
            return 0.22F;
        }
        if (parent_relation == "depends_on" &&
            (child_relation == "explains" || child_relation == "causal_support" ||
             child_relation == "procedural_support")) {
            return wants_dependency ? 0.18F : 0.08F;
        }
        if (parent_relation == "procedural_support" &&
            (child_relation == "explains" || child_relation == "causal_support" ||
             child_relation == "depends_on")) {
            return wants_how ? 0.16F : 0.08F;
        }
        if ((parent_relation == "explains" || parent_relation == "causal_support") &&
            (child_relation == "depends_on" || child_relation == "procedural_support")) {
            return wants_why ? 0.14F : 0.06F;
        }
        if (parent_relation == "uses" &&
            (child_relation == "depends_on" || child_relation == "explains" ||
             child_relation == "procedural_support")) {
            return wants_usage ? 0.17F : 0.08F;
        }
        if (parent_relation == "produces" &&
            (child_relation == "explains" || child_relation == "uses" ||
             child_relation == "consumes")) {
            return wants_production ? 0.17F : 0.08F;
        }
        if (parent_relation == "consumes" &&
            (child_relation == "explains" || child_relation == "uses")) {
            return wants_consumption ? 0.15F : 0.07F;
        }
        if (parent_relation == "located_in" &&
            (child_relation == "explains" || child_relation == "part_of" ||
             child_relation == "instance_of")) {
            return wants_location ? 0.16F : 0.07F;
        }
        if (parent_relation == "instance_of" &&
            (child_relation == "explains" || child_relation == "part_of" ||
             child_relation == "composed_of")) {
            return wants_instance ? 0.16F : 0.07F;
        }
        if (parent_relation == "enables" &&
            (child_relation == "depends_on" || child_relation == "explains" ||
             child_relation == "procedural_support")) {
            return wants_enablement ? 0.18F : 0.08F;
        }
        if ((parent_relation == "part_of" || parent_relation == "composed_of") &&
            (child_relation == "explains" || child_relation == "part_of" ||
             child_relation == "composed_of")) {
            return wants_structure ? 0.16F : 0.06F;
        }
        if (parent_relation == "related_to" &&
            (child_relation == "explains" || child_relation == "causal_support" ||
             child_relation == "procedural_support")) {
            return wants_similarity ? 0.12F : 0.04F;
        }
        return 0.04F;
    };

    std::vector<RelatedMemory> best_chain;
    float best_score = -1.0F;
    for (const auto& first_hop : first_hops) {
        std::vector<RelatedMemory> candidate_chain{first_hop};
        float candidate_score = first_hop.support;

        if (max_depth > 1) {
            std::unordered_set<std::string> excluded_ids = {node_id, first_hop.node.id};
            const auto next_hops =
                related_memories_filtered(first_hop.node.id,
                                          query,
                                          beam_width,
                                          excluded_ids,
                                          first_hop.edge.relation);
            if (!next_hops.empty()) {
                const auto& second_hop = next_hops.front();
                candidate_chain.push_back(second_hop);
                candidate_score += 0.82F * second_hop.support +
                                   chain_compatibility_bonus(first_hop.edge.relation,
                                                             second_hop.edge.relation);
            }
        }

        if (candidate_score > best_score) {
            best_chain = std::move(candidate_chain);
            best_score = candidate_score;
        }
    }
    return best_chain;
}

std::vector<RelatedMemory> KnowledgeBase::related_memories_filtered(
    const std::string& node_id,
    const std::string& query,
    int limit,
    const std::unordered_set<std::string>& excluded_ids,
    std::string_view preferred_relation) const {
    if (limit <= 0) {
        return {};
    }
    const auto adj_it = adjacency_.find(node_id);
    if (adj_it == adjacency_.end()) {
        return {};
    }

    const std::string normalized_query = normalize(query);
    const std::vector<std::string> query_tokens = tokenize(query);
    const bool wants_why = normalized_query.find("why") != std::string::npos ||
                           normalized_query.find("because") != std::string::npos ||
                           normalized_query.find("cause") != std::string::npos ||
                           normalized_query.find("reason") != std::string::npos;
    const bool wants_how = (normalized_query.find("how") != std::string::npos &&
                            normalized_query.find("how many") == std::string::npos &&
                            normalized_query.find("how much") == std::string::npos &&
                            normalized_query.find("how long") == std::string::npos) ||
                           normalized_query.find("works") != std::string::npos ||
                           normalized_query.find("process") != std::string::npos ||
                           normalized_query.find("mechanism") != std::string::npos;
    const bool wants_dependency = normalized_query.find("depend") != std::string::npos ||
                                  normalized_query.find("requires") != std::string::npos ||
                                  normalized_query.find("relies") != std::string::npos;
    const bool wants_enablement = normalized_query.find("enable") != std::string::npos ||
                                  normalized_query.find("allows") != std::string::npos ||
                                  normalized_query.find("permits") != std::string::npos ||
                                  normalized_query.find("possible") != std::string::npos;
    const bool wants_structure = normalized_query.find("part of") != std::string::npos ||
                                 normalized_query.find("parts of") != std::string::npos ||
                                 normalized_query.find("component") != std::string::npos ||
                                 normalized_query.find("composed of") != std::string::npos ||
                                 normalized_query.find("consists of") != std::string::npos ||
                                 normalized_query.find("made of") != std::string::npos ||
                                 normalized_query.find("belongs to") != std::string::npos;
    const bool wants_usage = ((normalized_query.find("what does") != std::string::npos &&
                               normalized_query.find(" use") != std::string::npos) ||
                              normalized_query.find("what uses") != std::string::npos ||
                              normalized_query.find("used for") != std::string::npos ||
                              normalized_query.find("used by") != std::string::npos) &&
                             normalized_query.find("how do i use") == std::string::npos &&
                             normalized_query.find("how to use") == std::string::npos;
    const bool wants_production = normalized_query.find("what produces") != std::string::npos ||
                                  normalized_query.find("what does") != std::string::npos &&
                                      normalized_query.find(" produce") != std::string::npos ||
                                  normalized_query.find("generated by") != std::string::npos;
    const bool wants_consumption = normalized_query.find("what consumes") != std::string::npos ||
                                   normalized_query.find("what does") != std::string::npos &&
                                       normalized_query.find(" consume") != std::string::npos ||
                                   normalized_query.find("uses up") != std::string::npos;
    const bool wants_location = normalized_query.find("where is") != std::string::npos ||
                                normalized_query.find("where are") != std::string::npos ||
                                normalized_query.find("located in") != std::string::npos ||
                                normalized_query.find("found in") != std::string::npos ||
                                normalized_query.find("lives in") != std::string::npos;
    const bool wants_instance = normalized_query.find("what type of") != std::string::npos ||
                                normalized_query.find("what kind of") != std::string::npos ||
                                normalized_query.find("what category of") != std::string::npos ||
                                normalized_query.find("example of") != std::string::npos;
    const bool wants_similarity = normalized_query.find("similar") != std::string::npos ||
                                  normalized_query.find("in common") != std::string::npos ||
                                  normalized_query.find(" alike") != std::string::npos ||
                                  normalized_query.find(" like ") != std::string::npos;
    const bool wants_comparison = normalized_query.find("difference") != std::string::npos ||
                                  normalized_query.find("compare") != std::string::npos ||
                                  normalized_query.find("contrast") != std::string::npos ||
                                  normalized_query.find("versus") != std::string::npos ||
                                  normalized_query.find(" vs ") != std::string::npos;

    std::unordered_map<std::string, RelatedMemory> best_by_neighbor;
    for (const std::size_t edge_idx : adj_it->second) {
        const auto& edge = edges_[edge_idx];
        const std::string& neighbor_id = edge.source_id == node_id ? edge.target_id : edge.source_id;
        if (excluded_ids.contains(neighbor_id)) {
            continue;
        }
        const auto node_it = nodes_.find(neighbor_id);
        if (node_it == nodes_.end()) {
            continue;
        }
        const MemoryNode& neighbor = node_it->second;
        if (neighbor.truth_status == "superseded" || neighbor.truth_status == "contradicted") {
            continue;
        }

        const auto neighbor_token_vec = tokenize(indexable_text(neighbor));
        const std::unordered_set<std::string> neighbor_tokens(neighbor_token_vec.begin(),
                                                              neighbor_token_vec.end());
        std::size_t matched = 0;
        for (const auto& token : query_tokens) {
            if (neighbor_tokens.contains(token)) {
                ++matched;
            }
        }
        const float focus_support = query_tokens.empty()
            ? 0.0F
            : clamp_unit(static_cast<float>(matched) / static_cast<float>(query_tokens.size()));
        float relation_bonus = 0.0F;
        if (wants_why && (edge.relation == "explains" || edge.relation == "causal_support")) {
            relation_bonus += 0.22F;
        }
        if (wants_why && edge.relation == "depends_on") {
            relation_bonus += 0.10F;
        }
        if (wants_how && (edge.relation == "procedural_support" || edge.relation == "explains")) {
            relation_bonus += 0.20F;
        }
        if (wants_how && edge.relation == "depends_on") {
            relation_bonus += 0.08F;
        }
        if (wants_dependency && edge.relation == "depends_on") {
            relation_bonus += 0.24F;
        }
        if (wants_dependency &&
            (edge.relation == "explains" || edge.relation == "causal_support")) {
            relation_bonus += 0.10F;
        }
        if (wants_usage && edge.relation == "uses") {
            relation_bonus += 0.22F;
        }
        if (wants_usage &&
            (edge.relation == "procedural_support" || edge.relation == "depends_on" ||
             edge.relation == "explains")) {
            relation_bonus += 0.08F;
        }
        if (wants_production && edge.relation == "produces") {
            relation_bonus += 0.22F;
        }
        if (wants_production &&
            (edge.relation == "explains" || edge.relation == "uses")) {
            relation_bonus += 0.08F;
        }
        if (wants_consumption && edge.relation == "consumes") {
            relation_bonus += 0.22F;
        }
        if (wants_consumption &&
            (edge.relation == "explains" || edge.relation == "uses")) {
            relation_bonus += 0.08F;
        }
        if (wants_location && edge.relation == "located_in") {
            relation_bonus += 0.22F;
        }
        if (wants_location &&
            (edge.relation == "part_of" || edge.relation == "instance_of" ||
             edge.relation == "explains")) {
            relation_bonus += 0.08F;
        }
        if (wants_instance && edge.relation == "instance_of") {
            relation_bonus += 0.22F;
        }
        if (wants_instance &&
            (edge.relation == "part_of" || edge.relation == "composed_of" ||
             edge.relation == "explains")) {
            relation_bonus += 0.08F;
        }
        if (wants_enablement && edge.relation == "enables") {
            relation_bonus += 0.24F;
        }
        if (wants_enablement &&
            (edge.relation == "explains" || edge.relation == "procedural_support" ||
             edge.relation == "depends_on")) {
            relation_bonus += 0.08F;
        }
        if (wants_structure &&
            (edge.relation == "part_of" || edge.relation == "composed_of")) {
            relation_bonus += 0.22F;
        }
        if (wants_structure && edge.relation == "explains") {
            relation_bonus += 0.08F;
        }
        if (wants_comparison && edge.relation == "contrasts_with") {
            relation_bonus += 0.22F;
        }
        if (wants_similarity && edge.relation == "related_to") {
            relation_bonus += 0.20F;
        }
        if (wants_similarity &&
            (edge.relation == "explains" || edge.relation == "procedural_support")) {
            relation_bonus += 0.08F;
        }
        if (!preferred_relation.empty()) {
            if (edge.relation == preferred_relation) {
                relation_bonus += 0.10F;
            } else if ((preferred_relation == "depends_on" &&
                        (edge.relation == "explains" || edge.relation == "causal_support" ||
                         edge.relation == "procedural_support")) ||
                       (preferred_relation == "uses" &&
                        (edge.relation == "explains" || edge.relation == "depends_on" ||
                         edge.relation == "procedural_support")) ||
                       (preferred_relation == "produces" &&
                        (edge.relation == "explains" || edge.relation == "uses" ||
                         edge.relation == "consumes")) ||
                       (preferred_relation == "consumes" &&
                        (edge.relation == "explains" || edge.relation == "uses")) ||
                       (preferred_relation == "located_in" &&
                        (edge.relation == "part_of" || edge.relation == "instance_of" ||
                         edge.relation == "explains")) ||
                       (preferred_relation == "instance_of" &&
                        (edge.relation == "part_of" || edge.relation == "composed_of" ||
                         edge.relation == "explains")) ||
                       (preferred_relation == "enables" &&
                        (edge.relation == "explains" || edge.relation == "depends_on" ||
                         edge.relation == "procedural_support")) ||
                       ((preferred_relation == "part_of" || preferred_relation == "composed_of") &&
                        (edge.relation == "explains" || edge.relation == "part_of" ||
                         edge.relation == "composed_of")) ||
                       ((preferred_relation == "explains" || preferred_relation == "causal_support") &&
                        (edge.relation == "depends_on" || edge.relation == "procedural_support" ||
                         edge.relation == "enables")) ||
                       (preferred_relation == "procedural_support" &&
                        (edge.relation == "explains" || edge.relation == "causal_support" ||
                         edge.relation == "depends_on" || edge.relation == "enables"))) {
                relation_bonus += 0.05F;
            }
        }
        if (edge.relation == "related_to") {
            relation_bonus *= wants_similarity ? 0.9F : 0.4F;
        }

        const float trust = clamp_unit(static_cast<float>(neighbor.source_trust));
        const float support = clamp_unit(0.52F * clamp_unit(static_cast<float>(edge.weight)) +
                                         0.28F * focus_support +
                                         0.10F * trust +
                                         relation_bonus);
        if (support <= 0.12F) {
            continue;
        }
        const auto existing = best_by_neighbor.find(neighbor_id);
        if (existing == best_by_neighbor.end() || existing->second.support < support) {
            best_by_neighbor[neighbor_id] = {neighbor, edge, support};
        }
    }

    std::vector<RelatedMemory> related;
    related.reserve(best_by_neighbor.size());
    for (auto& [neighbor_id, item] : best_by_neighbor) {
        (void)neighbor_id;
        related.push_back(item);
    }
    std::sort(related.begin(), related.end(), [](const RelatedMemory& lhs, const RelatedMemory& rhs) {
        if (lhs.support == rhs.support) {
            return lhs.node.content.size() < rhs.node.content.size();
        }
        return lhs.support > rhs.support;
    });
    if (related.size() > static_cast<std::size_t>(limit)) {
        related.resize(static_cast<std::size_t>(limit));
    }
    return related;
}

std::string KnowledgeBase::explain_retrieval(const RetrievedMemory& item) const {
    std::vector<std::pair<float, std::string>> reasons;
    reasons.push_back({item.score.lexical, "keyword overlap"});
    reasons.push_back({item.score.dense, "semantic similarity"});
    reasons.push_back({item.score.focus_coverage, "focus coverage"});
    reasons.push_back({item.score.phrase, "phrase match"});
    reasons.push_back({item.score.neighbor_support, "neighbor support"});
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
        // Decay is measured from last_decayed_at rather than last_accessed_at so
        // repeated calls to decay_memories do not double-compound the same interval.
        const std::int64_t anchor = node.last_decayed_at > 0 ? node.last_decayed_at
                                                             : (node.created_at > 0 ? node.created_at : current_time);
        const std::int64_t delta_seconds = std::max<std::int64_t>(0, current_time - anchor);
        const double delta_days = static_cast<double>(delta_seconds) / (60.0 * 60.0 * 24.0);
        if (delta_days <= 0.0) {
            node.last_decayed_at = current_time;
            continue;
        }
        const double retention = std::exp(-(delta_days * node.decay_rate) /
                                          (1.0 + std::log1p(std::max(0, node.use_count))));
        node.salience = std::clamp(node.salience * retention, kSalienceFloor, 1.0);
        node.last_decayed_at = current_time;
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
        write_scalar(out, node.last_decayed_at);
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

    const std::uint64_t schema_count = static_cast<std::uint64_t>(relation_schemas_.size());
    write_scalar(out, schema_count);
    for (const auto& [fact_key, schema] : relation_schemas_) {
        write_string(out, fact_key);
        write_string(out, schema.schema_node_id);
        write_string(out, schema.relation_name);
        write_string(out, schema.canonical_pattern);

        const std::uint64_t role_count = static_cast<std::uint64_t>(schema.role_labels.size());
        write_scalar(out, role_count);
        for (const auto& role : schema.role_labels) {
            write_string(out, role);
        }

        const std::uint64_t hint_count = static_cast<std::uint64_t>(schema.compatibility_hints.size());
        write_scalar(out, hint_count);
        for (const auto& hint : schema.compatibility_hints) {
            write_string(out, hint);
        }

        const std::uint64_t example_count = static_cast<std::uint64_t>(schema.example_node_ids.size());
        write_scalar(out, example_count);
        for (const auto& example_id : schema.example_node_ids) {
            write_string(out, example_id);
        }

        const std::uint64_t negative_example_count =
            static_cast<std::uint64_t>(schema.negative_example_node_ids.size());
        write_scalar(out, negative_example_count);
        for (const auto& example_id : schema.negative_example_node_ids) {
            write_string(out, example_id);
        }
        write_scalar(out, schema.transfer_attempts);
        write_scalar(out, schema.transfer_successes);
        write_scalar(out, schema.transfer_failures);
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
                !read_scalar(binary, node.created_at) || !read_scalar(binary, node.last_accessed_at)) {
                clear();
                return false;
            }
            if (version >= 4) {
                if (!read_scalar(binary, node.last_decayed_at)) {
                    clear();
                    return false;
                }
            } else {
                node.last_decayed_at = node.last_accessed_at;
            }
            if (!read_string(binary, node.source_id) || !read_string(binary, node.source_type) ||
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
            node.last_decayed_at = node.created_at;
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

    if (version >= 5) {
        std::uint64_t schema_count = 0;
        if (!read_scalar(binary, schema_count)) {
            clear();
            return false;
        }
        for (std::uint64_t index = 0; index < schema_count; ++index) {
            RelationSchema schema;
            if (!read_string(binary, schema.fact_key) ||
                !read_string(binary, schema.schema_node_id) ||
                !read_string(binary, schema.relation_name) ||
                !read_string(binary, schema.canonical_pattern)) {
                clear();
                return false;
            }

            std::uint64_t role_count = 0;
            if (!read_scalar(binary, role_count)) {
                clear();
                return false;
            }
            for (std::uint64_t role_index = 0; role_index < role_count; ++role_index) {
                std::string role;
                if (!read_string(binary, role)) {
                    clear();
                    return false;
                }
                schema.role_labels.push_back(std::move(role));
            }

            std::uint64_t hint_count = 0;
            if (!read_scalar(binary, hint_count)) {
                clear();
                return false;
            }
            for (std::uint64_t hint_index = 0; hint_index < hint_count; ++hint_index) {
                std::string hint;
                if (!read_string(binary, hint)) {
                    clear();
                    return false;
                }
                schema.compatibility_hints.push_back(std::move(hint));
            }

            std::uint64_t example_count = 0;
            if (!read_scalar(binary, example_count)) {
                clear();
                return false;
            }
            for (std::uint64_t example_index = 0; example_index < example_count; ++example_index) {
                std::string example_id;
                if (!read_string(binary, example_id)) {
                    clear();
                    return false;
                }
                schema.example_node_ids.push_back(std::move(example_id));
            }

            if (version >= 6) {
                std::uint64_t negative_example_count = 0;
                if (!read_scalar(binary, negative_example_count)) {
                    clear();
                    return false;
                }
                for (std::uint64_t example_index = 0; example_index < negative_example_count; ++example_index) {
                    std::string example_id;
                    if (!read_string(binary, example_id)) {
                        clear();
                        return false;
                    }
                    schema.negative_example_node_ids.push_back(std::move(example_id));
                }
                if (!read_scalar(binary, schema.transfer_attempts) ||
                    !read_scalar(binary, schema.transfer_successes) ||
                    !read_scalar(binary, schema.transfer_failures)) {
                    clear();
                    return false;
                }
            }

            relation_schemas_.emplace(schema.fact_key, std::move(schema));
        }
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
    std::unordered_set<std::string> seen_raw;
    std::unordered_set<std::string> seen_filtered;
    std::string token;
    auto emit = [&](const std::string& candidate) {
        if (candidate.size() <= 1) {
            return;
        }
        if (seen_raw.insert(candidate).second) {
            raw_tokens.push_back(candidate);
        }
        if (!stop_words_.contains(candidate) && seen_filtered.insert(candidate).second) {
            filtered_tokens.push_back(candidate);
        }
    };

    auto normalized_relation_lemma = [](const std::string& candidate) -> std::string {
        if (candidate == "uses" || candidate == "used" || candidate == "using") {
            return "use";
        }
        if (candidate == "produces" || candidate == "produced" || candidate == "producing") {
            return "produce";
        }
        if (candidate == "consumes" || candidate == "consumed" || candidate == "consuming") {
            return "consume";
        }
        if (candidate == "depends" || candidate == "depended" || candidate == "depending") {
            return "depend";
        }
        if (candidate == "requires" || candidate == "required" || candidate == "requiring") {
            return "require";
        }
        if (candidate == "enables" || candidate == "enabled" || candidate == "enabling") {
            return "enable";
        }
        if (candidate == "located" || candidate == "locates" || candidate == "locating") {
            return "locate";
        }
        if (candidate == "generates" || candidate == "generated" || candidate == "generating") {
            return "generate";
        }
        return {};
    };

    while (iss >> token) {
        if (token.size() <= 1) {
            continue;
        }
        emit(token);
        if (const std::string lemma = normalized_relation_lemma(token); !lemma.empty()) {
            emit(lemma);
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

float KnowledgeBase::cosine_similarity(const std::vector<float>& a, const std::vector<float>& b) {
    if (a.size() != b.size() || a.empty()) {
        return 0.0F;
    }
    float dot = 0.0F;
    float norm_a = 0.0F;
    float norm_b = 0.0F;
    for (std::size_t index = 0; index < a.size(); ++index) {
        dot += a[index] * b[index];
        norm_a += a[index] * a[index];
        norm_b += b[index] * b[index];
    }
    const float denom = std::sqrt(norm_a) * std::sqrt(norm_b);
    if (denom <= std::numeric_limits<float>::epsilon()) {
        return 0.0F;
    }
    return std::max(0.0F, dot / denom);
}

float KnowledgeBase::dot_product(const std::vector<float>& a, const std::vector<float>& b) {
    if (a.size() != b.size() || a.empty()) {
        return 0.0F;
    }
    float dot = 0.0F;
    for (std::size_t index = 0; index < a.size(); ++index) {
        dot += a[index] * b[index];
    }
    return std::max(0.0F, dot);
}

float KnowledgeBase::idf(const std::string& term) const {
    const std::size_t total_docs = std::max<std::size_t>(1, nodes_.size());
    std::size_t df = 0;
    if (const auto it = document_frequency_.find(term); it != document_frequency_.end()) {
        df = it->second;
    }
    return static_cast<float>(std::log((static_cast<double>(total_docs) + 1.0) /
                                        (static_cast<double>(df) + 1.0)) + 1.0);
}

std::string KnowledgeBase::indexable_text(const MemoryNode& node) const {
    std::ostringstream oss;
    oss << node.fact_key << ' '
        << node.prompt << ' '
        << node.content << ' '
        << node.author << ' '
        << node.title << ' '
        << node.topic << ' '
        << node.subtopic << ' '
        << node.source_path;
    return oss.str();
}

void KnowledgeBase::update_document_frequency(const MemoryNode& node, int delta) {
    const auto tokens = tokenize(indexable_text(node));
    std::unordered_set<std::string> unique_tokens(tokens.begin(), tokens.end());
    for (const auto& token : unique_tokens) {
        auto it = document_frequency_.find(token);
        if (delta > 0) {
            if (it == document_frequency_.end()) {
                document_frequency_[token] = 1;
            } else {
                it->second += 1;
            }
        } else if (delta < 0 && it != document_frequency_.end()) {
            if (it->second <= 1) {
                document_frequency_.erase(it);
            } else {
                it->second -= 1;
            }
        }
    }
}

std::vector<MemoryNode> KnowledgeBase::top_salient_nodes(std::size_t limit) const {
    std::vector<MemoryNode> result;
    result.reserve(nodes_.size());
    for (const auto& [id, node] : nodes_) {
        (void)id;
        if (node.truth_status == "superseded" || node.truth_status == "contradicted") {
            continue;
        }
        result.push_back(node);
    }
    std::sort(result.begin(), result.end(), [](const MemoryNode& lhs, const MemoryNode& rhs) {
        if (lhs.salience == rhs.salience) {
            return lhs.confidence_db > rhs.confidence_db;
        }
        return lhs.salience > rhs.salience;
    });
    if (result.size() > limit) {
        result.resize(limit);
    }
    return result;
}

std::size_t KnowledgeBase::auto_link_related(const std::string& seed_id, std::size_t max_new_edges) {
    // Skip linear auto-linking on very large KBs — it becomes O(N) per insert
    // and dominates bulk loading. Graph edges can still be added manually or
    // rebuilt via an offline consolidation pass.
    if (nodes_.size() > kAutoLinkMaxKbSize) {
        return 0;
    }
    const auto seed_it = nodes_.find(seed_id);
    if (seed_it == nodes_.end()) {
        return 0;
    }
    const MemoryNode& seed = seed_it->second;
    const auto seed_tokens_vec = tokenize(indexable_text(seed));
    if (seed_tokens_vec.empty()) {
        return 0;
    }
    const std::unordered_set<std::string> seed_tokens(seed_tokens_vec.begin(), seed_tokens_vec.end());

    std::unordered_set<std::string> already_linked;
    if (const auto adj_it = adjacency_.find(seed_id); adj_it != adjacency_.end()) {
        for (const std::size_t edge_idx : adj_it->second) {
            const auto& edge = edges_[edge_idx];
            already_linked.insert(edge.source_id == seed_id ? edge.target_id : edge.source_id);
        }
    }

    std::vector<std::pair<float, std::string>> candidates;
    candidates.reserve(nodes_.size());
    for (const auto& [id, other] : nodes_) {
        if (id == seed_id || already_linked.contains(id)) {
            continue;
        }
        if (other.truth_status == "superseded" || other.truth_status == "contradicted") {
            continue;
        }

        const auto other_tokens_vec = tokenize(indexable_text(other));
        if (other_tokens_vec.empty()) {
            continue;
        }
        const std::unordered_set<std::string> other_tokens(other_tokens_vec.begin(), other_tokens_vec.end());

        std::size_t intersect = 0;
        for (const auto& token : seed_tokens) {
            if (other_tokens.contains(token)) {
                ++intersect;
            }
        }
        const std::size_t union_size = seed_tokens.size() + other_tokens.size() - intersect;
        if (union_size == 0) {
            continue;
        }
        const float jaccard = static_cast<float>(intersect) / static_cast<float>(union_size);

        float score = jaccard;
        if (!seed.topic.empty() && !other.topic.empty() &&
            normalize(seed.topic) == normalize(other.topic)) {
            score += 0.15F;
        }
        if (!seed.author.empty() && !other.author.empty() &&
            normalize(seed.author) == normalize(other.author)) {
            score += 0.05F;
        }

        if (score >= kAutoLinkMinOverlap) {
            candidates.emplace_back(score, id);
        }
    }

    std::sort(candidates.begin(), candidates.end(), [](const auto& lhs, const auto& rhs) {
        return lhs.first > rhs.first;
    });

    std::size_t created = 0;
    for (const auto& [score, target_id] : candidates) {
        if (created >= max_new_edges) {
            break;
        }
        MemoryEdge edge;
        edge.source_id = seed_id;
        edge.target_id = target_id;
        edge.relation = infer_edge_relation(seed, nodes_.at(target_id));
        edge.weight = static_cast<double>(clamp_unit(score));
        const std::size_t idx = edges_.size();
        edges_.push_back(edge);
        adjacency_[edge.source_id].push_back(idx);
        adjacency_[edge.target_id].push_back(idx);
        ++created;
    }
    return created;
}

bool KnowledgeBase::forget_node(const std::string& node_id) {
    const auto it = nodes_.find(node_id);
    if (it == nodes_.end()) {
        return false;
    }

    update_document_frequency(it->second, -1);
    fingerprint_to_id_.erase(make_fingerprint(it->second.prompt, it->second.content));

    for (auto schema_it = relation_schemas_.begin(); schema_it != relation_schemas_.end();) {
        auto& schema = schema_it->second;
        if (schema.schema_node_id == node_id) {
            schema_it = relation_schemas_.erase(schema_it);
            continue;
        }
        schema.example_node_ids.erase(
            std::remove(schema.example_node_ids.begin(), schema.example_node_ids.end(), node_id),
            schema.example_node_ids.end());
        schema.negative_example_node_ids.erase(
            std::remove(schema.negative_example_node_ids.begin(),
                        schema.negative_example_node_ids.end(),
                        node_id),
            schema.negative_example_node_ids.end());
        ++schema_it;
    }

    nodes_.erase(it);

    std::vector<MemoryEdge> remaining;
    remaining.reserve(edges_.size());
    for (const auto& edge : edges_) {
        if (edge.source_id != node_id && edge.target_id != node_id) {
            remaining.push_back(edge);
        }
    }
    edges_ = std::move(remaining);

    adjacency_.clear();
    for (std::size_t idx = 0; idx < edges_.size(); ++idx) {
        adjacency_[edges_[idx].source_id].push_back(idx);
        adjacency_[edges_[idx].target_id].push_back(idx);
    }
    return true;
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

float KnowledgeBase::neighbor_focus_support_score(const MemoryNode& node,
                                                  const std::vector<std::string>& query_tokens,
                                                  int max_depth) const {
    if (query_tokens.empty() || max_depth <= 0) {
        return 0.0F;
    }

    const auto adj_it = adjacency_.find(node.id);
    if (adj_it == adjacency_.end()) {
        return 0.0F;
    }

    struct FrontierItem {
        std::string node_id;
        int depth = 1;
        float path_weight = 1.0F;
    };

    std::unordered_set<std::string> seen;
    seen.insert(node.id);
    std::vector<FrontierItem> frontier;
    for (const std::size_t edge_idx : adj_it->second) {
        const auto& edge = edges_[edge_idx];
        const std::string& neighbor_id = edge.source_id == node.id ? edge.target_id : edge.source_id;
        if (!seen.insert(neighbor_id).second) {
            continue;
        }
        frontier.push_back({neighbor_id, 1, clamp_unit(static_cast<float>(edge.weight))});
    }

    std::unordered_map<std::string, float> token_best_support;
    float strongest_neighbor = 0.0F;

    for (std::size_t index = 0; index < frontier.size(); ++index) {
        const FrontierItem current = frontier[index];
        const auto node_it = nodes_.find(current.node_id);
        if (node_it == nodes_.end()) {
            continue;
        }
        const MemoryNode& neighbor = node_it->second;
        if (neighbor.truth_status == "superseded" || neighbor.truth_status == "contradicted") {
            continue;
        }

        const auto neighbor_tokens = tokenize(indexable_text(neighbor));
        const std::unordered_set<std::string> neighbor_token_set(neighbor_tokens.begin(), neighbor_tokens.end());
        const float depth_decay = std::pow(0.68F, static_cast<float>(current.depth - 1));
        const float support_scale = clamp_unit(current.path_weight * depth_decay);

        std::size_t matched = 0;
        for (const auto& token : query_tokens) {
            if (neighbor_token_set.contains(token)) {
                ++matched;
                auto it = token_best_support.find(token);
                if (it == token_best_support.end()) {
                    token_best_support.emplace(token, support_scale);
                } else {
                    it->second = std::max(it->second, support_scale);
                }
            }
        }
        if (!query_tokens.empty() && matched > 0) {
            strongest_neighbor = std::max(
                strongest_neighbor,
                clamp_unit(static_cast<float>(matched) / static_cast<float>(query_tokens.size()) * support_scale));
        }

        if (current.depth >= max_depth) {
            continue;
        }
        const auto next_adj_it = adjacency_.find(current.node_id);
        if (next_adj_it == adjacency_.end()) {
            continue;
        }
        for (const std::size_t edge_idx : next_adj_it->second) {
            const auto& edge = edges_[edge_idx];
            const std::string& next_id = edge.source_id == current.node_id ? edge.target_id : edge.source_id;
            if (!seen.insert(next_id).second) {
                continue;
            }
            const float next_weight =
                clamp_unit(current.path_weight * clamp_unit(static_cast<float>(edge.weight)));
            frontier.push_back({next_id, current.depth + 1, next_weight});
        }
    }

    if (token_best_support.empty()) {
        return 0.0F;
    }

    float coverage = 0.0F;
    for (const auto& token : query_tokens) {
        if (const auto it = token_best_support.find(token); it != token_best_support.end()) {
            coverage += it->second;
        }
    }
    coverage = clamp_unit(coverage / static_cast<float>(query_tokens.size()));
    return clamp_unit(0.62F * coverage + 0.38F * strongest_neighbor);
}

std::string KnowledgeBase::infer_edge_relation(const MemoryNode& seed,
                                               const MemoryNode& other) const {
    const std::string normalized_seed = normalize(seed.prompt + " " + seed.content);
    const std::string normalized_other = normalize(other.prompt + " " + other.content);
    const std::string combined = normalized_seed + " " + normalized_other;

    if (contains_any_phrase(combined, {"depends on", "depend on", "requires", "relies on", "needs to"})) {
        return "depends_on";
    }
    if (contains_any_phrase(combined,
                            {"uses", "utilizes", "employs", "used by", "used for"})) {
        return "uses";
    }
    if (contains_any_phrase(combined,
                            {"produces", "generates", "creates", "yields"})) {
        return "produces";
    }
    if (contains_any_phrase(combined,
                            {"consumes", "uses up", "burns", "takes in"})) {
        return "consumes";
    }
    if (contains_any_phrase(combined,
                            {"located in", "found in", "resides in", "lives in", "occurs in"})) {
        return "located_in";
    }
    if (contains_any_phrase(combined,
                            {"is a type of", "is a kind of", "is an example of",
                             "belongs to the class of"})) {
        return "instance_of";
    }
    if (contains_any_phrase(combined,
                            {"enables", "allows", "permits", "makes possible"})) {
        return "enables";
    }
    if (contains_any_phrase(combined,
                            {"part of", "component of", "member of", "belongs to"})) {
        return "part_of";
    }
    if (contains_any_phrase(combined,
                            {"composed of", "consists of", "made of"})) {
        return "composed_of";
    }
    if (contains_any_phrase(combined,
                            {"causes", "caused by", "results in", "leads to", "produces",
                             "stems from", "driven by", "triggered by"})) {
        return "causal_support";
    }
    if (contains_any_phrase(combined,
                            {"because", "due to", "therefore", "as a result"})) {
        return "explains";
    }
    if (contains_any_phrase(combined,
                            {"both", "in common", "similar to", "are similar", "share a common",
                             "share the same", "likewise", "just as"})) {
        return "related_to";
    }
    if (contains_any_phrase(combined,
                            {"works by", "happens when", "process", "procedure", "steps", "algorithm"})) {
        return "procedural_support";
    }
    if (contains_any_phrase(combined,
                            {"unlike", "whereas", "in contrast", "however", "rather than",
                             "instead of", "by contrast", "compared with"})) {
        return "contrasts_with";
    }
    if (seed.kind == MemoryKind::Procedural || other.kind == MemoryKind::Procedural) {
        return "procedural_support";
    }
    return "related_to";
}

void KnowledgeBase::rebuild_indexes() {
    fingerprint_to_id_.clear();
    term_frequency_.clear();
    document_frequency_.clear();
    adjacency_.clear();
    next_id_counter_ = 0;
    for (const auto& [id, node] : nodes_) {
        fingerprint_to_id_[make_fingerprint(node.prompt, node.content)] = id;
        const auto tokens = tokenize(indexable_text(node));
        for (const auto& token : tokens) {
            ++term_frequency_[token];
        }
        std::unordered_set<std::string> unique_tokens(tokens.begin(), tokens.end());
        for (const auto& token : unique_tokens) {
            ++document_frequency_[token];
        }
        if (id.starts_with("mem_")) {
            try {
                const auto num = static_cast<std::uint64_t>(std::stoull(id.substr(4)));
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
