#pragma once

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
    std::string prompt;
    std::string expected_keyword;
};

struct EvaluationSummary {
    int passed = 0;
    int total = 0;
    int skipped = 0;
    std::vector<std::string> failing_prompts;
    std::vector<std::string> abstained_prompts;
};

struct EvaluationMatrix {
    EvaluationSummary native_only;
    EvaluationSummary local_model_only;
    EvaluationSummary hybrid;
    bool local_model_available = false;
};

class EvalRunner {
public:
    [[nodiscard]] EvaluationSummary run_native_suite(const NativeTrainer& trainer) const;
    [[nodiscard]] EvaluationSummary run_suite(const NativeTrainer& trainer, EvalMode mode) const;
    [[nodiscard]] EvaluationMatrix run_workflow_matrix(const NativeTrainer& trainer) const;
};

} // namespace cognos
