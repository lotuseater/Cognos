#pragma once

#include "common/storage_paths.h"

#include <memory>
#include <string>

namespace cognos {

class CorpusStore;
class KnowledgeBase;

struct SelfKnowledgeSeedReport {
    std::size_t command_documents = 0;
    std::size_t documentation_documents = 0;
    std::size_t semantic_memories = 0;
    std::size_t procedural_memories = 0;
};

class SelfKnowledgeSeeder {
public:
    explicit SelfKnowledgeSeeder(StorageLayout layout = discover_storage_layout());

    [[nodiscard]] SelfKnowledgeSeedReport seed(KnowledgeBase& kb,
                                               const std::shared_ptr<CorpusStore>& store) const;

private:
    StorageLayout layout_;
};

} // namespace cognos
