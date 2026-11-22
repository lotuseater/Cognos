#include "orchestration/evidence_fusion.h"

#include <cmath>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {

using cognos::EvidenceFusionEngine;
using cognos::FusedEstimate;
using cognos::FusionState;
using cognos::FusionVerdict;
using cognos::SensorReading;

void expect(bool condition, const std::string& message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

void expect_near(double actual, double expected, const std::string& message) {
    expect(std::isfinite(actual) && std::abs(actual - expected) < 1e-12,
           message + ": expected " + std::to_string(expected) +
               ", got " + std::to_string(actual));
}

void expect_same_estimate(const FusedEstimate& actual, const FusedEstimate& expected) {
    expect_near(actual.value, expected.value, "estimate value changed");
    expect_near(actual.uncertainty, expected.uncertainty, "estimate uncertainty changed");
}

void expect_same_state(const FusionState& actual, const FusionState& expected) {
    expect_same_estimate(actual.grounded_answer, expected.grounded_answer);
    expect_same_estimate(actual.needs_replan, expected.needs_replan);
    expect_same_estimate(actual.stop_or_abstain, expected.stop_or_abstain);
    expect_same_estimate(actual.command_help_certainty, expected.command_help_certainty);
}

SensorReading observation(std::string provenance = "document:a") {
    return {"retrieval", "grounded_answer", 0.9, 0.2,
            std::move(provenance), "retrieved evidence"};
}

void test_empty_input_requires_replanning() {
    const auto result = EvidenceFusionEngine().fuse({});
    expect_same_state(result.state, FusionState{});
    expect(result.verdict == FusionVerdict::ReplanBeforeAnswer &&
               result.final_recommendation == "replan_before_answer",
           "prior ranking alone must not authorize a grounded answer");
    expect(result.best_hypothesis.empty() && result.separation == 0.0,
           "empty evidence must not report an observed winner or separation");
    expect(result.readings.empty() && result.accepted_readings == 0 &&
               result.duplicate_readings == 0 && result.rejected_readings == 0,
           "empty input should have zero reading diagnostics");
    expect(result.rationale_summary.find("no usable evidence") != std::string::npos,
           "the no-evidence policy should be explicit in the trace");
}

void test_only_invalid_inputs_require_replanning() {
    auto unknown = observation();
    unknown.hypothesis = "unknown_hypothesis";
    auto not_finite = observation();
    not_finite.value = std::numeric_limits<double>::quiet_NaN();
    auto zero_uncertainty = observation();
    zero_uncertainty.uncertainty = 0.0;
    const auto result = EvidenceFusionEngine().fuse({unknown, not_finite, zero_uncertainty});
    expect_same_state(result.state, FusionState{});
    expect(result.verdict == FusionVerdict::ReplanBeforeAnswer &&
               result.final_recommendation == "replan_before_answer",
           "rejecting all observations must require replanning");
    expect(result.best_hypothesis.empty() && result.separation == 0.0,
           "rejected input must not create a fictitious best hypothesis");
    expect(result.accepted_readings == 0 && result.duplicate_readings == 0 &&
               result.rejected_readings == 3,
           "all malformed observations should be counted as rejected");
    expect(result.readings.size() == 3 && std::isnan(result.readings[1].value) &&
               result.readings[2].uncertainty == 0.0,
           "the all-rejected guard must preserve the original trace");
    expect(result.rationale_summary.find("no usable evidence") != std::string::npos &&
               result.rationale_summary.find("rejected=3") != std::string::npos,
           "the all-rejected rationale should report the missing evidence and rejection count");
}

void test_repeated_observation_is_idempotent() {
    const EvidenceFusionEngine engine;
    const auto single = engine.fuse({observation()});
    std::vector<SensorReading> repeated(100, observation());
    repeated.back().rationale = "same observation, different explanatory text";
    const auto result = engine.fuse(repeated);
    expect_same_state(result.state, single.state);
    expect(result.verdict == single.verdict, "duplicates must not change the verdict");
    expect(result.accepted_readings == 1 && result.duplicate_readings == 99 &&
               result.rejected_readings == 0,
           "duplicate diagnostics should describe the applied updates");
    expect(result.readings.size() == repeated.size() &&
               result.readings.back().rationale == repeated.back().rationale,
           "the original observations must remain in the trace");
}

void test_distinct_sources_accumulate() {
    const auto result = EvidenceFusionEngine().fuse(
        {observation("document:a"), observation("document:b")});
    // Exact scalar-update oracle: prior (9/20, 9/20), two observations (9/10, 1/5).
    expect_near(result.state.grounded_answer.value, 9.0 / 11.0,
                "distinct sources should both contribute");
    expect_near(result.state.grounded_answer.uncertainty, 9.0 / 110.0,
                "distinct sources should reduce uncertainty");
    expect(result.accepted_readings == 2 && result.duplicate_readings == 0,
           "equal observations from distinct sources must not be deduplicated");
}

void test_anonymous_observations_remain_distinct() {
    const auto result = EvidenceFusionEngine().fuse({observation(""), observation("")});
    expect_near(result.state.grounded_answer.value, 9.0 / 11.0,
                "anonymous observations have no source identity for deduplication");
    expect(result.accepted_readings == 2 && result.duplicate_readings == 0,
           "an empty provenance must not merge observations");
}

void test_source_label_does_not_merge_distinct_signals() {
    const auto base = observation();
    auto another_channel = base;
    another_channel.channel = "ocr";
    auto another_value = base;
    another_value.value = 0.7;
    auto another_uncertainty = base;
    another_uncertainty.uncertainty = 0.3;
    auto another_hypothesis = base;
    another_hypothesis.hypothesis = "needs_replan";
    const auto result = EvidenceFusionEngine().fuse(
        {base, another_channel, another_value, another_uncertainty, another_hypothesis});
    expect(result.accepted_readings == 5 && result.duplicate_readings == 0,
           "a shared source label must not collapse distinct channels, hypotheses, or measurements");
    expect(result.state.needs_replan.value > FusionState{}.needs_replan.value,
           "the distinct hypothesis must receive its own update");
}

void test_normalized_duplicates_preserve_raw_trace() {
    auto outside_bounds = observation();
    outside_bounds.value = 1.2;
    outside_bounds.uncertainty = 0.001;
    auto already_normalized = outside_bounds;
    already_normalized.value = 0.99;
    already_normalized.uncertainty = 0.05;
    const auto result = EvidenceFusionEngine().fuse({outside_bounds, already_normalized});
    expect_near(result.state.grounded_answer.value, 0.936, "finite clamping behavior changed");
    expect_near(result.state.grounded_answer.uncertainty, 0.05, "uncertainty floor changed");
    expect(result.accepted_readings == 1 && result.duplicate_readings == 1,
           "equivalent normalized observations should update once");
    expect(result.readings.front().value == 1.2 &&
               result.readings.front().uncertainty == 0.001 &&
               result.readings.back().value == 0.99,
           "normalization must not mutate the raw trace");
}

void test_invalid_observations_do_not_change_valid_evidence() {
    const auto valid = observation();
    std::vector<SensorReading> inputs{valid};
    const double nan = std::numeric_limits<double>::quiet_NaN();
    const double infinity = std::numeric_limits<double>::infinity();
    for (const double value : {nan, infinity, -infinity}) {
        auto invalid = valid;
        invalid.value = value;
        inputs.push_back(invalid);
    }
    for (const double uncertainty : {nan, infinity, -infinity, 0.0, -0.2}) {
        auto invalid = valid;
        invalid.uncertainty = uncertainty;
        inputs.push_back(invalid);
    }
    auto unknown = valid;
    unknown.hypothesis = "unknown_hypothesis";
    inputs.push_back(unknown);

    const EvidenceFusionEngine engine;
    const auto baseline = engine.fuse({valid});
    const auto result = engine.fuse(inputs);
    expect_same_state(result.state, baseline.state);
    expect(result.verdict == baseline.verdict, "invalid inputs must not alter a valid verdict");
    expect(result.accepted_readings == 1 && result.duplicate_readings == 0 &&
               result.rejected_readings == 9,
           "invalid inputs should be rejected before duplicate detection");
    expect(result.readings.size() == inputs.size() &&
               std::isnan(result.readings[1].value) &&
               result.readings[2].value == infinity &&
               result.readings.back().hypothesis == unknown.hypothesis,
           "raw rejected observations must remain available for diagnostics");
}

void test_unknown_hypothesis_is_not_stop_evidence() {
    auto unknown = observation();
    unknown.hypothesis = "grounded_anwser";
    const auto result = EvidenceFusionEngine().fuse({unknown});
    expect_same_state(result.state, FusionState{});
    expect(result.accepted_readings == 0 && result.rejected_readings == 1,
           "a misspelled hypothesis must be rejected, not mapped to stop_or_abstain");

    auto stop = observation();
    stop.hypothesis = "stop_or_abstain";
    const auto valid_stop = EvidenceFusionEngine().fuse({stop});
    expect(valid_stop.accepted_readings == 1 &&
               valid_stop.state.stop_or_abstain.value > FusionState{}.stop_or_abstain.value,
           "the explicit stop hypothesis must remain supported");
}

void test_first_occurrence_order_is_preserved() {
    auto high = observation("source:a");
    high.uncertainty = 0.05;
    auto low = observation("source:b");
    low.value = 0.1;
    low.uncertainty = 0.05;
    const EvidenceFusionEngine engine;
    const auto forward = engine.fuse({high, low});
    const auto repeated = engine.fuse({high, low, low, high});
    const auto reverse = engine.fuse({low, high});
    expect_near(forward.state.grounded_answer.value, 191.0 / 400.0,
                "existing forward-order behavior must be retained");
    expect_near(reverse.state.grounded_answer.value, 207.0 / 400.0,
                "distinct observations must not be sorted during deduplication");
    expect_same_state(repeated.state, forward.state);
    expect(repeated.accepted_readings == 2 && repeated.duplicate_readings == 2,
           "only first occurrences should reach the update");
}

} // namespace

int main() {
    try {
        test_empty_input_requires_replanning();
        test_only_invalid_inputs_require_replanning();
        test_repeated_observation_is_idempotent();
        test_distinct_sources_accumulate();
        test_anonymous_observations_remain_distinct();
        test_source_label_does_not_merge_distinct_signals();
        test_normalized_duplicates_preserve_raw_trace();
        test_invalid_observations_do_not_change_valid_evidence();
        test_unknown_hypothesis_is_not_stop_evidence();
        test_first_occurrence_order_is_preserved();
        std::cout << "Evidence fusion: 10 regression tests passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "Evidence fusion regression failed: " << error.what() << '\n';
        return 1;
    }
}
