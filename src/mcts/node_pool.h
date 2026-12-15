#ifndef SRC_MCTS_NODE_POOL_H
#define SRC_MCTS_NODE_POOL_H

#include <stdio.h>
#include "../games/checkers/checkers.h"

#define NODE_POOL_OK                  10
#define NODE_POOL_ERR_OUT_OF_CAPACITY 11
#define NODE_POOL_ERR_INVALID_INDEX   12
#define NODE_POOL_ERR_GAME_FINISHED   13
#define NODE_POOL_ERR_NO_CHILDREN     14

#ifndef MAX_NODES
/* Fixed pool capacity (number of MCTS nodes). Kept within int range since node
 * indices are int; override at build time with -DMAX_NODES=... if needed. */
#define MAX_NODES (1UL << 25)
#endif

#ifndef MAX_CHILDREN
#define MAX_CHILDREN 64
#endif

/* Node handles are plain int indices into the pool; -1 means invalid. */

/* Public API */
int node_pool_init(void);
void node_pool_destroy(void);
int node_pool_new_root(int *out_idx, const checkers_t *state);
int node_pool_expand(int idx, int *out_child_idx);
int node_pool_update_result(int idx, double result, int team);
int node_pool_average_reward(int idx, double *out_avg);

/* Accessors */
int node_pool_get_nchildren(int idx, size_t *out_nchildren);
int node_pool_get_child(int idx, size_t i, int *out_child);

/* Additional accessors used by MCTS */
int node_pool_get_visits(int idx, size_t *out_visits);
int node_pool_get_parent(int idx, int *out_parent);
int node_pool_get_play(int idx, Path *out_play);
int node_pool_get_state(int idx, checkers_t *out_state);

/* Set `use_adjudicator` on every loaded node's game state, so the per-player
 * flag from the worker preamble governs this whole search. Children generated
 * during expansion inherit it by struct-copy from their parent, so setting the
 * loaded tree once is enough. */
void node_pool_set_use_adjudicator(int use_adjudicator);

/* Read a serialized tree from `fin` (DFS preorder, as written by
 * serialize_tree on the Python side and node_pool_dump_tree here),
 * allocate pool nodes, and return the root's index in `out_root_idx`. */
int node_pool_load_tree(FILE *fin, int *out_root_idx);

/* Write the subtree rooted at `root_idx` to `fout` in the same DFS
 * preorder format consumed by node_pool_load_tree. */
int node_pool_dump_tree(int root_idx, FILE *fout);

/* Re-root the pool at `new_root` (a node inside `old_root`'s subtree): free every
 * node reachable from `old_root` except the `new_root` subtree, and set new_root's
 * parent to -1. Freed slots are recycled by later allocation, keeping a persistent
 * (per-game) pool memory-bounded. Used by the serve loop when descending to the
 * position that actually occurred. */
int node_pool_reroot(int old_root, int new_root);

/* Find `idx`'s child whose play equals *play → *out_child.
 * NODE_POOL_ERR_NO_CHILDREN when none matches (the caller then builds a fresh root
 * from the applied move). Used to descend the retained tree by a played move. */
int node_pool_find_child_by_play(int idx, const Path *play, int *out_child);

/* One-level dump: the root plus its immediate children (each written with 0
 * children so the reader stops there). This is the top the Python side needs for
 * branches.csv + best-child, without serializing the whole tree. Same per-node
 * format as node_pool_dump_tree. */
int node_pool_dump_tree_shallow(int root_idx, FILE *fout);

#endif /* SRC_MCTS_NODE_POOL_H */
