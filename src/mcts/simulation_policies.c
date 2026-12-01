#include "simulation_policies.h"

#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <limits.h>

#include "../games/checkers/mstone.h"
#include "../games/checkers/types.h"

int evaluate_board_c(const BoardT *board, int current_player)
{
    const int N = DEFAULT_SIZE;

    const int PAWN_VALUE = 10;
    const int KING_VALUE = 30;
    const int CENTER_BONUS = 2;
    const int DEFFENSE_BONUS = 5;

    int total_score = 0;
    int min_center = N / 4;
    int max_center = N - (N / 4) - 1;

    for (int r = 0; r < N; ++r)
    {
        for (int c = 0; c < N; ++c)
        {
            int stone = board->a[r][c];
            if (stone == 0)
                continue;

            int stone_team = mstone_team(stone);
            int is_king = mstone_is_king(stone);

            int position_value = 0;

            /* Material Value */
            position_value += is_king ? KING_VALUE : PAWN_VALUE;

            if (!is_king)
            {
                /* Progression */
                int advanced_distance = (stone_team == 1) ? r : (N - 1 - r);
                position_value += advanced_distance;

                /* Defense Bonus (start line) */
                int base_line = (stone_team == 1) ? 0 : (N - 1);
                if (r == base_line)
                    position_value += DEFFENSE_BONUS;
            }

            /* Center control */
            if (r >= min_center && r <= max_center && c >= min_center && c <= max_center)
            {
                position_value += CENTER_BONUS;
            }

            total_score += (position_value * stone_team);
        }
    }

    return total_score * current_player;
}

int random_policy(checkers_t *game, checkers_t *out_game)
{
    GameList gl;
    checkers_gamelist_init(&gl);
    PathList plays;
    types_pathlist_init(&plays);
    int moves_type;

    int res = checkers_generate_possible_games(game, &gl, &plays, &moves_type);
    (void)res; /* some implementations may return codes we can ignore here */

    if (gl.len == 0)
        return SIM_POLICY_ERR_NO_MOVES;

    /* Ensure rand is seeded by caller/tests if deterministic behavior desired */
    size_t idx = (size_t)(rand() % (int)gl.len);
    memcpy(out_game, &gl.items[idx], sizeof(checkers_t));
    return SIM_POLICY_OK;
}

int heuristic_policy(checkers_t *game, checkers_t *out_game)
{
    GameList gl;
    checkers_gamelist_init(&gl);
    PathList plays;
    types_pathlist_init(&plays);
    int moves_type;

    int res = checkers_generate_possible_games(game, &gl, &plays, &moves_type);
    (void)res;

    if (gl.len == 0)
        return SIM_POLICY_ERR_NO_MOVES;

    int bests[MAX_GAMES];
    int bests_count = 0;
    int best_score = INT_MIN;
    for (size_t i = 0; i < gl.len; ++i)
    {
        int turn = gl.items[i].turn;
        int score = evaluate_board_c(&gl.items[i].board, turn);
        if (score > best_score)
        {
            best_score = score;
            bests_count = 0;
            bests[bests_count++] = (int)i;
        }
        else if (score == best_score)
        {
            if (bests_count < MAX_GAMES)
                bests[bests_count++] = (int)i;
        }
    }

    size_t best = (size_t)(rand() % bests_count);
    int i = bests[best];
    memcpy(out_game, &gl.items[i], sizeof(checkers_t));
    return SIM_POLICY_OK;
}

int material_count_c(const BoardT *board, int current_player)
{
    const int N = DEFAULT_SIZE;

    int total_score = 0;
    for (int r = 0; r < N; ++r)
    {
        for (int c = 0; c < N; ++c)
        {
            int stone = board->a[r][c];
            if (stone == 0)
                continue;

            total_score += stone;
        }
    }

    return total_score * current_player;
}

/* Bookkeeping for an instrumented negamax search (see minimax_trace). */
typedef struct
{
    negamax_visit_fn visit;
    void *ctx;
    int next_id;
} negamax_trace_t;

/* Negamax: best achievable score for the side to move in `game`, searching
 * `depth` plies. Each child's turn is the opponent, hence the sign flip on the
 * recursive value. When `tr` is non-NULL, every visited node is reported to the
 * tracer's visitor (used by minimax_trace); the production path passes NULL and
 * is unaffected. */
static int negamax_core(checkers_t *game, int depth, negamax_trace_t *tr,
                        int parent_id, const Path *move_from_parent)
{
    /* Claim this node's id before recursing so children reference it. */
    int my_id = tr ? tr->next_id++ : -1;

    if (checkers_finished(game))
    {
        /* A finished game does not flip turn, so `game->turn` is the side that
         * just moved. A win for that side is good for it (negative here, since
         * the parent negates); a win for the other side -- which the endgame
         * database can declare even though `turn` just moved -- is bad. A draw is
         * neutral. Decided by outcome, not material, which can be 0 even at a win. */
        const int WIN_SCORE = 12*2; // multiplicando por dois pelo peso das damas.
        int value = 0;
        if (checkers_won(game))
            value = (checkers_winner(game) == game->turn) ? -WIN_SCORE : WIN_SCORE;
        if (tr)
            tr->visit(tr->ctx, my_id, parent_id, depth, game->turn, &game->board,
                      NEGAMAX_NODE_TERMINAL, value, move_from_parent);
        return value;
    }

    GameList gl;
    checkers_gamelist_init(&gl);
    PathList plays;
    types_pathlist_init(&plays);
    int moves_type;

    checkers_generate_possible_games(game, &gl, &plays, &moves_type);

    if (depth <= 0 && moves_type == MOVETYPE_WALK)
    {
        int value = material_count_c(&game->board, game->turn);
        if (tr)
            tr->visit(tr->ctx, my_id, parent_id, depth, game->turn, &game->board,
                      NEGAMAX_NODE_LEAF, value, move_from_parent);
        return value;
    }

    int best = INT_MIN;
    for (size_t i = 0; i < gl.len; ++i)
    {
        const Path *child_move = tr ? &plays.items[i] : NULL;
        int v = -negamax_core(&gl.items[i], depth - 1, tr, my_id, child_move);
        if (v > best)
            best = v;
    }

    if (tr)
        tr->visit(tr->ctx, my_id, parent_id, depth, game->turn, &game->board,
                  NEGAMAX_NODE_INTERNAL, best, move_from_parent);
    return best;
}

static int negamax(checkers_t *game, int depth)
{
    return negamax_core(game, depth, NULL, -1, NULL);
}

int minimax_policy(checkers_t *game, checkers_t *out_game, int depth)
{
    GameList gl;
    checkers_gamelist_init(&gl);
    PathList plays;
    types_pathlist_init(&plays);
    int moves_type;

    checkers_generate_possible_games(game, &gl, &plays, &moves_type);

    int bests[MAX_GAMES];
    int bests_count = 0;
    int best_score = INT_MIN;
    for (size_t i = 0; i < gl.len; ++i)
    {
        int score = -negamax(&gl.items[i], depth - 1);
        if (score > best_score)
        {
            best_score = score;
            bests_count = 0;
            bests[bests_count++] = (int)i;
        }
        else if (score == best_score)
        {
            bests[bests_count++] = (int)i;
        }
    }

    size_t best = (size_t)(rand() % bests_count);
    int i = bests[best];
    memcpy(out_game, &gl.items[i], sizeof(checkers_t));
    return SIM_POLICY_OK;
}

int minimax_trace(checkers_t *game, int depth, negamax_visit_fn visit, void *ctx)
{
    /* Trace the search from the root: the root's backed-up value is the minimax
     * decision value, and its best children are those whose negated value
     * equals it -- exactly the move(s) minimax_policy chooses among. */
    negamax_trace_t tr = { .visit = visit, .ctx = ctx, .next_id = 0 };
    negamax_core(game, depth, &tr, -1, NULL);
    return SIM_POLICY_OK;
}
