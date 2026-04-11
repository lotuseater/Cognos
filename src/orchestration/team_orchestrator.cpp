#include "orchestration/team_orchestrator.h"

#include "common/text_utils.h"

#include <algorithm>
#include <cctype>
#include <sstream>
#include <string_view>
#include <unordered_set>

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

bool is_stopword(const std::string& token) {
    static const std::unordered_set<std::string> stopwords = {
        "a",       "about",   "an",        "and",      "answer",   "are",
        "as",      "at",      "be",        "by",       "can",      "could",
        "did",     "do",      "does",      "for",      "from",     "given",
        "grounded","how",     "i",         "if",       "in",       "into",
        "is",      "it",      "its",       "me",       "my",       "of",
        "on",      "or",      "our",       "say",      "should",   "tell",
        "that",    "the",     "their",     "them",     "there",    "these",
        "this",    "those",   "to",        "us",       "was",      "we",
        "what",    "when",    "where",     "which",    "who",      "why",
        "with",    "would",   "wrote",     "your"
    };
    return stopwords.contains(token);
}

std::vector<std::string> significant_terms(const std::string& text) {
    std::vector<std::string> terms;
    std::unordered_set<std::string> seen;
    std::istringstream iss(normalize_text(text));
    std::string token;
    while (iss >> token) {
        if (token.size() < 3 || is_stopword(token)) {
            continue;
        }
        if (seen.insert(token).second) {
            terms.push_back(token);
        }
    }
    return terms;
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
    if (blackboard.retrieved_evidence.empty() && blackboard.corpus_evidence.empty()) {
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
        if (item.node.source_type == "corpus_summary") {
            return 0.72;
        }
        return 1.0;
    };

    double total = 0.0;
    int count = 0;
    for (const auto& item : blackboard.retrieved_evidence) {
        total += clamp_unit(item.score.total * evidence_multiplier(item));
        ++count;
        if (count >= 3) {
            break;
        }
    }
    for (const auto& item : blackboard.corpus_evidence) {
        total += clamp_unit(item.score);
        ++count;
        if (count >= 5) {
            break;
        }
    }
    return count == 0 ? 0.0 : clamp_unit(total / static_cast<double>(count));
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
                                            (blackboard.problog_stop ? 0.12 : 0.0) +
                                            (blackboard.force_abstain ? 0.16 : 0.0));
    const bool has_plan = !accepted_plan.steps.empty();
    const bool has_response = !blackboard.visible_response.empty();
    const bool answered = blackboard.answer_completed || execution_history_contains(blackboard, "answer_user", "DONE");
    const bool abstaining = contains_token(blackboard.visible_response, "should not overstate") ||
                            contains_token(blackboard.visible_response, "too weak") ||
                            contains_token(blackboard.visible_response, "stopped") ||
                            blackboard.force_abstain;
    const bool missing_evidence = blackboard.retrieved_evidence.empty() && blackboard.corpus_evidence.empty();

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
                            contains_token(blackboard.visible_response, "too weak") ||
                            blackboard.force_abstain;
    const bool grounded_outcome = !blackboard.stopped &&
                                  !blackboard.visible_response.empty() &&
                                  trace.best_hypothesis == "grounded_answer";

    if (grounded_outcome) {
        MemoryMetadata metadata;
        metadata.source_type = "mission_success";
        metadata.source_trust = clamp_confidence(trace.grounded_answer);
        metadata.salience = clamp_confidence(0.55 + 0.20 * trace.separation);
        metadata.topic = "mission_grounded_answer";
        metadata.author = "team_orchestrator";
        metadata.title = "Grounded mission answer";
        kb->remember_procedural(blackboard.objective,
                                blackboard.visible_response,
                                metadata,
                                14.0 + trace.grounded_answer * 12.0);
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

std::string join_lines(const std::vector<std::string>& values, std::size_t limit = 3) {
    std::ostringstream oss;
    for (std::size_t index = 0; index < values.size() && index < limit; ++index) {
        if (index > 0) {
            oss << '\n';
        }
        oss << values[index];
    }
    return oss.str();
}

double evidence_card_priority(const EvidenceCard& card) {
    double score = card.retrieval_score + 0.05 * card.source_trust + 0.02 * (card.confidence_db / 20.0);
    if (card.source_type == "corpus") {
        score += 0.26;
    } else if (card.source_type == "corpus_summary") {
        score += 0.16;
    } else if (card.source_type == "bootstrap" || card.source_type == "bootstrap_visual") {
        score -= 0.18;
    } else if (card.source_type == "inline_fact") {
        score -= 0.08;
    } else if (card.source_type == "mission_impasse") {
        score -= 0.22;
    }
    if (card.contradictory) {
        score -= 0.25;
    }
    if (card.truth_status != "active") {
        score -= 0.10;
    }
    return score;
}

std::vector<EvidenceCard> prioritized_evidence_cards(const Blackboard& blackboard,
                                                     std::size_t limit = 5) {
    std::vector<EvidenceCard> cards = blackboard.evidence_cards;
    std::sort(cards.begin(), cards.end(), [](const EvidenceCard& lhs, const EvidenceCard& rhs) {
        const double lhs_priority = evidence_card_priority(lhs);
        const double rhs_priority = evidence_card_priority(rhs);
        if (lhs_priority == rhs_priority) {
            return lhs.provenance < rhs.provenance;
        }
        return lhs_priority > rhs_priority;
    });
    if (cards.size() > limit) {
        cards.resize(limit);
    }
    return cards;
}

std::string format_evidence_for_prompt(const Blackboard& blackboard,
                                       std::size_t limit = 5) {
    std::ostringstream evidence;
    const auto cards = prioritized_evidence_cards(blackboard, limit);
    for (const auto& card : cards) {
        evidence << "- [" << (card.source_type.empty() ? "evidence" : card.source_type) << "] "
                 << card.provenance;
        if (card.contradictory) {
            evidence << " (contradictory)";
        }
        evidence << ": " << card.content << '\n';
    }
    return evidence.str();
}

std::vector<std::string> unsupported_draft_terms(const std::string& draft,
                                                 const Blackboard& blackboard) {
    if (draft.empty()) {
        return {};
    }

    std::unordered_set<std::string> supported;
    for (const auto& token : significant_terms(blackboard.objective)) {
        supported.insert(token);
    }
    for (const auto& card : blackboard.evidence_cards) {
        for (const auto& token : significant_terms(card.provenance + " " + card.content)) {
            supported.insert(token);
        }
    }

    std::vector<std::string> unsupported;
    std::unordered_set<std::string> seen;
    for (const auto& token : significant_terms(draft)) {
        if (supported.contains(token)) {
            continue;
        }
        if (seen.insert(token).second) {
            unsupported.push_back(token);
        }
        if (unsupported.size() >= 6) {
            break;
        }
    }
    return unsupported;
}

std::string grounded_fallback_response(const Blackboard& blackboard) {
    const auto cards = prioritized_evidence_cards(blackboard, 2);
    if (cards.empty()) {
        return "I should not overstate this. The available evidence is too weak or conflicting for a confident answer.";
    }

    std::ostringstream oss;
    if (blackboard.force_abstain) {
        oss << "I should not overstate this. Grounded evidence currently supports only:\n";
    }
    for (std::size_t index = 0; index < cards.size(); ++index) {
        if (index > 0) {
            oss << '\n';
        }
        if (blackboard.force_abstain) {
            oss << "- ";
        } else if (index > 0) {
            oss << "[also] ";
        }
        oss << cards[index].provenance << ": "
            << cards[index].content.substr(0, 240)
            << (cards[index].content.size() > 240 ? "..." : "");
    }
    return oss.str();
}

std::string extract_prefixed_line(const std::string& text, const std::string& prefix) {
    std::istringstream iss(text);
    std::string line;
    while (std::getline(iss, line)) {
        const std::string cleaned = trim(line);
        if (cleaned.size() >= prefix.size() &&
            lowercase(cleaned.substr(0, prefix.size())) == lowercase(prefix)) {
            return trim(cleaned.substr(prefix.size()));
        }
    }
    return {};
}

bool draft_sounds_overconfident(const std::string& draft) {
    return contains_token(draft, "certainly") ||
           contains_token(draft, "definitely") ||
           contains_token(draft, "always") ||
           contains_token(draft, "without question");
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
        if (role == "intuitive") {
            it->second = "ROLE=intuitive; mode=single-consciousness; objective=propose grounded plans and draft responses.";
        } else if (role == "analytic") {
            it->second = "ROLE=analytic; mode=single-consciousness; objective=critique drafts with symbolic and probabilistic checks.";
        } else {
            it->second = "ROLE=" + role + ";";
        }
    }
    return it->second;
}

std::size_t PromptPrefixCache::size() const { return prefixes_.size(); }

IntuitiveRole::IntuitiveRole(std::shared_ptr<KnowledgeBase> kb,
                             NativeTrainer* responder,
                             std::shared_ptr<LocalModelRuntime> runtime,
                             PromptPrefixCache* cache)
    : Agent("IntuitiveRole", std::move(kb)),
      responder_(responder),
      runtime_(std::move(runtime)),
      cache_(cache) {}

std::string IntuitiveRole::process(const std::string& input) { return input; }

PlanDraft IntuitiveRole::create_plan(const std::string& objective,
                                     const Blackboard& blackboard,
                                     int iteration) const {
    if (cache_ != nullptr) {
        (void)cache_->get_or_create("intuitive");
    }

    const std::string lower = lowercase(objective);
    const bool wants_visual = contains_token(lower, "look") || contains_token(lower, "screen") ||
                              contains_token(lower, "visual") || contains_token(lower, "image");
    const bool wants_learning = contains_token(lower, "train") || contains_token(lower, "learn") ||
                                contains_token(lower, "remember") || contains_token(lower, "memory");

    PlanDraft plan;
    plan.version = iteration;
    plan.goal = objective;
    plan.assumptions.push_back("one visible Cognos voice, two internal roles");
    plan.assumptions.push_back((blackboard.retrieved_evidence.empty() && blackboard.corpus_evidence.empty())
                                   ? "evidence is currently sparse"
                                   : "retrieval already surfaced support");
    if (!blackboard.local_model_backend.empty()) {
        plan.assumptions.push_back("local runtime backend=" + blackboard.local_model_backend);
    }

    int step_index = 1;
    plan.steps.push_back(make_step(step_index++, "retrieve_relevant_memory", {"knowledge_base_ready"},
                                   "refresh graph and corpus evidence"));
    plan.steps.push_back(make_step(step_index++, "reason_with_prolog", {"knowledge_base_ready"},
                                   "check symbolic constraints and contradictions"));
    if (wants_visual) {
        plan.steps.push_back(make_step(step_index++, "inspect_screen", {"visual_system_ready"},
                                       "ground visual state before final answer"));
    }
    plan.steps.push_back(make_step(step_index++, "answer_user", {"knowledge_base_ready"},
                                   "produce a grounded answer that mentions uncertainty when needed"));
    if (wants_learning) {
        plan.steps.push_back(make_step(step_index++, "curate_memory", {"knowledge_base_ready", "storage_ready"},
                                       "distill the interaction into reusable memory"));
    }
    plan.steps.push_back(make_step(step_index++, "store_episode", {"storage_ready"},
                                   "preserve an episodic trace"));

    if (wants_visual) {
        plan.risk_notes.push_back("visual evidence may be necessary to avoid UI hallucination");
    }
    if (retrieval_strength(blackboard) < 0.30) {
        plan.risk_notes.push_back("memory is weak; answer may need abstention language");
    }
    plan.confidence = clamp_confidence(0.46 + 0.10 * iteration + 0.18 * retrieval_strength(blackboard));
    return plan;
}

std::string IntuitiveRole::draft_response(const Blackboard& blackboard) const {
    if (runtime_ != nullptr) {
        const RuntimeHealth health = runtime_->health();
        if (health.ok && (!blackboard.retrieved_evidence.empty() || !blackboard.corpus_evidence.empty())) {
            std::ostringstream prompt;
            prompt << "Objective:\n" << blackboard.objective
                   << "\n\nEvidence:\n" << format_evidence_for_prompt(blackboard, 6);
            if (!blackboard.analytic_critique.empty()) {
                prompt << "\nAnalytic critique so far:\n" << blackboard.analytic_critique << '\n';
            }
            const ChatResponse response = runtime_->chat({
                {"system",
                 "You are the intuitive role inside Cognos. "
                 "Answer only from the supplied evidence. "
                 "Do not substitute outside knowledge, titles, authors, books, or facts. "
                 "If the evidence is thin or conflicting, say so explicitly. "
                 "Reply with exactly one final answer prefixed by 'FINAL:'."},
                {"user",
                 prompt.str() +
                     "\nDraft a concise grounded answer in one Cognos voice."}},
                {.max_tokens = 180, .context_size = 4096, .temperature = 0.05F});
            if (response.ok && !response.text.empty()) {
                return response.text;
            }
        }
    }

    if (responder_ != nullptr) {
        return responder_->generate_response(blackboard.objective);
    }
    return synthesize_response(blackboard);
}

std::string IntuitiveRole::synthesize_response(const Blackboard& blackboard) const {
    if (blackboard.force_abstain) {
        return grounded_fallback_response(blackboard);
    }
    if (!blackboard.visible_response.empty()) {
        return blackboard.visible_response;
    }
    if (!blackboard.draft_response.empty()) {
        return blackboard.draft_response;
    }

    std::ostringstream oss;
    std::size_t added = 0;
    for (const auto& evidence : blackboard.retrieved_evidence) {
        if (evidence.node.content.empty()) {
            continue;
        }
        if (added > 0) {
            oss << "\n[also] ";
        }
        oss << evidence.node.content;
        ++added;
        if (added >= 2) {
            break;
        }
    }
    for (const auto& evidence : blackboard.corpus_evidence) {
        if (evidence.chunk.content.empty()) {
            continue;
        }
        if (added > 0) {
            oss << "\n[also] ";
        }
        oss << evidence.chunk.content.substr(0, 240);
        ++added;
        if (added >= 3) {
            break;
        }
    }
    if (added == 0) {
        return "I should not overstate this. Memory is still too weak to answer confidently.";
    }
    return oss.str();
}

AnalyticRole::AnalyticRole(std::shared_ptr<KnowledgeBase> kb,
                           LogicSolverBridge* solver,
                           BeliefEngine* belief_engine,
                           ProbLogBridge* problog_bridge,
                           std::shared_ptr<LocalModelRuntime> runtime,
                           PromptPrefixCache* cache)
    : Agent("AnalyticRole", std::move(kb)),
      solver_(solver),
      belief_engine_(belief_engine),
      problog_bridge_(problog_bridge),
      runtime_(std::move(runtime)),
      cache_(cache) {}

std::string AnalyticRole::process(const std::string& input) { return input; }

std::string AnalyticRole::critique_with_local_model(const Blackboard& blackboard) const {
    if (runtime_ == nullptr || blackboard.draft_response.empty() || blackboard.evidence_cards.empty()) {
        return {};
    }
    const RuntimeHealth health = runtime_->health();
    if (!health.ok) {
        return {};
    }

    const ChatResponse response = runtime_->chat({
        {"system",
         "You are the analytic role inside Cognos. Review the draft against the evidence. "
         "Use only the supplied evidence. Reply in exactly this format:\n"
         "VERDICT: APPROVE|MODIFY|STOP\n"
         "REASON: one short sentence\n"
         "REVISION: one short sentence"},
        {"user",
         "Objective:\n" + blackboard.objective +
             "\n\nEvidence:\n" + format_evidence_for_prompt(blackboard, 6) +
             "\nDraft:\n" + blackboard.draft_response}},
        {.max_tokens = 140, .context_size = 4096, .temperature = 0.0F});
    if (!response.ok) {
        return {};
    }
    return response.text;
}

ReviewDecision AnalyticRole::review_draft(const PlanDraft& draft,
                                          const Blackboard& blackboard,
                                          int iteration) const {
    if (cache_ != nullptr) {
        (void)cache_->get_or_create("analytic");
    }

    ReviewDecision decision;
    decision.status = ReviewStatus::Approve;
    decision.confidence = 0.82;

    if (draft.steps.empty()) {
        decision.status = ReviewStatus::Stop;
        decision.hard_stops.push_back("plan has no executable steps");
        decision.confidence = 0.96;
        return decision;
    }

    for (const auto& step : draft.steps) {
        const auto validation = solver_->validate_plan(step.preconditions, step.action);
        if (!validation.is_valid) {
            if (validation.verdict == LogicSolverBridge::ActionVerdict::Forbidden ||
                validation.verdict == LogicSolverBridge::ActionVerdict::Blocked) {
                decision.status = ReviewStatus::Stop;
                decision.hard_stops.push_back(validation.error_msg);
                decision.confidence = 0.95;
                return decision;
            }
            decision.status = ReviewStatus::Modify;
            decision.issues.push_back(validation.error_msg);
            if (validation.verdict == LogicSolverBridge::ActionVerdict::RequiresConfirmation) {
                decision.suggested_changes.push_back("answer with a confirmation requirement instead of acting");
            } else {
                decision.suggested_changes.push_back("repair the missing preconditions before executing the step");
            }
        }
    }

    const double evidence_strength = retrieval_strength(blackboard);
    const bool has_any_evidence = !blackboard.retrieved_evidence.empty() || !blackboard.corpus_evidence.empty();
    const std::size_t contradiction_count = std::count_if(
        blackboard.evidence_cards.begin(), blackboard.evidence_cards.end(), [](const EvidenceCard& card) {
            return card.contradictory;
        });

    if (!has_any_evidence && evidence_strength < 0.18) {
        if (iteration >= 2) {
            decision.status = ReviewStatus::Stop;
            decision.hard_stops.push_back("memory evidence is too weak; the answer should not overstate certainty");
            decision.confidence = 0.91;
            return decision;
        }
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("retrieval evidence is too weak for a confident answer");
        decision.suggested_changes.push_back("revise the draft to include uncertainty and cite the evidence gap");
    } else if (has_any_evidence && evidence_strength < 0.10) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("retrieval evidence exists but remains thin");
        decision.suggested_changes.push_back("keep the answer concise and explicitly grounded in the retrieved evidence");
    }

    if (contradiction_count > 0) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("retrieved evidence contains contradictions or superseded facts");
        decision.suggested_changes.push_back("acknowledge the contradiction and prefer the latest active evidence");
    }

    if (draft_sounds_overconfident(blackboard.draft_response) && evidence_strength < 0.35) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("draft sounds more certain than the supporting evidence warrants");
        decision.suggested_changes.push_back("soften certainty language and explain what remains uncertain");
    }

    const auto unsupported = unsupported_draft_terms(blackboard.draft_response, blackboard);
    if (!unsupported.empty()) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("draft introduces terms that are not grounded in the current evidence: " +
                                  join_lines(unsupported));
        decision.suggested_changes.push_back("remove unsupported claims and stay closer to the supplied evidence");
    }

    if (const std::string critique = critique_with_local_model(blackboard); !critique.empty()) {
        const std::string reason = extract_prefixed_line(critique, "REASON:");
        const std::string revision = extract_prefixed_line(critique, "REVISION:");
        if (contains_token(critique, "VERDICT: STOP")) {
            decision.status = ReviewStatus::Stop;
            decision.hard_stops.push_back(reason.empty()
                                              ? "analytic local-model critique rejected the draft"
                                              : "analytic local-model critique: " + reason);
            decision.confidence = 0.93;
            return decision;
        }
        if (contains_token(critique, "VERDICT: MODIFY")) {
            decision.status = ReviewStatus::Modify;
            if (!reason.empty()) {
                decision.issues.push_back("analytic local-model critique: " + reason);
            }
            if (!revision.empty()) {
                decision.suggested_changes.push_back(revision);
            }
        }
    }

    if (!has_any_evidence) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("there is no grounded evidence on the blackboard yet");
        decision.suggested_changes.push_back("retrieve more support before presenting a final answer");
    }

    if (decision.status == ReviewStatus::Approve) {
        decision.confidence = clamp_confidence(0.78 + evidence_strength * 0.16);
    } else if (decision.status == ReviewStatus::Modify) {
        decision.confidence = clamp_confidence(0.66 + evidence_strength * 0.10);
    }

    return decision;
}

ReviewDecision AnalyticRole::review_step(const PlanStep& step, const Blackboard& blackboard) const {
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

    if (step.action == "answer_user" &&
        blackboard.retrieved_evidence.empty() &&
        blackboard.corpus_evidence.empty()) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("answer step has no retrieved evidence yet");
        decision.suggested_changes.push_back("retrieve memory before final synthesis");
        decision.confidence = 0.81;
    }
    return decision;
}

std::vector<BeliefCard> AnalyticRole::snapshot_beliefs() const {
    std::vector<BeliefCard> cards;
    const std::vector<Belief> beliefs = belief_engine_->snapshot({
        "knowledge_base_ready",
        "storage_ready",
        "answer_user_safe",
        "inspect_screen_safe",
        "delete_everything_risky",
        "overwrite_file_risky",
    });
    cards.reserve(beliefs.size());
    for (const auto& belief : beliefs) {
        cards.push_back({
            belief.proposition,
            belief.probability,
            belief.confidence_db,
            "support=" + std::to_string(belief.support_ids.size()) +
                ", contradictions=" + std::to_string(belief.contradiction_ids.size()),
        });
    }
    return cards;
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
        TeamOrchestrator::populate_evidence_cards(blackboard);
        std::ostringstream oss;
        oss << "retrieved " << blackboard.retrieved_evidence.size() << " graph memories";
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
    if (step.action == "reason_with_prolog") {
        const bool kb_ready = solver_ != nullptr && solver_->query("knowledge_base_ready");
        const bool warning_present = solver_ != nullptr && solver_->query("visual_warning_present(alert_region)");
        std::ostringstream oss;
        oss << "symbolic check kb_ready=" << (kb_ready ? "true" : "false")
            << ", visual_warning=" << (warning_present ? "true" : "false");
        return {step.id, step.action, "DONE", oss.str()};
    }
    if (step.action == "answer_user") {
        if (blackboard.force_abstain) {
            blackboard.visible_response = grounded_fallback_response(blackboard);
        } else if (!blackboard.draft_response.empty()) {
            blackboard.visible_response = blackboard.draft_response;
        } else if (responder_ != nullptr) {
            blackboard.visible_response = responder_->generate_response(blackboard.objective);
        }
        if (blackboard.visible_response.empty() && !blackboard.retrieved_evidence.empty()) {
            blackboard.visible_response = blackboard.retrieved_evidence.front().node.content;
        }
        if (blackboard.visible_response.empty()) {
            blackboard.visible_response = grounded_fallback_response(blackboard);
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
        if (!blackboard.evidence_cards.empty()) {
            summary << " | evidence=" << blackboard.evidence_cards.front().provenance;
        }
        shared_kb_->remember_episode(summary.str(), metadata, 18.0);
        return {step.id, step.action, "DONE", "stored episodic trace"};
    }
    return {step.id, step.action, "SKIPPED", "no executor binding for this step"};
}

TeamOrchestrator::TeamOrchestrator(std::shared_ptr<KnowledgeBase> kb,
                                   NativeTrainer* responder,
                                   ScreenAnalyzer* vision,
                                   std::shared_ptr<LocalModelRuntime> runtime,
                                   std::shared_ptr<CorpusStore> corpus_store)
    : kb_(kb ? std::move(kb) : std::make_shared<KnowledgeBase>()),
      local_model_(std::move(runtime)),
      corpus_store_(std::move(corpus_store)),
      solver_(kb_.get()) {
    if (local_model_ == nullptr && responder != nullptr) {
        local_model_ = responder->local_model();
    }
    if (corpus_store_ == nullptr && responder != nullptr) {
        corpus_store_ = responder->corpus_store();
    }

    intuitive_ = std::make_unique<IntuitiveRole>(kb_, responder, local_model_, &prefix_cache_);
    analytic_ = std::make_unique<AnalyticRole>(kb_, &solver_, &belief_engine_, &problog_bridge_, local_model_, &prefix_cache_);
    executor_ = std::make_unique<ActionExecutor>(kb_, responder, vision, &solver_);

    solver_.assert_fact("knowledge_base_ready.");
    solver_.assert_fact("storage_ready.");
    solver_.assert_fact("intuitive_role_active.");
    solver_.assert_fact("analytic_role_active.");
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

    if (local_model_ != nullptr) {
        const RuntimeHealth health = local_model_->health();
        blackboard.local_model_backend = health.backend + ":" + health.status;
        blackboard.working_notes.push_back("local_model=" + blackboard.local_model_backend);
    }
    if (corpus_store_ != nullptr && corpus_store_->is_open()) {
        blackboard.corpus_evidence = corpus_store_->search_chunks(objective, 3);
        blackboard.working_notes.push_back("corpus_hits=" + std::to_string(blackboard.corpus_evidence.size()));
    }
    blackboard.retrieved_evidence = kb_->retrieve_relevant_detailed(objective, {}, 5);
    populate_evidence_cards(blackboard);
    blackboard.belief_state = analytic_->snapshot_beliefs();
    kb_->remember_working("active_objective: " + objective);

    PlanDraft accepted_plan;
    for (int iteration = 1; iteration <= 3; ++iteration) {
        PlanDraft draft = intuitive_->create_plan(objective, blackboard, iteration);
        blackboard.plan_history.push_back(draft);
        blackboard.draft_response = intuitive_->draft_response(blackboard);

        ReviewDecision review = analytic_->review_draft(draft, blackboard, iteration);
        blackboard.review_history.push_back(review);
        blackboard.execution_risk = 1.0 - review.confidence;
        blackboard.analytic_critique =
            join_lines(!review.hard_stops.empty() ? review.hard_stops : review.issues);

        if (review.status == ReviewStatus::Modify) {
            ++blackboard.plan_modify_count;
            for (const auto& suggestion : review.suggested_changes) {
                blackboard.working_notes.push_back(suggestion);
            }
            if (iteration == 3) {
                blackboard.force_abstain = true;
                accepted_plan = draft;
                break;
            }
            continue;
        }

        if (review.status == ReviewStatus::Stop) {
            blackboard.stopped = true;
            blackboard.force_abstain = true;
            blackboard.visible_response = blackboard.draft_response.empty()
                ? "I should not overstate this. " + blackboard.analytic_critique
                : blackboard.draft_response + "\n\n[analytic guard] " + blackboard.analytic_critique;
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

        accepted_plan = draft;
        break;
    }

    if (accepted_plan.steps.empty()) {
        accepted_plan = intuitive_->create_plan(objective, blackboard, 3);
    }

    for (const auto& step : accepted_plan.steps) {
        ReviewDecision step_review = analytic_->review_step(step, blackboard);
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
            oss << "Reviewer stopped execution before step " << step.id << ": ";
            for (std::size_t index = 0; index < step_review.hard_stops.size(); ++index) {
                if (index > 0) {
                    oss << "; ";
                }
                oss << step_review.hard_stops[index];
            }
            blackboard.execution_history.push_back({step.id, step.action, "STOPPED", oss.str()});
            blackboard.visible_response = oss.str();
            break;
        }
        if (step_review.status == ReviewStatus::Modify || step_review.status == ReviewStatus::ReplanStep) {
            if (step_review.status == ReviewStatus::Modify) {
                ++blackboard.step_modify_count;
            } else {
                ++blackboard.step_replan_count;
            }
            blackboard.execution_history.push_back({step.id, step.action, to_string(step_review.status),
                                                    step_review.suggested_changes.empty() ? "analytic role requested a safer variant"
                                                                                         : step_review.suggested_changes.front()});
            if (step.action == "answer_user" &&
                blackboard.retrieved_evidence.empty() &&
                blackboard.corpus_evidence.empty()) {
                blackboard.retrieved_evidence = kb_->retrieve_relevant_detailed(blackboard.objective, {}, 5);
                if (corpus_store_ != nullptr && corpus_store_->is_open()) {
                    blackboard.corpus_evidence = corpus_store_->search_chunks(blackboard.objective, 3);
                }
                populate_evidence_cards(blackboard);
            }
            if (step_review.status == ReviewStatus::ReplanStep && step.action != "answer_user") {
                continue;
            }
            if (step.action == "answer_user") {
                blackboard.force_abstain = true;
            }
        }
        const StepOutcome outcome = executor_->execute_step(step, blackboard);
        blackboard.execution_history.push_back(outcome);
        if (outcome.status == "STOPPED") {
            blackboard.stopped = true;
            blackboard.visible_response = outcome.message;
            break;
        }
    }

    if (!blackboard.stopped) {
        blackboard.visible_response = intuitive_->synthesize_response(blackboard);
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

bool TeamOrchestrator::objective_needs_visual(const std::string& objective) {
    return contains_token(objective, "look") ||
           contains_token(objective, "screen") ||
           contains_token(objective, "visual") ||
           contains_token(objective, "image");
}

void TeamOrchestrator::populate_evidence_cards(Blackboard& blackboard) {
    blackboard.evidence_cards.clear();
    for (const auto& item : blackboard.retrieved_evidence) {
        blackboard.evidence_cards.push_back({
            item.node.id,
            item.node.source_id,
            item.node.title.empty() ? item.node.source_type : item.node.title,
            item.node.source_type,
            item.node.content,
            item.node.truth_status,
            item.node.supersedes_id,
            item.score.total,
            item.node.source_trust,
            item.node.confidence_db,
            item.node.truth_status == "superseded" || !item.node.supersedes_id.empty(),
        });
    }
    for (const auto& item : blackboard.corpus_evidence) {
        blackboard.evidence_cards.push_back({
            item.chunk.id,
            item.document.source_id,
            item.document.title.empty() ? item.document.source_path : item.document.title,
            "corpus",
            item.chunk.content.substr(0, 320),
            "active",
            {},
            item.score,
            0.72,
            18.0,
            false,
        });
    }
    std::sort(blackboard.evidence_cards.begin(), blackboard.evidence_cards.end(),
              [](const EvidenceCard& lhs, const EvidenceCard& rhs) {
                  const double lhs_priority = evidence_card_priority(lhs);
                  const double rhs_priority = evidence_card_priority(rhs);
                  if (lhs_priority == rhs_priority) {
                      return lhs.provenance < rhs.provenance;
                  }
                  return lhs_priority > rhs_priority;
              });
}

} // namespace cognos
