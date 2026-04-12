#pragma once

#include "common/command_catalog.h"
#include "core/probability.h"
#include "corpus/corpus_store.h"
#include "logic/problog_bridge.h"
#include "logic/solver_bridge.h"
#include "orchestration/agent.h"
#include "orchestration/evidence_fusion.h"
#include "runtime/local_model_runtime.h"
#include "training/trainer.h"
#include "vision/scene_bridge.h"
#include "vision/vision_backend.h"

#include <memory>
#include <optional>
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

struct EvidenceCard {
    std::string memory_id;
    std::string source_id;
    std::string provenance;
    std::string source_type;
    std::string relation;
    std::string content;
    std::string truth_status;
    std::string supersedes_id;
    double retrieval_score = 0.0;
    double source_trust = 0.0;
    double confidence_db = 0.0;
    bool contradictory = false;
    std::string anchor_memory_id;
    int relation_depth = 0;
    std::string linked_memory_id;
    std::string parent_linked_memory_id;
};

struct BeliefCard {
    std::string proposition;
    double probability = 0.0;
    double confidence_db = 0.0;
    std::string rationale;
};

struct CognitiveBlackboard {
    std::string objective;
    std::vector<RetrievedMemory> retrieved_evidence;
    std::vector<CorpusSearchResult> corpus_evidence;
    std::vector<EvidenceCard> evidence_cards;
    std::vector<BeliefCard> belief_state;
    std::vector<std::string> working_notes;
    std::vector<PlanDraft> plan_history;
    std::vector<ReviewDecision> review_history;
    std::vector<StepOutcome> execution_history;
    std::vector<VisualFact> active_visual_facts;
    VisualScene active_visual_scene;
    std::vector<SceneFact> active_scene_facts;
    std::vector<std::string> visual_mission_states;
    std::optional<AffordanceAssessment> visual_affordance_assessment;
    std::optional<ProbLogVisualAssessment> visual_probabilistic_assessment;
    std::string draft_response;
    std::string analytic_critique;
    std::string visible_response;
    std::string local_model_backend;
    std::optional<CommandCatalogMatch> command_match;
    std::optional<std::string> self_knowledge_answer;
    bool strict_grounding_requested = false;
    bool general_reasoning_allowed = false;
    FusionTrace fusion_trace;
    bool stopped = false;
    bool force_abstain = false;
    int plan_modify_count = 0;
    int step_modify_count = 0;
    int step_replan_count = 0;
    int step_stop_count = 0;
    bool validation_stop = false;
    bool confirmation_stop = false;
    bool probabilistic_stop = false;
    bool problog_stop = false;
    bool answer_completed = false;
    double execution_risk = 0.0;
};

using Blackboard = CognitiveBlackboard;

struct MissionConfidenceTrace {
    double grounded_answer = 0.0;
    double needs_replan = 0.0;
    double stop_or_abstain = 0.0;
    double command_help_certainty = 0.0;
    std::string best_hypothesis;
    double separation = 0.0;
    std::string final_recommendation;
    std::string rationale_summary;
    std::vector<SensorReading> sensor_readings;
};

struct MissionReport {
    std::string visible_response;
    PlanDraft accepted_plan;
    std::vector<PlanDraft> plan_history;
    std::vector<ReviewDecision> review_history;
    std::vector<StepOutcome> execution_history;
    MissionConfidenceTrace confidence_trace;
    FusionTrace fusion_trace;
    bool stopped = false;
};

class PromptPrefixCache {
public:
    [[nodiscard]] const std::string& get_or_create(const std::string& role);
    [[nodiscard]] std::size_t size() const;

private:
    std::unordered_map<std::string, std::string> prefixes_;
};

class IntuitiveRole : public Agent {
public:
    IntuitiveRole(std::shared_ptr<KnowledgeBase> kb,
                  NativeTrainer* responder,
                  std::shared_ptr<LocalModelRuntime> runtime,
                  PromptPrefixCache* cache);
    std::string process(const std::string& input) override;
    [[nodiscard]] PlanDraft create_plan(const std::string& objective,
                                        const Blackboard& blackboard,
                                        int iteration) const;
    [[nodiscard]] std::string draft_response(const Blackboard& blackboard) const;
    [[nodiscard]] std::string synthesize_response(const Blackboard& blackboard) const;

private:
    [[nodiscard]] std::string finalize_response(const Blackboard& blackboard) const;

    NativeTrainer* responder_;
    std::shared_ptr<LocalModelRuntime> runtime_;
    PromptPrefixCache* cache_;
};

class AnalyticRole : public Agent {
public:
    AnalyticRole(std::shared_ptr<KnowledgeBase> kb,
                 LogicSolverBridge* solver,
                 BeliefEngine* belief_engine,
                 ProbLogBridge* problog_bridge,
                 std::shared_ptr<LocalModelRuntime> runtime,
                 PromptPrefixCache* cache);
    std::string process(const std::string& input) override;
    [[nodiscard]] ReviewDecision review_draft(const PlanDraft& draft,
                                              const Blackboard& blackboard,
                                              int iteration) const;
    [[nodiscard]] ReviewDecision review_step(const PlanStep& step,
                                             const Blackboard& blackboard) const;
    [[nodiscard]] std::vector<BeliefCard> snapshot_beliefs() const;

private:
    [[nodiscard]] std::string critique_with_local_model(const Blackboard& blackboard) const;

    LogicSolverBridge* solver_;
    BeliefEngine* belief_engine_;
    ProbLogBridge* problog_bridge_;
    std::shared_ptr<LocalModelRuntime> runtime_;
    PromptPrefixCache* cache_;
};

class ActionExecutor : public Agent {
public:
    ActionExecutor(std::shared_ptr<KnowledgeBase> kb,
                   NativeTrainer* responder,
                   std::shared_ptr<VisionBackendRegistry> vision_registry,
                   LogicSolverBridge* solver,
                   ProbLogBridge* problog_bridge);
    std::string process(const std::string& input) override;
    [[nodiscard]] StepOutcome execute_step(const PlanStep& step,
                                           Blackboard& blackboard);

private:
    NativeTrainer* responder_;
    std::shared_ptr<VisionBackendRegistry> vision_registry_;
    LogicSolverBridge* solver_;
    ProbLogBridge* problog_bridge_;
};

class TeamOrchestrator {
public:
    explicit TeamOrchestrator(std::shared_ptr<KnowledgeBase> kb = nullptr,
                              NativeTrainer* responder = nullptr,
                              ScreenAnalyzer* vision = nullptr,
                              std::shared_ptr<LocalModelRuntime> runtime = nullptr,
                              std::shared_ptr<CorpusStore> corpus_store = nullptr);
    [[nodiscard]] MissionReport run_mission(const std::string& objective);
    [[nodiscard]] std::string run_mission_silent(const std::string& objective);
    static bool objective_needs_visual(const std::string& objective);
    static void populate_evidence_cards(Blackboard& blackboard);

private:
    std::shared_ptr<KnowledgeBase> kb_;
    std::shared_ptr<LocalModelRuntime> local_model_;
    std::shared_ptr<CorpusStore> corpus_store_;
    std::shared_ptr<VisionBackendRegistry> vision_registry_;
    std::unique_ptr<IntuitiveRole> intuitive_;
    std::unique_ptr<AnalyticRole> analytic_;
    std::unique_ptr<ActionExecutor> executor_;
    LogicSolverBridge solver_;
    BeliefEngine belief_engine_;
    ProbLogBridge problog_bridge_;
    PromptPrefixCache prefix_cache_;
    EvidenceFusionEngine fusion_engine_;
};

} // namespace cognos
