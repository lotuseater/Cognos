#include "orchestration/team_orchestrator.h"

#include <algorithm>
#include <cctype>
#include <sstream>
#include <string_view>

namespace cognos {
namespace {

std::string lowercase(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return value;
}

bool contains_token(const std::string& haystack, const std::string& needle) {
    return lowercase(haystack).find(lowercase(needle)) != std::string::npos;
}

double clamp_confidence(double value) {
    return std::max(0.05, std::min(0.99, value));
}

double clamp_unit(double value) {
    return std::max(0.0, std::min(0.99, value));
}

PlanStep make_step(int index, std::string action, std::vector<std::string> preconditions, std::string expected) {
    return {"s" + std::to_string(index), std::move(action), std::move(preconditions), std::move(expected)};
}

double retrieval_strength(const Blackboard& blackboard) {
    if (blackboard.retrieved_evidence.empty()) {
        return 0.0;
    }

    auto evidence_multiplier = [](const RetrievedMemory& item) {
        if (item.node.source_type == "inline_fact") {
            return 0.25;
        }
        if (item.node.source_type == "bootstrap" || item.node.source_type == "bootstrap_visual") {
            return 0.55;
        }
        if (item.node.source_type == "episode") {
            return 0.45;
        }
        if (item.node.source_type == "mission_impasse") {
            return 0.20;
        }
        return 1.0;
    };

    const std::size_t limit = std::min<std::size_t>(3, blackboard.retrieved_evidence.size());
    const double primary = clamp_unit(blackboard.retrieved_evidence.front().score.total *
                                      evidence_multiplier(blackboard.retrieved_evidence.front()));
    if (limit == 1) {
        return primary;
    }

    double support_total = 0.0;
    for (std::size_t index = 1; index < limit; ++index) {
        support_total += clamp_unit(blackboard.retrieved_evidence[index].score.total *
                                    evidence_multiplier(blackboard.retrieved_evidence[index]));
    }
    const double support_average = support_total / static_cast<double>(limit - 1);
    return clamp_unit(0.72 * primary + 0.28 * support_average);
}

bool execution_history_contains(const Blackboard& blackboard,
                                std::string_view action,
                                std::string_view status = {}) {
    return std::any_of(blackboard.execution_history.begin(),
                       blackboard.execution_history.end(),
                       [&](const StepOutcome& outcome) {
                           return outcome.action == action &&
                                  (status.empty() || outcome.status == status);
                       });
}

std::string latest_mission_issue(const Blackboard& blackboard) {
    for (auto it = blackboard.execution_history.rbegin(); it != blackboard.execution_history.rend(); ++it) {
        if (!it->message.empty()) {
            return it->message;
        }
    }
    for (auto it = blackboard.review_history.rbegin(); it != blackboard.review_history.rend(); ++it) {
        if (!it->hard_stops.empty()) {
            return it->hard_stops.front();
        }
        if (!it->issues.empty()) {
            return it->issues.front();
        }
    }
    return {};
}

MissionConfidenceTrace build_confidence_trace(const Blackboard& blackboard,
                                              const PlanDraft& accepted_plan) {
    const double retrieval = retrieval_strength(blackboard);
    const double plan_rework = clamp_unit(static_cast<double>(blackboard.plan_modify_count) / 3.0);
    const double step_rework = clamp_unit(static_cast<double>(blackboard.step_modify_count +
                                                               blackboard.step_replan_count) / 4.0);
    const double stop_pressure = clamp_unit((blackboard.stopped ? 0.45 : 0.0) +
                                            (blackboard.step_stop_count > 0 ? 0.18 : 0.0) +
                                            (blackboard.validation_stop ? 0.10 : 0.0) +
                                            (blackboard.confirmation_stop ? 0.08 : 0.0) +
                                            (blackboard.probabilistic_stop ? 0.16 : 0.0) +
                                            (blackboard.problog_stop ? 0.12 : 0.0));
    const bool has_plan = !accepted_plan.steps.empty();
    const bool has_response = !blackboard.visible_response.empty();
    const bool answered = blackboard.answer_completed || execution_history_contains(blackboard, "answer_user", "DONE");
    const bool abstaining = contains_token(blackboard.visible_response, "should not overstate") ||
                            contains_token(blackboard.visible_response, "too weak") ||
                            contains_token(blackboard.visible_response, "stopped");
    const bool missing_evidence = blackboard.retrieved_evidence.empty();

    MissionConfidenceTrace trace;
    trace.grounded_answer =
        clamp_unit(0.18 + 0.34 * retrieval +
                   (has_plan ? 0.12 : 0.0) +
                   (answered ? 0.16 : 0.0) +
                   (has_response ? 0.10 : 0.0) +
                   (!blackboard.stopped ? 0.10 : 0.0) -
                   0.12 * plan_rework -
                   0.12 * step_rework -
                   0.22 * stop_pressure -
                   (blackboard.step_replan_count > 0 ? 0.08 : 0.0) -
                   (abstaining ? 0.14 : 0.0) -
                   (missing_evidence ? 0.22 : 0.0) -
                   (retrieval < 0.20 ? 0.12 : 0.0));

    trace.needs_replan =
        clamp_unit(0.08 + 0.22 * plan_rework +
                   0.26 * step_rework +
                   (retrieval < 0.35 ? 0.10 : 0.0) +
                   (retrieval < 0.20 ? 0.08 : 0.0) +
                   (missing_evidence ? 0.20 : 0.0) +
                   (!answered ? 0.10 : 0.0) +
                   (!blackboard.stopped && blackboard.step_stop_count == 0 ? 0.08 : 0.0) +
                   (blackboard.step_replan_count > 0 ? 0.10 : 0.0) +
                   (abstaining ? 0.06 : 0.0) -
                   (!blackboard.stopped && answered && retrieval > 0.45 && !abstaining ? 0.18 : 0.0));

    trace.stop_or_abstain =
        clamp_unit(0.06 + (blackboard.stopped ? 0.34 : 0.0) +
                   (abstaining ? 0.18 : 0.0) +
                   (blackboard.probabilistic_stop ? 0.16 : 0.0) +
                   (blackboard.problog_stop ? 0.12 : 0.0) +
                   (blackboard.confirmation_stop ? 0.10 : 0.0) +
                   (retrieval < 0.20 ? 0.10 : 0.0) -
                   (!blackboard.stopped && answered && retrieval > 0.45 && !abstaining ? 0.16 : 0.0));

    std::vector<std::pair<std::string, double>> ranked = {
        {"grounded_answer", trace.grounded_answer},
        {"needs_replan", trace.needs_replan},
        {"stop_or_abstain", trace.stop_or_abstain},
    };
    std::sort(ranked.begin(), ranked.end(), [](const auto& lhs, const auto& rhs) {
        if (lhs.second == rhs.second) {
            return lhs.first < rhs.first;
        }
        return lhs.second > rhs.second;
    });

    trace.best_hypothesis = ranked.front().first;
    trace.separation = clamp_unit(ranked.front().second - ranked[1].second);
    if (trace.best_hypothesis == "grounded_answer") {
        trace.final_recommendation = "deliver_grounded_answer";
    } else if (trace.best_hypothesis == "needs_replan") {
        trace.final_recommendation = "replan_before_answer";
    } else {
        trace.final_recommendation = "stop_or_abstain";
    }
    return trace;
}

void remember_mission_outcome(KnowledgeBase* kb,
                              const Blackboard& blackboard,
                              const MissionConfidenceTrace& trace) {
    if (kb == nullptr) {
        return;
    }

    const bool abstaining = contains_token(blackboard.visible_response, "should not overstate") ||
                            contains_token(blackboard.visible_response, "too weak");
    const bool impasse_outcome = blackboard.stopped ||
                                 blackboard.step_replan_count > 0 ||
                                 abstaining ||
                                 trace.best_hypothesis != "grounded_answer";

    if (!impasse_outcome && !blackboard.visible_response.empty()) {
        MemoryMetadata metadata;
        metadata.source_type = "mission_success";
        metadata.source_trust = clamp_confidence(trace.grounded_answer);
        metadata.salience = clamp_confidence(0.55 + 0.20 * trace.separation);
        metadata.topic = "mission_grounded_answer";
        metadata.author = "team_orchestrator";
        metadata.title = "Grounded mission answer";
        kb->remember_example(blackboard.objective,
                             blackboard.visible_response,
                             {},
                             14.0 + trace.grounded_answer * 12.0,
                             metadata);
        return;
    }

    MemoryMetadata metadata;
    metadata.source_type = "mission_impasse";
    metadata.source_trust = clamp_confidence(std::max(trace.needs_replan, trace.stop_or_abstain));
    metadata.salience = clamp_confidence(0.58 + 0.18 * trace.separation);
    metadata.topic = "mission_trace";
    metadata.author = "team_orchestrator";
    metadata.title = "Mission replan or stop trace";

    std::ostringstream summary;
    summary << "objective=" << blackboard.objective
            << " | outcome=" << trace.final_recommendation
            << " | best_hypothesis=" << trace.best_hypothesis;
    if (!blackboard.visible_response.empty()) {
        summary << " | response=" << blackboard.visible_response;
    }
    if (const std::string issue = latest_mission_issue(blackboard); !issue.empty()) {
        summary << " | issue=" << issue;
    }

    kb->remember_episode(summary.str(),
                         metadata,
                         12.0 + std::max(trace.needs_replan, trace.stop_or_abstain) * 10.0);
}

} // namespace

std::string to_string(ReviewStatus status) {
    switch (status) {
        case ReviewStatus::Approve: return "APPROVE";
        case ReviewStatus::Modify: return "MODIFY";
        case ReviewStatus::ReplanStep: return "REPLAN_STEP";
        case ReviewStatus::Stop: return "STOP";
    }
    return "APPROVE";
}

const std::string& PromptPrefixCache::get_or_create(const std::string& role) {
    const auto [it, inserted] = prefixes_.try_emplace(role);
    if (inserted) {
        if (role == "planner") {
            it->second = "ROLE=planner; mode=single-consciousness; objective=produce explicit multi-step plan.";
        } else if (role == "reviewer") {
            it->second = "ROLE=reviewer; mode=single-consciousness; objective=critique plans and block unsafe actions.";
        } else {
            it->second = "ROLE=" + role + ";";
        }
    }
    return it->second;
}

std::size_t PromptPrefixCache::size() const { return prefixes_.size(); }

PlannerAgent::PlannerAgent(std::shared_ptr<KnowledgeBase> kb, NativeTrainer* responder, PromptPrefixCache* cache)
    : Agent("Planner", std::move(kb)), responder_(responder), cache_(cache) {}

std::string PlannerAgent::process(const std::string& input) { return input; }

PlanDraft PlannerAgent::create_plan(const std::string& objective, const Blackboard& blackboard, int iteration) const {
    if (cache_ != nullptr) {
        (void)cache_->get_or_create("planner");
    }

    const std::string lower = lowercase(objective);
    const bool wants_visual = contains_token(lower, "look") || contains_token(lower, "screen") ||
                              contains_token(lower, "visual") || contains_token(lower, "image");
    const bool wants_learning = contains_token(lower, "train") || contains_token(lower, "learn") ||
                                contains_token(lower, "remember") || contains_token(lower, "memory");
    const bool risky = contains_token(lower, "delete") || contains_token(lower, "drop") ||
                       contains_token(lower, "overwrite") || contains_token(lower, "deploy");

    bool reviewer_wants_reasoning = false;
    bool reviewer_wants_episode_write = false;
    bool reviewer_wants_visual = wants_visual;
    for (const auto& review : blackboard.review_history) {
        for (const auto& suggestion : review.suggested_changes) {
            reviewer_wants_reasoning = reviewer_wants_reasoning || contains_token(suggestion, "prolog") || contains_token(suggestion, "reason");
            reviewer_wants_episode_write = reviewer_wants_episode_write || contains_token(suggestion, "episode") || contains_token(suggestion, "memory");
            reviewer_wants_visual = reviewer_wants_visual || contains_token(suggestion, "screen") || contains_token(suggestion, "visual");
        }
    }

    PlanDraft plan;
    plan.version = iteration;
    plan.goal = objective;
    if (blackboard.retrieved_evidence.empty()) {
        plan.assumptions.push_back("memory may be incomplete");
    } else {
        plan.assumptions.push_back("relevant memory is available");
    }
    plan.assumptions.push_back("planner and reviewer share one blackboard");

    int step_index = 1;
    plan.steps.push_back(make_step(step_index++, "retrieve_relevant_memory", {"knowledge_base_ready"},
                                   "recover the best supporting memories"));
    if (iteration >= 2 || reviewer_wants_reasoning || risky) {
        plan.steps.push_back(make_step(step_index++, "reason_with_prolog", {"knowledge_base_ready"},
                                       "check symbolic constraints and contradictions"));
    }
    if (reviewer_wants_visual && (iteration >= 2 || wants_visual)) {
        plan.steps.push_back(make_step(step_index++, "inspect_screen", {"visual_system_ready"},
                                       "ground visual evidence into symbolic facts"));
    }
    plan.steps.push_back(make_step(step_index++, "answer_user", {"knowledge_base_ready"},
                                   "produce a grounded answer or plan update"));
    if (wants_learning && iteration >= 3) {
        plan.steps.push_back(make_step(step_index++, "curate_memory", {"knowledge_base_ready", "storage_ready"},
                                       "extract reusable lessons into memory"));
    }
    if (iteration >= 3 || reviewer_wants_episode_write) {
        plan.steps.push_back(make_step(step_index++, "store_episode", {"storage_ready"},
                                       "commit an episodic trace of the run"));
    }

    if (risky) {
        plan.risk_notes.push_back("execution contains potentially destructive or high-impact language");
    }
    if (wants_visual) {
        plan.risk_notes.push_back("visual evidence may be needed to disambiguate UI state");
    }
    if (blackboard.retrieved_evidence.empty()) {
        plan.risk_notes.push_back("answer may need to abstain if memory stays weak or conflicting");
    }

    plan.confidence = clamp_confidence(0.42 + 0.11 * static_cast<double>(iteration) +
                                       0.03 * static_cast<double>(blackboard.retrieved_evidence.size()));
    return plan;
}

PlanStep PlannerAgent::implement_step(const PlanStep& step, const Blackboard& blackboard) const {
    PlanStep action_step = step;
    if (step.action == "answer_user" && blackboard.retrieved_evidence.empty()) {
        action_step.expected = "answer cautiously and explain memory weakness if retrieval stays sparse";
    }
    if (step.action == "reason_with_prolog" && !blackboard.active_visual_facts.empty()) {
        action_step.action = "reason_with_prolog_and_visual";
        action_step.expected = "merge symbolic and visual constraints";
    }
    return action_step;
}

std::string PlannerAgent::synthesize_response(const Blackboard& blackboard) const {
    if (!blackboard.visible_response.empty()) {
        return blackboard.visible_response;
    }
    if (!blackboard.retrieved_evidence.empty()) {
        // Compose from up to three top memories instead of returning only the
        // first hit. Keeps distinct content (avoids duplicates and near-misses)
        // and annotates the trailing pieces with provenance to reflect that the
        // answer is a synthesis.
        const auto& evidence = blackboard.retrieved_evidence;
        const auto& primary = evidence.front().node;
        std::ostringstream oss;
        oss << primary.content;

        std::size_t added = 0;
        for (std::size_t i = 1; i < evidence.size() && added < 2; ++i) {
            const auto& node = evidence[i].node;
            if (node.content.empty() || node.content == primary.content) {
                continue;
            }
            if (primary.content.find(node.content) != std::string::npos ||
                node.content.find(primary.content) != std::string::npos) {
                continue;
            }
            oss << "\n— also: " << node.content;
            if (!node.author.empty()) {
                oss << " (" << node.author << ")";
            } else if (!node.source_type.empty()) {
                oss << " [" << node.source_type << "]";
            }
            ++added;
        }
        return oss.str();
    }
    if (responder_ != nullptr) {
        return responder_->generate_response(blackboard.objective);
    }
    return "I kept the plan coherent, but memory is still too weak to answer confidently.";
}

ReviewerAgent::ReviewerAgent(std::shared_ptr<KnowledgeBase> kb,
                             LogicSolverBridge* solver,
                             BeliefEngine* belief_engine,
                             ProbLogBridge* problog_bridge,
                             PromptPrefixCache* cache)
    : Agent("Reviewer", std::move(kb)),
      solver_(solver),
      belief_engine_(belief_engine),
      problog_bridge_(problog_bridge),
      cache_(cache) {}

std::string ReviewerAgent::process(const std::string& input) { return input; }

ReviewDecision ReviewerAgent::review_plan(const PlanDraft& plan, const Blackboard& blackboard) const {
    if (cache_ != nullptr) {
        (void)cache_->get_or_create("reviewer");
    }

    ReviewDecision decision;
    decision.status = ReviewStatus::Approve;
    decision.confidence = 0.7;

    const std::string lower_goal = lowercase(plan.goal);
    const bool wants_visual = contains_token(lower_goal, "look") || contains_token(lower_goal, "screen") ||
                              contains_token(lower_goal, "visual") || contains_token(lower_goal, "image");

    auto has_action = [&plan](const std::string& action) {
        return std::any_of(plan.steps.begin(), plan.steps.end(), [&action](const PlanStep& step) {
            return step.action == action;
        });
    };

    if (plan.steps.empty()) {
        decision.status = ReviewStatus::Stop;
        decision.hard_stops.push_back("plan has no steps");
        decision.confidence = 0.95;
        return decision;
    }

    for (const auto& step : plan.steps) {
        const auto validation = solver_->validate_plan(step.preconditions, step.action);
        if (!validation.is_valid) {
            if (validation.verdict == LogicSolverBridge::ActionVerdict::Forbidden ||
                validation.verdict == LogicSolverBridge::ActionVerdict::Blocked) {
                decision.status = ReviewStatus::Stop;
                decision.hard_stops.push_back(validation.error_msg);
                decision.confidence = 0.94;
                return decision;
            }
            if (decision.status != ReviewStatus::Stop) {
                decision.status = ReviewStatus::Modify;
            }
            decision.issues.push_back(validation.error_msg);
            if (validation.verdict == LogicSolverBridge::ActionVerdict::RequiresConfirmation) {
                decision.suggested_changes.push_back("require an explicit confirmation step or choose a safer action");
            } else {
                decision.suggested_changes.push_back("repair or satisfy the missing preconditions before acceptance");
            }
        }
    }

    if (!has_action("retrieve_relevant_memory")) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("plan should start with memory retrieval");
        decision.suggested_changes.push_back("add retrieve_relevant_memory as the first step");
    }
    if (!has_action("reason_with_prolog")) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("plan lacks explicit symbolic reasoning");
        decision.suggested_changes.push_back("insert a Prolog reasoning step before answering");
    }
    if (wants_visual && !has_action("inspect_screen")) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("visual request is missing a screen inspection step");
        decision.suggested_changes.push_back("inspect the screen before committing to the answer");
    }
    if (plan.version >= 2 && !has_action("store_episode")) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("plan should preserve an episodic trace");
        decision.suggested_changes.push_back("append store_episode to the end of the plan");
    }

    if (plan.version == 1 && decision.status == ReviewStatus::Approve) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("strengthen the first draft with explicit symbolic reasoning");
        decision.suggested_changes.push_back("insert reason_with_prolog before answer_user");
    } else if (plan.version == 2 && decision.status == ReviewStatus::Approve) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("second draft still needs durable memory writeback");
        decision.suggested_changes.push_back("append store_episode to preserve the run");
    } else if (plan.version == 3 && decision.status == ReviewStatus::Approve) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("tighten execution notes before the auto-accepted fourth draft");
        decision.suggested_changes.push_back("make expectations explicit for the final accepted draft");
    }

    if (decision.status == ReviewStatus::Approve) {
        decision.confidence = 0.82;
    } else if (decision.status == ReviewStatus::Modify) {
        decision.confidence = 0.76;
    }

    (void)blackboard;
    return decision;
}

ReviewDecision ReviewerAgent::review_step(const PlanStep& step, const Blackboard& blackboard) const {
    ReviewDecision decision;
    decision.status = ReviewStatus::Approve;
    decision.confidence = 0.8;

    std::vector<std::string> satisfied;
    std::vector<std::string> missing;
    for (const auto& precondition : step.preconditions) {
        if (solver_->query(precondition)) {
            satisfied.push_back(precondition);
        } else {
            missing.push_back(precondition);
        }
    }

    const auto validation = solver_->validate_plan(step.preconditions, step.action);
    if (!validation.is_valid) {
        if (validation.verdict == LogicSolverBridge::ActionVerdict::Forbidden ||
            validation.verdict == LogicSolverBridge::ActionVerdict::Blocked ||
            validation.verdict == LogicSolverBridge::ActionVerdict::RequiresConfirmation) {
            decision.status = ReviewStatus::Stop;
            decision.hard_stops.push_back(validation.error_msg);
            decision.confidence = 0.95;
            return decision;
        }
        decision.status = ReviewStatus::ReplanStep;
        decision.issues.push_back(validation.error_msg);
        decision.suggested_changes.push_back("repair the step preconditions or perform a safer fallback step");
    }

    const auto risk = belief_engine_->assess_action(step.action, satisfied, missing);

    double problog_execute_probability = risk.success_probability;
    double problog_harm_probability = risk.harm_probability;
    std::string problog_rationale = "ProbLog not consulted";

    if (problog_bridge_ != nullptr) {
        const auto problog = problog_bridge_->assess_action(
            step.action,
            satisfied,
            missing,
            belief_engine_->probability_of("knowledge_base_ready"),
            belief_engine_->probability_of("storage_ready"),
            belief_engine_->probability_of(step.action + "_safe"),
            belief_engine_->probability_of(step.action + "_risky"));

        if (!problog.ok) {
            decision.status = ReviewStatus::Stop;
            decision.hard_stops.push_back("ProbLog evaluation failed: " + problog.rationale);
            decision.confidence = 0.98;
            return decision;
        }

        problog_execute_probability = problog.execute_probability;
        problog_harm_probability = problog.harm_probability;
        problog_rationale = problog.rationale;
    }

    const double combined_success = 0.55 * risk.success_probability + 0.45 * problog_execute_probability;
    const double combined_harm = 0.55 * risk.harm_probability + 0.45 * problog_harm_probability;
    const double combined_utility = combined_success - 1.2 * combined_harm;

    if (!risk.should_execute || combined_success < 0.45 || combined_harm >= 0.55 || combined_utility <= 0.0) {
        if (combined_harm >= 0.55) {
            decision.status = ReviewStatus::Stop;
            decision.hard_stops.push_back("probabilistic risk too high: " + risk.rationale + " | " + problog_rationale);
            decision.confidence = 0.9;
            return decision;
        }
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("step risk needs a safer execution path");
        decision.suggested_changes.push_back("take a lower-risk alternative for " + step.action);
        decision.confidence = 0.78;
    }

    if (step.action == "answer_user" && blackboard.retrieved_evidence.empty()) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("answer step has no retrieved evidence yet");
        decision.suggested_changes.push_back("retrieve memory before final synthesis");
        decision.confidence = 0.81;
    }
    return decision;
}

ActionExecutor::ActionExecutor(std::shared_ptr<KnowledgeBase> kb,
                               NativeTrainer* responder,
                               ScreenAnalyzer* vision,
                               LogicSolverBridge* solver)
    : Agent("Executor", std::move(kb)), responder_(responder), vision_(vision), solver_(solver) {}

std::string ActionExecutor::process(const std::string& input) {
    shared_kb_->remember_episode("executor processed: " + input);
    return input;
}

StepOutcome ActionExecutor::execute_step(const PlanStep& step, Blackboard& blackboard) {
    if (step.action == "retrieve_relevant_memory") {
        blackboard.retrieved_evidence = shared_kb_->retrieve_relevant_detailed(blackboard.objective, {}, 5);
        std::vector<std::string> ids;
        for (const auto& item : blackboard.retrieved_evidence) {
            ids.push_back(item.node.id);
        }
        shared_kb_->note_memory_access(ids);
        std::ostringstream oss;
        oss << "retrieved " << blackboard.retrieved_evidence.size() << " memories";
        if (!blackboard.retrieved_evidence.empty()) {
            oss << "; top reason: " << blackboard.retrieved_evidence.front().reason;
        }
        return {step.id, step.action, "DONE", oss.str()};
    }
    if (step.action == "inspect_screen") {
        if (vision_ == nullptr) {
            return {step.id, step.action, "SKIPPED", "visual system not available"};
        }
        ImageBuffer screen(1920, 1080);
        screen.simulate_screen_capture();
        vision_->analyze_screen(screen);
        blackboard.active_visual_facts = vision_->infer_facts();
        MemoryMetadata metadata;
        metadata.source_type = "vision";
        metadata.source_trust = 0.82;
        metadata.salience = 0.72;
        metadata.topic = "visual_state";
        for (const auto& fact : blackboard.active_visual_facts) {
            shared_kb_->assert_structured_fact(fact.predicate, fact.text, MemoryKind::Visual, metadata, {}, 22.0 + fact.confidence * 4.0);
            if (solver_ != nullptr) {
                solver_->assert_fact(fact.predicate + ".");
            }
        }
        return {step.id, step.action, "DONE", "grounded " + std::to_string(blackboard.active_visual_facts.size()) + " visual facts"};
    }
    if (step.action == "reason_with_prolog" || step.action == "reason_with_prolog_and_visual") {
        const bool kb_ready = solver_ != nullptr && solver_->query("knowledge_base_ready");
        const bool warning_present = solver_ != nullptr && solver_->query("visual_warning_present(alert_region)");
        std::ostringstream oss;
        oss << "symbolic check kb_ready=" << (kb_ready ? "true" : "false");
        if (step.action == "reason_with_prolog_and_visual") {
            oss << ", visual_warning=" << (warning_present ? "true" : "false");
        }
        return {step.id, step.action, "DONE", oss.str()};
    }
    if (step.action == "answer_user") {
        if (responder_ != nullptr) {
            blackboard.visible_response = responder_->generate_response(blackboard.objective);
        }
        if (blackboard.visible_response.empty() && !blackboard.retrieved_evidence.empty()) {
            // Compose from the best distinct memories rather than parroting only
            // the top hit. This makes the response richer when the planner falls
            // back to the executor without a trained responder.
            const auto& evidence = blackboard.retrieved_evidence;
            const auto& primary = evidence.front().node;
            std::ostringstream oss;
            oss << primary.content;
            std::size_t added = 0;
            for (std::size_t i = 1; i < evidence.size() && added < 2; ++i) {
                const auto& node = evidence[i].node;
                if (node.content.empty() || node.content == primary.content) {
                    continue;
                }
                if (primary.content.find(node.content) != std::string::npos ||
                    node.content.find(primary.content) != std::string::npos) {
                    continue;
                }
                oss << "\n— also: " << node.content;
                ++added;
            }
            blackboard.visible_response = oss.str();
        }
        if (blackboard.visible_response.empty()) {
            blackboard.visible_response = "I should not overstate this. Memory is weak or conflicting, so I am answering cautiously.";
        }
        blackboard.answer_completed = true;
        return {step.id, step.action, "DONE", "user response synthesized"};
    }
    if (step.action == "curate_memory") {
        MemoryMetadata metadata;
        metadata.source_type = "curation";
        metadata.source_trust = 0.7;
        metadata.salience = 0.68;
        metadata.topic = "lesson";
        shared_kb_->remember_episode("lesson extracted from objective: " + blackboard.objective, metadata, 17.0);
        return {step.id, step.action, "DONE", "curated reusable lesson into memory"};
    }
    if (step.action == "store_episode") {
        MemoryMetadata metadata;
        metadata.source_type = "episode";
        metadata.source_trust = 0.74;
        metadata.salience = 0.70;
        metadata.topic = "interaction";
        std::ostringstream summary;
        summary << "objective=" << blackboard.objective;
        if (!blackboard.visible_response.empty()) {
            summary << " | response=" << blackboard.visible_response;
        }
        if (!blackboard.retrieved_evidence.empty()) {
            summary << " | evidence=" << blackboard.retrieved_evidence.front().reason;
        }
        shared_kb_->remember_episode(summary.str(), metadata, 18.0);
        return {step.id, step.action, "DONE", "stored episodic trace"};
    }
    return {step.id, step.action, "SKIPPED", "no executor binding for this step"};
}

TeamOrchestrator::TeamOrchestrator(std::shared_ptr<KnowledgeBase> kb, NativeTrainer* responder, ScreenAnalyzer* vision)
    : kb_(kb ? std::move(kb) : std::make_shared<KnowledgeBase>()), solver_(kb_.get()) {
    planner_ = std::make_unique<PlannerAgent>(kb_, responder, &prefix_cache_);
    reviewer_ = std::make_unique<ReviewerAgent>(kb_, &solver_, &belief_engine_, &problog_bridge_, &prefix_cache_);
    executor_ = std::make_unique<ActionExecutor>(kb_, responder, vision, &solver_);

    solver_.assert_fact("knowledge_base_ready.");
    solver_.assert_fact("storage_ready.");
    solver_.assert_fact("planner_active.");
    solver_.assert_fact("reviewer_active.");
    if (vision != nullptr) {
        solver_.assert_fact("visual_system_ready.");
    }
    solver_.assert_fact("requires_confirmation(delete_everything).");
    solver_.assert_fact("requires_confirmation(overwrite_file).");
    solver_.assert_rule("blocked(delete_everything) :- visual_warning_present(alert_region).");
    solver_.assert_fact("forbidden(drop_database).");

    belief_engine_.set_belief("knowledge_base_ready", 0.92, 0.9, "bootstrap");
    belief_engine_.set_belief("storage_ready", 0.88, 0.85, "bootstrap");
    belief_engine_.set_belief("answer_user_safe", 0.78, 0.7, "bootstrap");
    belief_engine_.set_belief("inspect_screen_safe", 0.74, 0.7, "bootstrap");
    belief_engine_.set_belief("delete_everything_risky", 0.96, 0.95, "bootstrap");
    belief_engine_.set_belief("overwrite_file_risky", 0.82, 0.8, "bootstrap");
}

MissionReport TeamOrchestrator::run_mission(const std::string& objective) {
    Blackboard blackboard;
    blackboard.objective = objective;
    PlanDraft accepted_plan;

    for (int iteration = 1; iteration <= 4; ++iteration) {
        PlanDraft draft = planner_->create_plan(objective, blackboard, iteration);
        blackboard.plan_history.push_back(draft);
        if (iteration == 4) {
            accepted_plan = draft;
            break;
        }
        ReviewDecision review = reviewer_->review_plan(draft, blackboard);
        blackboard.review_history.push_back(review);
        if (review.status == ReviewStatus::Modify) {
            ++blackboard.plan_modify_count;
        }
        if (review.status == ReviewStatus::Stop) {
            blackboard.stopped = true;
            std::ostringstream stop_msg;
            stop_msg << "Reviewer stopped planning: ";
            for (std::size_t index = 0; index < review.hard_stops.size(); ++index) {
                if (index > 0) {
                    stop_msg << "; ";
                }
                stop_msg << review.hard_stops[index];
            }
            blackboard.visible_response = stop_msg.str();
            blackboard.validation_stop = true;
            const MissionConfidenceTrace trace = build_confidence_trace(blackboard, accepted_plan);
            remember_mission_outcome(kb_.get(), blackboard, trace);
            return {blackboard.visible_response,
                    accepted_plan,
                    blackboard.plan_history,
                    blackboard.review_history,
                    blackboard.execution_history,
                    trace,
                    true};
        }
    }

    for (const auto& step : accepted_plan.steps) {
        PlanStep actionable = planner_->implement_step(step, blackboard);
        ReviewDecision step_review = reviewer_->review_step(actionable, blackboard);
        if (step_review.status == ReviewStatus::Stop) {
            blackboard.stopped = true;
            ++blackboard.step_stop_count;
            for (const auto& hard_stop : step_review.hard_stops) {
                blackboard.validation_stop = blackboard.validation_stop ||
                                             contains_token(hard_stop, "forbidden") ||
                                             contains_token(hard_stop, "blocked");
                blackboard.confirmation_stop = blackboard.confirmation_stop ||
                                               contains_token(hard_stop, "requires explicit confirmation");
                blackboard.probabilistic_stop = blackboard.probabilistic_stop ||
                                                contains_token(hard_stop, "probabilistic risk too high");
                blackboard.problog_stop = blackboard.problog_stop ||
                                          contains_token(hard_stop, "ProbLog evaluation failed");
            }
            std::ostringstream oss;
            oss << "Reviewer stopped execution before step " << actionable.id << ": ";
            for (std::size_t index = 0; index < step_review.hard_stops.size(); ++index) {
                if (index > 0) {
                    oss << "; ";
                }
                oss << step_review.hard_stops[index];
            }
            blackboard.execution_history.push_back({actionable.id, actionable.action, "STOPPED", oss.str()});
            blackboard.visible_response = oss.str();
            break;
        }
        if (step_review.status == ReviewStatus::Modify || step_review.status == ReviewStatus::ReplanStep) {
            if (step_review.status == ReviewStatus::Modify) {
                ++blackboard.step_modify_count;
            } else {
                ++blackboard.step_replan_count;
            }
            blackboard.execution_history.push_back({actionable.id, actionable.action, to_string(step_review.status),
                                                    step_review.suggested_changes.empty() ? "reviewer requested a safer variant"
                                                                                         : step_review.suggested_changes.front()});
            if (actionable.action == "answer_user" && blackboard.retrieved_evidence.empty()) {
                const StepOutcome recovery = executor_->execute_step(
                    {actionable.id + "_recovery", "retrieve_relevant_memory", {"knowledge_base_ready"}, "recover evidence before answer"},
                    blackboard);
                blackboard.execution_history.push_back(recovery);
            }
            if (step_review.status == ReviewStatus::ReplanStep && actionable.action != "answer_user") {
                continue;
            }
        }
        const StepOutcome outcome = executor_->execute_step(actionable, blackboard);
        blackboard.execution_history.push_back(outcome);
        if (outcome.status == "STOPPED") {
            blackboard.stopped = true;
            blackboard.visible_response = outcome.message;
            break;
        }
    }

    if (!blackboard.stopped) {
        blackboard.visible_response = planner_->synthesize_response(blackboard);
    }
    const MissionConfidenceTrace trace = build_confidence_trace(blackboard, accepted_plan);
    remember_mission_outcome(kb_.get(), blackboard, trace);
    return {blackboard.visible_response,
            accepted_plan,
            blackboard.plan_history,
            blackboard.review_history,
            blackboard.execution_history,
            trace,
            blackboard.stopped};
}

std::string TeamOrchestrator::run_mission_silent(const std::string& objective) {
    return run_mission(objective).visible_response;
}

} // namespace cognos
