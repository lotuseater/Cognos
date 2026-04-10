#pragma once

#include "core/probability.h"
#include "logic/problog_bridge.h"
#include "logic/solver_bridge.h"
#include "orchestration/agent.h"
#include "training/trainer.h"
#include "vision/visual_processor.h"

#include <memory>
#include <string>
#include <unordered_map>
#include <vector>

namespace cognos {

enum class ReviewStatus {
    Approve,
    Modify,
    ReplanStep,
    Stop
};

[[nodiscard]] std::string to_string(ReviewStatus status);

struct PlanStep {
    std::string id;
    std::string action;
    std::vector<std::string> preconditions;
    std::string expected;
};

struct PlanDraft {
    int version = 1;
    std::string goal;
    std::vector<std::string> assumptions;
    std::vector<PlanStep> steps;
    std::vector<std::string> risk_notes;
    double confidence = 0.0;
};

struct ReviewDecision {
    ReviewStatus status = ReviewStatus::Approve;
    std::vector<std::string> issues;
    std::vector<std::string> suggested_changes;
    std::vector<std::string> hard_stops;
    double confidence = 0.0;
};

struct StepOutcome {
    std::string step_id;
    std::string action;
    std::string status;
    std::string message;
};

struct Blackboard {
    std::string objective;
    std::vector<RetrievedMemory> retrieved_evidence;
    std::vector<PlanDraft> plan_history;
    std::vector<ReviewDecision> review_history;
    std::vector<StepOutcome> execution_history;
    std::vector<VisualFact> active_visual_facts;
    std::string visible_response;
    bool stopped = false;
    int plan_modify_count = 0;
    int step_modify_count = 0;
    int step_replan_count = 0;
    int step_stop_count = 0;
    bool validation_stop = false;
    bool confirmation_stop = false;
    bool probabilistic_stop = false;
    bool problog_stop = false;
    bool answer_completed = false;
};

struct MissionConfidenceTrace {
    double grounded_answer = 0.0;
    double needs_replan = 0.0;
    double stop_or_abstain = 0.0;
    std::string best_hypothesis;
    double separation = 0.0;
    std::string final_recommendation;
};

struct MissionReport {
    std::string visible_response;
    PlanDraft accepted_plan;
    std::vector<PlanDraft> plan_history;
    std::vector<ReviewDecision> review_history;
    std::vector<StepOutcome> execution_history;
    MissionConfidenceTrace confidence_trace;
    bool stopped = false;
};

class PromptPrefixCache {
public:
    [[nodiscard]] const std::string& get_or_create(const std::string& role);
    [[nodiscard]] std::size_t size() const;

private:
    std::unordered_map<std::string, std::string> prefixes_;
};

class PlannerAgent : public Agent {
public:
    PlannerAgent(std::shared_ptr<KnowledgeBase> kb,
                 NativeTrainer* responder,
                 PromptPrefixCache* cache);
    std::string process(const std::string& input) override;
    [[nodiscard]] PlanDraft create_plan(const std::string& objective,
                                        const Blackboard& blackboard,
                                        int iteration) const;
    [[nodiscard]] PlanStep implement_step(const PlanStep& step,
                                          const Blackboard& blackboard) const;
    [[nodiscard]] std::string synthesize_response(const Blackboard& blackboard) const;

private:
    NativeTrainer* responder_;
    PromptPrefixCache* cache_;
};

class ReviewerAgent : public Agent {
public:
    ReviewerAgent(std::shared_ptr<KnowledgeBase> kb,
                  LogicSolverBridge* solver,
                  BeliefEngine* belief_engine,
                  ProbLogBridge* problog_bridge,
                  PromptPrefixCache* cache);
    std::string process(const std::string& input) override;
    [[nodiscard]] ReviewDecision review_plan(const PlanDraft& plan,
                                             const Blackboard& blackboard) const;
    [[nodiscard]] ReviewDecision review_step(const PlanStep& step,
                                             const Blackboard& blackboard) const;

private:
    LogicSolverBridge* solver_;
    BeliefEngine* belief_engine_;
    ProbLogBridge* problog_bridge_;
    PromptPrefixCache* cache_;
};

class ActionExecutor : public Agent {
public:
    ActionExecutor(std::shared_ptr<KnowledgeBase> kb,
                   NativeTrainer* responder,
                   ScreenAnalyzer* vision,
                   LogicSolverBridge* solver);
    std::string process(const std::string& input) override;
    [[nodiscard]] StepOutcome execute_step(const PlanStep& step,
                                           Blackboard& blackboard);

private:
    NativeTrainer* responder_;
    ScreenAnalyzer* vision_;
    LogicSolverBridge* solver_;
};

class TeamOrchestrator {
public:
    explicit TeamOrchestrator(std::shared_ptr<KnowledgeBase> kb = nullptr,
                              NativeTrainer* responder = nullptr,
                              ScreenAnalyzer* vision = nullptr);
    [[nodiscard]] MissionReport run_mission(const std::string& objective);
    [[nodiscard]] std::string run_mission_silent(const std::string& objective);

private:
    std::shared_ptr<KnowledgeBase> kb_;
    std::unique_ptr<PlannerAgent> planner_;
    std::unique_ptr<ReviewerAgent> reviewer_;
    std::unique_ptr<ActionExecutor> executor_;
    LogicSolverBridge solver_;
    BeliefEngine belief_engine_;
    ProbLogBridge problog_bridge_;
    PromptPrefixCache prefix_cache_;
};

} // namespace cognos
