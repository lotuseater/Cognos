#pragma once

#include <filesystem>
#include <string>
#include <unordered_map>
#include <vector>

namespace cognos {

struct ProbLogInferenceResult {
    bool ok = false;
    std::unordered_map<std::string, double> query_probabilities;
    std::string error_message;
};

struct ProbLogActionAssessment {
    bool ok = false;
    double execute_probability = 0.5;
    double harm_probability = 0.5;
    std::string rationale;
    std::string model_text;
};

struct ProbLogVisualAssessment {
    bool ok = false;
    double ready_probability = 0.5;
    double blocked_probability = 0.5;
    std::string rationale;
    std::string model_text;
};

class ProbLogBridge {
public:
    ProbLogBridge();
    ProbLogBridge(std::string python_executable,
                  std::filesystem::path helper_script);

    [[nodiscard]] bool available() const;
    [[nodiscard]] const std::string& python_executable() const;
    [[nodiscard]] const std::filesystem::path& helper_script() const;

    [[nodiscard]] ProbLogInferenceResult evaluate_model(const std::string& model_text) const;
    [[nodiscard]] ProbLogActionAssessment assess_action(const std::string& action,
                                                        const std::vector<std::string>& satisfied_preconditions,
                                                        const std::vector<std::string>& missing_preconditions,
                                                        double knowledge_base_ready_probability,
                                                        double storage_ready_probability,
                                                        double safe_probability,
                                                        double risky_probability) const;
    [[nodiscard]] ProbLogVisualAssessment assess_visual_scene(bool warning_present,
                                                              bool primary_action_visible,
                                                              bool disabled_present,
                                                              double ocr_coverage) const;

private:
    std::string python_executable_;
    std::filesystem::path helper_script_;

    [[nodiscard]] static std::string quote(const std::string& value);
    [[nodiscard]] static std::string sanitize_atom(const std::string& text);
    [[nodiscard]] static std::filesystem::path make_temp_path(const std::string& extension);
};

} // namespace cognos
