#pragma once

#include <map>
#include <string>
#include <vector>

namespace cognos {

class KnowledgeBase;
class NativeTrainer;

enum class EvalMode {
    NativeOnly,
    LocalModelOnly,
    Hybrid
};

[[nodiscard]] std::string to_string(EvalMode mode);

struct EvalCase {
    std::string category;
    std::string prompt;
    std::vector<std::string> expected_keywords;
    bool require_all_keywords = true;
    bool expect_abstention = false;
};

struct EvalFailure {
    std::string category;
    std::string prompt;
    std::vector<std::string> expected_keywords;
    std::string answer;
    bool require_all_keywords = true;
    bool expect_abstention = false;
    bool abstained = false;
};

struct EvalRecord {
    std::string category;
    std::string prompt;
    std::vector<std::string> expected_keywords;
    std::string answer;
    bool require_all_keywords = true;
    bool expect_abstention = false;
    bool abstained = false;
    bool passed = false;
};

struct EvaluationSummary {
    int passed = 0;
    int total = 0;
    int skipped = 0;
    int abstained = 0;
    std::vector<std::string> failing_prompts;
    std::vector<std::string> abstained_prompts;
    std::map<std::string, std::pair<int, int>> category_scores;
    std::vector<EvalFailure> failures;
};

struct EvaluationMatrix {
    EvaluationSummary native_only;
    EvaluationSummary local_model_only;
    EvaluationSummary hybrid;
    bool local_model_available = false;
};

class EvalRunner {
public:
    [[nodiscard]] std::vector<EvalCase> build_default_suite() const;
    [[nodiscard]] EvaluationSummary run_native_suite(const NativeTrainer& trainer) const;
    [[nodiscard]] EvaluationSummary run_suite(const NativeTrainer& trainer, EvalMode mode) const;
    [[nodiscard]] std::vector<EvalRecord> run_suite_detailed(const NativeTrainer& trainer, EvalMode mode) const;
    [[nodiscard]] EvaluationMatrix run_workflow_matrix(const NativeTrainer& trainer) const;
};

} // namespace cognos
