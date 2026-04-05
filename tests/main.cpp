#include "core/probability.h"
#include "memory/knowledge_base.h"
#include "logic/solver_bridge.h"
#include "llm_bridge/hybrid_evaluator.h"
#include <iostream>
#include <iomanip>

using namespace cognos;

int main() {
    std::cout << "Initializing Neuro-Symbolic Cognitive Engine (Cognos)...\n";
    KnowledgeBase kb;
    LogicSolverBridge solver(&kb);
    HybridEvaluator evaluator(solver);

    // 1. Provide Initial State
    solver.assert_fact("has(robot, key)");
    solver.assert_fact("at(robot, door)");

    // 2. Simulate System 1 (LLM) Proposal
    LlmProposal proposal{
        "Open Door",
        {"at(robot, door)", "has(robot, key)", "has(robot, secret_code)"} // Hallucination!
    };

    std::cout << "\n--- Starting Hybrid Evaluation ---\n";
    bool success = evaluator.evaluate_proposal(proposal);

    std::cout << "\n--- Final Results ---\n";
    if (success) {
        double base_confidence = JaynesianConfidence::prob_to_db(0.5);
        double evidence = JaynesianConfidence::get_evidence_weight(0.9, 0.1);
        double final_confidence = JaynesianConfidence::update_belief(base_confidence, evidence);
        
        std::cout << "Confidence (Jaynesian dB): " << final_confidence << " db\n";
        std::cout << "Confidence (Probability): " << std::fixed << std::setprecision(1) << (JaynesianConfidence::db_to_prob(final_confidence) * 100) << "%\n";
    }

    return 0;
}
