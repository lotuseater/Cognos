#include "training/self_knowledge.h"

#include "common/command_catalog.h"
#include "common/source_identity.h"
#include "common/text_utils.h"
#include "corpus/corpus_store.h"
#include "memory/knowledge_base.h"

#include <algorithm>
#include <fstream>
#include <sstream>
#include <unordered_set>

namespace cognos {
namespace fs = std::filesystem;

namespace {

struct MarkdownSectionSeed {
    fs::path path;
    std::string heading;
    std::string question;
    std::string topic;
};

struct ExplicitSelfKnowledgeSeed {
    std::string source_key;
    std::string question;
    std::string answer;
    std::string title;
    std::string topic;
    std::string subtopic;
};

std::vector<std::string> extract_keywords(const std::string& text,
                                          std::size_t limit = 8) {
    std::vector<std::string> keywords;
    std::unordered_set<std::string> seen;
    std::istringstream iss(normalize_text(text));
    std::string token;
    while (iss >> token) {
        if (token.size() < 4 || !seen.insert(token).second) {
            continue;
        }
        keywords.push_back(token);
        if (keywords.size() >= limit) {
            break;
        }
    }
    return keywords;
}

std::string join_keywords(const std::vector<std::string>& keywords) {
    std::ostringstream out;
    for (std::size_t index = 0; index < keywords.size(); ++index) {
        if (index > 0) {
            out << ", ";
        }
        out << keywords[index];
    }
    return out.str();
}

std::string make_command_answer(const CommandCatalogEntry& entry) {
    std::ostringstream out;
    out << "Use `" << entry.command << "` to " << entry.summary;
    if (!entry.usage.empty()) {
        out << " Run `" << entry.usage << "`.";
    }
    if (!entry.details.empty()) {
        out << ' ' << entry.details;
    }
    return out.str();
}

std::string markdown_section_body(const fs::path& path, const std::string& heading) {
    std::ifstream in(path);
    if (!in.is_open()) {
        return {};
    }

    const std::string target = normalize_text(heading);
    std::ostringstream body;
    std::string line;
    bool inside = false;

    while (std::getline(in, line)) {
        const std::string trimmed = trim(line);
        if (!trimmed.empty() && trimmed[0] == '#') {
            std::size_t marker_count = 0;
            while (marker_count < trimmed.size() && trimmed[marker_count] == '#') {
                ++marker_count;
            }
            const std::string header_text = trim(trimmed.substr(marker_count));
            if (normalize_text(header_text) == target) {
                inside = true;
                continue;
            }
            if (inside && marker_count <= 2) {
                break;
            }
        }
        if (!inside) {
            continue;
        }
        body << line << '\n';
    }

    return trim(body.str());
}

std::string relative_repo_path(const StorageLayout& layout, const fs::path& path) {
    std::error_code ec;
    const fs::path rel = fs::relative(path, layout.repo_root, ec);
    return ec ? path.filename().string() : rel.generic_string();
}

} // namespace

SelfKnowledgeSeeder::SelfKnowledgeSeeder(StorageLayout layout)
    : layout_(std::move(layout)) {}

SelfKnowledgeSeedReport SelfKnowledgeSeeder::seed(KnowledgeBase& kb,
                                                  const std::shared_ptr<CorpusStore>& store) const {
    SelfKnowledgeSeedReport report;
    const auto entries = load_command_catalog(layout_);
    const bool use_store = store != nullptr && store->is_open();
    const bool had_transaction = use_store && store->write_transaction_active();
    const bool started_transaction =
        use_store && !had_transaction && store->begin_write_transaction();
    const auto rollback_transaction = [&]() {
        if (started_transaction) {
            (void)store->rollback_write_transaction();
        }
    };
    const auto commit_transaction = [&]() {
        if (started_transaction) {
            (void)store->commit_write_transaction();
        }
    };

    for (const auto& entry : entries) {
        MemoryMetadata metadata;
        metadata.source_id = "command/" + entry.command;
        metadata.source_type = "command_catalog";
        metadata.source_path = default_command_catalog_path(layout_).string();
        metadata.author = "Cognos";
        metadata.title = entry.command;
        metadata.topic = "commands";
        metadata.subtopic = entry.category;
        metadata.language = "english";
        metadata.source_trust = 0.96;
        metadata.salience = 0.84;

        const std::string answer = make_command_answer(entry);
        if (kb.remember_semantic("command/" + entry.command,
                                 "Command `" + entry.command + "`: " + entry.summary,
                                 metadata,
                                 26.0)) {
            ++report.semantic_memories;
        }
        for (const auto& prompt : split_catalog_field(entry.prompts)) {
            if (kb.remember_procedural(prompt, answer, metadata, 24.0)) {
                ++report.procedural_memories;
            }
        }

        if (use_store) {
            CorpusDocument document;
            document.source_id = normalize_source_id(metadata.source_id, metadata.source_path, metadata.title);
            document.source_path = relative_repo_path(layout_, default_command_catalog_path(layout_));
            document.title = "Command " + entry.command;
            document.author = "Cognos";
            document.topic = "commands";
            document.subtopic = entry.category;
            document.language = "english";
            document.source_type = "command_catalog";
            document.extraction_method = "generated";
            document.summary = answer;
            document.quality_score = 0.96;
            if (!store->upsert_document(document)) {
                rollback_transaction();
                return report;
            }

            CorpusChunk chunk;
            chunk.id = document.source_id + "#1";
            chunk.source_id = document.source_id;
            chunk.chunk_index = 1;
            chunk.page_start = 1;
            chunk.page_end = 1;
            const auto prompts = split_catalog_field(entry.prompts);
            chunk.instruction = prompts.empty()
                ? ("How do I use " + entry.command + "?")
                : prompts.front();
            chunk.content = answer + "\nAliases: " + entry.aliases;
            chunk.keywords = join_keywords(extract_keywords(entry.command + " " + entry.aliases + " " + entry.summary + " " + entry.details));
            chunk.confidence = 0.96;
            if (!store->upsert_chunk(chunk)) {
                rollback_transaction();
                return report;
            }
            ++report.command_documents;
        }
    }

    const std::vector<MarkdownSectionSeed> doc_seeds = {
        {layout_.repo_root / "README.md", "What Cognos Is", "What is Cognos?", "self_knowledge"},
        {layout_.repo_root / "README.md", "How It Works", "How does Cognos work?", "self_knowledge"},
        {layout_.repo_root / "README.md", "Quick Start", "How do I get started with Cognos?", "self_knowledge"},
        {layout_.repo_root / "docs" / "local_llm_workflows.md", "Summary", "What local LLM workflows does Cognos support?", "local_llm"},
        {layout_.repo_root / "docs" / "local_llm_workflows.md", "Commands", "What workflows and commands are available for the local model?", "local_llm"},
    };

    const std::vector<ExplicitSelfKnowledgeSeed> explicit_seeds = {
        {
            "identity",
            "Who are you?",
            "I am Cognos, a local-first hybrid cognitive assistant written in C++23. I combine a native memory graph, a grounded corpus store, dual-role orchestration, and a local llama.cpp runtime.",
            "Cognos Identity",
            "self_knowledge",
            "identity",
        },
        {
            "native_memory_train",
            "How do I train native memory?",
            "Run `./build/cognos native-memory-train` to ingest `training_data.jsonl`, refresh `corpus.sqlite`, update the native memory graph, and write `cognos_v1.bin` plus `system1_weights.bin`.",
            "Native Memory Training",
            "self_knowledge",
            "workflows",
        },
        {
            "model_status",
            "What command shows runtime GGUF and adapter status?",
            "Run `./build/cognos model-status` to inspect the active local GGUF runtime, quantization, and any active adapter metadata.",
            "Model Status",
            "self_knowledge",
            "commands",
        },
    };

    int section_index = 0;
    for (const auto& seed : doc_seeds) {
        const std::string body = markdown_section_body(seed.path, seed.heading);
        if (body.empty()) {
            continue;
        }

        MemoryMetadata metadata;
        metadata.source_id = "self_doc/" + sanitize_atom(seed.path.filename().string() + "_" + seed.heading);
        metadata.source_type = "self_knowledge_doc";
        metadata.source_path = relative_repo_path(layout_, seed.path);
        metadata.author = "Cognos";
        metadata.title = seed.heading;
        metadata.topic = seed.topic;
        metadata.language = "english";
        metadata.source_trust = 0.92;
        metadata.salience = 0.74;

        const std::string compact_body = trim(body.substr(0, 900));
        if (kb.remember_semantic("self_doc/" + seed.heading,
                                 seed.heading + ": " + compact_body,
                                 metadata,
                                 21.0)) {
            ++report.semantic_memories;
        }
        if (kb.remember_procedural(seed.question,
                                   compact_body,
                                   metadata,
                                   19.0)) {
            ++report.procedural_memories;
        }

        if (use_store) {
            CorpusDocument document;
            document.source_id = normalize_source_id(metadata.source_id, metadata.source_path, metadata.title);
            document.source_path = metadata.source_path;
            document.title = seed.heading;
            document.author = "Cognos";
            document.topic = seed.topic;
            document.language = "english";
            document.source_type = "self_knowledge_doc";
            document.extraction_method = "generated_from_repo_docs";
            document.summary = compact_body.substr(0, 280);
            document.quality_score = 0.90;
            if (!store->upsert_document(document)) {
                rollback_transaction();
                return report;
            }

            CorpusChunk chunk;
            chunk.id = document.source_id + "#" + std::to_string(++section_index);
            chunk.source_id = document.source_id;
            chunk.chunk_index = 1;
            chunk.page_start = 1;
            chunk.page_end = 1;
            chunk.instruction = seed.question;
            chunk.content = compact_body;
            chunk.keywords = join_keywords(extract_keywords(seed.heading + " " + body));
            chunk.confidence = 0.90;
            if (!store->upsert_chunk(chunk)) {
                rollback_transaction();
                return report;
            }
            ++report.documentation_documents;
        }
    }

    int explicit_index = 0;
    for (const auto& seed : explicit_seeds) {
        MemoryMetadata metadata;
        metadata.source_id = "self_fact/" + seed.source_key;
        metadata.source_type = "self_knowledge_fact";
        metadata.source_path = "generated/self_knowledge";
        metadata.author = "Cognos";
        metadata.title = seed.title;
        metadata.topic = seed.topic;
        metadata.subtopic = seed.subtopic;
        metadata.language = "english";
        metadata.source_trust = 0.97;
        metadata.salience = 0.88;

        if (kb.remember_semantic(metadata.source_id,
                                 seed.answer,
                                 metadata,
                                 27.0)) {
            ++report.semantic_memories;
        }
        if (kb.remember_procedural(seed.question,
                                   seed.answer,
                                   metadata,
                                   26.0)) {
            ++report.procedural_memories;
        }

        if (use_store) {
            CorpusDocument document;
            document.source_id = normalize_source_id(metadata.source_id, metadata.source_path, metadata.title);
            document.source_path = metadata.source_path;
            document.title = seed.title;
            document.author = "Cognos";
            document.topic = seed.topic;
            document.subtopic = seed.subtopic;
            document.language = "english";
            document.source_type = "self_knowledge_fact";
            document.extraction_method = "generated";
            document.summary = seed.answer.substr(0, 280);
            document.quality_score = 0.97;
            if (!store->upsert_document(document)) {
                rollback_transaction();
                return report;
            }

            CorpusChunk chunk;
            chunk.id = document.source_id + "#" + std::to_string(++explicit_index);
            chunk.source_id = document.source_id;
            chunk.chunk_index = 1;
            chunk.page_start = 1;
            chunk.page_end = 1;
            chunk.instruction = seed.question;
            chunk.content = seed.answer;
            chunk.keywords = join_keywords(extract_keywords(seed.question + " " + seed.answer));
            chunk.confidence = 0.97;
            if (!store->upsert_chunk(chunk)) {
                rollback_transaction();
                return report;
            }
            ++report.documentation_documents;
        }
    }

    if (use_store) {
        if (!store->finalize_document_statistics()) {
            rollback_transaction();
            return report;
        }
        commit_transaction();
    }
    return report;
}

} // namespace cognos
