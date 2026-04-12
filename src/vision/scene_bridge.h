#pragma once

#include "logic/problog_bridge.h"
#include "memory/knowledge_base.h"
#include "vision/vision_backend.h"

#include <string>
#include <vector>

namespace cognos {

struct SceneFact {
    std::string predicate;
    std::string text;
    double confidence = 0.0;
};

struct AffordanceAssessment {
    bool visual_grounding_ready = false;
    bool ocr_coverage_weak = false;
    bool affordance_conflict = false;
    bool action_blocked_by_visual_evidence = false;
    bool warning_present = false;
    bool primary_action_visible = false;
    bool disabled_present = false;
    double readiness_probability = 0.0;
    double risk_probability = 0.0;
    std::vector<std::string> notes;
};

class SceneFactEmitter {
public:
    [[nodiscard]] std::vector<SceneFact> emit(const VisualScene& scene) const;
    [[nodiscard]] std::vector<std::string> emit_prolog_facts(const VisualScene& scene) const;
};

class SceneBeliefProjector {
public:
    [[nodiscard]] int project(const std::vector<SceneFact>& scene_facts,
                              KnowledgeBase& kb,
                              const MemoryMetadata& metadata) const;
};

class AffordanceGate {
public:
    [[nodiscard]] AffordanceAssessment assess(const VisualScene& scene) const;
    [[nodiscard]] ProbLogVisualAssessment probabilistic_assessment(
        const VisualScene& scene,
        const ProbLogBridge* bridge) const;
};

} // namespace cognos
