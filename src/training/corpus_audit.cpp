#include "training/corpus_audit.h"

#include "common/source_identity.h"
#include "common/text_utils.h"
#include "corpus/corpus_store.h"

#include <algorithm>
#include <fstream>
#include <sstream>
#include <unordered_map>

namespace cognos {
namespace fs = std::filesystem;

namespace {

struct CoverageSnapshot {
    std::string status;
    std::size_t record_count = 0;
};

bool extract_json_string_field(const std::string& line,
                               const std::string& key,
                               std::string& value) {
    const std::string quoted_key = '"' + key + '"';
    const std::size_t key_pos = line.find(quoted_key);
    if (key_pos == std::string::npos) {
        return false;
    }
    std::size_t cursor = line.find(':', key_pos + quoted_key.size());
    if (cursor == std::string::npos) {
        return false;
    }
    ++cursor;
    while (cursor < line.size() && std::isspace(static_cast<unsigned char>(line[cursor]))) {
        ++cursor;
    }
    if (cursor >= line.size() || line[cursor] != '"') {
        return false;
    }
    ++cursor;

    value.clear();
    bool escaped = false;
    for (; cursor < line.size(); ++cursor) {
        const char ch = line[cursor];
        if (escaped) {
            switch (ch) {
                case 'n': value.push_back('\n'); break;
                case 'r': value.push_back('\r'); break;
                case 't': value.push_back('\t'); break;
                case '\\': value.push_back('\\'); break;
                case '"': value.push_back('"'); break;
                default: value.push_back(ch); break;
            }
            escaped = false;
            continue;
        }
        if (ch == '\\') {
            escaped = true;
            continue;
        }
        if (ch == '"') {
            return true;
        }
        value.push_back(ch);
    }
    return false;
}

std::size_t extract_json_uint_field(const std::string& line,
                                    const std::string& key) {
    const std::string quoted_key = '"' + key + '"';
    const std::size_t key_pos = line.find(quoted_key);
    if (key_pos == std::string::npos) {
        return 0;
    }
    std::size_t cursor = line.find(':', key_pos + quoted_key.size());
    if (cursor == std::string::npos) {
        return 0;
    }
    ++cursor;
    while (cursor < line.size() && std::isspace(static_cast<unsigned char>(line[cursor]))) {
        ++cursor;
    }
    std::size_t end = cursor;
    while (end < line.size() && std::isdigit(static_cast<unsigned char>(line[end]))) {
        ++end;
    }
    if (end == cursor) {
        return 0;
    }
    return static_cast<std::size_t>(std::stoull(line.substr(cursor, end - cursor)));
}

std::string json_escape(const std::string& value) {
    std::string escaped;
    escaped.reserve(value.size() + 8);
    for (const char ch : value) {
        switch (ch) {
            case '\\': escaped += "\\\\"; break;
            case '"': escaped += "\\\""; break;
            case '\n': escaped += "\\n"; break;
            case '\r': escaped += "\\r"; break;
            case '\t': escaped += "\\t"; break;
            default: escaped.push_back(ch); break;
        }
    }
    return escaped;
}

std::string source_probe_query(const CorpusAuditEntry& entry) {
    if (!trim(entry.title).empty()) {
        return entry.title;
    }
    if (!trim(entry.source_path).empty()) {
        return fs::path(entry.source_path).stem().string();
    }
    if (!trim(entry.raw_source_id).empty()) {
        return entry.raw_source_id;
    }
    return entry.source_id;
}

std::unordered_map<std::string, CoverageSnapshot> load_coverage_snapshot(const fs::path& path) {
    std::unordered_map<std::string, CoverageSnapshot> snapshot;
    std::ifstream in(path);
    if (!in.is_open()) {
        return snapshot;
    }

    CoverageSnapshot current;
    std::string current_source_id;
    std::string line;
    while (std::getline(in, line)) {
        std::string source_id;
        if (extract_json_string_field(line, "source_id", source_id)) {
            current_source_id = normalize_source_id(source_id, {}, {});
            current = {};
            continue;
        }
        std::string status;
        if (!current_source_id.empty() && extract_json_string_field(line, "status", status)) {
            current.status = status;
            continue;
        }
        if (!current_source_id.empty() && line.find("\"record_count\"") != std::string::npos) {
            current.record_count = extract_json_uint_field(line, "record_count");
            snapshot[current_source_id] = current;
            current_source_id.clear();
        }
    }
    return snapshot;
}

void merge_coverage_snapshot(std::unordered_map<std::string, CoverageSnapshot>& target,
                             const std::unordered_map<std::string, CoverageSnapshot>& incoming) {
    for (const auto& [source_id, snapshot] : incoming) {
        auto& current = target[source_id];
        if (!snapshot.status.empty()) {
            current.status = snapshot.status;
        }
        current.record_count = std::max(current.record_count, snapshot.record_count);
    }
}

} // namespace

bool CorpusAuditReport::has_blocking_issues() const {
    return missing_from_corpus > 0 || zero_searchable_chunks > 0;
}

std::string CorpusAuditReport::summary() const {
    std::ostringstream out;
    out << "dataset_sources=" << dataset_sources
        << ", corpus_documents=" << corpus_documents
        << ", missing_from_corpus=" << missing_from_corpus
        << ", placeholder_only=" << placeholder_only
        << ", duplicate_only=" << duplicate_only
        << ", zero_searchable_chunks=" << zero_searchable_chunks
        << ", normalized_mismatches=" << normalized_mismatches;
    return out.str();
}

CorpusAuditor::CorpusAuditor(std::shared_ptr<CorpusStore> store,
                             StorageLayout layout)
    : store_(std::move(store)),
      layout_(std::move(layout)) {}

CorpusAuditReport CorpusAuditor::audit(const fs::path& dataset_path,
                                       const fs::path& coverage_report_path) const {
    CorpusAuditReport report;
    if (store_ == nullptr || !store_->is_open()) {
        return report;
    }

    auto coverage = load_coverage_snapshot(layout_.dataset_coverage_report_path());
    merge_coverage_snapshot(coverage, load_coverage_snapshot(coverage_report_path));
    const auto corpus_documents = store_->list_documents();
    report.corpus_documents = corpus_documents.size();

    std::unordered_map<std::string, CorpusDocument> corpus_by_source;
    for (const auto& document : corpus_documents) {
        corpus_by_source[document.source_id] = document;
    }

    std::unordered_map<std::string, CorpusAuditEntry> entries;
    std::ifstream in(dataset_path);
    std::string line;
    while (std::getline(in, line)) {
        if (trim(line).empty()) {
            continue;
        }

        std::string instruction;
        std::string output;
        std::string source_id;
        std::string source_path;
        std::string title;
        (void)extract_json_string_field(line, "instruction", instruction);
        (void)extract_json_string_field(line, "output", output);
        (void)extract_json_string_field(line, "source_id", source_id);
        (void)extract_json_string_field(line, "source_path", source_path);
        (void)extract_json_string_field(line, "title", title);

        const std::string normalized_source_id = normalize_source_id(source_id, source_path, title);
        auto& entry = entries[normalized_source_id];
        if (entry.source_id.empty()) {
            entry.source_id = normalized_source_id;
            entry.raw_source_id = source_id;
            entry.source_path = source_path;
            entry.title = title;
            entry.normalized_mismatch = !trim(source_id).empty() && normalize_source_id(source_id, {}, {}) != trim(source_id);
        }
        ++entry.dataset_records;
        entry.placeholder_only = entry.dataset_records == 1
            ? looks_like_placeholder_content(output)
            : (entry.placeholder_only && looks_like_placeholder_content(output));
    }

    report.dataset_sources = entries.size();
    for (auto& [source_id, entry] : entries) {
        if (const auto coverage_it = coverage.find(source_id); coverage_it != coverage.end()) {
            entry.coverage_status = coverage_it->second.status;
            if (coverage_it->second.record_count > 0) {
                entry.dataset_records = std::max(entry.dataset_records, coverage_it->second.record_count);
            }
        } else {
            entry.coverage_status = "unknown";
        }

        if (const auto corpus_it = corpus_by_source.find(source_id); corpus_it != corpus_by_source.end()) {
            entry.present_in_corpus = true;
            entry.corpus_chunks = static_cast<std::size_t>(std::max(0, corpus_it->second.chunk_count));
        }

        entry.duplicate_only =
            !entry.present_in_corpus &&
            entry.coverage_status.find("duplicate") != std::string::npos;

        if (entry.present_in_corpus && entry.corpus_chunks > 0) {
            const auto search_results = store_->search_chunks(source_probe_query(entry), 3);
            entry.searchable = std::any_of(search_results.begin(), search_results.end(),
                                           [&](const CorpusSearchResult& result) {
                                               return result.document.source_id == entry.source_id;
                                           });
        }

        if (!entry.placeholder_only && !entry.duplicate_only && !entry.present_in_corpus) {
            ++report.missing_from_corpus;
        }
        if (entry.placeholder_only) {
            ++report.placeholder_only;
        }
        if (entry.duplicate_only) {
            ++report.duplicate_only;
        }
        if (entry.present_in_corpus && entry.corpus_chunks > 0 && !entry.searchable) {
            ++report.zero_searchable_chunks;
        }
        if (entry.normalized_mismatch) {
            ++report.normalized_mismatches;
        }

        report.entries.push_back(entry);
    }

    std::sort(report.entries.begin(), report.entries.end(), [](const auto& lhs, const auto& rhs) {
        if (lhs.present_in_corpus != rhs.present_in_corpus) {
            return !lhs.present_in_corpus;
        }
        if (lhs.searchable != rhs.searchable) {
            return !lhs.searchable;
        }
        return lhs.source_id < rhs.source_id;
    });
    return report;
}

bool CorpusAuditor::write_report(const fs::path& path,
                                 const CorpusAuditReport& report) const {
    std::error_code ec;
    fs::create_directories(path.parent_path(), ec);
    std::ofstream out(path, std::ios::binary | std::ios::trunc);
    if (!out.is_open()) {
        return false;
    }

    out << "{\n";
    out << "  \"summary\": {\n";
    out << "    \"dataset_sources\": " << report.dataset_sources << ",\n";
    out << "    \"corpus_documents\": " << report.corpus_documents << ",\n";
    out << "    \"missing_from_corpus\": " << report.missing_from_corpus << ",\n";
    out << "    \"placeholder_only\": " << report.placeholder_only << ",\n";
    out << "    \"duplicate_only\": " << report.duplicate_only << ",\n";
    out << "    \"zero_searchable_chunks\": " << report.zero_searchable_chunks << ",\n";
    out << "    \"normalized_mismatches\": " << report.normalized_mismatches << ",\n";
    out << "    \"blocking\": " << (report.has_blocking_issues() ? "true" : "false") << '\n';
    out << "  },\n";
    out << "  \"sources\": [\n";
    for (std::size_t index = 0; index < report.entries.size(); ++index) {
        const auto& entry = report.entries[index];
        out << "    {\n";
        out << "      \"source_id\": \"" << json_escape(entry.source_id) << "\",\n";
        out << "      \"raw_source_id\": \"" << json_escape(entry.raw_source_id) << "\",\n";
        out << "      \"source_path\": \"" << json_escape(entry.source_path) << "\",\n";
        out << "      \"title\": \"" << json_escape(entry.title) << "\",\n";
        out << "      \"coverage_status\": \"" << json_escape(entry.coverage_status) << "\",\n";
        out << "      \"dataset_records\": " << entry.dataset_records << ",\n";
        out << "      \"corpus_chunks\": " << entry.corpus_chunks << ",\n";
        out << "      \"present_in_corpus\": " << (entry.present_in_corpus ? "true" : "false") << ",\n";
        out << "      \"searchable\": " << (entry.searchable ? "true" : "false") << ",\n";
        out << "      \"placeholder_only\": " << (entry.placeholder_only ? "true" : "false") << ",\n";
        out << "      \"duplicate_only\": " << (entry.duplicate_only ? "true" : "false") << ",\n";
        out << "      \"normalized_mismatch\": " << (entry.normalized_mismatch ? "true" : "false") << '\n';
        out << "    }";
        if (index + 1 < report.entries.size()) {
            out << ',';
        }
        out << '\n';
    }
    out << "  ]\n";
    out << "}\n";
    return static_cast<bool>(out);
}

} // namespace cognos
