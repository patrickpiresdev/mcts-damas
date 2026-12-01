/* policies.h
 * Minimal C translation of the UCB logic from src/mab/policies.py
 * Provides ucb1() and ucb1_select_idx() array-based APIs.
 */

#ifndef MAB_POLICIES_H
#define MAB_POLICIES_H

#include <stddef.h>

/* UCB1 exploration weight, hardcoded (~sqrt(2)). Not a tunable — the same value
 * is baked into the Python side (policies.py UCB1_C). */
#define MAB_UCB1_C 1.41421356237

/* Compute UCB1 value for an arm.
 * v: estimated average reward for the arm
 * n: number of arm visits
 * N: total number of parent's plays
 * Returns: UCB value (double). If n == 0 returns 0.0 (matches Python behavior).
 */
double ucb1(double v, size_t n, size_t N);

/* Select an arm index using UCB1 over arrays of average rewards and visits.
 * avg_rewards: array of length n_arms with estimated average rewards
 * visits: array of length n_arms with visit counts
 * n_arms: number of arms
 * parent_N: total plays of the parent (usually sum of visits)
 * Returns: selected arm index (0..n_arms-1) or -1 on error.
 * Behavior: if any visits[i] == 0, returns that index immediately (first-play safety).
 */
int ucb1_select_idx(const double *avg_rewards, const size_t *visits, size_t n_arms, size_t parent_N);

#endif /* MAB_POLICIES_H */
