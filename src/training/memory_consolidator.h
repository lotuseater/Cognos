#pragma once

#include "corpus/corpus_store.h"
#include "memory/knowledge_base.h"

#include <memory>

namespace cognos {

struct ConsolidationReport {
    std::size_t documents_processed = 0;
    std::size_t semantic_memories = 0;
    std::size_t procedural_memories = 0;
    std::size_t working_memories = 0;
    std::size_t relation_memories = 0;
    std::size_t relation_edges = 0;
    std::size_t schema_memories = 0;
    std::size_t schema_edges = 0;
};

class MemoryConsolidator {
public:
    [[nodiscard]] ConsolidationReport consolidate(const std::shared_ptr<CorpusStore>& store,
                                                  KnowledgeBase& kb,
                                                  std::size_t max_documents = 0) const;
};

} // namespace cognos
