#include "llm_bridge/hybrid_evaluator.h"

#include <iostream>

namespace cognos {

HybridEvaluator::HybridEvaluator(LogicSolverBridge& solver) : solver_(solver) {}

bool HybridEvaluator::evaluate_proposal(const LlmProposal& proposal, int max_retries) const {
    LlmProposal current = proposal;

    for (int attempt = 0; attempt < std::max(1, max_retries); ++attempt) {
        std::cout << "[HybridEvaluator] Attempt " << (attempt + 1) << ": action='" << current.action << "'\n";
        const auto validation = solver_.validate_plan(current.preconditions);
        if (validation.is_valid) {
            std::cout << "[HybridEvaluator] Validation passed.\n";
            return true;
        }

        std::cout << "[HybridEvaluator] Validation failed: " << validation.error_msg << "\n";
        if (current.preconditions.empty()) {
            break;
        }

        std::vector<std::string> surviving_preconditions;
        for (const auto& precondition : current.preconditions) {
            if (solver_.query(precondition)) {
                surviving_preconditions.push_back(precondition);
            }
        }
        current.preconditions = std::move(surviving_preconditions);
        current.action += " [refined]";
    }

    std::cout << "[HybridEvaluator] Proposal could not be validated.\n";
    return false;
}

} // namespace cognos
