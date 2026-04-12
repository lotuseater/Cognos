#include "training/memory_consolidator.h"

#include "common/text_utils.h"

#include <algorithm>
#include <cctype>
#include <functional>
#include <optional>
#include <sstream>
#include <string_view>
#include <unordered_set>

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

struct ExtractedRelation {
    std::string relation;
    std::string sentence;
    double confidence = 0.0;
};

std::string collapse_whitespace(const std::string& text) {
    std::ostringstream out;
    bool previous_space = false;
    for (const unsigned char ch : text) {
        if (std::isspace(ch)) {
            if (!previous_space) {
                out << ' ';
            }
            previous_space = true;
        } else {
            out << static_cast<char>(ch);
            previous_space = false;
        }
    }
    return trim(out.str());
}

std::string strip_source_banner(const std::string& text) {
    std::string cleaned = trim(text);
    if (cleaned.size() >= 8 && normalize_text(cleaned.substr(0, 8)) == " source ") {
        const auto closing = cleaned.find(']');
        if (closing != std::string::npos) {
            cleaned = trim(cleaned.substr(closing + 1));
        }
    }
    if (cleaned.rfind("[Source:", 0) == 0) {
        const auto closing = cleaned.find(']');
        if (closing != std::string::npos) {
            cleaned = trim(cleaned.substr(closing + 1));
        }
    }
    return cleaned;
}

std::vector<std::string> sentence_candidates(const std::string& text) {
    const std::string compact = collapse_whitespace(strip_source_banner(text));
    if (compact.empty()) {
        return {};
    }

    std::vector<std::string> sentences;
    std::string current;
    auto flush = [&]() {
        std::string cleaned = collapse_whitespace(current);
        if (cleaned.size() >= 32) {
            sentences.push_back(cleaned);
        }
        current.clear();
    };

    for (const char ch : compact) {
        current.push_back(ch);
        if (ch == '.' || ch == '!' || ch == '?' || ch == ';') {
            flush();
        }
    }
    flush();

    if (sentences.empty() && compact.size() >= 24) {
        sentences.push_back(compact);
    }
    return sentences;
}

bool contains_any_phrase(const std::string& haystack,
                         std::initializer_list<std::string_view> phrases) {
    return std::any_of(phrases.begin(), phrases.end(), [&](std::string_view phrase) {
        return haystack.find(phrase) != std::string::npos;
    });
}

std::optional<ExtractedRelation> extract_relation_from_sentence(const std::string& sentence) {
    const std::string normalized = normalize_text(sentence);
    if (normalized.size() < 24) {
        return std::nullopt;
    }

    if (contains_any_phrase(normalized,
                            {"causes", "caused by", "results in", "leads to",
                             "stems from", "driven by", "triggered by"})) {
        return ExtractedRelation{"causal_support", sentence, 0.88};
    }
    if (contains_any_phrase(normalized,
                            {"because", "due to", "therefore", "as a result"})) {
        return ExtractedRelation{"explains", sentence, 0.86};
    }
    if (contains_any_phrase(normalized,
                            {"depends on", "depend on", "requires", "relies on"})) {
        return ExtractedRelation{"depends_on", sentence, 0.88};
    }
    if (contains_any_phrase(normalized,
                            {"uses", "utilizes", "employs", "used by", "used for"})) {
        return ExtractedRelation{"uses", sentence, 0.82};
    }
    if (contains_any_phrase(normalized,
                            {"produces", "generates", "creates", "yields"})) {
        return ExtractedRelation{"produces", sentence, 0.84};
    }
    if (contains_any_phrase(normalized,
                            {"consumes", "uses up", "burns", "takes in"})) {
        return ExtractedRelation{"consumes", sentence, 0.80};
    }
    if (contains_any_phrase(normalized,
                            {"located in", "found in", "resides in", "lives in", "occurs in"})) {
        return ExtractedRelation{"located_in", sentence, 0.84};
    }
    if (contains_any_phrase(normalized,
                            {"is a type of", "is a kind of", "is an example of",
                             "belongs to the class of"})) {
        return ExtractedRelation{"instance_of", sentence, 0.80};
    }
    if (contains_any_phrase(normalized,
                            {"enables", "allows", "permits", "makes possible"})) {
        return ExtractedRelation{"enables", sentence, 0.84};
    }
    if (contains_any_phrase(normalized,
                            {"part of", "component of", "member of", "belongs to"})) {
        return ExtractedRelation{"part_of", sentence, 0.78};
    }
    if (contains_any_phrase(normalized,
                            {"composed of", "consists of", "made of"})) {
        return ExtractedRelation{"composed_of", sentence, 0.80};
    }
    if (contains_any_phrase(normalized,
                            {"both", "in common", "similar to", "are similar", "share a common",
                             "share the same", "likewise", "just as"})) {
        return ExtractedRelation{"related_to", sentence, 0.72};
    }
    if (contains_any_phrase(normalized,
                            {"works by", "happens when", "process", "procedure", "algorithm", "step by step"})) {
        return ExtractedRelation{"procedural_support", sentence, 0.80};
    }
    if (contains_any_phrase(normalized,
                            {"unlike", "whereas", "in contrast", "however", "rather than",
                             "instead of", "by contrast", "compared with"})) {
        return ExtractedRelation{"contrasts_with", sentence, 0.76};
    }
    return std::nullopt;
}

std::vector<ExtractedRelation> extract_relations(const CorpusDocument& document,
                                                 const std::vector<CorpusChunk>& chunks,
                                                 std::size_t max_relations = 8) {
    std::vector<ExtractedRelation> results;
    std::unordered_set<std::string> seen_sentences;

    auto consider_text = [&](const std::string& text) {
        for (const auto& sentence : sentence_candidates(text)) {
            if (results.size() >= max_relations) {
                break;
            }
            const std::string signature = normalize_text(sentence);
            if (signature.empty() || !seen_sentences.insert(signature).second) {
                continue;
            }
            if (auto extracted = extract_relation_from_sentence(sentence); extracted.has_value()) {
                results.push_back(*extracted);
            }
        }
    };

    consider_text(document.summary);
    for (std::size_t index = 0; index < chunks.size() && results.size() < max_relations; ++index) {
        consider_text(chunks[index].content);
    }
    return results;
}

std::string document_summary_text(const CorpusDocument& document,
                                  const std::vector<CorpusChunk>& chunks) {
    if (!document.summary.empty()) {
        return document.summary;
    }
    if (!chunks.empty()) {
        return strip_source_banner(chunks.front().content).substr(0, 320);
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

std::string relation_fact_key(const CorpusDocument& document,
                              const ExtractedRelation& relation,
                              std::size_t index) {
    const std::string seed =
        document.source_id + "|" + relation.relation + "|" + normalize_text(relation.sentence);
    return "relation/" + document.source_id + "/" + relation.relation + "/" +
           std::to_string(std::hash<std::string>{}(seed)) + "/" + std::to_string(index);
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
        const std::vector<CorpusChunk> chunks = store->list_chunks(document.source_id, 6);

        MemoryMetadata semantic_meta;
        semantic_meta.fact_key = "document/" + document.source_id;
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

        MemoryMetadata procedural_meta = semantic_meta;
        procedural_meta.fact_key = "procedure/" + document.source_id;
        procedural_meta.source_type = "corpus_distilled_example";
        procedural_meta.salience = 0.66;
        if (!chunks.empty()) {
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
        working_meta.fact_key = "catalog/" + document.source_id;
        working_meta.source_type = "corpus_catalog";
        working_meta.salience = 0.52;
        if (kb.remember_working("Cataloged source '" + document.title + "' with " +
                                    std::to_string(document.chunk_count) + " chunks.",
                                working_meta,
                                14.0)) {
            ++report.working_memories;
        }

        const auto summary_id = kb.find_node_id_by_fact_key("document/" + document.source_id);
        const auto procedural_id = kb.find_node_id_by_fact_key("procedure/" + document.source_id);
        const auto relations = extract_relations(document, chunks);
        for (std::size_t index = 0; index < relations.size(); ++index) {
            const auto& relation = relations[index];
            MemoryMetadata relation_meta = semantic_meta;
            relation_meta.fact_key = relation_fact_key(document, relation, index);
            relation_meta.source_type = "corpus_relation";
            relation_meta.salience = 0.64;
            relation_meta.source_trust = std::max(relation_meta.source_trust, relation.confidence);

            if (kb.remember_semantic(relation_meta.fact_key,
                                     relation.sentence,
                                     relation_meta,
                                     18.5 + relation.confidence * 6.0)) {
                ++report.relation_memories;
            }

            const auto relation_id = kb.find_node_id_by_fact_key(relation_meta.fact_key);
            if (!relation_id.has_value()) {
                continue;
            }
            if (summary_id.has_value()) {
                kb.add_edge({*summary_id, *relation_id, relation.relation, relation.confidence});
                ++report.relation_edges;
            }
            if (procedural_id.has_value() &&
                (relation.relation == "procedural_support" ||
                 relation.relation == "explains" ||
                 relation.relation == "causal_support" ||
                 relation.relation == "uses" ||
                 relation.relation == "produces" ||
                 relation.relation == "consumes" ||
                 relation.relation == "enables")) {
                kb.add_edge({*procedural_id, *relation_id, relation.relation, relation.confidence});
                ++report.relation_edges;
            }
        }

        ++report.documents_processed;
    }

    return report;
}

} // namespace cognos
