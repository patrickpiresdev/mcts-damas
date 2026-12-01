#ifndef SRC_MCTS_MCTS_H
#define SRC_MCTS_MCTS_H

#include <stddef.h>
#include "node_pool.h"

/* simulation policies */
#define MCTS_SIM_RANDOM    0
#define MCTS_SIM_HEURISTIC 1
#define MCTS_SIM_MINIMAX   2

/* MCTS return codes (2X) */
#define MCTS_OK          20
#define MCTS_ERR_UCB1    22  /* ucb1_select_idx returned an out-of-range index */
#define MCTS_ERR_ADJUDICATOR 23  /* a rollout consulted the endgame adjudicator for an
                                  * in-domain position (<= 6 pieces, no capture) and got no
                                  * WIN/LOSS/DRAW: invalid board / DB bug. The offending state
                                  * is written to mcts_run's out_err_state. */

int mcts_init(void);
int mcts_new_root(int *out_idx, const checkers_t *state);

/* Run MCTS from `root_idx` until `timeout_seconds`. `use_adjudicator` opts this
 * search's rollout states into the endgame adjudicator (per-player). On
 * MCTS_ERR_ADJUDICATOR, `*out_err_state` receives the offending game state (its
 * board + turn) so the caller can report it; it is untouched otherwise. */
int mcts_run(int root_idx, int team, int simulation_policy, int simulation_depth, double timeout_seconds, int use_adjudicator, checkers_t *out_err_state);

#endif /* SRC_MCTS_MCTS_H */
