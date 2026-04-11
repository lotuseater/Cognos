#include "training/eval_runner.h"

#include "orchestration/team_orchestrator.h"
#include "runtime/local_model_runtime.h"
#include "training/trainer.h"

#include <algorithm>
#include <cctype>

namespace cognos {

namespace {

bool looks_like_abstention(const std::string& answer) {
    return answer.find("i should not overstate") != std::string::npos ||
           answer.find("too weak") != std::string::npos ||
           answer.find("cannot provide a grounded answer") != std::string::npos;
}

} // namespace

std::string to_string(EvalMode mode) {
    switch (mode) {
        case EvalMode::NativeOnly: return "native-only";
        case EvalMode::LocalModelOnly: return "local-model-only";
        case EvalMode::Hybrid: return "hybrid";
    }
    return "hybrid";
}

EvaluationSummary EvalRunner::run_native_suite(const NativeTrainer& trainer) const {
    return run_suite(trainer, EvalMode::NativeOnly);
}

EvaluationSummary EvalRunner::run_suite(const NativeTrainer& trainer, EvalMode mode) const {
    const std::vector<EvalCase> cases = {
        {"who are you?", "cognos"},
        {"what command shows runtime gguf and adapter status?", "model-status"},
        {"how do i train native memory?", "native-memory-train"},
        {"what is an HTN planner?", "planner"},
        {"who wrote alice in wonderland?", "lewis carroll"},
        {"what can be grounded from vurt?", "jeff noon"},
        {"what can be grounded about the second ring of power?", "castaneda"},
    };

    EvaluationSummary summary;
    summary.total = static_cast<int>(cases.size());

    if (mode == EvalMode::LocalModelOnly) {
        const auto runtime = trainer.local_model();
        const RuntimeHealth health = runtime != nullptr ? runtime->health() : RuntimeHealth{};
        if (!health.ok) {
            summary.skipped = summary.total;
            return summary;
        }
    }

    for (const auto& test_case : cases) {
        std::string answer;
        if (mode == EvalMode::Hybrid) {
            TeamOrchestrator orchestrator(trainer.knowledge_base(),
                                          const_cast<NativeTrainer*>(&trainer),
                                          nullptr,
                                          trainer.local_model(),
                                          trainer.corpus_store());
            answer = orchestrator.run_mission_silent(test_case.prompt);
        } else {
            answer = trainer.generate_response(
                test_case.prompt,
                mode == EvalMode::NativeOnly
                    ? NativeTrainer::ResponseMode::NativeOnly
                    : NativeTrainer::ResponseMode::LocalModelOnly);
        }
        std::transform(answer.begin(), answer.end(), answer.begin(), [](unsigned char ch) {
            return static_cast<char>(std::tolower(ch));
        });
        if (looks_like_abstention(answer)) {
            summary.abstained_prompts.push_back(test_case.prompt);
        }
        if (answer.find(test_case.expected_keyword) != std::string::npos) {
            ++summary.passed;
        } else {
            summary.failing_prompts.push_back(test_case.prompt);
        }
    }
    return summary;
}

EvaluationMatrix EvalRunner::run_workflow_matrix(const NativeTrainer& trainer) const {
    EvaluationMatrix matrix;
    matrix.native_only = run_suite(trainer, EvalMode::NativeOnly);
    matrix.hybrid = run_suite(trainer, EvalMode::Hybrid);

    const auto runtime = trainer.local_model();
    const RuntimeHealth health = runtime != nullptr ? runtime->health() : RuntimeHealth{};
    matrix.local_model_available = health.ok;
    matrix.local_model_only = run_suite(trainer, EvalMode::LocalModelOnly);
    return matrix;
}

} // namespace cognos
