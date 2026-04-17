#include "corpus/corpus_store.h"

#include "common/source_identity.h"
#include "common/text_utils.h"

#include <sqlite3.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <numeric>
#include <sstream>
#include <unordered_map>
#include <unordered_set>

namespace cognos {
namespace fs = std::filesystem;

struct CorpusStore::Impl {
    sqlite3* db = nullptr;
    sqlite3_stmt* upsert_document_stmt = nullptr;
    sqlite3_stmt* upsert_chunk_stmt = nullptr;
    sqlite3_stmt* delete_chunk_fts_stmt = nullptr;
    sqlite3_stmt* insert_chunk_fts_stmt = nullptr;
    bool write_transaction_active = false;
    bool fts5_available = true;
};

namespace {

class Statement final {
public:
    Statement(sqlite3* db, const std::string& sql) {
        if (db != nullptr) {
            sqlite3_prepare_v2(db, sql.c_str(), -1, &stmt_, nullptr);
        }
    }

    ~Statement() {
        if (stmt_ != nullptr) {
            sqlite3_finalize(stmt_);
        }
    }

    Statement(const Statement&) = delete;
    Statement& operator=(const Statement&) = delete;

    [[nodiscard]] sqlite3_stmt* get() const { return stmt_; }
    [[nodiscard]] bool valid() const { return stmt_ != nullptr; }

private:
    sqlite3_stmt* stmt_ = nullptr;
};

bool bind_text(sqlite3_stmt* stmt, int index, const std::string& value) {
    return sqlite3_bind_text(stmt, index, value.c_str(), -1, SQLITE_TRANSIENT) == SQLITE_OK;
}

bool bind_int(sqlite3_stmt* stmt, int index, int value) {
    return sqlite3_bind_int(stmt, index, value) == SQLITE_OK;
}

bool bind_double(sqlite3_stmt* stmt, int index, double value) {
    return sqlite3_bind_double(stmt, index, value) == SQLITE_OK;
}

std::string column_text(sqlite3_stmt* stmt, int index) {
    const unsigned char* value = sqlite3_column_text(stmt, index);
    return value == nullptr ? std::string{} : std::string(reinterpret_cast<const char*>(value));
}

std::string last_error(sqlite3* db) {
    if (db == nullptr) {
        return "sqlite db handle is null";
    }
    const char* message = sqlite3_errmsg(db);
    return message == nullptr ? "unknown sqlite error" : std::string(message);
}

void finalize_cached_statement(sqlite3_stmt*& stmt) {
    if (stmt != nullptr) {
        sqlite3_finalize(stmt);
        stmt = nullptr;
    }
}

bool prepare_cached_statement(sqlite3* db,
                              sqlite3_stmt*& stmt,
                              const char* sql) {
    if (stmt != nullptr) {
        return true;
    }
    return sqlite3_prepare_v2(db, sql, -1, &stmt, nullptr) == SQLITE_OK;
}

void reset_cached_statement(sqlite3_stmt* stmt) {
    if (stmt == nullptr) {
        return;
    }
    sqlite3_reset(stmt);
    sqlite3_clear_bindings(stmt);
}

double cosine_similarity(const std::vector<float>& lhs, const std::vector<float>& rhs) {
    if (lhs.empty() || rhs.empty() || lhs.size() != rhs.size()) {
        return 0.0;
    }

    double dot = 0.0;
    double lhs_norm = 0.0;
    double rhs_norm = 0.0;
    for (std::size_t index = 0; index < lhs.size(); ++index) {
        dot += static_cast<double>(lhs[index]) * static_cast<double>(rhs[index]);
        lhs_norm += static_cast<double>(lhs[index]) * static_cast<double>(lhs[index]);
        rhs_norm += static_cast<double>(rhs[index]) * static_cast<double>(rhs[index]);
    }
    if (lhs_norm <= 0.0 || rhs_norm <= 0.0) {
        return 0.0;
    }
    return dot / (std::sqrt(lhs_norm) * std::sqrt(rhs_norm));
}

std::vector<float> hash_embedding(const std::string& text) {
    constexpr std::size_t kEmbeddingDim = 128;
    std::vector<float> embedding(kEmbeddingDim, 0.0F);
    const std::string normalized = normalize_text(text);
    if (normalized.empty()) {
        return embedding;
    }

    std::size_t offset = 0;
    for (const char ch : normalized) {
        const std::size_t bucket =
            (static_cast<std::size_t>(static_cast<unsigned char>(ch)) * 167U + offset) % embedding.size();
        embedding[bucket] += 1.0F;
        ++offset;
    }

    const float norm = std::sqrt(std::inner_product(embedding.begin(), embedding.end(),
                                                    embedding.begin(), 0.0F));
    if (norm > 0.0F) {
        for (float& value : embedding) {
            value /= norm;
        }
    }
    return embedding;
}

std::string sanitize_fts_query(const std::string& query) {
    std::string cleaned;
    cleaned.reserve(query.size());
    bool previous_space = false;
    for (const char ch : normalize_text(query)) {
        if (std::isalnum(static_cast<unsigned char>(ch))) {
            cleaned.push_back(ch);
            previous_space = false;
        } else if (!previous_space) {
            cleaned.push_back(' ');
            previous_space = true;
        }
    }
    while (!cleaned.empty() && cleaned.front() == ' ') {
        cleaned.erase(cleaned.begin());
    }
    while (!cleaned.empty() && cleaned.back() == ' ') {
        cleaned.pop_back();
    }
    return cleaned;
}

bool is_query_stopword(const std::string& token) {
    static const std::unordered_set<std::string> stopwords = {
        "a",      "about",  "an",      "and",   "are",     "as",      "at",
        "be",     "by",     "can",     "could", "do",      "does",    "for",
        "from",   "how",    "i",       "if",    "in",      "into",    "is",
        "it",     "its",    "of",      "on",    "or",      "should",  "tell",
        "that",   "the",    "their",   "them",  "there",   "these",   "this",
        "those",  "to",     "us",      "was",   "we",      "what",    "when",
        "where",  "which",  "who",     "why",   "with",    "would",   "wrote"
    };
    return stopwords.contains(token);
}

std::vector<std::string> extract_query_terms(const std::string& query) {
    std::vector<std::string> terms;
    std::unordered_set<std::string> seen;
    std::istringstream iss(sanitize_fts_query(query));
    std::string token;
    while (iss >> token) {
        if (token.size() < 3 || is_query_stopword(token)) {
            continue;
        }
        if (seen.insert(token).second) {
            terms.push_back(token);
        }
    }
    return terms;
}

std::string join_with_spaces(const std::vector<std::string>& tokens) {
    std::ostringstream oss;
    for (std::size_t index = 0; index < tokens.size(); ++index) {
        if (index > 0) {
            oss << ' ';
        }
        oss << tokens[index];
    }
    return oss.str();
}

bool query_looks_help_or_self_knowledge(const std::string& query) {
    const std::string normalized = normalize_text(query);
    return normalized.find("command") != std::string::npos ||
           normalized.find("commands") != std::string::npos ||
           normalized.find("help") != std::string::npos ||
           normalized.find("model status") != std::string::npos ||
           normalized.find("runtime backend") != std::string::npos ||
           normalized.find("how do i") != std::string::npos;
}

std::string trim_focus_phrase(std::string phrase) {
    phrase = trim(sanitize_fts_query(phrase));
    if (phrase.empty()) {
        return {};
    }

    std::istringstream iss(phrase);
    std::vector<std::string> tokens;
    std::string token;
    while (iss >> token) {
        if (!token.empty()) {
            tokens.push_back(token);
        }
    }
    while (!tokens.empty() && is_query_stopword(tokens.front())) {
        tokens.erase(tokens.begin());
    }
    while (!tokens.empty() && is_query_stopword(tokens.back())) {
        tokens.pop_back();
    }
    return join_with_spaces(tokens);
}

std::string extract_focus_phrase(const std::string& query) {
    if (query_looks_help_or_self_knowledge(query)) {
        return {};
    }

    const std::string normalized = normalize_text(query);
    const std::array<std::string, 5> markers = {
        "who wrote ",
        "written by ",
        "about ",
        "from ",
        "regarding ",
    };
    std::size_t best_pos = std::string::npos;
    std::size_t best_marker_size = 0;
    for (const auto& marker : markers) {
        if (const std::size_t pos = normalized.rfind(marker); pos != std::string::npos) {
            if (best_pos == std::string::npos || pos > best_pos) {
                best_pos = pos;
                best_marker_size = marker.size();
            }
        }
    }
    if (best_pos == std::string::npos) {
        return {};
    }
    return trim_focus_phrase(normalized.substr(best_pos + best_marker_size));
}

std::string build_fts_query(const std::vector<std::string>& terms,
                            const std::string& fallback) {
    if (terms.empty()) {
        return fallback;
    }

    std::ostringstream oss;
    for (std::size_t index = 0; index < terms.size(); ++index) {
        if (index > 0) {
            oss << " OR ";
        }
        oss << terms[index] << '*';
    }
    return oss.str();
}

double token_overlap_score(const std::vector<std::string>& query_terms,
                           const std::string& text) {
    if (query_terms.empty()) {
        return 0.0;
    }

    std::unordered_set<std::string> text_terms;
    std::istringstream iss(normalize_text(text));
    std::string token;
    while (iss >> token) {
        if (token.size() >= 3) {
            text_terms.insert(token);
        }
    }

    std::size_t matches = 0;
    for (const auto& query_term : query_terms) {
        if (text_terms.contains(query_term)) {
            ++matches;
        }
    }
    return query_terms.empty() ? 0.0 : static_cast<double>(matches) / static_cast<double>(query_terms.size());
}

bool document_is_command_like(const CorpusDocument& document) {
    const std::string normalized_topic = normalize_text(document.topic + " " + document.subtopic);
    return normalized_topic.find("command") != std::string::npos ||
           normalized_topic.find("self knowledge") != std::string::npos ||
           normalized_topic.find("self_knowledge") != std::string::npos;
}

bool query_targets_author_lookup(const std::string& query) {
    const std::string normalized = normalize_text(query);
    return normalized.find("who wrote") != std::string::npos ||
           normalized.find("author") != std::string::npos ||
           normalized.find("written by") != std::string::npos;
}

double author_signal_score(const CorpusChunk& chunk) {
    const std::string chunk_author = infer_source_author({}, {}, {}, chunk.content.substr(0, 320));
    double score = 0.0;
    if (!chunk_author.empty()) {
        score += 0.85;
    }
    if (chunk.chunk_index <= 2) {
        score += 0.25;
    }
    if (chunk.page_start >= 0 && chunk.page_start <= 3) {
        score += 0.20;
    }
    return std::clamp(score, 0.0, 1.0);
}

double focus_match_score(const std::vector<std::string>& focus_terms,
                         const std::string& focus_phrase,
                         const CorpusDocument& document,
                         const CorpusChunk& chunk) {
    if (focus_terms.empty()) {
        return 0.0;
    }
    const double title_rank = token_overlap_score(focus_terms, document.title);
    const double source_rank = token_overlap_score(focus_terms, document.source_path);
    const double summary_rank = token_overlap_score(focus_terms, document.summary);
    const double content_rank = token_overlap_score(focus_terms, chunk.content.substr(0, 320));
    const bool exact_title = !focus_phrase.empty() &&
                             normalize_text(document.title) == normalize_text(focus_phrase);
    const bool exact_source = !focus_phrase.empty() &&
                              sanitize_atom(document.source_id) == sanitize_atom(focus_phrase);
    double score = std::max({title_rank, source_rank, summary_rank, content_rank});
    if (exact_title || exact_source) {
        score = std::max(score, 1.0);
    }
    return score;
}

double noisy_text_penalty(const std::string& text) {
    const std::string normalized = normalize_text(text);
    if (normalized.empty()) {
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
    double penalty = 0.0;
    for (const auto& marker : noisy_markers) {
        if (normalized.find(marker) != std::string::npos) {
            penalty += 0.08;
        }
    }
    return std::min(0.32, penalty);
}

void enrich_document_metadata(CorpusDocument& document,
                              const CorpusChunk& chunk) {
    const std::string original_title = document.title;
    const std::string text_hint = chunk.content + "\n" + document.summary;
    if (const std::string inferred_title = infer_source_title(document.title, document.source_path, text_hint);
        !inferred_title.empty()) {
        document.title = inferred_title;
    }
    if (const std::string inferred_author =
            infer_source_author(document.author, original_title, document.source_path, text_hint);
        !inferred_author.empty()) {
        document.author = inferred_author;
    }
}

double metadata_quality_rank(const CorpusDocument& document,
                             const CorpusChunk& chunk) {
    double rank = std::clamp(document.quality_score, 0.0, 1.0);
    if (!trim(document.author).empty() && normalize_text(document.author) != "unknown") {
        rank += 0.14;
    }
    if (!trim(document.summary).empty()) {
        rank += 0.05;
    }
    if (!document.ocr_used) {
        rank += 0.03;
    }
    if (normalize_text(chunk.content).find(" by ") != std::string::npos) {
        rank += 0.06;
    }
    rank -= noisy_text_penalty(document.summary);
    rank -= noisy_text_penalty(chunk.content);
    return std::clamp(rank, 0.0, 1.0);
}

} // namespace

CorpusStore::CorpusStore(fs::path db_path)
    : impl_(std::make_unique<Impl>()),
      db_path_(std::move(db_path)) {}

CorpusStore::~CorpusStore() {
    close();
}

void CorpusStore::close() {
    if (impl_ != nullptr && impl_->db != nullptr) {
        finalize_cached_statement(impl_->upsert_document_stmt);
        finalize_cached_statement(impl_->upsert_chunk_stmt);
        finalize_cached_statement(impl_->delete_chunk_fts_stmt);
        finalize_cached_statement(impl_->insert_chunk_fts_stmt);
        sqlite3_close(impl_->db);
        impl_->db = nullptr;
        impl_->write_transaction_active = false;
    }
}

bool CorpusStore::open(const fs::path& path) {
    db_path_ = path;
    std::error_code ec;
    fs::create_directories(path.parent_path(), ec);

    if (impl_->db != nullptr) {
        finalize_cached_statement(impl_->upsert_document_stmt);
        finalize_cached_statement(impl_->upsert_chunk_stmt);
        finalize_cached_statement(impl_->delete_chunk_fts_stmt);
        finalize_cached_statement(impl_->insert_chunk_fts_stmt);
        sqlite3_close(impl_->db);
        impl_->db = nullptr;
        impl_->write_transaction_active = false;
    }

    if (sqlite3_open(db_path_.string().c_str(), &impl_->db) != SQLITE_OK) {
        std::cerr << "[CorpusStore] sqlite3_open failed for " << db_path_
                  << ": " << last_error(impl_->db) << '\n';
        if (impl_->db != nullptr) {
            sqlite3_close(impl_->db);
            impl_->db = nullptr;
        }
        return false;
    }

    sqlite3_busy_timeout(impl_->db, 15000);

    return ensure_schema();
}

bool CorpusStore::is_open() const {
    return impl_ != nullptr && impl_->db != nullptr;
}

const fs::path& CorpusStore::path() const {
    return db_path_;
}

bool CorpusStore::ensure_schema() {
    const bool base_schema_ok = exec(
        "PRAGMA foreign_keys = ON;"
        "PRAGMA busy_timeout = 15000;"
        "PRAGMA journal_mode = WAL;"
        "PRAGMA synchronous = NORMAL;"
        "CREATE TABLE IF NOT EXISTS documents ("
        "  source_id TEXT PRIMARY KEY,"
        "  source_path TEXT NOT NULL,"
        "  title TEXT,"
        "  author TEXT,"
        "  topic TEXT,"
        "  subtopic TEXT,"
        "  language TEXT,"
        "  source_type TEXT,"
        "  extraction_method TEXT,"
        "  ocr_used INTEGER NOT NULL DEFAULT 0,"
        "  page_count INTEGER NOT NULL DEFAULT 0,"
        "  chunk_count INTEGER NOT NULL DEFAULT 0,"
        "  quality_score REAL NOT NULL DEFAULT 0.0,"
        "  summary TEXT"
        ");"
        "CREATE TABLE IF NOT EXISTS chunks ("
        "  id TEXT PRIMARY KEY,"
        "  source_id TEXT NOT NULL REFERENCES documents(source_id) ON DELETE CASCADE,"
        "  chunk_index INTEGER NOT NULL,"
        "  page_start INTEGER NOT NULL,"
        "  page_end INTEGER NOT NULL,"
        "  instruction TEXT,"
        "  content TEXT NOT NULL,"
        "  keywords TEXT,"
        "  confidence REAL NOT NULL DEFAULT 0.0"
        ");");
    if (!base_schema_ok) {
        return false;
    }

    char* fts_error = nullptr;
    const int fts_rc = sqlite3_exec(
        impl_->db,
        "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5("
        "  chunk_id UNINDEXED,"
        "  source_id UNINDEXED,"
        "  title,"
        "  author,"
        "  topic,"
        "  content,"
        "  keywords"
        ");",
        nullptr,
        nullptr,
        &fts_error);
    if (fts_error != nullptr) {
        sqlite3_free(fts_error);
    }
    if (fts_rc == SQLITE_OK) {
        impl_->fts5_available = true;
        return true;
    }

    impl_->fts5_available = false;
    return exec(
        "CREATE TABLE IF NOT EXISTS chunk_fts ("
        "  chunk_id TEXT PRIMARY KEY,"
        "  source_id TEXT,"
        "  title TEXT,"
        "  author TEXT,"
        "  topic TEXT,"
        "  content TEXT,"
        "  keywords TEXT"
        ");");
}

bool CorpusStore::clear() {
    return exec(
        "DELETE FROM chunk_fts;"
        "DELETE FROM chunks;"
        "DELETE FROM documents;");
}

bool CorpusStore::begin_write_transaction() {
    if (!is_open()) {
        return false;
    }
    if (impl_->write_transaction_active) {
        return true;
    }
    if (!exec("BEGIN IMMEDIATE;")) {
        std::cerr << "[CorpusStore] begin transaction failed: "
                  << last_error(impl_->db) << '\n';
        return false;
    }
    impl_->write_transaction_active = true;
    return true;
}

bool CorpusStore::commit_write_transaction() {
    if (!is_open()) {
        return false;
    }
    if (!impl_->write_transaction_active) {
        return true;
    }
    if (!exec("COMMIT;")) {
        std::cerr << "[CorpusStore] commit transaction failed: "
                  << last_error(impl_->db) << '\n';
        return false;
    }
    impl_->write_transaction_active = false;
    return true;
}

bool CorpusStore::rollback_write_transaction() {
    if (!is_open()) {
        return false;
    }
    if (!impl_->write_transaction_active) {
        return true;
    }
    if (!exec("ROLLBACK;")) {
        std::cerr << "[CorpusStore] rollback transaction failed: "
                  << last_error(impl_->db) << '\n';
        return false;
    }
    impl_->write_transaction_active = false;
    return true;
}

bool CorpusStore::write_transaction_active() const {
    return impl_ != nullptr && impl_->write_transaction_active;
}

bool CorpusStore::upsert_document(const CorpusDocument& document) {
    if (!is_open()) {
        return false;
    }

    if (!prepare_cached_statement(
            impl_->db,
            impl_->upsert_document_stmt,
        "INSERT INTO documents ("
        "  source_id, source_path, title, author, topic, subtopic, language, source_type,"
        "  extraction_method, ocr_used, page_count, chunk_count, quality_score, summary"
        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(source_id) DO UPDATE SET "
        "  source_path=excluded.source_path,"
        "  title=excluded.title,"
        "  author=excluded.author,"
        "  topic=excluded.topic,"
        "  subtopic=excluded.subtopic,"
        "  language=excluded.language,"
        "  source_type=excluded.source_type,"
        "  extraction_method=excluded.extraction_method,"
        "  ocr_used=excluded.ocr_used,"
        "  page_count=excluded.page_count,"
        "  chunk_count=excluded.chunk_count,"
        "  quality_score=excluded.quality_score,"
        "  summary=excluded.summary;")) {
        std::cerr << "[CorpusStore] failed to prepare upsert_document statement: "
                  << last_error(impl_->db) << '\n';
        return false;
    }
    reset_cached_statement(impl_->upsert_document_stmt);

    const bool bound =
        bind_text(impl_->upsert_document_stmt, 1, document.source_id) &&
        bind_text(impl_->upsert_document_stmt, 2, document.source_path) &&
        bind_text(impl_->upsert_document_stmt, 3, document.title) &&
        bind_text(impl_->upsert_document_stmt, 4, document.author) &&
        bind_text(impl_->upsert_document_stmt, 5, document.topic) &&
        bind_text(impl_->upsert_document_stmt, 6, document.subtopic) &&
        bind_text(impl_->upsert_document_stmt, 7, document.language) &&
        bind_text(impl_->upsert_document_stmt, 8, document.source_type) &&
        bind_text(impl_->upsert_document_stmt, 9, document.extraction_method) &&
        bind_int(impl_->upsert_document_stmt, 10, document.ocr_used ? 1 : 0) &&
        bind_int(impl_->upsert_document_stmt, 11, document.page_count) &&
        bind_int(impl_->upsert_document_stmt, 12, document.chunk_count) &&
        bind_double(impl_->upsert_document_stmt, 13, document.quality_score) &&
        bind_text(impl_->upsert_document_stmt, 14, document.summary);
    if (!bound) {
        std::cerr << "[CorpusStore] failed to bind upsert_document values for source_id="
                  << document.source_id << ": " << last_error(impl_->db) << '\n';
        return false;
    }

    if (sqlite3_step(impl_->upsert_document_stmt) != SQLITE_DONE) {
        std::cerr << "[CorpusStore] upsert_document failed for source_id=" << document.source_id
                  << ": " << last_error(impl_->db) << '\n';
        return false;
    }
    return true;
}

bool CorpusStore::upsert_chunk(const CorpusChunk& chunk) {
    if (!is_open()) {
        return false;
    }

    if (!prepare_cached_statement(
            impl_->db,
            impl_->upsert_chunk_stmt,
        "INSERT INTO chunks (id, source_id, chunk_index, page_start, page_end, instruction, content, keywords, confidence) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET "
        "  source_id=excluded.source_id,"
        "  chunk_index=excluded.chunk_index,"
        "  page_start=excluded.page_start,"
        "  page_end=excluded.page_end,"
        "  instruction=excluded.instruction,"
        "  content=excluded.content,"
        "  keywords=excluded.keywords,"
        "  confidence=excluded.confidence;")) {
        std::cerr << "[CorpusStore] failed to prepare upsert_chunk statement: "
                  << last_error(impl_->db) << '\n';
        return false;
    }
    reset_cached_statement(impl_->upsert_chunk_stmt);

    const bool bound_chunk =
        bind_text(impl_->upsert_chunk_stmt, 1, chunk.id) &&
        bind_text(impl_->upsert_chunk_stmt, 2, chunk.source_id) &&
        bind_int(impl_->upsert_chunk_stmt, 3, chunk.chunk_index) &&
        bind_int(impl_->upsert_chunk_stmt, 4, chunk.page_start) &&
        bind_int(impl_->upsert_chunk_stmt, 5, chunk.page_end) &&
        bind_text(impl_->upsert_chunk_stmt, 6, chunk.instruction) &&
        bind_text(impl_->upsert_chunk_stmt, 7, chunk.content) &&
        bind_text(impl_->upsert_chunk_stmt, 8, chunk.keywords) &&
        bind_double(impl_->upsert_chunk_stmt, 9, chunk.confidence);
    if (!bound_chunk || sqlite3_step(impl_->upsert_chunk_stmt) != SQLITE_DONE) {
        std::cerr << "[CorpusStore] upsert_chunk failed for chunk_id=" << chunk.id
                  << " source_id=" << chunk.source_id
                  << ": " << last_error(impl_->db) << '\n';
        return false;
    }

    if (!prepare_cached_statement(
            impl_->db,
            impl_->delete_chunk_fts_stmt,
            "DELETE FROM chunk_fts WHERE chunk_id = ?;") ||
        !prepare_cached_statement(
            impl_->db,
            impl_->insert_chunk_fts_stmt,
        "INSERT INTO chunk_fts (chunk_id, source_id, title, author, topic, content, keywords) "
        "SELECT ?, d.source_id, d.title, d.author, d.topic, ?, ? "
        "FROM documents d WHERE d.source_id = ?;")) {
        std::cerr << "[CorpusStore] failed to prepare FTS statements for chunk_id=" << chunk.id
                  << ": " << last_error(impl_->db) << '\n';
        return false;
    }
    reset_cached_statement(impl_->delete_chunk_fts_stmt);
    reset_cached_statement(impl_->insert_chunk_fts_stmt);

    if (!bind_text(impl_->delete_chunk_fts_stmt, 1, chunk.id) ||
        sqlite3_step(impl_->delete_chunk_fts_stmt) != SQLITE_DONE) {
        std::cerr << "[CorpusStore] failed to delete FTS row for chunk_id=" << chunk.id
                  << ": " << last_error(impl_->db) << '\n';
        return false;
    }

    if (!bind_text(impl_->insert_chunk_fts_stmt, 1, chunk.id) ||
        !bind_text(impl_->insert_chunk_fts_stmt, 2, chunk.content) ||
        !bind_text(impl_->insert_chunk_fts_stmt, 3, chunk.keywords) ||
        !bind_text(impl_->insert_chunk_fts_stmt, 4, chunk.source_id)) {
        std::cerr << "[CorpusStore] failed to bind FTS insert for chunk_id=" << chunk.id
                  << ": " << last_error(impl_->db) << '\n';
        return false;
    }

    if (sqlite3_step(impl_->insert_chunk_fts_stmt) != SQLITE_DONE) {
        std::cerr << "[CorpusStore] failed to insert FTS row for chunk_id=" << chunk.id
                  << " source_id=" << chunk.source_id
                  << ": " << last_error(impl_->db) << '\n';
        return false;
    }
    return true;
}

bool CorpusStore::finalize_document_statistics() {
    if (!exec(
        "UPDATE documents "
        "SET chunk_count = COALESCE((SELECT COUNT(*) FROM chunks c WHERE c.source_id = documents.source_id), 0),"
        "    page_count = COALESCE((SELECT MAX(c.page_end) FROM chunks c WHERE c.source_id = documents.source_id), page_count);")) {
        std::cerr << "[CorpusStore] finalize_document_statistics failed: "
                  << last_error(impl_->db) << '\n';
        return false;
    }
    return true;
}

std::size_t CorpusStore::document_count() const {
    if (!is_open()) {
        return 0;
    }
    Statement statement(impl_->db, "SELECT COUNT(*) FROM documents;");
    if (!statement.valid() || sqlite3_step(statement.get()) != SQLITE_ROW) {
        return 0;
    }
    return static_cast<std::size_t>(sqlite3_column_int64(statement.get(), 0));
}

std::size_t CorpusStore::chunk_count() const {
    if (!is_open()) {
        return 0;
    }
    Statement statement(impl_->db, "SELECT COUNT(*) FROM chunks;");
    if (!statement.valid() || sqlite3_step(statement.get()) != SQLITE_ROW) {
        return 0;
    }
    return static_cast<std::size_t>(sqlite3_column_int64(statement.get(), 0));
}

std::vector<CorpusDocument> CorpusStore::list_documents(std::size_t limit) const {
    std::vector<CorpusDocument> documents;
    if (!is_open()) {
        return documents;
    }

    std::ostringstream sql;
    sql << "SELECT source_id, source_path, title, author, topic, subtopic, language, source_type, "
           "extraction_method, ocr_used, page_count, chunk_count, quality_score, summary "
           "FROM documents ORDER BY topic, author, title";
    if (limit > 0) {
        sql << " LIMIT " << limit;
    }
    sql << ';';

    Statement statement(impl_->db, sql.str());
    if (!statement.valid()) {
        return documents;
    }

    while (sqlite3_step(statement.get()) == SQLITE_ROW) {
        CorpusDocument document;
        document.source_id = column_text(statement.get(), 0);
        document.source_path = column_text(statement.get(), 1);
        document.title = column_text(statement.get(), 2);
        document.author = column_text(statement.get(), 3);
        document.topic = column_text(statement.get(), 4);
        document.subtopic = column_text(statement.get(), 5);
        document.language = column_text(statement.get(), 6);
        document.source_type = column_text(statement.get(), 7);
        document.extraction_method = column_text(statement.get(), 8);
        document.ocr_used = sqlite3_column_int(statement.get(), 9) != 0;
        document.page_count = sqlite3_column_int(statement.get(), 10);
        document.chunk_count = sqlite3_column_int(statement.get(), 11);
        document.quality_score = sqlite3_column_double(statement.get(), 12);
        document.summary = column_text(statement.get(), 13);
        documents.push_back(std::move(document));
    }
    return documents;
}

std::vector<CorpusChunk> CorpusStore::list_chunks(const std::string& source_id,
                                                  std::size_t limit) const {
    std::vector<CorpusChunk> chunks;
    if (!is_open()) {
        return chunks;
    }

    std::ostringstream sql;
    sql << "SELECT id, source_id, chunk_index, page_start, page_end, instruction, content, keywords, confidence "
           "FROM chunks WHERE source_id = ? ORDER BY chunk_index";
    if (limit > 0) {
        sql << " LIMIT " << limit;
    }
    sql << ';';

    Statement statement(impl_->db, sql.str());
    if (!statement.valid() || !bind_text(statement.get(), 1, source_id)) {
        return chunks;
    }

    while (sqlite3_step(statement.get()) == SQLITE_ROW) {
        CorpusChunk chunk;
        chunk.id = column_text(statement.get(), 0);
        chunk.source_id = column_text(statement.get(), 1);
        chunk.chunk_index = sqlite3_column_int(statement.get(), 2);
        chunk.page_start = sqlite3_column_int(statement.get(), 3);
        chunk.page_end = sqlite3_column_int(statement.get(), 4);
        chunk.instruction = column_text(statement.get(), 5);
        chunk.content = column_text(statement.get(), 6);
        chunk.keywords = column_text(statement.get(), 7);
        chunk.confidence = sqlite3_column_double(statement.get(), 8);
        chunks.push_back(std::move(chunk));
    }
    return chunks;
}

std::optional<CorpusDocument> CorpusStore::get_document(const std::string& source_id) const {
    if (!is_open()) {
        return std::nullopt;
    }
    Statement statement(
        impl_->db,
        "SELECT source_id, source_path, title, author, topic, subtopic, language, source_type, "
        "extraction_method, ocr_used, page_count, chunk_count, quality_score, summary "
        "FROM documents WHERE source_id = ?;");
    if (!statement.valid() || !bind_text(statement.get(), 1, source_id) ||
        sqlite3_step(statement.get()) != SQLITE_ROW) {
        return std::nullopt;
    }

    CorpusDocument document;
    document.source_id = column_text(statement.get(), 0);
    document.source_path = column_text(statement.get(), 1);
    document.title = column_text(statement.get(), 2);
    document.author = column_text(statement.get(), 3);
    document.topic = column_text(statement.get(), 4);
    document.subtopic = column_text(statement.get(), 5);
    document.language = column_text(statement.get(), 6);
    document.source_type = column_text(statement.get(), 7);
    document.extraction_method = column_text(statement.get(), 8);
    document.ocr_used = sqlite3_column_int(statement.get(), 9) != 0;
    document.page_count = sqlite3_column_int(statement.get(), 10);
    document.chunk_count = sqlite3_column_int(statement.get(), 11);
    document.quality_score = sqlite3_column_double(statement.get(), 12);
    document.summary = column_text(statement.get(), 13);
    return document;
}

std::vector<CorpusSearchResult> CorpusStore::search_chunks(const std::string& query,
                                                           std::size_t limit) const {
    std::vector<CorpusSearchResult> results;
    if (!is_open() || query.empty() || limit == 0) {
        return results;
    }

    const std::vector<std::string> query_terms = extract_query_terms(query);
    const std::string focus_phrase = extract_focus_phrase(query);
    const std::vector<std::string> focus_terms = extract_query_terms(focus_phrase);
    const bool focus_lookup = !focus_terms.empty();
    const std::vector<std::string>& retrieval_terms = focus_lookup ? focus_terms : query_terms;
    const std::string retrieval_query = focus_lookup ? focus_phrase : query;
    const std::string cleaned_query = sanitize_fts_query(query);
    const std::string cleaned_retrieval_query = sanitize_fts_query(retrieval_query);
    const std::string fts_query = build_fts_query(retrieval_terms,
                                                  cleaned_retrieval_query.empty() ? cleaned_query
                                                                                  : cleaned_retrieval_query);
    const std::string trimmed_query = trim(query);
    const std::string exact_lookup_text = focus_lookup ? focus_phrase : trimmed_query;
    const std::string normalized_identity = sanitize_atom(focus_lookup ? focus_phrase : query);
    const bool author_lookup = query_targets_author_lookup(query);
    std::vector<float> query_embedding = hash_embedding(retrieval_query + "\n" + cleaned_retrieval_query);

    if (!exact_lookup_text.empty() && normalized_identity != "unnamed_atom") {
        Statement statement(
            impl_->db,
            "SELECT c.id, c.source_id, c.chunk_index, c.page_start, c.page_end, c.instruction, c.content, "
            "       c.keywords, c.confidence, d.source_path, d.title, d.author, d.topic, d.subtopic, "
            "       d.language, d.source_type, d.extraction_method, d.ocr_used, d.page_count, d.chunk_count, "
            "       d.quality_score, d.summary "
            "FROM chunks c "
            "JOIN documents d ON d.source_id = c.source_id "
            "WHERE d.source_id = ? OR lower(d.title) = lower(?) OR lower(d.source_path) = lower(?) "
            "ORDER BY CASE "
            "           WHEN d.source_id = ? THEN 0 "
            "           WHEN lower(d.title) = lower(?) THEN 1 "
            "           ELSE 2 "
            "         END, c.chunk_index "
            "LIMIT ?;");
        if (statement.valid() &&
            bind_text(statement.get(), 1, normalized_identity) &&
            bind_text(statement.get(), 2, exact_lookup_text) &&
            bind_text(statement.get(), 3, exact_lookup_text) &&
            bind_text(statement.get(), 4, normalized_identity) &&
            bind_text(statement.get(), 5, exact_lookup_text) &&
            bind_int(statement.get(), 6, static_cast<int>(limit))) {
            while (sqlite3_step(statement.get()) == SQLITE_ROW) {
                CorpusSearchResult result;
                result.chunk.id = column_text(statement.get(), 0);
                result.chunk.source_id = column_text(statement.get(), 1);
                result.chunk.chunk_index = sqlite3_column_int(statement.get(), 2);
                result.chunk.page_start = sqlite3_column_int(statement.get(), 3);
                result.chunk.page_end = sqlite3_column_int(statement.get(), 4);
                result.chunk.instruction = column_text(statement.get(), 5);
                result.chunk.content = column_text(statement.get(), 6);
                result.chunk.keywords = column_text(statement.get(), 7);
                result.chunk.confidence = sqlite3_column_double(statement.get(), 8);
                result.document.source_path = column_text(statement.get(), 9);
                result.document.title = column_text(statement.get(), 10);
                result.document.author = column_text(statement.get(), 11);
                result.document.topic = column_text(statement.get(), 12);
                result.document.subtopic = column_text(statement.get(), 13);
                result.document.language = column_text(statement.get(), 14);
                result.document.source_type = column_text(statement.get(), 15);
                result.document.extraction_method = column_text(statement.get(), 16);
                result.document.ocr_used = sqlite3_column_int(statement.get(), 17) != 0;
                result.document.page_count = sqlite3_column_int(statement.get(), 18);
                result.document.chunk_count = sqlite3_column_int(statement.get(), 19);
                result.document.quality_score = sqlite3_column_double(statement.get(), 20);
                result.document.summary = column_text(statement.get(), 21);
                result.document.source_id = result.chunk.source_id;
                enrich_document_metadata(result.document, result.chunk);

                const bool source_id_match = result.document.source_id == normalized_identity;
                const bool title_match =
                    normalize_text(result.document.title) == normalize_text(exact_lookup_text);
                const double focus_rank =
                    focus_match_score(focus_terms, focus_phrase, result.document, result.chunk);
                result.score = (source_id_match ? 1.0 : (title_match ? 0.98 : 0.96)) +
                               0.05 * metadata_quality_rank(result.document, result.chunk);
                if (focus_lookup) {
                    result.score += 0.28 * focus_rank;
                    if (document_is_command_like(result.document)) {
                        result.score -= 0.24;
                    }
                }
                if (author_lookup) {
                    result.score += 0.12 * author_signal_score(result.chunk);
                }
                result.snippet = result.chunk.content.substr(0, 220);
                results.push_back(std::move(result));
            }
        }
    }

    if (results.empty() && focus_lookup && !exact_lookup_text.empty()) {
        Statement statement(
            impl_->db,
            "SELECT c.id, c.source_id, c.chunk_index, c.page_start, c.page_end, c.instruction, c.content, "
            "       c.keywords, c.confidence, d.source_path, d.title, d.author, d.topic, d.subtopic, "
            "       d.language, d.source_type, d.extraction_method, d.ocr_used, d.page_count, d.chunk_count, "
            "       d.quality_score, d.summary "
            "FROM chunks c "
            "JOIN documents d ON d.source_id = c.source_id "
            "WHERE lower(d.title) LIKE lower(?) OR lower(d.source_path) LIKE lower(?) OR lower(d.source_id) LIKE lower(?) "
            "ORDER BY c.chunk_index "
            "LIMIT ?;");
        const std::string like_focus = "%" + exact_lookup_text + "%";
        if (statement.valid() &&
            bind_text(statement.get(), 1, like_focus) &&
            bind_text(statement.get(), 2, like_focus) &&
            bind_text(statement.get(), 3, like_focus) &&
            bind_int(statement.get(), 4, static_cast<int>(limit * 3))) {
            while (sqlite3_step(statement.get()) == SQLITE_ROW) {
                CorpusSearchResult result;
                result.chunk.id = column_text(statement.get(), 0);
                result.chunk.source_id = column_text(statement.get(), 1);
                result.chunk.chunk_index = sqlite3_column_int(statement.get(), 2);
                result.chunk.page_start = sqlite3_column_int(statement.get(), 3);
                result.chunk.page_end = sqlite3_column_int(statement.get(), 4);
                result.chunk.instruction = column_text(statement.get(), 5);
                result.chunk.content = column_text(statement.get(), 6);
                result.chunk.keywords = column_text(statement.get(), 7);
                result.chunk.confidence = sqlite3_column_double(statement.get(), 8);
                result.document.source_path = column_text(statement.get(), 9);
                result.document.title = column_text(statement.get(), 10);
                result.document.author = column_text(statement.get(), 11);
                result.document.topic = column_text(statement.get(), 12);
                result.document.subtopic = column_text(statement.get(), 13);
                result.document.language = column_text(statement.get(), 14);
                result.document.source_type = column_text(statement.get(), 15);
                result.document.extraction_method = column_text(statement.get(), 16);
                result.document.ocr_used = sqlite3_column_int(statement.get(), 17) != 0;
                result.document.page_count = sqlite3_column_int(statement.get(), 18);
                result.document.chunk_count = sqlite3_column_int(statement.get(), 19);
                result.document.quality_score = sqlite3_column_double(statement.get(), 20);
                result.document.summary = column_text(statement.get(), 21);
                result.document.source_id = result.chunk.source_id;
                enrich_document_metadata(result.document, result.chunk);

                const double focus_rank =
                    focus_match_score(focus_terms, focus_phrase, result.document, result.chunk);
                result.score = 0.92 + 0.30 * focus_rank +
                               0.08 * metadata_quality_rank(result.document, result.chunk);
                if (document_is_command_like(result.document)) {
                    result.score -= 0.24;
                }
                result.snippet = result.chunk.content.substr(0, 220);
                results.push_back(std::move(result));
            }
        }
    }

    if (results.empty() && !fts_query.empty() && impl_->fts5_available) {
        Statement statement(
            impl_->db,
            "SELECT c.id, c.source_id, c.chunk_index, c.page_start, c.page_end, c.instruction, c.content, "
            "       c.keywords, c.confidence, d.source_path, d.title, d.author, d.topic, d.subtopic, "
            "       d.language, d.source_type, d.extraction_method, d.ocr_used, d.page_count, d.chunk_count, "
            "       d.quality_score, d.summary, bm25(chunk_fts) "
            "FROM chunk_fts "
            "JOIN chunks c ON c.id = chunk_fts.chunk_id "
            "JOIN documents d ON d.source_id = c.source_id "
            "WHERE chunk_fts MATCH ? "
            "ORDER BY bm25(chunk_fts) LIMIT ?;");
        if (statement.valid() &&
            bind_text(statement.get(), 1, fts_query) &&
            bind_int(statement.get(), 2, static_cast<int>(limit * 3))) {
            while (sqlite3_step(statement.get()) == SQLITE_ROW) {
                CorpusSearchResult result;
                result.chunk.id = column_text(statement.get(), 0);
                result.chunk.source_id = column_text(statement.get(), 1);
                result.chunk.chunk_index = sqlite3_column_int(statement.get(), 2);
                result.chunk.page_start = sqlite3_column_int(statement.get(), 3);
                result.chunk.page_end = sqlite3_column_int(statement.get(), 4);
                result.chunk.instruction = column_text(statement.get(), 5);
                result.chunk.content = column_text(statement.get(), 6);
                result.chunk.keywords = column_text(statement.get(), 7);
                result.chunk.confidence = sqlite3_column_double(statement.get(), 8);
                result.document.source_path = column_text(statement.get(), 9);
                result.document.title = column_text(statement.get(), 10);
                result.document.author = column_text(statement.get(), 11);
                result.document.topic = column_text(statement.get(), 12);
                result.document.subtopic = column_text(statement.get(), 13);
                result.document.language = column_text(statement.get(), 14);
                result.document.source_type = column_text(statement.get(), 15);
                result.document.extraction_method = column_text(statement.get(), 16);
                result.document.ocr_used = sqlite3_column_int(statement.get(), 17) != 0;
                result.document.page_count = sqlite3_column_int(statement.get(), 18);
                result.document.chunk_count = sqlite3_column_int(statement.get(), 19);
                result.document.quality_score = sqlite3_column_double(statement.get(), 20);
                result.document.summary = column_text(statement.get(), 21);
                result.document.source_id = result.chunk.source_id;
                enrich_document_metadata(result.document, result.chunk);

                const double raw_bm25 = -sqlite3_column_double(statement.get(), 22);
                const double lexical_rank = raw_bm25 <= 0.0 ? 0.0 : raw_bm25 / (1.0 + raw_bm25);
                const double dense_rank = cosine_similarity(
                    query_embedding,
                    hash_embedding(result.document.title + "\n" + result.document.author + "\n" +
                                   result.document.topic + "\n" + result.document.summary + "\n" +
                                   result.chunk.content));
                const double title_rank = token_overlap_score(retrieval_terms, result.document.title);
                const double author_rank = token_overlap_score(retrieval_terms, result.document.author);
                const double topic_rank =
                    token_overlap_score(retrieval_terms, result.document.topic + " " + result.document.subtopic);
                const double summary_rank = token_overlap_score(retrieval_terms, result.document.summary);
                const double metadata_rank = metadata_quality_rank(result.document, result.chunk);
                const double author_signal = author_lookup ? author_signal_score(result.chunk) : 0.0;
                const double focus_rank =
                    focus_match_score(focus_terms, focus_phrase, result.document, result.chunk);
                result.score = 0.44 * lexical_rank +
                               0.22 * dense_rank +
                               0.16 * title_rank +
                               0.08 * author_rank +
                               0.05 * topic_rank +
                               0.05 * summary_rank +
                               0.06 * metadata_rank +
                               0.18 * author_signal;
                if (focus_lookup) {
                    result.score += 0.22 * focus_rank;
                    if (document_is_command_like(result.document)) {
                        result.score -= 0.24;
                    }
                }
                result.snippet = result.chunk.content.substr(0, 220);
                results.push_back(std::move(result));
            }
        }
    }

    if (results.empty()) {
        Statement statement(
            impl_->db,
            "SELECT c.id, c.source_id, c.chunk_index, c.page_start, c.page_end, c.instruction, c.content, "
            "       c.keywords, c.confidence, d.source_path, d.title, d.author, d.topic, d.subtopic, "
            "       d.language, d.source_type, d.extraction_method, d.ocr_used, d.page_count, d.chunk_count, "
            "       d.quality_score, d.summary "
            "FROM chunks c "
            "JOIN documents d ON d.source_id = c.source_id "
            "WHERE c.content LIKE ? OR c.instruction LIKE ? OR d.title LIKE ? OR d.author LIKE ? OR "
            "      d.topic LIKE ? OR d.summary LIKE ? OR d.source_path LIKE ? "
            "LIMIT ?;");
        const std::string fallback_term = !retrieval_terms.empty() ? retrieval_terms.front() : retrieval_query;
        const std::string like_query = "%" + fallback_term + "%";
        if (statement.valid() &&
            bind_text(statement.get(), 1, like_query) &&
            bind_text(statement.get(), 2, like_query) &&
            bind_text(statement.get(), 3, like_query) &&
            bind_text(statement.get(), 4, like_query) &&
            bind_text(statement.get(), 5, like_query) &&
            bind_text(statement.get(), 6, like_query) &&
            bind_text(statement.get(), 7, like_query) &&
            bind_int(statement.get(), 8, static_cast<int>(limit * 3))) {
            while (sqlite3_step(statement.get()) == SQLITE_ROW) {
                CorpusSearchResult result;
                result.chunk.id = column_text(statement.get(), 0);
                result.chunk.source_id = column_text(statement.get(), 1);
                result.chunk.chunk_index = sqlite3_column_int(statement.get(), 2);
                result.chunk.page_start = sqlite3_column_int(statement.get(), 3);
                result.chunk.page_end = sqlite3_column_int(statement.get(), 4);
                result.chunk.instruction = column_text(statement.get(), 5);
                result.chunk.content = column_text(statement.get(), 6);
                result.chunk.keywords = column_text(statement.get(), 7);
                result.chunk.confidence = sqlite3_column_double(statement.get(), 8);
                result.document.source_path = column_text(statement.get(), 9);
                result.document.title = column_text(statement.get(), 10);
                result.document.author = column_text(statement.get(), 11);
                result.document.topic = column_text(statement.get(), 12);
                result.document.subtopic = column_text(statement.get(), 13);
                result.document.language = column_text(statement.get(), 14);
                result.document.source_type = column_text(statement.get(), 15);
                result.document.extraction_method = column_text(statement.get(), 16);
                result.document.ocr_used = sqlite3_column_int(statement.get(), 17) != 0;
                result.document.page_count = sqlite3_column_int(statement.get(), 18);
                result.document.chunk_count = sqlite3_column_int(statement.get(), 19);
                result.document.quality_score = sqlite3_column_double(statement.get(), 20);
                result.document.summary = column_text(statement.get(), 21);
                result.document.source_id = result.chunk.source_id;
                enrich_document_metadata(result.document, result.chunk);
                const double source_path_rank = token_overlap_score(retrieval_terms, result.document.source_path);
                const double metadata_rank = metadata_quality_rank(result.document, result.chunk);
                const double author_signal = author_lookup ? author_signal_score(result.chunk) : 0.0;
                const double focus_rank =
                    focus_match_score(focus_terms, focus_phrase, result.document, result.chunk);
                result.score = 0.55 * cosine_similarity(
                                   query_embedding,
                                   hash_embedding(result.document.title + "\n" + result.document.author + "\n" +
                                                  result.document.source_path + "\n" +
                                                  result.document.summary + "\n" + result.chunk.content)) +
                               0.35 * token_overlap_score(retrieval_terms, result.document.title + " " + result.document.summary) +
                               0.10 * source_path_rank +
                               0.06 * metadata_rank +
                               0.18 * author_signal;
                if (focus_lookup) {
                    result.score += 0.22 * focus_rank;
                    if (document_is_command_like(result.document)) {
                        result.score -= 0.24;
                    }
                }
                result.snippet = result.chunk.content.substr(0, 220);
                results.push_back(std::move(result));
            }
        }
    }

    std::sort(results.begin(), results.end(), [](const auto& lhs, const auto& rhs) {
        if (lhs.score == rhs.score) {
            return lhs.chunk.id < rhs.chunk.id;
        }
        return lhs.score > rhs.score;
    });

    std::unordered_map<std::string, std::pair<std::string, double>> preferred_source_by_work;
    for (const auto& result : results) {
        const std::string work_key = canonical_work_key(result.document.title, result.document.source_path);
        const double candidate_score = result.score + 0.08 * metadata_quality_rank(result.document, result.chunk);
        auto it = preferred_source_by_work.find(work_key);
        if (it == preferred_source_by_work.end() || candidate_score > it->second.second) {
            preferred_source_by_work[work_key] = {result.document.source_id, candidate_score};
        }
    }

    std::vector<CorpusSearchResult> filtered;
    filtered.reserve(std::min(limit, results.size()));
    for (auto& result : results) {
        if (focus_lookup) {
            const double focus_rank =
                focus_match_score(focus_terms, focus_phrase, result.document, result.chunk);
            const bool exact_focus_match =
                normalize_text(result.document.title) == normalize_text(focus_phrase) ||
                sanitize_atom(result.document.source_id) == sanitize_atom(focus_phrase);
            const double min_focus_rank = focus_terms.size() <= 1 ? 0.55 : 0.40;
            if (!exact_focus_match && focus_rank < min_focus_rank) {
                continue;
            }
        }
        const std::string work_key = canonical_work_key(result.document.title, result.document.source_path);
        const auto it = preferred_source_by_work.find(work_key);
        if (it != preferred_source_by_work.end() && it->second.first != result.document.source_id) {
            continue;
        }
        filtered.push_back(std::move(result));
        if (filtered.size() >= limit) {
            break;
        }
    }
    return filtered;
}

bool CorpusStore::export_dense_index(const fs::path& output_path) const {
    if (!is_open()) {
        return false;
    }

    std::error_code ec;
    fs::create_directories(output_path.parent_path(), ec);
    std::ofstream out(output_path, std::ios::binary | std::ios::trunc);
    if (!out.is_open()) {
        return false;
    }

    const std::vector<CorpusDocument> documents = list_documents();
    const std::uint64_t doc_count = static_cast<std::uint64_t>(documents.size());
    out.write(reinterpret_cast<const char*>(&doc_count), sizeof(doc_count));
    for (const auto& document : documents) {
        const std::vector<float> embedding =
            hash_embedding(document.title + "\n" + document.author + "\n" + document.topic + "\n" + document.summary);
        const std::uint64_t id_size = static_cast<std::uint64_t>(document.source_id.size());
        const std::uint64_t dims = static_cast<std::uint64_t>(embedding.size());
        out.write(reinterpret_cast<const char*>(&id_size), sizeof(id_size));
        out.write(document.source_id.data(), static_cast<std::streamsize>(id_size));
        out.write(reinterpret_cast<const char*>(&dims), sizeof(dims));
        out.write(reinterpret_cast<const char*>(embedding.data()),
                  static_cast<std::streamsize>(embedding.size() * sizeof(float)));
    }
    return static_cast<bool>(out);
}

bool CorpusStore::exec(const std::string& sql) const {
    if (!is_open()) {
        return false;
    }
    char* error = nullptr;
    const int rc = sqlite3_exec(impl_->db, sql.c_str(), nullptr, nullptr, &error);
    if (error != nullptr) {
        std::cerr << "[CorpusStore] sqlite exec failed: " << error << '\n';
        sqlite3_free(error);
    }
    return rc == SQLITE_OK;
}

} // namespace cognos
