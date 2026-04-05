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
        HybridEvaluator eval(solver);
        if (eval.evaluate_proposal(prop, 1)) {
            std::cout << "[" << name << "] Plan is logically sound.\n";
            return "APPROVED_PLAN";
        }
    }
    return "REJECTED_PLAN";
}

std::string WorkerAgent::process(const std::string& input) {
    std::cout << "[" << name << "] Executing approved plan natively...\n";
    shared_kb->episodic.record_action("Worker Execution", {{"plan", input}}, "Success", true);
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

void TeamOrchestrator::run_mission(const std::string& objective) {
    std::cout << "\n=== Starting Native C++ Team Mission ===\n";
    std::cout << "Objective: " << objective << "\n\n";

    std::string plan = planner->process(objective);
    std::string validation_result = validator->process(plan);

    if (validation_result == "APPROVED_PLAN") {
        std::string execution_result = worker->process(plan);
        std::cout << "\nMission Status: " << execution_result << "\n";
    } else {
        std::cout << "\nMission aborted during validation.\n";
    }
    
    std::cout << "=== Mission Complete ===\n";
}

} // namespace cognos
