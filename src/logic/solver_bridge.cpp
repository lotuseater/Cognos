#include "logic/solver_bridge.h"

#include <algorithm>
#include <cctype>

namespace cognos {

LogicSolverBridge::LogicSolverBridge(KnowledgeBase* kb_ptr) : kb_(kb_ptr) {}

bool LogicSolverBridge::assert_fact(const std::string& fact) {
    local_facts_.insert(normalize(fact));
    if (kb_ != nullptr) {
        kb_->assert_fact(fact);
    }
    return true;
}

bool LogicSolverBridge::query(const std::string& query_str) const {
    const std::string normalized = normalize(query_str);
    if (local_facts_.contains(normalized)) {
        return true;
    }
    return kb_ != nullptr && kb_->has_fact(query_str);
}

LogicSolverBridge::ValidationResult LogicSolverBridge::validate_plan(
    const std::vector<std::string>& preconditions) const {
    for (const auto& precondition : preconditions) {
        if (!query(precondition)) {
            return {false, "Missing precondition: " + precondition};
        }
    }
    return {true, "Plan logically valid."};
}

std::string LogicSolverBridge::normalize(const std::string& text) {
    std::string out = text;
    std::transform(out.begin(), out.end(), out.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return out;
}

} // namespace cognos
