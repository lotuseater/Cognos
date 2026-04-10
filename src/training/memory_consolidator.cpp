#include "training/memory_consolidator.h"

#include <algorithm>
#include <sstream>

namespace cognos {
namespace {

class BulkIngestGuard {
public:
    explicit BulkIngestGuard(KnowledgeBase& kb) : kb_(kb) {
        kb_.set_bulk_ingest_mode(true);
    }

    ~BulkIngestGuard() {
        kb_.set_bulk_ingest_mode(false);
    }

private:
    KnowledgeBase& kb_;
};

std::string document_summary_text(const CorpusDocument& document,
                                  const std::vector<CorpusChunk>& chunks) {
    if (!document.summary.empty()) {
        return document.summary;
    }
    if (!chunks.empty()) {
        return chunks.front().content.substr(0, 320);
    }
    std::ostringstream oss;
    oss << "Document " << document.title;
    if (!document.author.empty()) {
        oss << " by " << document.author;
    }
    if (!document.topic.empty()) {
        oss << " covers topic " << document.topic;
    }
    return oss.str();
}

} // namespace

ConsolidationReport MemoryConsolidator::consolidate(const std::shared_ptr<CorpusStore>& store,
                                                    KnowledgeBase& kb,
                                                    std::size_t max_documents) const {
    ConsolidationReport report;
    if (store == nullptr || !store->is_open()) {
        return report;
    }

    const std::vector<CorpusDocument> documents = store->list_documents(max_documents);
    BulkIngestGuard bulk_guard(kb);
    for (const auto& document : documents) {
        const std::vector<CorpusChunk> chunks = store->list_chunks(document.source_id, 2);

        MemoryMetadata semantic_meta;
        semantic_meta.fact_key = "corpus_doc_" + document.source_id;
        semantic_meta.source_id = document.source_id;
        semantic_meta.source_type = "corpus_summary";
        semantic_meta.source_path = document.source_path;
        semantic_meta.author = document.author;
        semantic_meta.title = document.title;
        semantic_meta.topic = document.topic;
        semantic_meta.subtopic = document.subtopic;
        semantic_meta.language = document.language;
        semantic_meta.source_trust = 0.76;
        semantic_meta.salience = 0.70;

        const std::string summary_text = document_summary_text(document, chunks);
        if (kb.remember_semantic("document/" + document.source_id,
                                 "Document '" + document.title + "' summary: " + summary_text,
                                 semantic_meta,
                                 20.0)) {
            ++report.semantic_memories;
        }

        if (!chunks.empty()) {
            MemoryMetadata procedural_meta = semantic_meta;
            procedural_meta.source_type = "corpus_distilled_example";
            procedural_meta.salience = 0.66;
            if (kb.remember_procedural(chunks.front().instruction.empty()
                                           ? ("What does " + document.title + " discuss?")
                                           : chunks.front().instruction,
                                       chunks.front().content,
                                       procedural_meta,
                                       18.0)) {
                ++report.procedural_memories;
            }
        }

        MemoryMetadata working_meta = semantic_meta;
        working_meta.source_type = "corpus_catalog";
        working_meta.salience = 0.52;
        if (kb.remember_working("Cataloged source '" + document.title + "' with " +
                                    std::to_string(document.chunk_count) + " chunks.",
                                working_meta,
                                14.0)) {
            ++report.working_memories;
        }

        ++report.documents_processed;
    }

    return report;
}

} // namespace cognos
