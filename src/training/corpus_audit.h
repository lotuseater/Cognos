#pragma once

#include "common/storage_paths.h"

#include <filesystem>
#include <memory>
#include <string>
#include <vector>

namespace cognos {

class CorpusStore;

struct CorpusAuditEntry {
    std::string source_id;
    std::string raw_source_id;
    std::string source_path;
    std::string title;
    std::string coverage_status;
    std::size_t dataset_records = 0;
    std::size_t corpus_chunks = 0;
    bool present_in_corpus = false;
    bool searchable = false;
    bool placeholder_only = false;
    bool duplicate_only = false;
    bool normalized_mismatch = false;
};

struct CorpusAuditReport {
    std::size_t dataset_sources = 0;
    std::size_t corpus_documents = 0;
    std::size_t missing_from_corpus = 0;
    std::size_t placeholder_only = 0;
    std::size_t duplicate_only = 0;
    std::size_t zero_searchable_chunks = 0;
    std::size_t normalized_mismatches = 0;
    std::vector<CorpusAuditEntry> entries;

    [[nodiscard]] bool has_blocking_issues() const;
    [[nodiscard]] std::string summary() const;
};

class CorpusAuditor {
public:
    explicit CorpusAuditor(std::shared_ptr<CorpusStore> store,
                           StorageLayout layout = discover_storage_layout());

    [[nodiscard]] CorpusAuditReport audit(const std::filesystem::path& dataset_path,
                                          const std::filesystem::path& coverage_report_path) const;
    [[nodiscard]] bool write_report(const std::filesystem::path& path,
                                    const CorpusAuditReport& report) const;

private:
    std::shared_ptr<CorpusStore> store_;
    StorageLayout layout_;
};

} // namespace cognos
