#include "orchestration/team_orchestrator.h"

#include <algorithm>
#include <cctype>
#include <iostream>
#include <sstream>

namespace cognos {
namespace {

std::string lowercase(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return value;
}

std::vector<std::string> split_csv(const std::string& value) {
    std::vector<std::string> result;
    std::stringstream ss(value);
    std::string item;
    while (std::getline(ss, item, ',')) {
        if (!item.empty()) {
            result.push_back(item);
        }
    }
    return result;
}

LlmProposal parse_plan(const std::string& serialized) {
    LlmProposal proposal;
    const std::size_t action_pos = serialized.find("ACTION=");
    const std::size_t pre_pos = serialized.find(";PRE=");

    if (action_pos != std::string::npos) {
        if (pre_pos != std::string::npos) {
            proposal.action = serialized.substr(action_pos + 7, pre_pos - (action_pos + 7));
        } else {
            proposal.action = serialized.substr(action_pos + 7);
        }
    }
    if (pre_pos != std::string::npos) {
        proposal.preconditions = split_csv(serialized.substr(pre_pos + 5));
    }
    return proposal;
}

} // namespace

PlannerAgent::PlannerAgent(std::shared_ptr<KnowledgeBase> kb)
    : Agent("Subconscious Planner", std::move(kb)) {}

std::string PlannerAgent::process(const std::string& input) {
    const std::string lower = lowercase(input);
    if (lower.find("deploy") != std::string::npos || lower.find("train") != std::string::npos) {
        return "ACTION=deploy_native_model;PRE=knowledge_base_ready,storage_ready";
    }
    if (lower.find("analyze") != std::string::npos || lower.find("validate") != std::string::npos) {
        return "ACTION=analyze_request;PRE=knowledge_base_ready";
    }
    return "ACTION=answer_query;PRE=knowledge_base_ready";
}

ValidatorAgent::ValidatorAgent(std::shared_ptr<KnowledgeBase> kb, LogicSolverBridge* solver)
    : Agent("Subconscious Validator", std::move(kb)), solver_(solver) {}

std::string ValidatorAgent::process(const std::string& input) {
    const LlmProposal proposal = parse_plan(input);
    HybridEvaluator evaluator(*solver_);
    return evaluator.evaluate_proposal(proposal, 2) ? "APPROVED_PLAN" : "REJECTED_PLAN";
}

WorkerAgent::WorkerAgent(std::shared_ptr<KnowledgeBase> kb)
    : Agent("Subconscious Executor", std::move(kb)) {}

std::string WorkerAgent::process(const std::string& input) {
    shared_kb_->assert_fact("episodic: executed plan -> " + input);
    return "TASK_COMPLETE";
}

TeamOrchestrator::TeamOrchestrator()
    : kb_(std::make_shared<KnowledgeBase>()),
      solver_(kb_.get()),
      evaluator_(solver_) {
    planner_ = std::make_unique<PlannerAgent>(kb_);
    validator_ = std::make_unique<ValidatorAgent>(kb_, &solver_);
    worker_ = std::make_unique<WorkerAgent>(kb_);

    solver_.assert_fact("knowledge_base_ready");
    solver_.assert_fact("storage_ready");
}

std::string TeamOrchestrator::run_mission_silent(const std::string& objective) {
    const std::string plan = planner_->process(objective);
    const std::string verdict = validator_->process(plan);
    if (verdict == "APPROVED_PLAN") {
        return worker_->process(plan);
    }
    return "VALIDATION_FAILED";
}

} // namespace cognos
