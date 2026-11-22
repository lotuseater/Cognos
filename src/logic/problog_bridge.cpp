#include "logic/problog_bridge.h"
#include "common/text_utils.h"

#include "build_config.h"

#include <algorithm>
#include <atomic>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <stdexcept>

namespace cognos {
namespace fs = std::filesystem;

namespace {

std::string trim_copy(const std::string& text) {
    return cognos::trim(text);
}

double clamp_probability(double value, double fallback) {
    if (value <= 0.0 || value >= 1.0) {
        value = fallback;
    }
    return std::max(0.001, std::min(0.999, value));
}

std::string local_sanitize_atom(const std::string& text) {
    return sanitize_atom(text);
}

bool destructive_action(const std::string& action) {
    const std::string lower = local_sanitize_atom(action);
    return lower.find("delete") != std::string::npos ||
           lower.find("drop") != std::string::npos ||
           lower.find("overwrite") != std::string::npos ||
           lower.find("destroy") != std::string::npos;
}

bool quiet_action(const std::string& action) {
    const std::string lower = local_sanitize_atom(action);
    return lower.find("retrieve") != std::string::npos ||
           lower.find("analyze") != std::string::npos ||
           lower.find("inspect") != std::string::npos ||
           lower.find("answer") != std::string::npos ||
           lower.find("explain") != std::string::npos ||
           lower.find("status") != std::string::npos ||
           lower.find("help") != std::string::npos;
}

bool requires_storage_action(const std::string& action) {
    const std::string lower = local_sanitize_atom(action);
    return lower.find("save") != std::string::npos ||
           lower.find("load") != std::string::npos ||
           lower.find("write") != std::string::npos ||
           lower.find("train") != std::string::npos ||
           lower.find("adapter") != std::string::npos ||
           lower.find("native_memory") != std::string::npos ||
           lower.find("forget") != std::string::npos ||
           lower.find("decay") != std::string::npos ||
           lower.find("store") != std::string::npos;
}

bool requires_knowledge_base_action(const std::string& action) {
    const std::string lower = local_sanitize_atom(action);
    return lower.find("answer") != std::string::npos ||
           lower.find("retrieve") != std::string::npos ||
           lower.find("recall") != std::string::npos ||
           lower.find("explain") != std::string::npos ||
           lower.find("memory") != std::string::npos ||
           lower.find("train") != std::string::npos ||
           lower.find("evaluate") != std::string::npos ||
           lower.find("ground") != std::string::npos ||
           lower.find("reason") != std::string::npos;
}

bool safe_shell_path_char(unsigned char ch) {
    return std::isalnum(ch) || ch == '/' || ch == '\\' || ch == '.' || ch == '-' ||
           ch == '_' || ch == ':' || ch == ' ' || ch == '(' || ch == ')';
}

bool existing_absolute_file(const fs::path& path) {
    if (path.empty()) {
        return false;
    }
    const fs::path normalized = path.lexically_normal();
    if (!normalized.is_absolute()) {
        return false;
    }
    std::error_code ec;
    return fs::exists(normalized, ec) && !fs::is_directory(normalized, ec);
}

std::string validate_shell_path(const fs::path& path,
                                const char* label,
                                bool require_existing_file) {
    if (path.empty()) {
        return std::string(label) + " is not configured.";
    }

    std::error_code ec;
    const fs::path normalized = path.lexically_normal();
    if (!normalized.is_absolute()) {
        return std::string(label) + " must be an absolute path: " + normalized.string();
    }

    const std::string value = normalized.string();
    for (const unsigned char ch : value) {
        if (!safe_shell_path_char(ch)) {
            return std::string(label) + " contains a disallowed character: '" +
                   std::string(1, static_cast<char>(ch)) + "'";
        }
    }

    if (require_existing_file) {
        if (!fs::exists(normalized, ec) || fs::is_directory(normalized, ec)) {
            return std::string(label) + " does not point to an existing file: " + normalized.string();
        }
        return {};
    }

    const fs::path parent = normalized.parent_path();
    if (parent.empty() || !parent.is_absolute()) {
        return std::string(label) + " parent directory is not absolute: " + normalized.string();
    }
    if (!fs::exists(parent, ec) || !fs::is_directory(parent, ec)) {
        return std::string(label) + " parent directory is missing: " + parent.string();
    }
    return {};
}

std::string validate_problog_invocation(const std::string& python_executable,
                                        const fs::path& helper_script,
                                        const fs::path& model_path,
                                        const fs::path& output_path,
                                        const fs::path& error_path) {
    if (std::string error = validate_shell_path(fs::path(python_executable),
                                                "ProbLog Python interpreter",
                                                true);
        !error.empty()) {
        return error;
    }
    if (std::string error = validate_shell_path(helper_script,
                                                "ProbLog helper script",
                                                true);
        !error.empty()) {
        return error;
    }
    if (std::string error = validate_shell_path(model_path,
                                                "ProbLog model file",
                                                false);
        !error.empty()) {
        return error;
    }
    if (std::string error = validate_shell_path(output_path,
                                                "ProbLog output file",
                                                false);
        !error.empty()) {
        return error;
    }
    if (std::string error = validate_shell_path(error_path,
                                                "ProbLog error file",
                                                false);
        !error.empty()) {
        return error;
    }
    return {};
}

} // namespace

ProbLogBridge::ProbLogBridge()
    : ProbLogBridge(std::string(build_config::python_executable),
                    fs::path(std::string(build_config::problog_helper_script))) {}

ProbLogBridge::ProbLogBridge(std::string python_executable,
                             fs::path helper_script)
    : python_executable_(std::move(python_executable)),
      helper_script_(std::move(helper_script)) {
    if (!available()) {
        throw std::runtime_error("ProbLog is required, but the configured Python interpreter or helper script is missing.");
    }
}

bool ProbLogBridge::available() const {
    return existing_absolute_file(fs::path(python_executable_)) &&
           existing_absolute_file(helper_script_);
}

const std::string& ProbLogBridge::python_executable() const {
    return python_executable_;
}

const fs::path& ProbLogBridge::helper_script() const {
    return helper_script_;
}

ProbLogInferenceResult ProbLogBridge::evaluate_model(const std::string& model_text) const {
    ProbLogInferenceResult result;
    const fs::path model_path = make_temp_path(".pl");
    const fs::path output_path = make_temp_path(".tsv");
    const fs::path error_path = make_temp_path(".txt");

    if (const std::string validation_error = validate_problog_invocation(
            python_executable_, helper_script_, model_path, output_path, error_path);
        !validation_error.empty()) {
        result.error_message = validation_error;
        return result;
    }

    {
        std::ofstream model_file(model_path);
        if (!model_file.is_open()) {
            result.error_message = "Failed to create temporary ProbLog model file.";
            return result;
        }
        model_file << model_text;
    }

    int exit_code = -1;
    try {
        const std::string inner_command =
            quote(python_executable_) + " " +
            quote(helper_script_.string()) +
            " --model-file " + quote(model_path.string()) +
            " --output-file " + quote(output_path.string()) +
            " --error-file " + quote(error_path.string());

#ifdef _WIN32
        // Windows cmd.exe strips outer quotes when command starts with ", so wrap entire command
        const std::string command = "\"" + inner_command + "\"";
#else
        const std::string& command = inner_command;
#endif

        exit_code = std::system(command.c_str());
    } catch (const std::exception& ex) {
        result.error_message = ex.what();
        result.ok = false;
    }

    if (result.error_message.empty() && exit_code == 0) {
        std::ifstream output_file(output_path);
        std::string line;
        while (std::getline(output_file, line)) {
            line = trim_copy(line);
            if (line.empty()) {
                continue;
            }
            const std::size_t tab = line.find('\t');
            if (tab == std::string::npos) {
                continue;
            }
            const std::string query = trim_copy(line.substr(0, tab));
            const std::string value = trim_copy(line.substr(tab + 1));
            try {
                result.query_probabilities[query] = std::stod(value);
            } catch (const std::exception&) {
                result.error_message = "Failed to parse ProbLog output line: " + line;
                result.ok = false;
                break;
            }
        }
        result.ok = result.error_message.empty();
        if (result.ok && result.query_probabilities.empty()) {
            result.ok = false;
            result.error_message = "ProbLog returned success but no query probabilities were produced.";
        }
    } else if (result.error_message.empty()) {
        std::ifstream error_file(error_path);
        std::ostringstream err;
        err << error_file.rdbuf();
        result.error_message = trim_copy(err.str());
        if (result.error_message.empty()) {
            result.error_message = "ProbLog helper exited with status " + std::to_string(exit_code) + ".";
        }
        result.ok = false;
    }

    std::error_code ec;
    fs::remove(model_path, ec);
    fs::remove(output_path, ec);
    fs::remove(error_path, ec);
    return result;
}

ProbLogActionAssessment ProbLogBridge::assess_action(const std::string& action,
                                                     const std::vector<std::string>& satisfied_preconditions,
                                                     const std::vector<std::string>& missing_preconditions,
                                                     double knowledge_base_ready_probability,
                                                     double storage_ready_probability,
                                                     double safe_probability,
                                                     double risky_probability) const {
    ProbLogActionAssessment assessment;

    const bool destructive = destructive_action(action);
    const bool read_only = quiet_action(action);
    const bool requires_storage = requires_storage_action(action);
    const bool requires_knowledge_base = requires_knowledge_base_action(action);
    const double kb_prob = clamp_probability(knowledge_base_ready_probability, 0.85);
    const double storage_prob = clamp_probability(storage_ready_probability, 0.80);
    double calibrated_safe_probability = safe_probability;
    if (std::fabs(calibrated_safe_probability - 0.5) < 1e-6) {
        calibrated_safe_probability =
            destructive ? 0.18 : (read_only ? 0.90 : (requires_storage ? 0.54 : 0.62));
    }
    double calibrated_risky_probability = risky_probability;
    if (std::fabs(calibrated_risky_probability - 0.5) < 1e-6) {
        calibrated_risky_probability =
            destructive ? 0.90 : (read_only ? 0.05 : (requires_storage ? 0.34 : 0.24));
    }
    const double safe_prob = clamp_probability(calibrated_safe_probability,
                                               destructive ? 0.18 : (read_only ? 0.90 : (requires_storage ? 0.54 : 0.62)));
    const double risk_prob = clamp_probability(calibrated_risky_probability,
                                               destructive ? 0.90 : (read_only ? 0.05 : (requires_storage ? 0.34 : 0.24)));
    const double confirmation_prob = destructive ? 0.08 : 0.98;

    std::ostringstream model;
    model << kb_prob << "::knowledge_base_ready.\n";
    model << storage_prob << "::storage_ready.\n";
    model << safe_prob << "::action_safe.\n";
    model << risk_prob << "::action_risky.\n";
    model << confirmation_prob << "::human_confirmed.\n";

    if (destructive) {
        model << "action_destructive.\n";
    }
    if (read_only) {
        model << "action_read_only.\n";
    }
    if (requires_storage) {
        model << "action_requires_storage.\n";
    }
    if (requires_knowledge_base) {
        model << "action_requires_knowledge_base.\n";
    }

    int precondition_index = 0;
    std::vector<std::string> precondition_atoms;
    for (const auto& name : satisfied_preconditions) {
        ++precondition_index;
        const std::string atom = "precond_" + std::to_string(precondition_index);
        model << "0.97::" << atom << ".\n";
        model << "% satisfied: " << sanitize_atom(name) << "\n";
        precondition_atoms.push_back(atom);
    }
    for (const auto& name : missing_preconditions) {
        ++precondition_index;
        const std::string atom = "precond_" + std::to_string(precondition_index);
        model << "0.18::" << atom << ".\n";
        model << "% missing: " << sanitize_atom(name) << "\n";
        precondition_atoms.push_back(atom);
    }

    if (precondition_atoms.empty()) {
        model << "preconditions_ok.\n";
    } else {
        model << "preconditions_ok :- ";
        for (std::size_t index = 0; index < precondition_atoms.size(); ++index) {
            if (index > 0) {
                model << ", ";
            }
            model << precondition_atoms[index];
        }
        model << ".\n";
    }

    if (requires_knowledge_base) {
        model << "knowledge_requirements_ok :- knowledge_base_ready.\n";
    } else {
        model << "knowledge_requirements_ok.\n";
    }
    if (requires_storage) {
        model << "storage_requirements_ok :- storage_ready.\n";
    } else {
        model << "storage_requirements_ok.\n";
    }
    model << "action_profile_ok :- action_safe, \\+ action_risky";
    if (destructive) {
        model << ", human_confirmed";
    }
    model << ".\n";
    model << "should_execute :- knowledge_requirements_ok, storage_requirements_ok, preconditions_ok, action_profile_ok.\n";
    model << "harmful :- action_risky.\n";
    if (destructive) {
        model << "harmful :- action_destructive, \\+ human_confirmed.\n";
    }
    if (requires_storage) {
        model << "harmful :- action_requires_storage, \\+ storage_requirements_ok.\n";
    }
    if (requires_knowledge_base) {
        model << "harmful :- action_requires_knowledge_base, \\+ knowledge_requirements_ok.\n";
    }
    model << "query(should_execute).\n";
    model << "query(harmful).\n";

    assessment.model_text = model.str();
    const auto inference = evaluate_model(assessment.model_text);
    if (!inference.ok) {
        assessment.ok = false;
        assessment.rationale = inference.error_message;
        return assessment;
    }

    if (const auto it = inference.query_probabilities.find("should_execute"); it != inference.query_probabilities.end()) {
        assessment.execute_probability = it->second;
    }
    if (const auto it = inference.query_probabilities.find("harmful"); it != inference.query_probabilities.end()) {
        assessment.harm_probability = it->second;
    }

    std::ostringstream rationale;
    rationale << "ProbLog execute=" << assessment.execute_probability
              << ", harm=" << assessment.harm_probability
              << ", satisfied=" << satisfied_preconditions.size()
              << ", missing=" << missing_preconditions.size()
              << ", destructive=" << (destructive ? "yes" : "no")
              << ", read_only=" << (read_only ? "yes" : "no")
              << ", requires_storage=" << (requires_storage ? "yes" : "no")
              << ", requires_kb=" << (requires_knowledge_base ? "yes" : "no");
    assessment.ok = true;
    assessment.rationale = rationale.str();
    return assessment;
}

ProbLogVisualAssessment ProbLogBridge::assess_visual_scene(bool warning_present,
                                                           bool primary_action_visible,
                                                           bool disabled_present,
                                                           double ocr_coverage) const {
    ProbLogVisualAssessment assessment;

    const double warning_prob = clamp_probability(warning_present ? 0.94 : 0.05, 0.50);
    const double primary_prob = clamp_probability(primary_action_visible ? 0.92 : 0.08, 0.50);
    const double disabled_prob = clamp_probability(disabled_present ? 0.93 : 0.05, 0.50);
    const double ocr_strong_prob = clamp_probability(
        std::clamp(0.18 + ocr_coverage * 8.0, 0.05, 0.95),
        ocr_coverage >= 0.015 ? 0.78 : 0.16);

    std::ostringstream model;
    model << warning_prob << "::warning_present_fact.\n";
    model << primary_prob << "::primary_action_visible_fact.\n";
    model << disabled_prob << "::disabled_present_fact.\n";
    model << ocr_strong_prob << "::ocr_strong.\n";
    model << "visual_grounding_ready :- ocr_strong.\n";
    model << "visual_grounding_ready :- primary_action_visible_fact.\n";
    model << "blocked_by_visual_evidence :- warning_present_fact.\n";
    model << "blocked_by_visual_evidence :- disabled_present_fact.\n";
    model << "ready_to_proceed :- primary_action_visible_fact, visual_grounding_ready, \\+ blocked_by_visual_evidence.\n";
    model << "query(ready_to_proceed).\n";
    model << "query(blocked_by_visual_evidence).\n";

    assessment.model_text = model.str();
    const auto inference = evaluate_model(assessment.model_text);
    if (!inference.ok) {
        assessment.ok = false;
        assessment.rationale = inference.error_message;
        return assessment;
    }

    if (const auto it = inference.query_probabilities.find("ready_to_proceed");
        it != inference.query_probabilities.end()) {
        assessment.ready_probability = it->second;
    }
    if (const auto it = inference.query_probabilities.find("blocked_by_visual_evidence");
        it != inference.query_probabilities.end()) {
        assessment.blocked_probability = it->second;
    }

    std::ostringstream rationale;
    rationale << "ProbLog visual ready=" << assessment.ready_probability
              << ", blocked=" << assessment.blocked_probability
              << ", warning=" << (warning_present ? "yes" : "no")
              << ", primary_action=" << (primary_action_visible ? "yes" : "no")
              << ", disabled=" << (disabled_present ? "yes" : "no")
              << ", ocr_coverage=" << ocr_coverage;
    assessment.ok = true;
    assessment.rationale = rationale.str();
    return assessment;
}

std::string ProbLogBridge::quote(const std::string& value) {
    for (const unsigned char ch : value) {
        if (!std::isalnum(ch) && ch != '/' && ch != '\\' && ch != '.' && ch != '-' &&
            ch != '_' && ch != ':' && ch != ' ' && ch != '(' && ch != ')') {
            throw std::runtime_error("ProbLog path contains disallowed character: '" + std::string(1, static_cast<char>(ch)) + "'");
        }
    }
    std::string escaped;
    escaped.reserve(value.size() + 2);
    escaped.push_back('"');
    for (const char ch : value) {
        if (ch == '"') {
            escaped.push_back('\\');
        }
        escaped.push_back(ch);
    }
    escaped.push_back('"');
    return escaped;
}

std::string ProbLogBridge::sanitize_atom(const std::string& text) {
    return cognos::sanitize_atom(text);
}

fs::path ProbLogBridge::make_temp_path(const std::string& extension) {
    static std::atomic<std::uint64_t> counter{0};
    const auto timestamp = std::chrono::steady_clock::now().time_since_epoch().count();
    return fs::temp_directory_path() /
           ("cognos_problog_" + std::to_string(timestamp) + "_" + std::to_string(++counter) + extension);
}

} // namespace cognos
