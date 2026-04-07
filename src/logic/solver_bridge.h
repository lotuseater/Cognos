#pragma once

#include "memory/knowledge_base.h"

#include <string>
#include <unordered_map>
#include <vector>

namespace cognos {

struct PrologTerm {
    std::string name;
    std::vector<std::string> args;
};

struct PrologClause {
    PrologTerm head;
    std::vector<PrologTerm> body;
};

class PrologBridge {
public:
    explicit PrologBridge(KnowledgeBase* kb_ptr = nullptr);

    bool assert_fact(const std::string& fact);
    bool assert_rule(const std::string& rule);
    [[nodiscard]] bool query(const std::string& query_str) const;

    struct ValidationResult {
        bool is_valid = false;
        std::string error_msg;
        std::vector<std::string> missing_preconditions;
    };

    [[nodiscard]] ValidationResult validate_plan(const std::vector<std::string>& preconditions,
                                                 const std::string& action = {}) const;

private:
    using Substitution = std::unordered_map<std::string, std::string>;

    KnowledgeBase* kb_;
    std::vector<PrologClause> clauses_;

    [[nodiscard]] static std::string trim(const std::string& text);
    [[nodiscard]] static std::string normalize_atom(const std::string& text);
    [[nodiscard]] static bool is_variable(const std::string& token);
    [[nodiscard]] static std::vector<std::string> split_top_level(const std::string& text, char delimiter);
    [[nodiscard]] static bool parse_term(const std::string& text, PrologTerm& term);
    [[nodiscard]] static bool parse_clause(const std::string& text, PrologClause& clause);
    [[nodiscard]] static std::string resolve_token(const std::string& token, const Substitution& subst);
    [[nodiscard]] static std::string rename_variable(const std::string& token, std::size_t suffix);
    [[nodiscard]] static PrologTerm apply_substitutions(const PrologTerm& term, const Substitution& subst);
    [[nodiscard]] PrologClause rename_clause(const PrologClause& clause, std::size_t suffix) const;
    static bool unify_token(const std::string& left, const std::string& right, Substitution& subst);
    static bool unify_term(const PrologTerm& left, const PrologTerm& right, Substitution& subst);
    [[nodiscard]] bool prove(const std::vector<PrologTerm>& goals,
                             Substitution subst,
                             int depth,
                             std::size_t& rename_counter) const;
};

using LogicSolverBridge = PrologBridge;

} // namespace cognos
