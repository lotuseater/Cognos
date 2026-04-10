#pragma once

#include <cmath>
#include <limits>
#include <string>
#include <unordered_map>
#include <vector>

namespace cognos {

class JaynesianConfidence {
public:
    static double prob_to_db(double probability);
    static double db_to_prob(double db);
    static double update_belief(double prior_db, double evidence_db);
    static double get_evidence_weight(double likelihood_given_h, double likelihood_given_not_h);
};

struct Belief {
    std::string proposition;
    double probability = 0.5;
    double confidence_db = 0.0;
    double alpha = 1.0;
    double beta = 1.0;
    double source_reliability = 0.7;
    std::vector<std::string> support_ids;
    std::vector<std::string> contradiction_ids;
};

struct ActionRiskAssessment {
    double success_probability = 0.5;
    double harm_probability = 0.1;
    double expected_utility = 0.0;
    bool should_execute = true;
    std::string rationale;
};

class BeliefEngine {
public:
    void clear();
    void set_belief(const std::string& proposition,
                    double probability,
                    double source_reliability = 0.7,
                    const std::string& evidence_id = {});
    void reinforce(const std::string& proposition,
                   bool evidence_supports,
                   double strength = 1.0,
                   double source_reliability = 0.7,
                   const std::string& evidence_id = {});
    [[nodiscard]] double probability_of(const std::string& proposition) const;
    [[nodiscard]] std::vector<Belief> snapshot(const std::vector<std::string>& propositions) const;
    [[nodiscard]] ActionRiskAssessment assess_action(const std::string& action,
                                                     const std::vector<std::string>& satisfied_preconditions,
                                                     const std::vector<std::string>& missing_preconditions) const;

private:
    std::unordered_map<std::string, Belief> beliefs_;
};

} // namespace cognos
