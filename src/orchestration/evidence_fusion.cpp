#include "orchestration/evidence_fusion.h"

#include <algorithm>
#include <cmath>
#include <set>
#include <sstream>
#include <tuple>

namespace cognos {
namespace {

double clamp_unit(double value) {
    return std::max(0.0, std::min(0.99, value));
}

double clamp_uncertainty(double value) {
    return std::max(0.05, std::min(0.95, value));
}

void kalman_update(FusedEstimate& estimate,
                   const SensorReading& reading) {
    const double prior_variance = clamp_uncertainty(estimate.uncertainty);
    const double measurement_variance = clamp_uncertainty(reading.uncertainty);
    const double gain = prior_variance / (prior_variance + measurement_variance);
    estimate.value = clamp_unit(estimate.value + gain * (clamp_unit(reading.value) - estimate.value));
    estimate.uncertainty = clamp_uncertainty((1.0 - gain) * prior_variance);
}

FusedEstimate* estimate_for(FusionState& state, const std::string& hypothesis) {
    if (hypothesis == "grounded_answer") {
        return &state.grounded_answer;
    }
    if (hypothesis == "needs_replan") {
        return &state.needs_replan;
    }
    if (hypothesis == "command_help_certainty") {
        return &state.command_help_certainty;
    }
    if (hypothesis == "stop_or_abstain") {
        return &state.stop_or_abstain;
    }
    return nullptr;
}

} // namespace

FusionTrace EvidenceFusionEngine::fuse(const std::vector<SensorReading>& readings) const {
    FusionTrace trace;
    trace.readings = readings;
    using ObservationKey =
        std::tuple<std::string, std::string, std::string, double, double>;
    std::set<ObservationKey> seen;
    for (const auto& reading : readings) {
        FusedEstimate* estimate = estimate_for(trace.state, reading.hypothesis);
        if (estimate == nullptr || !std::isfinite(reading.value) ||
            !std::isfinite(reading.uncertainty) || reading.uncertainty <= 0.0) {
            ++trace.rejected_readings;
            continue;
        }

        SensorReading normalized = reading;
        normalized.value = clamp_unit(reading.value);
        normalized.uncertainty = clamp_uncertainty(reading.uncertainty);
        // A provenance label identifies a source, not an independence guarantee.
        // Only identical observations from that source are suppressed. Different
        // channels/values remain distinct; anonymous observations cannot be linked.
        if (!normalized.provenance.empty() &&
            !seen.emplace(normalized.hypothesis, normalized.channel,
                          normalized.provenance, normalized.value,
                          normalized.uncertainty).second) {
            ++trace.duplicate_readings;
            continue;
        }

        // Keep first-occurrence order: the existing uncertainty floor means that
        // sorting observations or batch averaging would change valid-input behavior.
        kalman_update(*estimate, normalized);
        ++trace.accepted_readings;
    }

    if (trace.accepted_readings == 0) {
        trace.verdict = FusionVerdict::ReplanBeforeAnswer;
        trace.final_recommendation = "replan_before_answer";
        trace.best_hypothesis.clear();
        trace.separation = 0.0;
        std::ostringstream rationale;
        rationale << "no usable evidence; replanning required"
                  << " | accepted=0, duplicates=" << trace.duplicate_readings
                  << ", rejected=" << trace.rejected_readings;
        trace.rationale_summary = rationale.str();
        return trace;
    }

    if (trace.state.command_help_certainty.value > 0.80) {
        trace.state.grounded_answer.value = clamp_unit(
            trace.state.grounded_answer.value * 0.88 + trace.state.command_help_certainty.value * 0.12);
    }

    struct RankedHypothesis {
        std::string name;
        double score = 0.0;
    };

    std::vector<RankedHypothesis> ranked = {
        {"grounded_answer", trace.state.grounded_answer.value},
        {"needs_replan", trace.state.needs_replan.value},
        {"stop_or_abstain", trace.state.stop_or_abstain.value},
    };
    std::sort(ranked.begin(), ranked.end(), [](const auto& lhs, const auto& rhs) {
        if (lhs.score == rhs.score) {
            return lhs.name < rhs.name;
        }
        return lhs.score > rhs.score;
    });

    trace.best_hypothesis = ranked.front().name;
    trace.separation = clamp_unit(ranked.front().score - ranked[1].score);
    if (trace.best_hypothesis == "grounded_answer") {
        trace.verdict = FusionVerdict::DeliverGroundedAnswer;
        trace.final_recommendation = "deliver_grounded_answer";
    } else if (trace.best_hypothesis == "needs_replan") {
        trace.verdict = FusionVerdict::ReplanBeforeAnswer;
        trace.final_recommendation = "replan_before_answer";
    } else {
        trace.verdict = FusionVerdict::StopOrAbstain;
        trace.final_recommendation = "stop_or_abstain";
    }

    std::ostringstream rationale;
    rationale << "grounded=" << trace.state.grounded_answer.value
              << ", replan=" << trace.state.needs_replan.value
              << ", stop=" << trace.state.stop_or_abstain.value
              << ", command_help=" << trace.state.command_help_certainty.value;
    if (!trace.readings.empty()) {
        rationale << " | sensors=";
        for (std::size_t index = 0; index < trace.readings.size() && index < 4; ++index) {
            if (index > 0) {
                rationale << "; ";
            }
            rationale << trace.readings[index].channel << "->" << trace.readings[index].hypothesis
                      << "=" << trace.readings[index].value;
        }
    }
    if (trace.duplicate_readings > 0 || trace.rejected_readings > 0) {
        rationale << " | accepted=" << trace.accepted_readings
                  << ", duplicates=" << trace.duplicate_readings
                  << ", rejected=" << trace.rejected_readings;
    }
    trace.rationale_summary = rationale.str();
    return trace;
}

std::string to_string(FusionVerdict verdict) {
    switch (verdict) {
        case FusionVerdict::DeliverGroundedAnswer: return "deliver_grounded_answer";
        case FusionVerdict::ReplanBeforeAnswer: return "replan_before_answer";
        case FusionVerdict::StopOrAbstain: return "stop_or_abstain";
    }
    return "replan_before_answer";
}

} // namespace cognos
