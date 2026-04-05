#pragma once
#include "logic/solver_bridge.h"
#include <string>
#include <vector>
#include <iostream>

namespace cognos {

struct LlmProposal {
    std::string action;
    std::vector<std::string> preconditions;
};

class HybridEvaluator {
    LogicSolverBridge& solver;
public:
    HybridEvaluator(LogicSolverBridge& ls) : solver(ls) {}

    bool evaluate_proposal(LlmProposal proposal, int max_retries = 3) {
        int retries = 0;
        LlmProposal current_proposal = proposal;

        while (retries < max_retries) {
            std::cout << "--- Iteration " << (retries + 1) << " ---\n";
            std::cout << "System 1 (LLM) Proposed Plan: " << current_proposal.action << "\n";
            
            auto [is_valid, error_msg] = solver.validate_plan(current_proposal.preconditions);

            if (is_valid) {
                std::cout << "System 2 (Logic): Validation SUCCESS. Plan approved.\n";
                return true;
            }
            
            std::cout << "System 2 (Logic): Validation FAILED -> " << error_msg << "\n";
            
            std::cout << "System 1 (LLM) Refining proposal based on Logic feedback...\n";
            std::vector<std::string> new_pre;
            for (const auto& p : current_proposal.preconditions) {
                if (solver.query(p)) new_pre.push_back(p);
            }
            current_proposal.preconditions = new_pre;
            current_proposal.action += " (Refined)";
            retries++;
        }

        std::cout << "Refinement loop failed to produce a valid plan.\n";
        return false;
    }
};

} // namespace cognos
