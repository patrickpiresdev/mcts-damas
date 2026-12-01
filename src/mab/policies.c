/* policies.c
 * C implementation of UCB1 and a selection helper.
 */

#include "policies.h"
#include <math.h>
#include <stddef.h>
#include <float.h>

double ucb1(double v, size_t n, size_t N) {
    if (n == 0) {
        return 0.0;
    }

    return v + MAB_UCB1_C * sqrt(log((double)N) / (double)n);
}

int ucb1_select_idx(const double *avg_rewards, const size_t *visits, size_t n_arms, size_t parent_N) {
    if (!avg_rewards || !visits || n_arms == 0) return -1;

    int best_idx = -1;
    double best_ucb = -DBL_MAX;

    for (size_t i = 0; i < n_arms; ++i) {
        if (visits[i] == 0) {
            return (int)i; /* ensure each arm is tried at least once */
        }

        double u = ucb1(avg_rewards[i], visits[i], parent_N);

        if (u > best_ucb) {
            best_ucb = u;
            best_idx = (int)i;
        }
    }

    return best_idx;
}
