#include "training/eval_runner.h"

#include "training/trainer.h"

#include <algorithm>
#include <cctype>

namespace cognos {

EvaluationSummary EvalRunner::run_native_suite(const NativeTrainer& trainer) const {
    const std::vector<EvalCase> cases = {
        {"who are you?", "cognos"},
        {"analyze_visual_features: R:0.10 G:0.10 B:0.90 E:0.90", "blue"},
        {"what is an HTN planner?", "planner"},
        {"summarize document knowledge about planning", "plan"},
    };

    EvaluationSummary summary;
    summary.total = static_cast<int>(cases.size());
    for (const auto& test_case : cases) {
        std::string answer = trainer.generate_response(test_case.prompt);
        std::transform(answer.begin(), answer.end(), answer.begin(), [](unsigned char ch) {
            return static_cast<char>(std::tolower(ch));
        });
        if (answer.find(test_case.expected_keyword) != std::string::npos) {
            ++summary.passed;
        } else {
            summary.failing_prompts.push_back(test_case.prompt);
        }
    }
    return summary;
}

} // namespace cognos
