#include "logic/solver_bridge.h"
#include "common/text_utils.h"

#include <SWI-Prolog.h>

#include <algorithm>
#include <atomic>
#include <cctype>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace cognos {
namespace {

std::once_flag g_prolog_once;
std::mutex g_prolog_mutex;
std::atomic<std::size_t> g_module_counter{0};

std::string term_to_utf8(term_t term) {
    char* text = nullptr;
    if (PL_get_chars(term, &text, CVT_WRITE | BUF_DISCARDABLE | REP_UTF8) && text != nullptr) {
        return text;
    }
    return "<unprintable Prolog term>";
}

bool call_goal_locked(const std::string& goal_text, module_t module, std::string* error_message) {
    fid_t frame = PL_open_foreign_frame();
    term_t goal = PL_new_term_ref();
    const bool parsed = PL_chars_to_term(goal_text.c_str(), goal);
    if (!parsed) {
        if (error_message != nullptr) {
            *error_message = "Failed to parse Prolog text: " + goal_text;
        }
        PL_discard_foreign_frame(frame);
        return false;
    }

    const bool ok = PL_call(goal, module);
    if (!ok && error_message != nullptr) {
        term_t ex = PL_exception(0);
        if (ex != 0) {
            *error_message = term_to_utf8(ex);
        } else {
            *error_message = "Prolog goal failed: " + goal_text;
        }
    }

    PL_discard_foreign_frame(frame);
    return ok;
}

void ensure_engine() {
    std::call_once(g_prolog_once, [] {
        static std::vector<std::string> argv_storage = {"cognos", "-q", "--nosignals"};
        std::vector<char*> argv;
        argv.reserve(argv_storage.size());
        for (auto& item : argv_storage) {
            argv.push_back(item.data());
        }
        if (!PL_initialise(static_cast<int>(argv.size()), argv.data())) {
            throw std::runtime_error("PL_initialise() failed. Real SWI-Prolog embedding is required.");
        }
    });
}

bool action_name_contains(const std::string& action_atom,
                          std::initializer_list<std::string_view> fragments) {
    for (const std::string_view fragment : fragments) {
        if (action_atom.find(fragment) != std::string::npos) {
            return true;
        }
    }
    return false;
}

bool destructive_action_atom(const std::string& action_atom) {
    return action_name_contains(action_atom,
                                {"delete", "drop", "overwrite", "destroy", "forget", "purge", "erase"});
}

bool read_only_action_atom(const std::string& action_atom) {
    return action_name_contains(action_atom,
                                {"answer", "retrieve", "recall", "explain", "inspect", "analyze",
                                 "look", "stats", "help", "status", "search"});
}

bool storage_required_action_atom(const std::string& action_atom) {
    return action_name_contains(action_atom,
                                {"save", "load", "write", "train", "adapter", "native_memory",
                                 "forget", "decay", "store"});
}

bool knowledge_base_required_action_atom(const std::string& action_atom) {
    return action_name_contains(action_atom,
                                {"answer", "retrieve", "recall", "explain", "memory", "train",
                                 "evaluate", "ground", "reason"});
}

} // namespace

struct PrologBridge::Runtime {
    module_t module = nullptr;
    std::string module_name;
};

PrologBridge::PrologBridge(KnowledgeBase* kb_ptr)
    : runtime_(std::make_shared<Runtime>()), kb_(kb_ptr) {
    ensure_engine();

    {
        std::lock_guard<std::mutex> lock(g_prolog_mutex);
        runtime_->module_name = "cognos_runtime_" + std::to_string(++g_module_counter);
        runtime_->module = PL_new_module(PL_new_atom(runtime_->module_name.c_str()));
        if (runtime_->module == nullptr) {
            throw std::runtime_error("Failed to create an isolated SWI-Prolog module for Cognos.");
        }
    }
    module_name_ = runtime_->module_name;
    seed_default_policy_rules();
}

bool PrologBridge::assert_clause(const std::string& clause_text) const {
    const std::string cleaned = strip_full_stop(trim(clause_text));
    if (cleaned.empty()) {
        last_error_ = "Cannot assert an empty Prolog clause.";
        return false;
    }

    std::string error_message;
    const bool ok = call_goal("assertz((" + cleaned + "))", &error_message);
    last_error_ = ok ? std::string{} : std::move(error_message);
    return ok;
}

bool PrologBridge::assert_fact(const std::string& fact) {
    const bool ok = assert_clause(fact);
    if (ok && kb_ != nullptr) {
        kb_->assert_fact(strip_full_stop(trim(fact)));
    }
    return ok;
}

bool PrologBridge::assert_rule(const std::string& rule) {
    return assert_clause(rule);
}

bool PrologBridge::query(const std::string& query_str) const {
    std::string error_message;
    const std::string cleaned = strip_full_stop(trim(query_str));
    const bool ok = call_goal("catch((" + cleaned + "), error(existence_error(procedure,_), _), fail)", &error_message);
    last_error_ = ok ? std::string{} : std::move(error_message);
    return ok;
}

PrologBridge::ValidationResult PrologBridge::validate_plan(const std::vector<std::string>& preconditions,
                                                           const std::string& action) const {
    ValidationResult result;
    result.is_valid = true;
    result.verdict = ActionVerdict::Valid;

    for (const auto& precondition : preconditions) {
        if (!query(precondition)) {
            result.is_valid = false;
            result.verdict = ActionVerdict::MissingPreconditions;
            result.missing_preconditions.push_back(precondition);
        }
    }

    const std::string action_atom = normalize_atom(action);
    if (!action_atom.empty()) {
        ensure_action_facts(action_atom);
        if (query("forbidden(" + action_atom + ")")) {
            result.is_valid = false;
            result.verdict = ActionVerdict::Forbidden;
            result.error_msg = "Action forbidden by Prolog rule: " + action_atom;
            return result;
        }
        if (query("blocked(" + action_atom + ")")) {
            result.is_valid = false;
            result.verdict = ActionVerdict::Blocked;
            result.error_msg = "Action blocked by Prolog rule: " + action_atom;
            return result;
        }
        if (query("requires_confirmation(" + action_atom + ")") && !query("confirmed(" + action_atom + ")")) {
            result.is_valid = false;
            result.verdict = ActionVerdict::RequiresConfirmation;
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

    result.verdict = ActionVerdict::Valid;
    result.error_msg = "Plan logically valid.";
    return result;
}

const std::string& PrologBridge::last_error() const {
    return last_error_;
}

const std::string& PrologBridge::module_name() const {
    return module_name_;
}

bool PrologBridge::call_goal(const std::string& goal_text, std::string* error_message) const {
    const std::string cleaned = strip_full_stop(trim(goal_text));
    if (cleaned.empty()) {
        if (error_message != nullptr) {
            *error_message = "Cannot call an empty Prolog goal.";
        }
        return false;
    }

    std::lock_guard<std::mutex> lock(g_prolog_mutex);
    return call_goal_locked(cleaned, runtime_->module, error_message);
}

void PrologBridge::seed_default_policy_rules() const {
    (void)assert_clause("confirmed(_) :- fail");
    (void)assert_clause("forbidden(_) :- fail");
    (void)assert_clause("requires_confirmation(_) :- fail");
    (void)assert_clause("blocked(_) :- fail");
    (void)assert_clause("storage_ready :- fail");
    (void)assert_clause("knowledge_base_ready :- fail");
    (void)assert_clause("action_destructive(_) :- fail");
    (void)assert_clause("action_read_only(_) :- fail");
    (void)assert_clause("action_requires_storage(_) :- fail");
    (void)assert_clause("action_requires_knowledge_base(_) :- fail");
    (void)assert_clause("requires_confirmation(A) :- action_destructive(A), \\+ confirmed(A)");
    (void)assert_clause("blocked(A) :- action_requires_storage(A), \\+ storage_ready");
    (void)assert_clause("blocked(A) :- action_requires_knowledge_base(A), \\+ knowledge_base_ready");
}

void PrologBridge::ensure_action_facts(const std::string& action_atom) const {
    auto ensure_fact = [&](std::string_view predicate) {
        if (!query(std::string(predicate) + "(" + action_atom + ")")) {
            (void)assert_clause(std::string(predicate) + "(" + action_atom + ")");
        }
    };

    if (destructive_action_atom(action_atom)) {
        ensure_fact("action_destructive");
    }
    if (read_only_action_atom(action_atom)) {
        ensure_fact("action_read_only");
    }
    if (storage_required_action_atom(action_atom)) {
        ensure_fact("action_requires_storage");
    }
    if (knowledge_base_required_action_atom(action_atom)) {
        ensure_fact("action_requires_knowledge_base");
    }
}

std::string PrologBridge::trim(const std::string& text) {
    return cognos::trim(text);
}

std::string PrologBridge::strip_full_stop(const std::string& text) {
    return cognos::strip_full_stop(text);
}

std::string PrologBridge::normalize_atom(const std::string& text) {
    return sanitize_atom(text);
}

} // namespace cognos
