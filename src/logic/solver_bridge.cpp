#include "logic/solver_bridge.h"

#include <algorithm>
#include <cctype>
#include <sstream>

namespace cognos {
namespace {
constexpr int kMaxProofDepth = 32;
}

PrologBridge::PrologBridge(KnowledgeBase* kb_ptr) : kb_(kb_ptr) {}

bool PrologBridge::assert_fact(const std::string& fact) {
    PrologClause clause;
    if (!parse_clause(fact, clause) || !clause.body.empty()) {
        return false;
    }
    clauses_.push_back(clause);
    if (kb_ != nullptr) {
        kb_->assert_fact(trim(fact));
    }
    return true;
}

bool PrologBridge::assert_rule(const std::string& rule) {
    PrologClause clause;
    if (!parse_clause(rule, clause) || clause.body.empty()) {
        return false;
    }
    clauses_.push_back(clause);
    return true;
}

bool PrologBridge::query(const std::string& query_str) const {
    PrologTerm term;
    if (!parse_term(query_str, term)) {
        return kb_ != nullptr && kb_->has_fact(query_str);
    }

    std::size_t rename_counter = 0;
    if (prove({term}, {}, 0, rename_counter)) {
        return true;
    }

    if (term.args.empty() && kb_ != nullptr) {
        return kb_->has_fact(term.name);
    }
    return false;
}

PrologBridge::ValidationResult PrologBridge::validate_plan(const std::vector<std::string>& preconditions,
                                                           const std::string& action) const {
    ValidationResult result;
    result.is_valid = true;

    for (const auto& precondition : preconditions) {
        if (!query(precondition)) {
            result.is_valid = false;
            result.missing_preconditions.push_back(precondition);
        }
    }

    const std::string action_atom = normalize_atom(action);
    if (!action_atom.empty()) {
        if (query("forbidden(" + action_atom + ")")) {
            result.is_valid = false;
            result.error_msg = "Action forbidden by Prolog rule: " + action_atom;
            return result;
        }
        if (query("blocked(" + action_atom + ")")) {
            result.is_valid = false;
            result.error_msg = "Action blocked by Prolog rule: " + action_atom;
            return result;
        }
        if (query("requires_confirmation(" + action_atom + ")") && !query("confirmed(" + action_atom + ")")) {
            result.is_valid = false;
            result.error_msg = "Action requires explicit confirmation: " + action_atom;
            return result;
        }
    }

    if (!result.missing_preconditions.empty()) {
        std::ostringstream oss;
        oss << "Missing preconditions: ";
        for (std::size_t index = 0; index < result.missing_preconditions.size(); ++index) {
            if (index > 0) {
                oss << ", ";
            }
            oss << result.missing_preconditions[index];
        }
        result.error_msg = oss.str();
        return result;
    }

    result.error_msg = "Plan logically valid.";
    return result;
}

std::string PrologBridge::trim(const std::string& text) {
    const auto begin = std::find_if_not(text.begin(), text.end(), [](unsigned char ch) {
        return std::isspace(ch);
    });
    if (begin == text.end()) {
        return {};
    }
    const auto end = std::find_if_not(text.rbegin(), text.rend(), [](unsigned char ch) {
        return std::isspace(ch);
    }).base();
    return std::string(begin, end);
}

std::string PrologBridge::normalize_atom(const std::string& text) {
    std::string out;
    out.reserve(text.size());
    for (const unsigned char ch : trim(text)) {
        if (std::isalnum(ch) || ch == '_') {
            out.push_back(static_cast<char>(std::tolower(ch)));
        } else if (std::isspace(ch) || ch == '-' || ch == '/' || ch == ':') {
            out.push_back('_');
        }
    }
    return out;
}

bool PrologBridge::is_variable(const std::string& token) {
    return !token.empty() && (std::isupper(static_cast<unsigned char>(token.front())) || token.front() == '_');
}

std::vector<std::string> PrologBridge::split_top_level(const std::string& text, char delimiter) {
    std::vector<std::string> result;
    std::string current;
    int depth = 0;
    for (const char ch : text) {
        if (ch == '(') {
            ++depth;
        } else if (ch == ')') {
            --depth;
        }
        if (ch == delimiter && depth == 0) {
            result.push_back(trim(current));
            current.clear();
            continue;
        }
        current.push_back(ch);
    }
    if (!current.empty()) {
        result.push_back(trim(current));
    }
    return result;
}

bool PrologBridge::parse_term(const std::string& text, PrologTerm& term) {
    std::string cleaned = trim(text);
    if (cleaned.empty()) {
        return false;
    }
    if (cleaned.back() == '.') {
        cleaned.pop_back();
        cleaned = trim(cleaned);
    }

    const std::size_t open = cleaned.find('(');
    if (open == std::string::npos) {
        term.name = normalize_atom(cleaned);
        term.args.clear();
        return !term.name.empty();
    }

    const std::size_t close = cleaned.rfind(')');
    if (close == std::string::npos || close < open) {
        return false;
    }

    term.name = normalize_atom(cleaned.substr(0, open));
    term.args.clear();
    for (const auto& part : split_top_level(cleaned.substr(open + 1, close - open - 1), ',')) {
        if (part.empty()) {
            continue;
        }
        if (is_variable(part)) {
            term.args.push_back(trim(part));
        } else {
            term.args.push_back(normalize_atom(part));
        }
    }
    return !term.name.empty();
}

bool PrologBridge::parse_clause(const std::string& text, PrologClause& clause) {
    std::string cleaned = trim(text);
    if (cleaned.empty()) {
        return false;
    }
    if (cleaned.back() == '.') {
        cleaned.pop_back();
        cleaned = trim(cleaned);
    }

    const std::size_t split = cleaned.find(":-");
    if (split == std::string::npos) {
        clause.body.clear();
        return parse_term(cleaned, clause.head);
    }

    if (!parse_term(cleaned.substr(0, split), clause.head)) {
        return false;
    }
    clause.body.clear();
    for (const auto& goal : split_top_level(cleaned.substr(split + 2), ',')) {
        PrologTerm body_term;
        if (!parse_term(goal, body_term)) {
            return false;
        }
        clause.body.push_back(body_term);
    }
    return !clause.body.empty();
}

std::string PrologBridge::resolve_token(const std::string& token, const Substitution& subst) {
    std::string current = token;
    std::size_t guard = 0;
    while (is_variable(current)) {
        const auto it = subst.find(current);
        if (it == subst.end() || it->second == current) {
            break;
        }
        current = it->second;
        if (++guard > 64) {
            break;
        }
    }
    return current;
}

std::string PrologBridge::rename_variable(const std::string& token, std::size_t suffix) {
    if (!is_variable(token)) {
        return token;
    }
    return token + "__" + std::to_string(suffix);
}

PrologTerm PrologBridge::apply_substitutions(const PrologTerm& term, const Substitution& subst) {
    PrologTerm resolved = term;
    for (auto& arg : resolved.args) {
        arg = resolve_token(arg, subst);
    }
    return resolved;
}

PrologClause PrologBridge::rename_clause(const PrologClause& clause, std::size_t suffix) const {
    PrologClause renamed = clause;
    for (auto& arg : renamed.head.args) {
        arg = rename_variable(arg, suffix);
    }
    for (auto& term : renamed.body) {
        for (auto& arg : term.args) {
            arg = rename_variable(arg, suffix);
        }
    }
    return renamed;
}

bool PrologBridge::unify_token(const std::string& left, const std::string& right, Substitution& subst) {
    const std::string lhs = resolve_token(left, subst);
    const std::string rhs = resolve_token(right, subst);
    if (lhs == rhs) {
        return true;
    }
    if (is_variable(lhs)) {
        subst[lhs] = rhs;
        return true;
    }
    if (is_variable(rhs)) {
        subst[rhs] = lhs;
        return true;
    }
    return normalize_atom(lhs) == normalize_atom(rhs);
}

bool PrologBridge::unify_term(const PrologTerm& left, const PrologTerm& right, Substitution& subst) {
    if (left.name != right.name || left.args.size() != right.args.size()) {
        return false;
    }
    for (std::size_t index = 0; index < left.args.size(); ++index) {
        if (!unify_token(left.args[index], right.args[index], subst)) {
            return false;
        }
    }
    return true;
}

bool PrologBridge::prove(const std::vector<PrologTerm>& goals,
                         Substitution subst,
                         int depth,
                         std::size_t& rename_counter) const {
    if (goals.empty()) {
        return true;
    }
    if (depth > kMaxProofDepth) {
        return false;
    }

    const PrologTerm current_goal = apply_substitutions(goals.front(), subst);
    std::vector<PrologTerm> remaining(goals.begin() + 1, goals.end());

    for (const auto& clause : clauses_) {
        const PrologClause renamed = rename_clause(clause, rename_counter++);
        Substitution local_subst = subst;
        if (!unify_term(current_goal, renamed.head, local_subst)) {
            continue;
        }

        std::vector<PrologTerm> next_goals;
        next_goals.reserve(renamed.body.size() + remaining.size());
        for (const auto& body_goal : renamed.body) {
            next_goals.push_back(apply_substitutions(body_goal, local_subst));
        }
        for (const auto& rest_goal : remaining) {
            next_goals.push_back(apply_substitutions(rest_goal, local_subst));
        }
        if (prove(next_goals, local_subst, depth + 1, rename_counter)) {
            return true;
        }
    }

    if (current_goal.args.empty() && kb_ != nullptr && kb_->has_fact(current_goal.name)) {
        return prove(remaining, subst, depth + 1, rename_counter);
    }
    return false;
}

} // namespace cognos
