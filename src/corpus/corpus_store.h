#pragma once

#include <filesystem>
#include <memory>
#include <optional>
#include <string>
#include <vector>

namespace cognos {

struct CorpusDocument {
    std::string source_id;
    std::string source_path;
    std::string title;
    std::string author;
    std::string topic;
    std::string subtopic;
    std::string language;
    std::string source_type;
    std::string extraction_method;
    std::string summary;
    bool ocr_used = false;
    int page_count = 0;
    int chunk_count = 0;
    double quality_score = 0.0;
};

struct CorpusChunk {
    std::string id;
    std::string source_id;
    int chunk_index = 0;
    int page_start = 0;
    int page_end = 0;
    std::string instruction;
    std::string content;
    std::string keywords;
    double confidence = 0.0;
};

struct CorpusSearchResult {
    CorpusDocument document;
    CorpusChunk chunk;
    double score = 0.0;
    std::string snippet;
};

class CorpusStore {
public:
    explicit CorpusStore(std::filesystem::path db_path = {});
    ~CorpusStore();

    bool open(const std::filesystem::path& path);
    void close();
    [[nodiscard]] bool is_open() const;
    [[nodiscard]] const std::filesystem::path& path() const;

    bool ensure_schema();
    bool clear();
    bool begin_write_transaction();
    bool commit_write_transaction();
    bool rollback_write_transaction();
    [[nodiscard]] bool write_transaction_active() const;

    bool upsert_document(const CorpusDocument& document);
    bool upsert_chunk(const CorpusChunk& chunk);
    bool finalize_document_statistics();

    [[nodiscard]] std::size_t document_count() const;
    [[nodiscard]] std::size_t chunk_count() const;
    [[nodiscard]] std::vector<CorpusDocument> list_documents(std::size_t limit = 0) const;
    [[nodiscard]] std::vector<CorpusChunk> list_chunks(const std::string& source_id,
                                                       std::size_t limit = 0) const;
    [[nodiscard]] std::optional<CorpusDocument> get_document(const std::string& source_id) const;
    [[nodiscard]] std::vector<CorpusSearchResult> search_chunks(const std::string& query,
                                                                std::size_t limit = 5) const;

    bool export_dense_index(const std::filesystem::path& output_path) const;

private:
    struct Impl;

    std::unique_ptr<Impl> impl_;
    std::filesystem::path db_path_;

    [[nodiscard]] bool exec(const std::string& sql) const;
};

} // namespace cognos
