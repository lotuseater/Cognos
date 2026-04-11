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
    const std::string text_hint = document.summary + "\n" + chunk.content;
    if (const std::string inferred_title = infer_source_title(document.title, document.source_path);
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
    if (impl_ != nullptr && impl_->db != nullptr) {
        sqlite3_close(impl_->db);
        impl_->db = nullptr;
    }
}

bool CorpusStore::open(const fs::path& path) {
    db_path_ = path;
    std::error_code ec;
    fs::create_directories(path.parent_path(), ec);

    if (impl_->db != nullptr) {
        sqlite3_close(impl_->db);
        impl_->db = nullptr;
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
    return exec(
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
        ");"
        "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5("
        "  chunk_id UNINDEXED,"
        "  source_id UNINDEXED,"
        "  title,"
        "  author,"
        "  topic,"
        "  content,"
        "  keywords"
        ");");
}

bool CorpusStore::clear() {
    return exec(
        "DELETE FROM chunk_fts;"
        "DELETE FROM chunks;"
        "DELETE FROM documents;");
}

bool CorpusStore::upsert_document(const CorpusDocument& document) {
    if (!is_open()) {
        return false;
    }

    Statement statement(
        impl_->db,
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
        "  summary=excluded.summary;");
    if (!statement.valid()) {
        std::cerr << "[CorpusStore] failed to prepare upsert_document statement: "
                  << last_error(impl_->db) << '\n';
        return false;
    }

    const bool bound =
        bind_text(statement.get(), 1, document.source_id) &&
        bind_text(statement.get(), 2, document.source_path) &&
        bind_text(statement.get(), 3, document.title) &&
        bind_text(statement.get(), 4, document.author) &&
        bind_text(statement.get(), 5, document.topic) &&
        bind_text(statement.get(), 6, document.subtopic) &&
        bind_text(statement.get(), 7, document.language) &&
        bind_text(statement.get(), 8, document.source_type) &&
        bind_text(statement.get(), 9, document.extraction_method) &&
        bind_int(statement.get(), 10, document.ocr_used ? 1 : 0) &&
        bind_int(statement.get(), 11, document.page_count) &&
        bind_int(statement.get(), 12, document.chunk_count) &&
        bind_double(statement.get(), 13, document.quality_score) &&
        bind_text(statement.get(), 14, document.summary);
    if (!bound) {
        std::cerr << "[CorpusStore] failed to bind upsert_document values for source_id="
                  << document.source_id << ": " << last_error(impl_->db) << '\n';
        return false;
    }

    if (sqlite3_step(statement.get()) != SQLITE_DONE) {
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

    Statement chunk_statement(
        impl_->db,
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
        "  confidence=excluded.confidence;");
    if (!chunk_statement.valid()) {
        std::cerr << "[CorpusStore] failed to prepare upsert_chunk statement: "
                  << last_error(impl_->db) << '\n';
        return false;
    }

    const bool bound_chunk =
        bind_text(chunk_statement.get(), 1, chunk.id) &&
        bind_text(chunk_statement.get(), 2, chunk.source_id) &&
        bind_int(chunk_statement.get(), 3, chunk.chunk_index) &&
        bind_int(chunk_statement.get(), 4, chunk.page_start) &&
        bind_int(chunk_statement.get(), 5, chunk.page_end) &&
        bind_text(chunk_statement.get(), 6, chunk.instruction) &&
        bind_text(chunk_statement.get(), 7, chunk.content) &&
        bind_text(chunk_statement.get(), 8, chunk.keywords) &&
        bind_double(chunk_statement.get(), 9, chunk.confidence);
    if (!bound_chunk || sqlite3_step(chunk_statement.get()) != SQLITE_DONE) {
        std::cerr << "[CorpusStore] upsert_chunk failed for chunk_id=" << chunk.id
                  << " source_id=" << chunk.source_id
                  << ": " << last_error(impl_->db) << '\n';
        return false;
    }

    Statement delete_statement(impl_->db, "DELETE FROM chunk_fts WHERE chunk_id = ?;");
    Statement insert_statement(
        impl_->db,
        "INSERT INTO chunk_fts (chunk_id, source_id, title, author, topic, content, keywords) "
        "SELECT ?, d.source_id, d.title, d.author, d.topic, ?, ? "
        "FROM documents d WHERE d.source_id = ?;");
    if (!delete_statement.valid() || !insert_statement.valid()) {
        std::cerr << "[CorpusStore] failed to prepare FTS statements for chunk_id=" << chunk.id
                  << ": " << last_error(impl_->db) << '\n';
        return false;
    }

    if (!bind_text(delete_statement.get(), 1, chunk.id) ||
        sqlite3_step(delete_statement.get()) != SQLITE_DONE) {
        std::cerr << "[CorpusStore] failed to delete FTS row for chunk_id=" << chunk.id
                  << ": " << last_error(impl_->db) << '\n';
        return false;
    }

    if (!bind_text(insert_statement.get(), 1, chunk.id) ||
        !bind_text(insert_statement.get(), 2, chunk.content) ||
        !bind_text(insert_statement.get(), 3, chunk.keywords) ||
        !bind_text(insert_statement.get(), 4, chunk.source_id)) {
        std::cerr << "[CorpusStore] failed to bind FTS insert for chunk_id=" << chunk.id
                  << ": " << last_error(impl_->db) << '\n';
        return false;
    }

    if (sqlite3_step(insert_statement.get()) != SQLITE_DONE) {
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

    const std::string cleaned_query = sanitize_fts_query(query);
    const std::vector<std::string> query_terms = extract_query_terms(query);
    const std::string fts_query = build_fts_query(query_terms, cleaned_query);
    const std::string trimmed_query = trim(query);
    const std::string normalized_identity = sanitize_atom(query);
    std::vector<float> query_embedding = hash_embedding(query + "\n" + cleaned_query);

    if (!trimmed_query.empty() && normalized_identity != "unnamed_atom") {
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
            bind_text(statement.get(), 2, trimmed_query) &&
            bind_text(statement.get(), 3, trimmed_query) &&
            bind_text(statement.get(), 4, normalized_identity) &&
            bind_text(statement.get(), 5, trimmed_query) &&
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
                const bool title_match = normalize_text(result.document.title) == normalize_text(trimmed_query);
                result.score = (source_id_match ? 1.0 : (title_match ? 0.98 : 0.96)) +
                               0.05 * metadata_quality_rank(result.document, result.chunk);
                result.snippet = result.chunk.content.substr(0, 220);
                results.push_back(std::move(result));
            }
        }
    }

    if (results.empty() && !fts_query.empty()) {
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
                const double title_rank = token_overlap_score(query_terms, result.document.title);
                const double author_rank = token_overlap_score(query_terms, result.document.author);
                const double topic_rank = token_overlap_score(query_terms, result.document.topic + " " + result.document.subtopic);
                const double summary_rank = token_overlap_score(query_terms, result.document.summary);
                const double metadata_rank = metadata_quality_rank(result.document, result.chunk);
                result.score = 0.44 * lexical_rank +
                               0.22 * dense_rank +
                               0.16 * title_rank +
                               0.08 * author_rank +
                               0.05 * topic_rank +
                               0.05 * summary_rank +
                               0.06 * metadata_rank;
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
        const std::string fallback_term = !query_terms.empty() ? query_terms.front() : query;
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
                const double source_path_rank = token_overlap_score(query_terms, result.document.source_path);
                const double metadata_rank = metadata_quality_rank(result.document, result.chunk);
                result.score = 0.55 * cosine_similarity(
                                   query_embedding,
                                   hash_embedding(result.document.title + "\n" + result.document.author + "\n" +
                                                  result.document.source_path + "\n" +
                                                  result.document.summary + "\n" + result.chunk.content)) +
                               0.35 * token_overlap_score(query_terms, result.document.title + " " + result.document.summary) +
                               0.10 * source_path_rank +
                               0.06 * metadata_rank;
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
