#pragma once

#include <string>
#include <vector>

namespace cognos {

class KnowledgeBase;
class NativeTrainer;

struct EvalCase {
    std::string prompt;
    std::string expected_keyword;
};

struct EvaluationSummary {
    int passed = 0;
    int total = 0;
    std::vector<std::string> failing_prompts;
};

class EvalRunner {
public:
    [[nodiscard]] EvaluationSummary run_native_suite(const NativeTrainer& trainer) const;
};

} // namespace cognos
