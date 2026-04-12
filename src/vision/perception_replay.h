#pragma once

#include "common/storage_paths.h"

#include <filesystem>
#include <string>
#include <vector>

namespace cognos {

struct PerceptionReplayCase {
    std::string case_id;
    std::filesystem::path image_path;
    std::vector<std::string> expected_predicates;
    std::vector<std::string> expected_text_fragments;
    std::vector<std::string> expected_relations;
    std::vector<std::string> answer_constraints;
    std::string notes;
};

class PerceptionReplayStore {
public:
    explicit PerceptionReplayStore(StorageLayout layout = discover_storage_layout());

    [[nodiscard]] std::filesystem::path cases_path() const;
    bool append_case(const PerceptionReplayCase& replay_case) const;
    [[nodiscard]] std::vector<PerceptionReplayCase> load_cases() const;

private:
    StorageLayout layout_;
};

} // namespace cognos
