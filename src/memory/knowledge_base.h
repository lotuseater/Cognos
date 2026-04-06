#pragma once

#include <filesystem>
#include <string>
#include <unordered_map>
#include <vector>

namespace cognos {

struct MemoryNode {
    std::string id;
    std::string type;
    std::string prompt;
    std::string content;
    std::vector<float> embedding;
    std::vector<float> visual_features;
    double confidence_db = 0.0;
    int use_count = 0;
    bool is_known = false;
    double decay_rate = 0.0;
};

struct MemoryEdge {
    std::string source_id;
    std::string target_id;
    std::string relation;
    double weight = 0.0;
};

class KnowledgeBase {
public:
    KnowledgeBase();

    void clear();
    bool add_node(const MemoryNode& node);
    void add_edge(const MemoryEdge& edge);

    bool assert_fact(const std::string& fact,
                     const std::vector<float>& visual = {},
                     double confidence_db = 25.0);

    bool remember_example(const std::string& instruction,
                          const std::string& output,
                          const std::vector<float>& visual = {},
                          double confidence_db = 18.0);

    [[nodiscard]] bool has_fact(const std::string& fact) const;
    [[nodiscard]] std::vector<MemoryNode> retrieve_relevant(
        const std::string& query,
        const std::vector<float>& query_visual = {},
        int limit = 3) const;

    [[nodiscard]] std::size_t node_count() const;
    [[nodiscard]] std::size_t edge_count() const;

    bool save_model(const std::filesystem::path& filepath) const;
    bool load_model(const std::filesystem::path& filepath);

private:
    std::unordered_map<std::string, MemoryNode> nodes_;
    std::vector<MemoryEdge> edges_;
    std::unordered_map<std::string, std::string> fingerprint_to_id_;
    std::unordered_map<std::string, std::size_t> term_frequency_;
    std::vector<std::string> stop_words_;

    [[nodiscard]] std::string next_id() const;
    [[nodiscard]] static std::string normalize(const std::string& text);
    [[nodiscard]] std::vector<std::string> tokenize(const std::string& text) const;
    [[nodiscard]] std::vector<float> compute_embedding(const std::string& text) const;
    [[nodiscard]] static float vector_similarity(const std::vector<float>& a, const std::vector<float>& b);
    [[nodiscard]] std::string make_fingerprint(const std::string& prompt, const std::string& content) const;
    void rebuild_indexes();
    bool load_legacy_model(const std::filesystem::path& filepath);
};

} // namespace cognos
