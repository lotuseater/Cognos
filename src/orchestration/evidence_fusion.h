#pragma once

#include <cstddef>
#include <string>
#include <vector>

namespace cognos {

enum class FusionVerdict {
    DeliverGroundedAnswer,
    ReplanBeforeAnswer,
    StopOrAbstain
};

struct SensorReading {
    std::string channel;
    std::string hypothesis;
    double value = 0.0;
    double uncertainty = 0.5;
    std::string provenance;
    std::string rationale;
};

struct FusedEstimate {
    double value = 0.0;
    double uncertainty = 0.5;
};

struct FusionState {
    FusedEstimate grounded_answer{0.45, 0.45};
    FusedEstimate needs_replan{0.25, 0.50};
    FusedEstimate stop_or_abstain{0.15, 0.55};
    FusedEstimate command_help_certainty{0.20, 0.55};
};

struct FusionTrace {
    FusionState state;
    // Preserve the original observations for diagnostics, including rejected ones.
    std::vector<SensorReading> readings;
    FusionVerdict verdict = FusionVerdict::ReplanBeforeAnswer;
    std::string best_hypothesis;
    double separation = 0.0;
    std::string final_recommendation;
    std::string rationale_summary;
    std::size_t accepted_readings = 0;
    std::size_t duplicate_readings = 0;
    std::size_t rejected_readings = 0;
};

class EvidenceFusionEngine {
public:
    // With no usable observations, keep the priors and request replanning without
    // naming a best hypothesis: prior ranking alone is not observed evidence.
    [[nodiscard]] FusionTrace fuse(const std::vector<SensorReading>& readings) const;
};

[[nodiscard]] std::string to_string(FusionVerdict verdict);

} // namespace cognos
