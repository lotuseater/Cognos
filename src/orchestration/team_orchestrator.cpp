#include "orchestration/team_orchestrator.h"
#include <iostream>

namespace cognos {

std::string PlannerAgent::process(const std::string& input) {
    std::cout << "[" << name << "] Analyzing objective: " << input << "\n";
    std::cout << "[" << name << "] Proposing plan: [1. Synthesize code, 2. Run validations]\n";
    return "PROPOSED_PLAN";
}

std::string ValidatorAgent::process(const std::string& input) {
    std::cout << "[" << name << "] Reviewing plan...\n";
    if (input == "PROPOSED_PLAN") {
        LlmProposal prop{"Synthesize code", {}};
        HybridEvaluator eval(*solver);
        if (eval.evaluate_proposal(prop, 1)) {
            std::cout << "[" << name << "] Plan is logically sound.\n";
            return "APPROVED_PLAN";
        }
    }
    return "REJECTED_PLAN";
}

std::string WorkerAgent::process(const std::string& input) {
    std::cout << "[" << name << "] Executing approved plan natively...\n";
    MemoryNode node;
    node.id = "worker_exec_rand";
    node.type = "episodic";
    node.content = "Worker Execution: " + input;
    node.confidence_db = 10.0;
    node.use_count = 1;
    node.decay_rate = 0.01;
    shared_kb->add_node(node);
    return "TASK_COMPLETE";
}

TeamOrchestrator::TeamOrchestrator() : 
    kb(std::make_shared<KnowledgeBase>()),
    solver(kb.get()),
    evaluator(solver) 
{
    planner = std::make_unique<PlannerAgent>(kb);
    validator = std::make_unique<ValidatorAgent>(kb, &solver);
    worker = std::make_unique<WorkerAgent>(kb);
}

std::string TeamOrchestrator::run_mission_silent(const std::string& objective) {
    std::cout << "\n=== Starting Internal Subconscious Mission ===\n";
    std::string plan = planner->process(objective);
    std::string validation_result = validator->process(plan);

    if (validation_result == "APPROVED_PLAN") {
        return worker->process(plan);
    } else {
        return "VALIDATION_FAILED";
    }
}

} // namespace cognos

