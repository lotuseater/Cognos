#include <unordered_set>
#pragma once
#include "memory/knowledge_base.h"
#include <string>
#include <vector>

namespace cognos {

class LogicSolverBridge {
    KnowledgeBase* kb;
    std::unordered_set<std::string> local_facts;
public:
    LogicSolverBridge(KnowledgeBase* kb_ptr) : kb(kb_ptr) {}

    bool assert_fact(const std::string& fact) {
        local_facts.insert(fact);
        if (kb) kb->assert_fact(fact);
        return true;
    }

    bool query(const std::string& query_str) const {
        // Mock validation: Does the exact fact exist?
        return local_facts.find(query_str) != local_facts.end();
    }

    struct ValidationResult { bool is_valid; std::string error_msg; };

    ValidationResult validate_plan(const std::vector<std::string>& preconditions) const {
        for (const auto& pre : preconditions) {
            if (!query(pre)) {
                return {false, "Logical error: Precondition '" + pre + "' is not satisfied."};
            }
        }
        return {true, "Plan logically valid."};
    }
};

} // namespace cognos
