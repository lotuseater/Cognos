#pragma once

#include <cmath>
#include <limits>

namespace cognos {

class JaynesianConfidence {
public:
    static double prob_to_db(double probability);
    static double db_to_prob(double db);
    static double update_belief(double prior_db, double evidence_db);
    static double get_evidence_weight(double likelihood_given_h, double likelihood_given_not_h);
};

} // namespace cognos
