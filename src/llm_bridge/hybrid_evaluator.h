#pragma once

#include "logic/solver_bridge.h"

#include <string>
#include <vector>

namespace cognos {

struct LlmProposal {
    std::string action;
    std::vector<std::string> preconditions;
};

class HybridEvaluator {
public:
    explicit HybridEvaluator(LogicSolverBridge& solver);

    [[nodiscard]] bool evaluate_proposal(const LlmProposal& proposal, int max_retries = 2) const;

private:
    LogicSolverBridge& solver_;
};

} // namespace cognos
