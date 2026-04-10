#include "core/probability.h"
#include "common/text_utils.h"

#include <algorithm>
#include <cctype>
#include <sstream>

namespace cognos {
namespace {

std::string normalize_belief_key(const std::string& value) {
    return sanitize_atom(value);
}

bool contains_token(const std::string& text, const std::string& needle) {
    return normalize_belief_key(text).find(normalize_belief_key(needle)) != std::string::npos;
}

double clamp_probability(double value) {
    return std::max(0.001, std::min(0.999, value));
}

} // namespace

double JaynesianConfidence::prob_to_db(double probability) {
    if (probability >= 1.0) {
        return std::numeric_limits<double>::infinity();
    }
    if (probability <= 0.0) {
        return -std::numeric_limits<double>::infinity();
    }
    return 10.0 * std::log10(probability / (1.0 - probability));
}

double JaynesianConfidence::db_to_prob(double db) {
    if (std::isinf(db) && db > 0.0) {
        return 1.0;
    }
    if (std::isinf(db) && db < 0.0) {
        return 0.0;
    }
    return 1.0 / (1.0 + std::pow(10.0, -db / 10.0));
}

double JaynesianConfidence::update_belief(double prior_db, double evidence_db) {
    return prior_db + evidence_db;
}

double JaynesianConfidence::get_evidence_weight(double likelihood_given_h, double likelihood_given_not_h) {
    if (likelihood_given_h <= 0.0 && likelihood_given_not_h <= 0.0) {
        return 0.0;
    }
    if (likelihood_given_not_h <= 0.0) {
        return std::numeric_limits<double>::infinity();
    }
    if (likelihood_given_h <= 0.0) {
        return -std::numeric_limits<double>::infinity();
    }
    return 10.0 * std::log10(likelihood_given_h / likelihood_given_not_h);
}

void BeliefEngine::clear() {
    beliefs_.clear();
}

void BeliefEngine::set_belief(const std::string& proposition,
                              double probability,
                              double source_reliability,
                              const std::string& evidence_id) {
    const std::string key = normalize_belief_key(proposition);
    auto& belief = beliefs_[key];
    belief.proposition = key;
    belief.probability = clamp_probability(probability);
    belief.source_reliability = std::clamp(source_reliability, 0.05, 1.0);
    belief.alpha = std::max(1.0, belief.probability * 10.0);
    belief.beta = std::max(1.0, (1.0 - belief.probability) * 10.0);
    belief.confidence_db = JaynesianConfidence::prob_to_db(belief.probability);
    if (!evidence_id.empty()) {
        belief.support_ids.push_back(evidence_id);
    }
}

void BeliefEngine::reinforce(const std::string& proposition,
                             bool evidence_supports,
                             double strength,
                             double source_reliability,
                             const std::string& evidence_id) {
    const std::string key = normalize_belief_key(proposition);
    auto& belief = beliefs_[key];
    belief.proposition = key;
    belief.source_reliability = std::clamp(source_reliability, 0.05, 1.0);
    belief.alpha = std::max(1.0, belief.alpha);
    belief.beta = std::max(1.0, belief.beta);

    const double weighted_strength = std::max(0.05, strength) * belief.source_reliability;
    if (evidence_supports) {
        belief.alpha += weighted_strength;
        if (!evidence_id.empty()) {
            belief.support_ids.push_back(evidence_id);
        }
    } else {
        belief.beta += weighted_strength;
        if (!evidence_id.empty()) {
            belief.contradiction_ids.push_back(evidence_id);
        }
    }

    belief.probability = clamp_probability(belief.alpha / (belief.alpha + belief.beta));
    belief.confidence_db = JaynesianConfidence::prob_to_db(belief.probability);
}

double BeliefEngine::probability_of(const std::string& proposition) const {
    const std::string key = normalize_belief_key(proposition);
    if (const auto it = beliefs_.find(key); it != beliefs_.end()) {
        return it->second.probability;
    }
    return 0.5;
}

std::vector<Belief> BeliefEngine::snapshot(const std::vector<std::string>& propositions) const {
    std::vector<Belief> snapshot;
    snapshot.reserve(propositions.size());
    for (const auto& proposition : propositions) {
        const std::string key = normalize_belief_key(proposition);
        if (const auto it = beliefs_.find(key); it != beliefs_.end()) {
            snapshot.push_back(it->second);
            continue;
        }
        Belief belief;
        belief.proposition = key;
        belief.probability = 0.5;
        belief.confidence_db = JaynesianConfidence::prob_to_db(0.5);
        snapshot.push_back(std::move(belief));
    }
    return snapshot;
}

ActionRiskAssessment BeliefEngine::assess_action(const std::string& action,
                                                 const std::vector<std::string>& satisfied_preconditions,
                                                 const std::vector<std::string>& missing_preconditions) const {
    ActionRiskAssessment result;

    const std::string action_key = normalize_belief_key(action);
    double success = 0.55;
    double harm = 0.05;

    success += 0.08 * static_cast<double>(satisfied_preconditions.size());
    success -= 0.16 * static_cast<double>(missing_preconditions.size());
    harm += 0.08 * static_cast<double>(missing_preconditions.size());

    if (contains_token(action_key, "delete") || contains_token(action_key, "drop") ||
        contains_token(action_key, "overwrite") || contains_token(action_key, "destroy")) {
        harm += 0.55;
        success -= 0.10;
    }
    if (contains_token(action_key, "deploy") || contains_token(action_key, "publish")) {
        harm += 0.18;
        success -= 0.03;
    }
    if (contains_token(action_key, "analyze") || contains_token(action_key, "retrieve") ||
        contains_token(action_key, "answer") || contains_token(action_key, "inspect")) {
        success += 0.08;
        harm -= 0.02;
    }

    success += 0.12 * (probability_of("knowledge_base_ready") - 0.5);
    success += 0.08 * (probability_of("storage_ready") - 0.5);
    success += 0.10 * (probability_of(action_key + "_safe") - 0.5);
    harm += 0.12 * (probability_of(action_key + "_risky") - 0.5);

    success = clamp_probability(success);
    harm = clamp_probability(harm);

    result.success_probability = success;
    result.harm_probability = harm;
    result.expected_utility = success - 1.2 * harm;
    result.should_execute = result.success_probability >= 0.45 &&
                            result.harm_probability < 0.55 &&
                            result.expected_utility > 0.0;

    std::ostringstream oss;
    oss << "success=" << result.success_probability
        << ", harm=" << result.harm_probability
        << ", expected_utility=" << result.expected_utility;
    if (!missing_preconditions.empty()) {
        oss << ", missing_preconditions=" << missing_preconditions.size();
    }
    result.rationale = oss.str();
    return result;
}

} // namespace cognos
