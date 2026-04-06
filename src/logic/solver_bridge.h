#pragma once

#include "memory/knowledge_base.h"

#include <string>
#include <unordered_set>
#include <vector>

namespace cognos {

class LogicSolverBridge {
public:
    explicit LogicSolverBridge(KnowledgeBase* kb_ptr);

    bool assert_fact(const std::string& fact);
    [[nodiscard]] bool query(const std::string& query_str) const;

    struct ValidationResult {
        bool is_valid = false;
        std::string error_msg;
    };

    [[nodiscard]] ValidationResult validate_plan(const std::vector<std::string>& preconditions) const;

private:
    KnowledgeBase* kb_;
    std::unordered_set<std::string> local_facts_;

    static std::string normalize(const std::string& text);
};

} // namespace cognos
