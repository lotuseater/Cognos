#pragma once

#include "llm_bridge/hybrid_evaluator.h"
#include "logic/solver_bridge.h"
#include "orchestration/agent.h"

#include <memory>
#include <string>

namespace cognos {

class PlannerAgent : public Agent {
public:
    explicit PlannerAgent(std::shared_ptr<KnowledgeBase> kb);
    std::string process(const std::string& input) override;
};

class ValidatorAgent : public Agent {
public:
    ValidatorAgent(std::shared_ptr<KnowledgeBase> kb, LogicSolverBridge* solver);
    std::string process(const std::string& input) override;

private:
    LogicSolverBridge* solver_;
};

class WorkerAgent : public Agent {
public:
    explicit WorkerAgent(std::shared_ptr<KnowledgeBase> kb);
    std::string process(const std::string& input) override;
};

class TeamOrchestrator {
public:
    TeamOrchestrator();
    [[nodiscard]] std::string run_mission_silent(const std::string& objective);

private:
    std::shared_ptr<KnowledgeBase> kb_;
    std::unique_ptr<PlannerAgent> planner_;
    std::unique_ptr<ValidatorAgent> validator_;
    std::unique_ptr<WorkerAgent> worker_;
    LogicSolverBridge solver_;
    HybridEvaluator evaluator_;
};

} // namespace cognos
