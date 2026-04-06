#include "memory/knowledge_base.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <fstream>
#include <iostream>
#include <limits>
#include <set>
#include <sstream>

namespace cognos {
namespace fs = std::filesystem;

namespace {

constexpr std::uint32_t kModelMagic = 0x43474E53; // CGNS
constexpr std::uint32_t kModelVersion = 2;
constexpr std::size_t kEmbeddingDim = 256;

void write_string(std::ofstream& out, const std::string& value) {
    const std::uint64_t size = static_cast<std::uint64_t>(value.size());
    out.write(reinterpret_cast<const char*>(&size), sizeof(size));
    out.write(value.data(), static_cast<std::streamsize>(size));
}

bool read_string(std::ifstream& in, std::string& value) {
    std::uint64_t size = 0;
    if (!in.read(reinterpret_cast<char*>(&size), sizeof(size))) {
        return false;
    }
    value.resize(static_cast<std::size_t>(size));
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

} // namespace

KnowledgeBase::KnowledgeBase()
    : stop_words_{"the", "a", "an", "is", "at", "to", "of", "and", "in", "it", "who",
                  "are", "you", "what", "was", "for", "on", "with", "this", "that", "from"} {}

void KnowledgeBase::clear() {
    nodes_.clear();
    edges_.clear();
    fingerprint_to_id_.clear();
    term_frequency_.clear();
}

bool KnowledgeBase::add_node(const MemoryNode& node) {
    const std::string fingerprint = make_fingerprint(node.prompt, node.content);
    if (auto it = fingerprint_to_id_.find(fingerprint); it != fingerprint_to_id_.end()) {
        auto existing = nodes_.find(it->second);
        if (existing != nodes_.end()) {
            existing->second.use_count = std::max(existing->second.use_count, node.use_count);
            existing->second.confidence_db = std::max(existing->second.confidence_db, node.confidence_db);
            if (existing->second.visual_features.empty() && !node.visual_features.empty()) {
                existing->second.visual_features = node.visual_features;
            }
        }
        return false;
    }

    nodes_.emplace(node.id, node);
    fingerprint_to_id_[fingerprint] = node.id;
    for (const auto& token : tokenize(node.prompt + " " + node.content)) {
        ++term_frequency_[token];
    }
    return true;
}

void KnowledgeBase::add_edge(const MemoryEdge& edge) {
    edges_.push_back(edge);
}

bool KnowledgeBase::assert_fact(const std::string& fact,
                                const std::vector<float>& visual,
                                double confidence_db) {
    MemoryNode node;
    node.id = next_id();
    node.type = visual.empty() ? "fact" : "multi_modal_fact";
    node.prompt.clear();
    node.content = fact;
    node.embedding = compute_embedding(fact);
    node.visual_features = visual;
    node.confidence_db = confidence_db;
    node.use_count = 1;
    node.is_known = true;
    node.decay_rate = 0.01;
    return add_node(node);
}

bool KnowledgeBase::remember_example(const std::string& instruction,
                                     const std::string& output,
                                     const std::vector<float>& visual,
                                     double confidence_db) {
    MemoryNode node;
    node.id = next_id();
    node.type = visual.empty() ? "training_example" : "multi_modal_example";
    node.prompt = instruction;
    node.content = output;
    node.embedding = compute_embedding(instruction + "\n" + output);
    node.visual_features = visual;
    node.confidence_db = confidence_db;
    node.use_count = 1;
    node.is_known = false;
    node.decay_rate = 0.02;
    return add_node(node);
}

bool KnowledgeBase::has_fact(const std::string& fact) const {
    const std::string needle = normalize(fact);
    for (const auto& [id, node] : nodes_) {
        (void)id;
        const std::string haystack = normalize(node.prompt + " " + node.content);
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

    if (limit <= 0) {
        return {};
    }

    const auto query_tokens = tokenize(query);
    const auto query_embedding = compute_embedding(query);

    struct ScoredNode {
        float score;
        const MemoryNode* node;
    };

    std::vector<ScoredNode> scored;
    scored.reserve(nodes_.size());

    for (const auto& [id, node] : nodes_) {
        (void)id;
        const auto combined_text = node.prompt + " " + node.content;
        const auto node_tokens = tokenize(combined_text);
        const std::set<std::string> node_token_set(node_tokens.begin(), node_tokens.end());

        float keyword_score = 0.0F;
        for (const auto& token : query_tokens) {
            if (node_token_set.contains(token)) {
                keyword_score += 1.0F;
                const auto freq_it = term_frequency_.find(token);
                if (freq_it != term_frequency_.end() && freq_it->second > 0) {
                    keyword_score += 1.0F / static_cast<float>(freq_it->second);
                }
            }
        }

        const float semantic_score = vector_similarity(query_embedding, node.embedding);
        float visual_score = 0.0F;
        if (!query_visual.empty() && !node.visual_features.empty()) {
            visual_score = vector_similarity(query_visual, node.visual_features);
        }

        const float confidence_bonus = static_cast<float>(node.confidence_db / 100.0);
        float total_score = semantic_score * 2.5F + keyword_score * 1.5F + visual_score * 2.0F + confidence_bonus;
        if (!node.prompt.empty() && normalize(query) == normalize(node.prompt)) {
            total_score += 5.0F;
        }
        if (total_score > 0.45F) {
            scored.push_back({total_score, &node});
        }
    }

    std::sort(scored.begin(), scored.end(), [](const ScoredNode& lhs, const ScoredNode& rhs) {
        if (lhs.score == rhs.score) {
            return lhs.node->content.size() < rhs.node->content.size();
        }
        return lhs.score > rhs.score;
    });

    std::vector<MemoryNode> result;
    const std::size_t capped_limit = static_cast<std::size_t>(limit);
    for (std::size_t index = 0; index < std::min(capped_limit, scored.size()); ++index) {
        result.push_back(*scored[index].node);
    }
    return result;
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
        std::cerr << "[KnowledgeBase] Failed to open model for writing: " << filepath << '\n';
        return false;
    }

    out.write(reinterpret_cast<const char*>(&kModelMagic), sizeof(kModelMagic));
    out.write(reinterpret_cast<const char*>(&kModelVersion), sizeof(kModelVersion));

    const std::uint64_t node_count = static_cast<std::uint64_t>(nodes_.size());
    out.write(reinterpret_cast<const char*>(&node_count), sizeof(node_count));

    for (const auto& [id, node] : nodes_) {
        (void)id;
        write_string(out, node.id);
        write_string(out, node.type);
        write_string(out, node.prompt);
        write_string(out, node.content);
        write_vector(out, node.embedding);
        write_vector(out, node.visual_features);
        out.write(reinterpret_cast<const char*>(&node.confidence_db), sizeof(node.confidence_db));
        out.write(reinterpret_cast<const char*>(&node.use_count), sizeof(node.use_count));
        out.write(reinterpret_cast<const char*>(&node.is_known), sizeof(node.is_known));
        out.write(reinterpret_cast<const char*>(&node.decay_rate), sizeof(node.decay_rate));
    }

    const std::uint64_t edge_count = static_cast<std::uint64_t>(edges_.size());
    out.write(reinterpret_cast<const char*>(&edge_count), sizeof(edge_count));
    for (const auto& edge : edges_) {
        write_string(out, edge.source_id);
        write_string(out, edge.target_id);
        write_string(out, edge.relation);
        out.write(reinterpret_cast<const char*>(&edge.weight), sizeof(edge.weight));
    }

    return static_cast<bool>(out);
}

bool KnowledgeBase::load_model(const fs::path& filepath) {
    std::ifstream in(filepath, std::ios::binary);
    if (!in.is_open()) {
        return false;
    }

    std::uint32_t magic = 0;
    if (!in.read(reinterpret_cast<char*>(&magic), sizeof(magic))) {
        return false;
    }
    in.close();

    if (magic != kModelMagic) {
        return load_legacy_model(filepath);
    }

    std::ifstream binary(filepath, std::ios::binary);
    if (!binary.is_open()) {
        return false;
    }

    clear();

    std::uint32_t version = 0;
    binary.read(reinterpret_cast<char*>(&magic), sizeof(magic));
    binary.read(reinterpret_cast<char*>(&version), sizeof(version));
    if (version > kModelVersion) {
        std::cerr << "[KnowledgeBase] Unsupported model version: " << version << '\n';
        clear();
        return false;
    }

    std::uint64_t node_count = 0;
    if (!binary.read(reinterpret_cast<char*>(&node_count), sizeof(node_count))) {
        clear();
        return false;
    }

    for (std::uint64_t index = 0; index < node_count; ++index) {
        MemoryNode node;
        if (!read_string(binary, node.id) || !read_string(binary, node.type) ||
            !read_string(binary, node.prompt) || !read_string(binary, node.content) ||
            !read_vector(binary, node.embedding) || !read_vector(binary, node.visual_features) ||
            !binary.read(reinterpret_cast<char*>(&node.confidence_db), sizeof(node.confidence_db)) ||
            !binary.read(reinterpret_cast<char*>(&node.use_count), sizeof(node.use_count)) ||
            !binary.read(reinterpret_cast<char*>(&node.is_known), sizeof(node.is_known)) ||
            !binary.read(reinterpret_cast<char*>(&node.decay_rate), sizeof(node.decay_rate))) {
            clear();
            return false;
        }
        nodes_.emplace(node.id, node);
    }

    std::uint64_t edge_count = 0;
    if (!binary.read(reinterpret_cast<char*>(&edge_count), sizeof(edge_count))) {
        rebuild_indexes();
        return true;
    }

    for (std::uint64_t index = 0; index < edge_count; ++index) {
        MemoryEdge edge;
        if (!read_string(binary, edge.source_id) ||
            !read_string(binary, edge.target_id) ||
            !read_string(binary, edge.relation) ||
            !binary.read(reinterpret_cast<char*>(&edge.weight), sizeof(edge.weight))) {
            clear();
            return false;
        }
        edges_.push_back(edge);
    }

    rebuild_indexes();
    return true;
}

std::string KnowledgeBase::next_id() const {
    return "mem_" + std::to_string(nodes_.size());
}

std::string KnowledgeBase::normalize(const std::string& text) {
    std::string out;
    out.reserve(text.size());
    for (const unsigned char ch : text) {
        if (std::isalnum(ch) || std::isspace(ch) || ch == '_' || ch == ':') {
            out.push_back(static_cast<char>(std::tolower(ch)));
        } else {
            out.push_back(' ');
        }
    }
    return out;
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
        if (std::find(stop_words_.begin(), stop_words_.end(), token) == stop_words_.end()) {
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
        const std::size_t index = std::hash<std::string>{}(token) % kEmbeddingDim;
        embedding[index] += 1.0F;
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

void KnowledgeBase::rebuild_indexes() {
    fingerprint_to_id_.clear();
    term_frequency_.clear();
    for (const auto& [id, node] : nodes_) {
        fingerprint_to_id_[make_fingerprint(node.prompt, node.content)] = id;
        for (const auto& token : tokenize(node.prompt + " " + node.content)) {
            ++term_frequency_[token];
        }
    }
}

bool KnowledgeBase::load_legacy_model(const fs::path& filepath) {
    std::ifstream in(filepath, std::ios::binary);
    if (!in.is_open()) {
        return false;
    }

    clear();

    std::size_t legacy_node_count = 0;
    if (!in.read(reinterpret_cast<char*>(&legacy_node_count), sizeof(legacy_node_count))) {
        return false;
    }

    for (std::size_t index = 0; index < legacy_node_count; ++index) {
        auto legacy_read_string = [&in]() -> std::string {
            std::size_t size = 0;
            in.read(reinterpret_cast<char*>(&size), sizeof(size));
            std::string value(size, '\0');
            in.read(value.data(), static_cast<std::streamsize>(size));
            return value;
        };

        MemoryNode node;
        node.id = legacy_read_string();
        node.type = legacy_read_string();
        node.content = legacy_read_string();
        node.prompt.clear();

        std::size_t embedding_size = 0;
        in.read(reinterpret_cast<char*>(&embedding_size), sizeof(embedding_size));
        node.embedding.resize(embedding_size);
        if (!node.embedding.empty()) {
            in.read(reinterpret_cast<char*>(node.embedding.data()),
                    static_cast<std::streamsize>(node.embedding.size() * sizeof(float)));
        }

        std::size_t visual_size = 0;
        in.read(reinterpret_cast<char*>(&visual_size), sizeof(visual_size));
        node.visual_features.resize(visual_size);
        if (!node.visual_features.empty()) {
            in.read(reinterpret_cast<char*>(node.visual_features.data()),
                    static_cast<std::streamsize>(node.visual_features.size() * sizeof(float)));
        }

        in.read(reinterpret_cast<char*>(&node.confidence_db), sizeof(node.confidence_db));
        in.read(reinterpret_cast<char*>(&node.use_count), sizeof(node.use_count));
        in.read(reinterpret_cast<char*>(&node.is_known), sizeof(node.is_known));
        in.read(reinterpret_cast<char*>(&node.decay_rate), sizeof(node.decay_rate));

        if (node.embedding.empty()) {
            node.embedding = compute_embedding(node.content);
        }
        nodes_.emplace(node.id, node);
    }

    std::size_t legacy_edge_count = 0;
    if (in.read(reinterpret_cast<char*>(&legacy_edge_count), sizeof(legacy_edge_count))) {
        for (std::size_t index = 0; index < legacy_edge_count; ++index) {
            auto legacy_read_string = [&in]() -> std::string {
                std::size_t size = 0;
                in.read(reinterpret_cast<char*>(&size), sizeof(size));
                std::string value(size, '\0');
                in.read(value.data(), static_cast<std::streamsize>(size));
                return value;
            };
            MemoryEdge edge;
            edge.source_id = legacy_read_string();
            edge.target_id = legacy_read_string();
            edge.relation = legacy_read_string();
            in.read(reinterpret_cast<char*>(&edge.weight), sizeof(edge.weight));
            edges_.push_back(edge);
        }
    }

    rebuild_indexes();
    return true;
}

} // namespace cognos
