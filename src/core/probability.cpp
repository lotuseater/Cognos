#include "core/probability.h"

namespace cognos {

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

} // namespace cognos
