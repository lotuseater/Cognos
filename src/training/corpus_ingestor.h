#pragma once

#include "corpus/corpus_store.h"

#include <filesystem>
#include <memory>
#include <string>
#include <vector>

namespace cognos {

struct SourceCoverageEntry {
    std::string source_id;
    std::string source_path;
    std::string title;
    std::string author;
    std::string topic;
    std::string language;
    std::string extraction_method;
    std::string status = "ingested";
    int record_count = 0;
    int page_count = 0;
    bool ocr_used = false;
};

struct IngestReport {
    std::size_t examples_seen = 0;
    std::size_t examples_ingested = 0;
    std::size_t duplicates_skipped = 0;
    std::size_t documents_upserted = 0;
    std::size_t chunks_upserted = 0;
    std::size_t corpus_records = 0;
    std::vector<SourceCoverageEntry> coverage_entries;
};

class CorpusIngestor {
public:
    explicit CorpusIngestor(std::shared_ptr<CorpusStore> store);

    [[nodiscard]] bool ingest_jsonl(const std::filesystem::path& dataset_path,
                                    IngestReport& report,
                                    std::size_t max_examples = 0) const;
    [[nodiscard]] bool write_coverage_report(const std::filesystem::path& path,
                                             const IngestReport& report) const;

private:
    std::shared_ptr<CorpusStore> store_;

    [[nodiscard]] static bool extract_json_string_field(const std::string& line,
                                                        const std::string& key,
                                                        std::string& value);
    [[nodiscard]] static std::string normalize_source_id(std::string source_id,
                                                         const std::string& source_path,
                                                         const std::string& title);
    [[nodiscard]] static std::string fingerprint(const std::string& instruction,
                                                 const std::string& output,
                                                 const std::string& source_id);
    [[nodiscard]] static std::string join_keywords(const std::string& instruction,
                                                   const std::string& output);
};

} // namespace cognos
