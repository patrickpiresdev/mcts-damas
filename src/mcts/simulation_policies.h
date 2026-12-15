#ifndef SRC_MCTS_SIMULATION_POLICIES_H
#define SRC_MCTS_SIMULATION_POLICIES_H

#include "../games/checkers/checkers.h"
#include "../games/checkers/mboard.h"

/* Simulation policy return codes (5X) */
#define SIM_POLICY_OK           50
#define SIM_POLICY_ERR_NO_MOVES 51

/* Evaluate board from the perspective of `current_player` (1 for black, -1 for white).
 * Returns an integer score (higher is better for current_player).
 */
int evaluate_board_c(const BoardT *board, int current_player);

/* Choose a random next board for the given game.
 * Copies the chosen next board into `out_board` and returns 0 on success.
 * Returns non-zero if there are no legal moves.
 */
int random_policy(checkers_t *game, checkers_t *out_game);

/* Choose the best next board using a simple heuristic evaluation.
 * Copies the chosen next board into `out_board` and returns 0 on success.
 * Returns non-zero if there are no legal moves.
 */
int heuristic_policy(checkers_t *game, checkers_t *out_game);

/* Net material from the perspective of `current_player` (1 for black, -1 for white):
 * (my material - opponent material), counting pawn = 1, king = 2.
 */
int material_count_c(const BoardT *board, int current_player);

/* Choose the next board via a shallow negamax search of the given depth, scored
 * at the leaves by material_count_c. Biases play away from moves that concede a
 * near-future capture. Copies the chosen next board into `out_game` and returns
 * SIM_POLICY_OK; returns SIM_POLICY_ERR_NO_MOVES if there are no legal moves.
 */
int minimax_policy(checkers_t *game, checkers_t *out_game, int depth);

/* Kind of node encountered during the negamax search, reported to a visitor. */
#define NEGAMAX_NODE_INTERNAL 0  /* expanded; value = max(-child values)      */
#define NEGAMAX_NODE_LEAF     1  /* depth cutoff; value = material_count_c     */
#define NEGAMAX_NODE_TERMINAL 2  /* finished game; value = ±WIN_SCORE or 0     */

/* Visitor invoked once per node visited by minimax_trace, after the node's
 * value has been computed. `parent_id` is -1 for the root; `move_from_parent`
 * is the play that produced this state from its parent (NULL for the root).
 */
typedef void (*negamax_visit_fn)(void *ctx, int node_id, int parent_id,
                                 int depth, int turn, const BoardT *board,
                                 int kind, int value,
                                 const Path *move_from_parent);

/* Run the same negamax search minimax_policy uses on `game`, reporting every
 * visited node to `visit`. This is the instrumented entry point used by the
 * visualization tooling; the search logic is shared with minimax_policy so the
 * reported tree is exactly what the policy computes. Returns SIM_POLICY_OK.
 */
int minimax_trace(checkers_t *game, int depth, negamax_visit_fn visit, void *ctx);

#endif /* SRC_MCTS_SIMULATION_POLICIES_H */
