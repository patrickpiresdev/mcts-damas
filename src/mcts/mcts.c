/* clock_gettime / CLOCK_MONOTONIC are POSIX; request them under -std=c11. */
#define _POSIX_C_SOURCE 199309L

#include "mcts.h"

#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <time.h>

#include "../mab/policies.h"
#include "simulation_policies.h"
#include "../games/checkers/checkers.h"
#include "log.h"

/* Internal select: traverse from root to a leaf using UCB1 */
static int mcts_select(int root_idx, int *out_leaf_idx)
{
    int node = root_idx;
    while (1)
    {
        size_t nchildren = 0;
        int rc = node_pool_get_nchildren(node, &nchildren);
        if (rc != NODE_POOL_OK)
            return rc;
        if (nchildren == 0)
            break; /* leaf */

        double avg[MAX_CHILDREN];
        size_t visits[MAX_CHILDREN];
        for (size_t i = 0; i < nchildren; ++i)
        {
            int child;
            node_pool_get_child(node, i, &child);
            double a = 0.0;
            node_pool_average_reward(child, &a);
            avg[i] = a;
            size_t v = 0;
            node_pool_get_visits(child, &v);
            visits[i] = v;
        }

        size_t parent_N = 0;
        node_pool_get_visits(node, &parent_N);

        int pick = ucb1_select_idx(avg, visits, nchildren, parent_N);
        if (pick < 0 || (size_t)pick >= nchildren)
            return MCTS_ERR_UCB1;

        node_pool_get_child(node, (size_t)pick, &node);
    }

    *out_leaf_idx = node;
    return MCTS_OK;
}

/* Simulation: run a rollout from the node state. Returns MCTS_OK with the reward
 * in *out_reward, or MCTS_ERR_ADJUDICATOR (with the offending state in *out_err)
 * if a rollout state hit CHECKERS_STATUS_ADJUDICATOR_ERROR -- a gated-in endgame
 * consult that returned no WIN/LOSS/DRAW (invalid board / DB bug). The rollout
 * states inherit `use_adjudicator` from the pool (set by mcts_run). */
static int mcts_simulate(int node_idx, int simulation_policy, int team, int simulation_depth, double *out_reward, checkers_t *out_err)
{
    checkers_t game;
    if (node_pool_get_state(node_idx, &game) != NODE_POOL_OK)
    {
        *out_reward = 0.0;
        return MCTS_OK;
    }

    while (!checkers_finished(&game))
    {
        checkers_t next;
        int r;
        if (simulation_policy == MCTS_SIM_RANDOM)
        {
            r = random_policy(&game, &next);
        }
        else if (simulation_policy == MCTS_SIM_MINIMAX)
        {
            r = minimax_policy(&game, &next, simulation_depth);
        }
        else
        {
            r = heuristic_policy(&game, &next);
        }

        if (r != SIM_POLICY_OK)
        {
            break;
        }

        memcpy(&game, &next, sizeof(checkers_t));
    }

    if (game.status == CHECKERS_STATUS_ADJUDICATOR_ERROR)
    {
        *out_err = game;
        return MCTS_ERR_ADJUDICATOR;
    }

    if (checkers_tied(&game))
        *out_reward = 0.5;
    else if (checkers_won(&game) && checkers_winner(&game) == team)
        *out_reward = 1.0;
    else
        *out_reward = 0.0;
    return MCTS_OK;
}

/* Backpropagate result up to root */
static int mcts_backpropagate(int node_idx, double result, int team)
{
    int cur = node_idx;
    while (cur != -1)
    {
        int rc = node_pool_update_result(cur, result, team);
        if (rc != NODE_POOL_OK)
            return rc;
        int parent = -1;
        node_pool_get_parent(cur, &parent);
        cur = parent;
    }
    return MCTS_OK;
}

int mcts_init(void)
{
    return node_pool_init();
}

int mcts_new_root(int *out_idx, const checkers_t *state)
{
    return node_pool_new_root(out_idx, state);
}

int mcts_run(int root_idx, int team, int simulation_policy, int simulation_depth, double timeout_seconds, int use_adjudicator, checkers_t *out_err_state)
{
    /* The total iteration count is unknown up front, so log progress at a fixed cadence. */
    const size_t step = 1000;

    /* Opt this search's states into the endgame adjudicator per the player flag.
     * Loaded nodes are set here; expansion propagates it by struct-copy. */
    node_pool_set_use_adjudicator(use_adjudicator);

    struct timespec start_ts;
    clock_gettime(CLOCK_MONOTONIC, &start_ts);

    const char *policy_name =
        simulation_policy == MCTS_SIM_HEURISTIC ? "heuristic" :
        simulation_policy == MCTS_SIM_MINIMAX   ? "minimax"   : "random";
    MCTS_LOG("run: starting timeout=%.2fs (C=%.4f, policy=%s, depth=%d)",
             timeout_seconds, (double)MAB_UCB1_C, policy_name, simulation_depth);

    for (size_t i = 0; ; ++i)
    {
        struct timespec now;
        clock_gettime(CLOCK_MONOTONIC, &now);
        double elapsed = (now.tv_sec - start_ts.tv_sec)
                       + (now.tv_nsec - start_ts.tv_nsec) / 1e9;
        if (elapsed >= timeout_seconds) break;

        int leaf = -1;
        int rc = mcts_select(root_idx, &leaf);
        if (rc != MCTS_OK)
        {
            MCTS_LOG("run: select failed at iter %zu rc=%d", i, rc);
            return rc;
        }

        int child = -1;
        rc = node_pool_expand(leaf, &child);
        if (rc != NODE_POOL_OK && rc != NODE_POOL_ERR_GAME_FINISHED && rc != NODE_POOL_ERR_NO_CHILDREN)
        {
            MCTS_LOG("run: expand failed at iter %zu rc=%d", i, rc);
            return rc;
        }

        double reward = 0.0;
        rc = mcts_simulate(child, simulation_policy, team, simulation_depth, &reward, out_err_state);
        if (rc == MCTS_ERR_ADJUDICATOR)
        {
            /* A gated-in endgame consult returned no WIN/LOSS/DRAW. Not a game
             * outcome -- stop the search so the caller can report the offending
             * board (invalid board / DB bug). *out_err_state is already set. */
            MCTS_LOG("run: endgame adjudicator returned no WIN/LOSS/DRAW for an "
                     "in-domain position at iter %zu (invalid board / DB bug)", i);
            return MCTS_ERR_ADJUDICATOR;
        }

        rc = mcts_backpropagate(child, reward, team);
        if (rc != MCTS_OK)
        {
            MCTS_LOG("run: backprop failed at iter %zu rc=%d", i, rc);
            return rc;
        }

        size_t done = i + 1;
        if (done % step == 0)
        {
            size_t root_visits = 0, root_children = 0;
            node_pool_get_visits(root_idx, &root_visits);
            node_pool_get_nchildren(root_idx, &root_children);
            MCTS_LOG("iter %zu root_visits=%zu root_children=%zu",
                     done, root_visits, root_children);
        }
    }
    return MCTS_OK;
}

