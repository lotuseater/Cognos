#include "vision/scene_bridge.h"

#include "common/text_utils.h"

#include <algorithm>
#include <sstream>
#include <unordered_set>

namespace cognos {
namespace {

double clamp_confidence(double value) {
    return std::max(0.01, std::min(0.99, value));
}

std::string normalize_scene_predicate(const std::string& predicate) {
    const std::string cleaned = strip_full_stop(trim(predicate));
    if (cleaned.empty()) {
        return {};
    }
    if (cleaned.find('(') != std::string::npos && cleaned.find(')') != std::string::npos) {
        return cleaned;
    }
    return sanitize_atom(cleaned);
}

std::string fact_sentence(std::string subject,
                          std::string predicate,
                          std::string object = {}) {
    std::ostringstream out;
    out << subject << ' ' << predicate;
    if (!object.empty()) {
        out << ' ' << object;
    }
    return out.str();
}

} // namespace

std::vector<SceneFact> SceneFactEmitter::emit(const VisualScene& scene) const {
    std::vector<SceneFact> facts;
    std::unordered_set<std::string> seen_predicates;
    auto append_fact = [&](SceneFact fact) {
        if (fact.predicate.empty() || !seen_predicates.insert(fact.predicate).second) {
            return;
        }
        facts.push_back(std::move(fact));
    };

    for (const auto& object : scene.objects) {
        append_fact({"visible(" + object.id + ")",
                     "Visual object " + object.id + " is visible.",
                     clamp_confidence(object.confidence)});
        append_fact({"instance_of(" + object.id + "," + sanitize_atom(object.label) + ")",
                     fact_sentence(object.id, "is a", object.label) + ".",
                     clamp_confidence(object.confidence)});
        if (const auto role_it = object.attributes.find("role"); role_it != object.attributes.end()) {
            append_fact({sanitize_atom(role_it->second) + "(" + object.id + ")",
                         fact_sentence(object.id, "has role", role_it->second) + ".",
                         clamp_confidence(object.confidence)});
        }
    }

    for (const auto& relation : scene.relations) {
        const std::string rhs = relation.object_id.empty() ? relation.region_id : relation.object_id;
        if (rhs.empty()) {
            continue;
        }
        append_fact({sanitize_atom(relation.predicate) + "(" + relation.subject_id + "," + rhs + ")",
                     fact_sentence(relation.subject_id, relation.predicate, rhs) + ".",
                     clamp_confidence(relation.confidence)});
    }

    for (const auto& block : scene.text_blocks) {
        const std::string text_atom = sanitize_atom(block.text);
        append_fact({"visible_text(" + text_atom + ")",
                     "Visible screen text includes \"" + block.text + "\".",
                     clamp_confidence(block.confidence)});
    }

    for (const auto& affordance : scene.affordances) {
        if (affordance.clickable) {
            append_fact({"clickable(" + affordance.target_id + ")",
                         fact_sentence(affordance.target_id, "is clickable") + ".",
                         clamp_confidence(affordance.confidence)});
        }
        if (affordance.editable) {
            append_fact({"editable(" + affordance.target_id + ")",
                         fact_sentence(affordance.target_id, "is editable") + ".",
                         clamp_confidence(affordance.confidence)});
        }
        if (affordance.warning) {
            append_fact({"warning_present(" + affordance.target_id + ")",
                         fact_sentence(affordance.target_id, "has warning state") + ".",
                         clamp_confidence(affordance.confidence)});
        }
        if (affordance.primary_action) {
            append_fact({"primary_action(" + affordance.target_id + ")",
                         fact_sentence(affordance.target_id, "is the primary action") + ".",
                         clamp_confidence(affordance.confidence)});
        }
        if (affordance.disabled) {
            append_fact({"disabled(" + affordance.target_id + ")",
                         fact_sentence(affordance.target_id, "is disabled") + ".",
                         clamp_confidence(affordance.confidence)});
        }
        if (affordance.selected) {
            append_fact({"selected(" + affordance.target_id + ")",
                         fact_sentence(affordance.target_id, "is selected") + ".",
                         clamp_confidence(affordance.confidence)});
        }
    }

    for (const auto& fact : scene.facts) {
        append_fact({normalize_scene_predicate(fact.predicate),
                     fact.text,
                     clamp_confidence(fact.confidence)});
    }
    return facts;
}

std::vector<std::string> SceneFactEmitter::emit_prolog_facts(const VisualScene& scene) const {
    std::vector<std::string> prolog_facts;
    for (const auto& fact : emit(scene)) {
        if (!fact.predicate.empty()) {
            prolog_facts.push_back(fact.predicate);
        }
    }
    return prolog_facts;
}

int SceneBeliefProjector::project(const std::vector<SceneFact>& scene_facts,
                                  KnowledgeBase& kb,
                                  const MemoryMetadata& metadata) const {
    int committed = 0;
    for (const auto& fact : scene_facts) {
        if (kb.assert_structured_fact(fact.predicate,
                                      fact.text,
                                      MemoryKind::Visual,
                                      metadata,
                                      {},
                                      20.0 + fact.confidence * 6.0)) {
            ++committed;
        }
    }
    return committed;
}

AffordanceAssessment AffordanceGate::assess(const VisualScene& scene) const {
    AffordanceAssessment assessment;
    assessment.visual_grounding_ready = !scene.objects.empty() || !scene.facts.empty();
    assessment.ocr_coverage_weak = !scene.text_blocks.empty() && scene.ocr_coverage < 0.015;

    for (const auto& affordance : scene.affordances) {
        assessment.warning_present = assessment.warning_present || affordance.warning;
        assessment.primary_action_visible = assessment.primary_action_visible || affordance.primary_action;
        assessment.disabled_present = assessment.disabled_present || affordance.disabled;
    }

    assessment.affordance_conflict =
        assessment.warning_present && assessment.primary_action_visible;
    assessment.action_blocked_by_visual_evidence =
        assessment.warning_present || assessment.disabled_present;
    assessment.readiness_probability = clamp_confidence(
        0.20 +
        (assessment.visual_grounding_ready ? 0.28 : 0.0) +
        (assessment.primary_action_visible ? 0.26 : 0.0) +
        (!assessment.ocr_coverage_weak ? 0.12 : -0.08) +
        (assessment.action_blocked_by_visual_evidence ? -0.24 : 0.0));
    assessment.risk_probability = clamp_confidence(
        0.08 +
        (assessment.warning_present ? 0.42 : 0.0) +
        (assessment.disabled_present ? 0.34 : 0.0) +
        (assessment.affordance_conflict ? 0.10 : 0.0));

    if (assessment.visual_grounding_ready) {
        assessment.notes.push_back("visual_grounding_ready");
    }
    if (assessment.ocr_coverage_weak) {
        assessment.notes.push_back("ocr_coverage_weak");
    }
    if (assessment.affordance_conflict) {
        assessment.notes.push_back("affordance_conflict");
    }
    if (assessment.action_blocked_by_visual_evidence) {
        assessment.notes.push_back("action_blocked_by_visual_evidence");
    }
    return assessment;
}

ProbLogVisualAssessment AffordanceGate::probabilistic_assessment(
    const VisualScene& scene,
    const ProbLogBridge* bridge) const {
    const AffordanceAssessment assessment = assess(scene);
    if (bridge == nullptr) {
        return {};
    }
    return bridge->assess_visual_scene(assessment.warning_present,
                                       assessment.primary_action_visible,
                                       assessment.disabled_present,
                                       scene.ocr_coverage);
}

} // namespace cognos
