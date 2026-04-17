#pragma once

#include <cstdint>
#include <filesystem>
#include <optional>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace cognos {

enum class MemoryKind {
    Unknown,
    Working,
    Episodic,
    Semantic,
    Procedural,
    Visual
};

[[nodiscard]] std::string to_string(MemoryKind kind);
[[nodiscard]] MemoryKind memory_kind_from_string(const std::string& value);

struct MemoryNode {
    std::string id;
    MemoryKind kind = MemoryKind::Unknown;
    std::string type;
    std::string fact_key;
    std::string prompt;
    std::string content;
    std::vector<float> embedding;
    std::vector<float> visual_features;
    double confidence_db = 0.0;
    int use_count = 0;
    bool is_known = false;
    double decay_rate = 0.0;
    double salience = 0.5;
    double source_trust = 0.5;
    std::int64_t created_at = 0;
    std::int64_t last_accessed_at = 0;
    std::int64_t last_decayed_at = 0;
    std::string source_id;
    std::string source_type;
    std::string source_path;
    std::string author;
    std::string title;
    std::string topic;
    std::string subtopic;
    std::string language;
    std::string truth_status = "active";
    std::string supersedes_id;
};

struct MemoryEdge {
    std::string source_id;
    std::string target_id;
    std::string relation;
    double weight = 0.0;
};

struct MemoryMetadata {
    std::string fact_key;
    std::string source_id;
    std::string source_type;
    std::string source_path;
    std::string author;
    std::string title;
    std::string topic;
    std::string subtopic;
    std::string language;
    double source_trust = 0.6;
    double salience = 0.6;
    std::int64_t created_at = 0;
    std::string truth_status = "active";
};

struct RelationSchema {
    std::string fact_key;
    std::string schema_node_id;
    std::string relation_name;
    std::vector<std::string> role_labels;
    std::string canonical_pattern;
    std::vector<std::string> compatibility_hints;
    std::vector<std::string> example_node_ids;
    std::vector<std::string> negative_example_node_ids;
    std::uint32_t transfer_attempts = 0;
    std::uint32_t transfer_successes = 0;
    std::uint32_t transfer_failures = 0;
};

struct RetrievalFilters {
    std::string source_path;
    std::string author;
    std::string title;
    std::string topic;
    std::string subtopic;
    std::string language;
    std::optional<MemoryKind> kind;
};

struct RetrievalScoreBreakdown {
    float lexical = 0.0F;
    float dense = 0.0F;
    float recency = 0.0F;
    float source_trust = 0.0F;
    float graph_proximity = 0.0F;
    float focus_coverage = 0.0F;
    float neighbor_support = 0.0F;
    float usage = 0.0F;
    float confidence = 0.0F;
    float visual = 0.0F;
    float phrase = 0.0F;
    float forgetting_penalty = 0.0F;
    float total = 0.0F;
};

struct RetrievedMemory {
    MemoryNode node;
    RetrievalScoreBreakdown score;
    std::string reason;
};

struct RelatedMemory {
    MemoryNode node;
    MemoryEdge edge;
    float support = 0.0F;
};

struct SchemaAnalogyMatch {
    RelationSchema schema;
    std::vector<MemoryNode> examples;
    float score = 0.0F;
    std::string rationale;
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

    bool assert_structured_fact(const std::string& fact_key,
                                const std::string& fact,
                                MemoryKind kind = MemoryKind::Semantic,
                                const MemoryMetadata& metadata = {},
                                const std::vector<float>& visual = {},
                                double confidence_db = 25.0);

    bool remember_example(const std::string& instruction,
                          const std::string& output,
                          const std::vector<float>& visual = {},
                          double confidence_db = 18.0,
                          const MemoryMetadata& metadata = {});

    bool remember_working(const std::string& summary,
                          const MemoryMetadata& metadata = {},
                          double confidence_db = 14.0);
    bool remember_semantic(const std::string& fact_key,
                           const std::string& fact,
                           const MemoryMetadata& metadata = {},
                           double confidence_db = 20.0);
    bool remember_procedural(const std::string& instruction,
                             const std::string& output,
                             const MemoryMetadata& metadata = {},
                             double confidence_db = 18.0);

    bool remember_episode(const std::string& summary,
                          const MemoryMetadata& metadata = {},
                          double confidence_db = 16.0);
    bool upsert_relation_schema(const RelationSchema& schema);
    [[nodiscard]] std::optional<RelationSchema> get_relation_schema(const std::string& fact_key) const;
    [[nodiscard]] std::vector<MemoryNode> relation_schema_examples(const std::string& fact_key,
                                                                   std::size_t limit = 3) const;
    bool note_relation_schema_outcome(const std::string& fact_key,
                                      bool success,
                                      const std::vector<std::string>& supporting_example_ids = {});
    [[nodiscard]] std::vector<SchemaAnalogyMatch> lookup_relation_analogies(
        const std::string& query,
        std::size_t limit = 3,
        std::size_t examples_per_schema = 2) const;

    [[nodiscard]] bool has_fact(const std::string& fact) const;
    [[nodiscard]] std::optional<std::string> find_node_id_by_fact_key(const std::string& fact_key) const;
    [[nodiscard]] std::vector<MemoryNode> retrieve_relevant(
        const std::string& query,
        const std::vector<float>& query_visual = {},
        int limit = 3) const;

    [[nodiscard]] std::vector<RetrievedMemory> retrieve_relevant_detailed(
        const std::string& query,
        const std::vector<float>& query_visual = {},
        int limit = 3,
        const RetrievalFilters& filters = {}) const;
    [[nodiscard]] std::vector<RelatedMemory> related_memories(const std::string& node_id,
                                                              const std::string& query = {},
                                                              int limit = 3) const;
    [[nodiscard]] std::vector<RelatedMemory> best_relation_chain(const std::string& node_id,
                                                                 const std::string& query,
                                                                 int max_depth = 2,
                                                                 int beam_width = 4) const;

    [[nodiscard]] std::string explain_retrieval(const RetrievedMemory& item) const;

    void set_bulk_ingest_mode(bool enabled);
    [[nodiscard]] bool bulk_ingest_mode() const;

    void note_memory_access(const std::string& node_id);
    void note_memory_access(const std::vector<std::string>& node_ids);
    void decay_memories();

    [[nodiscard]] std::size_t node_count() const;
    [[nodiscard]] std::size_t edge_count() const;

    [[nodiscard]] std::vector<MemoryNode> top_salient_nodes(std::size_t limit) const;
    [[nodiscard]] std::size_t auto_link_related(const std::string& seed_id,
                                                std::size_t max_new_edges = 5);
    bool forget_node(const std::string& node_id);

    bool save_model(const std::filesystem::path& filepath) const;
    bool load_model(const std::filesystem::path& filepath);

private:
    std::unordered_map<std::string, MemoryNode> nodes_;
    std::vector<MemoryEdge> edges_;
    std::unordered_map<std::string, std::string> fingerprint_to_id_;
    std::unordered_map<std::string, std::size_t> term_frequency_;
    std::unordered_map<std::string, std::size_t> document_frequency_;
    std::unordered_map<std::string, std::vector<std::size_t>> adjacency_;
    std::unordered_map<std::string, RelationSchema> relation_schemas_;
    std::unordered_set<std::string> stop_words_;
    bool bulk_ingest_mode_ = false;
    std::uint64_t next_id_counter_ = 0;

    [[nodiscard]] std::string next_id();
    [[nodiscard]] static std::string normalize(const std::string& text);
    [[nodiscard]] std::vector<std::string> tokenize(const std::string& text) const;
    [[nodiscard]] std::vector<float> compute_embedding(const std::string& text) const;
    [[nodiscard]] static float cosine_similarity(const std::vector<float>& a, const std::vector<float>& b);
    [[nodiscard]] static float dot_product(const std::vector<float>& a, const std::vector<float>& b);
    [[nodiscard]] std::string make_fingerprint(const std::string& prompt, const std::string& content) const;
    [[nodiscard]] static std::int64_t now_ts();
    [[nodiscard]] static bool matches_filters(const MemoryNode& node, const RetrievalFilters& filters);
    [[nodiscard]] float graph_proximity_score(const MemoryNode& node,
                                              const std::vector<std::string>& query_tokens) const;
    [[nodiscard]] float neighbor_focus_support_score(const MemoryNode& node,
                                                     const std::vector<std::string>& query_tokens,
                                                     int max_depth = 2) const;
    [[nodiscard]] std::vector<RelatedMemory> related_memories_filtered(
        const std::string& node_id,
        const std::string& query,
        int limit,
        const std::unordered_set<std::string>& excluded_ids,
        std::string_view preferred_relation = {}) const;
    [[nodiscard]] std::string infer_edge_relation(const MemoryNode& seed,
                                                  const MemoryNode& other) const;
    [[nodiscard]] float idf(const std::string& term) const;
    [[nodiscard]] std::string indexable_text(const MemoryNode& node) const;
    void update_document_frequency(const MemoryNode& node, int delta);
    void rebuild_indexes();
    bool load_legacy_model(const std::filesystem::path& filepath);
};

} // namespace cognos
