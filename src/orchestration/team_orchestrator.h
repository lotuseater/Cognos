#pragma once
#include "orchestration/agent.h"
#include "logic/solver_bridge.h"
#include "llm_bridge/hybrid_evaluator.h"
#include <vector>
#include <memory>

namespace cognos {

class PlannerAgent : public Agent {
public:
    PlannerAgent(std::shared_ptr<KnowledgeBase> kb) : Agent("Erasmus (Planner)", kb) {}
    std::string process(const std::string& input) override;
};

class ValidatorAgent : public Agent {
    LogicSolverBridge* solver;
public:
    ValidatorAgent(std::shared_ptr<KnowledgeBase> kb, LogicSolverBridge* solver) 
        : Agent("Fenrus (Validator)", kb), solver(solver) {}
    std::string process(const std::string& input) override;
};

class WorkerAgent : public Agent {
public:
    WorkerAgent(std::shared_ptr<KnowledgeBase> kb) : Agent("Worker (Executor)", kb) {}
    std::string process(const std::string& input) override;
};

class TeamOrchestrator {
    std::shared_ptr<KnowledgeBase> kb;
    std::unique_ptr<PlannerAgent> planner;
    std::unique_ptr<ValidatorAgent> validator;
    std::unique_ptr<WorkerAgent> worker;
    LogicSolverBridge solver;
    HybridEvaluator evaluator;

public:
    TeamOrchestrator();
    void run_mission(const std::string& objective);
};

} // namespace cognos
