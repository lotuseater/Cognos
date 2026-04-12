#pragma once

#include "memory/knowledge_base.h"

#include <memory>
#include <string>
#include <vector>

namespace cognos {

class PrologBridge {
public:
    explicit PrologBridge(KnowledgeBase* kb_ptr = nullptr);
    ~PrologBridge() = default;

    bool assert_fact(const std::string& fact);
    bool assert_rule(const std::string& rule);
    [[nodiscard]] bool query(const std::string& query_str) const;

    enum class ActionVerdict {
        Valid,
        MissingPreconditions,
        RequiresConfirmation,
        Blocked,
        Forbidden
    };

    struct ValidationResult {
        bool is_valid = false;
        ActionVerdict verdict = ActionVerdict::Valid;
        std::string error_msg;
        std::vector<std::string> missing_preconditions;
    };

    [[nodiscard]] ValidationResult validate_plan(const std::vector<std::string>& preconditions,
                                                 const std::string& action = {}) const;
    [[nodiscard]] const std::string& last_error() const;
    [[nodiscard]] const std::string& module_name() const;

private:
    struct Runtime;

    std::shared_ptr<Runtime> runtime_;
    KnowledgeBase* kb_;
    std::string module_name_;
    mutable std::string last_error_;

    [[nodiscard]] bool assert_clause(const std::string& clause_text) const;
    [[nodiscard]] bool call_goal(const std::string& goal_text, std::string* error_message = nullptr) const;
    void seed_default_policy_rules() const;
    void ensure_action_facts(const std::string& action_atom) const;

    [[nodiscard]] static std::string trim(const std::string& text);
    [[nodiscard]] static std::string strip_full_stop(const std::string& text);
    [[nodiscard]] static std::string normalize_atom(const std::string& text);
};

using LogicSolverBridge = PrologBridge;

} // namespace cognos
