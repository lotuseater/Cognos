#pragma once
#include <cmath>
#include <limits>

namespace cognos {

class JaynesianConfidence {
public:
    static double prob_to_db(double probability) {
        if (probability >= 1.0) return std::numeric_limits<double>::infinity();
        if (probability <= 0.0) return -std::numeric_limits<double>::infinity();
        return 10.0 * std::log10(probability / (1.0 - probability));
    }

    static double db_to_prob(double db) {
        if (std::isinf(db) && db > 0) return 1.0;
        if (std::isinf(db) && db < 0) return 0.0;
        return 1.0 / (1.0 + std::pow(10.0, -db / 10.0));
    }

    static double update_belief(double prior_db, double evidence_db) {
        return prior_db + evidence_db;
    }

    static double get_evidence_weight(double likelihood_given_h, double likelihood_given_not_h) {
        if (likelihood_given_not_h == 0.0) {
            return (likelihood_given_h > 0.0) ? std::numeric_limits<double>::infinity() : 0.0;
        }
        return 10.0 * std::log10(likelihood_given_h / likelihood_given_not_h);
    }
};

} // namespace cognos
