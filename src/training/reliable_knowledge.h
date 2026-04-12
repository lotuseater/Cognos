#pragma once

#include "common/storage_paths.h"

#include <filesystem>
#include <memory>

namespace cognos {

class CorpusStore;
class KnowledgeBase;

struct ReliableKnowledgeSeedReport {
    int semantic_memories = 0;
    int procedural_memories = 0;
    int documents = 0;
};

class ReliableKnowledgeSeeder {
public:
    explicit ReliableKnowledgeSeeder(StorageLayout layout);

    [[nodiscard]] ReliableKnowledgeSeedReport seed(
        KnowledgeBase& kb,
        const std::shared_ptr<CorpusStore>& store) const;

private:
    StorageLayout layout_;
};

} // namespace cognos
