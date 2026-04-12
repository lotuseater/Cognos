#include "training/corpus_ingestor.h"

#include "common/source_identity.h"
#include "common/text_utils.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <regex>
#include <sstream>
#include <unordered_map>
#include <unordered_set>

namespace cognos {
namespace fs = std::filesystem;

namespace {

constexpr std::size_t kIngestProgressReportEvery = 5000;

int parse_int_field(const std::string& line, const std::string& key) {
    const std::regex pattern("\"" + key + R"(\"\s*:\s*([0-9]+))");
    std::smatch match;
    if (std::regex_search(line, match, pattern)) {
        return std::stoi(match[1].str());
    }
    return 0;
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

std::string strip_source_banner(const std::string& text) {
    std::string cleaned = trim(text);
    if (cleaned.rfind("[Source:", 0) != 0) {
        return cleaned;
    }
    const std::size_t separator = cleaned.find("\n\n");
    if (separator == std::string::npos) {
        return cleaned;
    }
    return trim(cleaned.substr(separator + 2));
}

double summary_quality_score(const std::string& text) {
    const std::string cleaned = normalize_text(strip_source_banner(text));
    if (cleaned.empty()) {
        return 0.0;
    }

    const std::array<std::string, 7> noisy_markers = {
        "digital edition",
        "all rights reserved",
        "patent pending",
        "publishing",
        "copyright",
        "volumeone",
        "bookvirtual",
    };

    double score = std::min<std::size_t>(cleaned.size(), 500) / 500.0;
    if (cleaned.find(" by ") != std::string::npos) {
        score += 0.3;
    }
    if (cleaned.find(". ") != std::string::npos) {
        score += 0.15;
    }
    for (const auto& marker : noisy_markers) {
        if (cleaned.find(marker) != std::string::npos) {
            score -= 0.2;
        }
    }
    return score;
}

double document_quality_score(const CorpusDocument& document,
                              const std::string& summary_candidate) {
    double score = 0.35;
    if (!trim(document.title).empty()) {
        score += 0.15;
    }
    if (!trim(document.author).empty()) {
        score += 0.18;
    }
    if (!trim(document.topic).empty() && document.topic != "general") {
        score += 0.04;
    }
    if (!document.ocr_used) {
        score += 0.03;
    }
    score += 0.25 * std::max(0.0, summary_quality_score(summary_candidate));
    return std::min(1.0, std::max(0.0, score));
}

} // namespace

CorpusIngestor::CorpusIngestor(std::shared_ptr<CorpusStore> store)
    : store_(std::move(store)) {}

bool CorpusIngestor::ingest_jsonl(const fs::path& dataset_path,
                                  IngestReport& report,
                                  std::size_t max_examples) const {
    report = {};
    if (store_ == nullptr || !store_->is_open()) {
        return false;
    }

    std::ifstream file(dataset_path);
    if (!file.is_open()) {
        return false;
    }

    if (!store_->begin_write_transaction()) {
        return false;
    }
    const auto rollback_transaction = [&]() {
        (void)store_->rollback_write_transaction();
    };
    if (!store_->clear()) {
        rollback_transaction();
        return false;
    }

    std::unordered_map<std::string, SourceCoverageEntry> coverage_by_source;
    std::unordered_map<std::string, int> chunk_index_by_source;
    std::unordered_map<std::string, CorpusDocument> documents;
    std::unordered_set<std::string> seen_fingerprints;
    const auto started_at = std::chrono::steady_clock::now();

    std::string line;
    while (std::getline(file, line)) {
        if (line.empty()) {
            continue;
        }
        ++report.examples_seen;

        std::string instruction;
        std::string output;
        if (!extract_json_string_field(line, "instruction", instruction) ||
            !extract_json_string_field(line, "output", output)) {
            continue;
        }

        std::string source_path;
        std::string source_id;
        std::string author;
        std::string title;
        std::string topic;
        std::string subtopic;
        std::string language;
        std::string source_type;
        std::string extraction_method;
        std::string ocr_used_field;
        (void)extract_json_string_field(line, "source_path", source_path);
        (void)extract_json_string_field(line, "source_id", source_id);
        (void)extract_json_string_field(line, "author", author);
        (void)extract_json_string_field(line, "title", title);
        (void)extract_json_string_field(line, "topic", topic);
        (void)extract_json_string_field(line, "subtopic", subtopic);
        (void)extract_json_string_field(line, "language", language);
        (void)extract_json_string_field(line, "source_type", source_type);
        (void)extract_json_string_field(line, "extraction_method", extraction_method);
        (void)extract_json_string_field(line, "ocr_used", ocr_used_field);

        source_id = normalize_source_id(std::move(source_id), source_path, title);
        const std::string record_fingerprint = fingerprint(instruction, output, source_id);
        if (!seen_fingerprints.insert(record_fingerprint).second) {
            ++report.duplicates_skipped;
            auto& coverage = coverage_by_source[source_id];
            coverage.source_id = source_id;
            coverage.source_path = source_path;
            coverage.title = title;
            coverage.author = author;
            coverage.topic = topic;
            coverage.language = language;
            coverage.extraction_method = extraction_method.empty() ? "dataset_import" : extraction_method;
            coverage.status = "duplicate_skipped";
            continue;
        }

        auto& document = documents[source_id];
        document.source_id = source_id;
        document.source_path = source_path.empty() ? source_id : source_path;
        const std::string text_hint = output;
        document.title = infer_source_title(title.empty() ? source_path : title, document.source_path);
        if (document.title.empty()) {
            document.title = title.empty() ? source_id : title;
        }
        document.author = infer_source_author(author, title, document.source_path, text_hint);
        document.topic = topic.empty() ? "general" : topic;
        document.subtopic = subtopic;
        document.language = language.empty() ? "unknown" : language;
        document.source_type = source_type.empty() ? "dataset" : source_type;
        document.extraction_method = extraction_method.empty() ? "dataset_import" : extraction_method;
        document.ocr_used = normalize_text(ocr_used_field) == "true" || normalize_text(ocr_used_field) == "1";
        const std::string summary_candidate = strip_source_banner(output);
        if (document.summary.empty() ||
            summary_quality_score(summary_candidate) > summary_quality_score(document.summary)) {
            document.summary = summary_candidate.substr(0, 420);
        }
        document.quality_score = std::max(document.quality_score,
                                          document_quality_score(document, summary_candidate));
        document.page_count = std::max(document.page_count, parse_int_field(line, "page_end"));

        if (!store_->upsert_document(document)) {
            std::cerr << "[CorpusIngestor] upsert_document failed for source_id=" << source_id
                      << " title=" << document.title << '\n';
            rollback_transaction();
            return false;
        }

        CorpusChunk chunk;
        chunk.source_id = source_id;
        chunk.chunk_index = ++chunk_index_by_source[source_id];
        chunk.id = source_id + "#" + std::to_string(chunk.chunk_index);
        chunk.page_start = parse_int_field(line, "page_start");
        chunk.page_end = parse_int_field(line, "page_end");
        chunk.instruction = instruction;
        chunk.content = output;
        chunk.keywords = join_keywords(instruction, output);
        chunk.confidence = 0.45 + std::min<std::size_t>(output.size(), 1800) / 3600.0;
        if (!store_->upsert_chunk(chunk)) {
            std::cerr << "[CorpusIngestor] upsert_chunk failed for source_id=" << source_id
                      << " chunk_index=" << chunk.chunk_index << '\n';
            rollback_transaction();
            return false;
        }

        auto& coverage = coverage_by_source[source_id];
        coverage.source_id = source_id;
        coverage.source_path = document.source_path;
        coverage.title = document.title;
        coverage.author = document.author;
        coverage.topic = document.topic;
        coverage.language = document.language;
        coverage.extraction_method = document.extraction_method;
        coverage.status = "ingested";
        coverage.ocr_used = document.ocr_used;
        coverage.page_count = std::max(coverage.page_count, chunk.page_end);
        ++coverage.record_count;

        ++report.examples_ingested;
        ++report.documents_upserted;
        ++report.chunks_upserted;
        if (report.examples_ingested % kIngestProgressReportEvery == 0) {
            const double elapsed_seconds =
                std::chrono::duration<double>(std::chrono::steady_clock::now() - started_at).count();
            std::cout << "[CorpusIngestor] ingested " << report.examples_ingested
                      << " examples, sources=" << documents.size()
                      << ", chunks=" << report.chunks_upserted;
            if (elapsed_seconds > 0.0) {
                std::cout << ", " << std::fixed << std::setprecision(1)
                          << (static_cast<double>(report.examples_ingested) / elapsed_seconds) << " ex/s"
                          << std::defaultfloat;
            }
            std::cout << '\n';
        }
        if (max_examples > 0 && report.examples_ingested >= max_examples) {
            break;
        }
    }

    std::cout << "[CorpusIngestor] finalizing document statistics for " << documents.size()
              << " sources and " << report.chunks_upserted << " chunks\n";
    if (!store_->finalize_document_statistics()) {
        std::cerr << "[CorpusIngestor] finalize_document_statistics failed\n";
        rollback_transaction();
        return false;
    }
    if (!store_->commit_write_transaction()) {
        rollback_transaction();
        return false;
    }
    report.corpus_records = store_->chunk_count();
    report.coverage_entries.reserve(coverage_by_source.size());
    for (const auto& [source_id, entry] : coverage_by_source) {
        (void)source_id;
        report.coverage_entries.push_back(entry);
    }
    std::sort(report.coverage_entries.begin(), report.coverage_entries.end(),
              [](const auto& lhs, const auto& rhs) {
                  if (lhs.record_count == rhs.record_count) {
                      return lhs.source_id < rhs.source_id;
                  }
                  return lhs.record_count > rhs.record_count;
              });
    return report.examples_ingested > 0;
}

bool CorpusIngestor::write_coverage_report(const fs::path& path,
                                           const IngestReport& report) const {
    std::error_code ec;
    fs::create_directories(path.parent_path(), ec);
    std::ofstream out(path, std::ios::binary | std::ios::trunc);
    if (!out.is_open()) {
        return false;
    }

    out << "{\n";
    out << "  \"examples_seen\": " << report.examples_seen << ",\n";
    out << "  \"examples_ingested\": " << report.examples_ingested << ",\n";
    out << "  \"duplicates_skipped\": " << report.duplicates_skipped << ",\n";
    out << "  \"documents_upserted\": " << report.documents_upserted << ",\n";
    out << "  \"chunks_upserted\": " << report.chunks_upserted << ",\n";
    out << "  \"sources\": [\n";
    for (std::size_t index = 0; index < report.coverage_entries.size(); ++index) {
        const auto& entry = report.coverage_entries[index];
        out << "    {\n";
        out << "      \"source_id\": \"" << json_escape(entry.source_id) << "\",\n";
        out << "      \"source_path\": \"" << json_escape(entry.source_path) << "\",\n";
        out << "      \"title\": \"" << json_escape(entry.title) << "\",\n";
        out << "      \"author\": \"" << json_escape(entry.author) << "\",\n";
        out << "      \"topic\": \"" << json_escape(entry.topic) << "\",\n";
        out << "      \"language\": \"" << json_escape(entry.language) << "\",\n";
        out << "      \"extraction_method\": \"" << json_escape(entry.extraction_method) << "\",\n";
        out << "      \"status\": \"" << json_escape(entry.status) << "\",\n";
        out << "      \"record_count\": " << entry.record_count << ",\n";
        out << "      \"page_count\": " << entry.page_count << ",\n";
        out << "      \"ocr_used\": " << (entry.ocr_used ? "true" : "false") << '\n';
        out << "    }";
        if (index + 1 < report.coverage_entries.size()) {
            out << ',';
        }
        out << '\n';
    }
    out << "  ]\n";
    out << "}\n";
    return static_cast<bool>(out);
}

bool CorpusIngestor::extract_json_string_field(const std::string& line,
                                               const std::string& key,
                                               std::string& value) {
    const std::string quoted_key = '"' + key + '"';
    const std::size_t key_pos = line.find(quoted_key);
    if (key_pos == std::string::npos) {
        return false;
    }

    std::size_t colon_pos = line.find(':', key_pos + quoted_key.size());
    if (colon_pos == std::string::npos) {
        return false;
    }
    colon_pos = line.find('"', colon_pos);
    if (colon_pos == std::string::npos) {
        return false;
    }

    std::string extracted;
    bool escaping = false;
    for (std::size_t index = colon_pos + 1; index < line.size(); ++index) {
        const char ch = line[index];
        if (escaping) {
            switch (ch) {
                case 'n': extracted.push_back('\n'); break;
                case 'r': extracted.push_back('\r'); break;
                case 't': extracted.push_back('\t'); break;
                case '"': extracted.push_back('"'); break;
                case '\\': extracted.push_back('\\'); break;
                default: extracted.push_back(ch); break;
            }
            escaping = false;
            continue;
        }
        if (ch == '\\') {
            escaping = true;
            continue;
        }
        if (ch == '"') {
            value = extracted;
            return true;
        }
        extracted.push_back(ch);
    }
    return false;
}

std::string CorpusIngestor::normalize_source_id(std::string source_id,
                                                const std::string& source_path,
                                                const std::string& title) {
    return cognos::normalize_source_id(source_id, source_path, title);
}

std::string CorpusIngestor::fingerprint(const std::string& instruction,
                                        const std::string& output,
                                        const std::string& source_id) {
    return normalize_text(source_id + "\n" + instruction + "\n" + output);
}

std::string CorpusIngestor::join_keywords(const std::string& instruction,
                                          const std::string& output) {
    std::istringstream iss(normalize_text(instruction + " " + output));
    std::unordered_set<std::string> seen;
    std::vector<std::string> keywords;
    std::string token;
    while (iss >> token) {
        if (token.size() < 4 || !seen.insert(token).second) {
            continue;
        }
        keywords.push_back(token);
        if (keywords.size() >= 10) {
            break;
        }
    }
    std::ostringstream oss;
    for (std::size_t index = 0; index < keywords.size(); ++index) {
        if (index > 0) {
            oss << ", ";
        }
        oss << keywords[index];
    }
    return oss.str();
}

} // namespace cognos
