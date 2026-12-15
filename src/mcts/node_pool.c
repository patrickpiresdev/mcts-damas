#include "node_pool.h"
#include "../games/checkers/checkers.h"
#include "log.h"
#include <string.h>
#include <stdlib.h>
#include <time.h>

typedef struct
{
    checkers_t state;
    int parent_idx; /* -1 for none */
    int children[MAX_CHILDREN];
    size_t nchildren;
    Path play;
    size_t visits;
    double rewards;
    int layer;
    int used; /* boolean */
} pool_node_t;

/* Capacity and the next-free counter are `int`, matching the node indices
 * (ints with -1 as the invalid sentinel). Capacity is the fixed MAX_NODES; an
 * int can't address past INT_MAX anyway, so allocate_node's return is exact with
 * no size_t->int narrowing. */
static pool_node_t *node_pool = NULL;
static int          node_pool_capacity = 0;
static int          pool_next = 0;
/* Explicit free-list: a stack of recycled node indices, separate from the pool.
 * free_node pushes a freed index; allocate_node pops one before growing pool_next.
 * Sized to the pool capacity (worst case: all-but-one node freed) and allocated
 * alongside the pool. free_count <= pool_next <= capacity always, so pushes never
 * overflow. The one-shot path never frees, so free_count stays 0 and allocation is
 * identical to before. */
static int         *free_list = NULL;
static int          free_count = 0;

static int allocate_node(void)
{
    /* Reuse a recycled slot before growing the high-water mark. */
    if (free_count > 0)
        return free_list[--free_count];
    if (pool_next < node_pool_capacity)
        return pool_next++;
    return -1;
}

/* Push a node onto the free-list for later reuse. Internal: only node_pool_reroot
 * frees nodes. Marks it unused so valid_idx rejects it until it is reallocated. */
static void free_node(int idx)
{
    node_pool[idx].used = 0;
    free_list[free_count++] = idx;
}

int node_pool_init(void)
{
    free(node_pool);
    free(free_list);
    node_pool_capacity = MAX_NODES;
    node_pool = calloc((size_t)node_pool_capacity, sizeof(pool_node_t));
    free_list = calloc((size_t)node_pool_capacity, sizeof(int));
    if (node_pool == NULL || free_list == NULL)
    {
        MCTS_LOG("node_pool_init: calloc failed for %d nodes (%zu bytes) / free-list",
                 node_pool_capacity,
                 (size_t)node_pool_capacity * sizeof(pool_node_t));
        free(node_pool);
        free(free_list);
        node_pool = NULL;
        free_list = NULL;
        node_pool_capacity = 0;

        return -1;
    }
    pool_next = 0;
    free_count = 0;
    srand((unsigned)time(NULL));

    return 0;
}

void node_pool_destroy(void)
{
    free(node_pool);
    free(free_list);
    node_pool = NULL;
    free_list = NULL;
    node_pool_capacity = 0;
    pool_next = 0;
    free_count = 0;
}

void node_pool_set_use_adjudicator(int use_adjudicator)
{
    for (int i = 0; i < pool_next; ++i)
        if (node_pool[i].used)
            node_pool[i].state.use_adjudicator = use_adjudicator;
}

int node_pool_new_root(int *out_idx, const checkers_t *state)
{
    int idx = allocate_node();
    if (idx < 0)
        return NODE_POOL_ERR_OUT_OF_CAPACITY;
    pool_node_t *n = &node_pool[idx];
    n->state = *state;
    n->parent_idx = -1;
    n->nchildren = 0;
    n->visits = 0;
    n->rewards = 0.0;
    n->layer = 1;
    n->used = 1;
    types_path_init(&n->play);
    *out_idx = idx;
    return NODE_POOL_OK;
}

static int valid_idx(int idx)
{
    return idx >= 0 && idx < node_pool_capacity && node_pool[idx].used;
}

int node_pool_get_nchildren(int idx, size_t *out_nchildren)
{
    if (!valid_idx(idx))
        return NODE_POOL_ERR_INVALID_INDEX;
    *out_nchildren = node_pool[idx].nchildren;
    return NODE_POOL_OK;
}

int node_pool_get_child(int idx, size_t i, int *out_child)
{
    if (!valid_idx(idx))
        return NODE_POOL_ERR_INVALID_INDEX;
    if (i >= node_pool[idx].nchildren)
        return NODE_POOL_ERR_NO_CHILDREN;
    *out_child = node_pool[idx].children[i];
    return NODE_POOL_OK;
}

int node_pool_expand(int idx, int *out_child_idx)
{
    if (!valid_idx(idx))
        return NODE_POOL_ERR_INVALID_INDEX;
    pool_node_t *n = &node_pool[idx];
    if (checkers_finished(&n->state))
    {
        *out_child_idx = idx;
        return NODE_POOL_ERR_GAME_FINISHED;
    }

    GameList gl;
    PathList pl;
    checkers_gamelist_init(&gl);
    types_pathlist_init(&pl);
    int moves_type;

    int rc = checkers_generate_possible_games(&n->state, &gl, &pl, &moves_type);
    if (rc != CHECKERS_OK || gl.len == 0)
    {
        *out_child_idx = idx;
        return NODE_POOL_ERR_NO_CHILDREN;
    }

    if (gl.len + n->nchildren > MAX_CHILDREN)
    {
        /* clamp to available slots */
        if (n->nchildren >= MAX_CHILDREN)
            return NODE_POOL_ERR_NO_CHILDREN;
    }

    for (size_t i = 0; i < gl.len && n->nchildren < MAX_CHILDREN; ++i)
    {
        int child_idx = allocate_node();

        if (child_idx < 0)
        {
            MCTS_LOG("node_pool_expand: out of capacity when trying to expand node. pool next=%d", pool_next);
            return NODE_POOL_ERR_OUT_OF_CAPACITY;
        }

        pool_node_t *child = &node_pool[child_idx];
        memcpy(&child->state, &gl.items[i], sizeof(checkers_t));
        child->parent_idx = idx;
        child->nchildren = 0;
        child->visits = 0;
        child->rewards = 0.0;
        child->layer = n->layer + 1;
        child->used = 1;
        child->play = pl.items[i];
        n->children[n->nchildren++] = child_idx;
    }

    if (n->nchildren == 0)
    {
        *out_child_idx = idx;
        return NODE_POOL_ERR_NO_CHILDREN;
    }

    size_t pick = (size_t)(rand() % n->nchildren);
    *out_child_idx = n->children[pick];
    return NODE_POOL_OK;
}

int node_pool_update_result(int idx, double result, int team)
{
    if (!valid_idx(idx))
        return NODE_POOL_ERR_INVALID_INDEX;
    pool_node_t *n = &node_pool[idx];
    n->visits += 1;
    if (n->parent_idx == -1)
        return NODE_POOL_OK;
    if (node_pool[n->parent_idx].state.turn == team)
        n->rewards += result;
    else
        n->rewards += 1.0 - result;
    return NODE_POOL_OK;
}

int node_pool_average_reward(int idx, double *out_avg)
{
    if (!valid_idx(idx))
        return NODE_POOL_ERR_INVALID_INDEX;
    pool_node_t *n = &node_pool[idx];
    if (n->visits == 0)
    {
        *out_avg = 0.0;
        return NODE_POOL_OK;
    }
    *out_avg = n->rewards / (double)n->visits;
    return NODE_POOL_OK;
}

int node_pool_get_visits(int idx, size_t *out_visits)
{
    if (!valid_idx(idx))
        return NODE_POOL_ERR_INVALID_INDEX;
    *out_visits = node_pool[idx].visits;
    return NODE_POOL_OK;
}

int node_pool_get_parent(int idx, int *out_parent)
{
    if (idx < 0 || idx >= node_pool_capacity)
        return NODE_POOL_ERR_INVALID_INDEX;
    if (!node_pool[idx].used)
        return NODE_POOL_ERR_INVALID_INDEX;
    *out_parent = node_pool[idx].parent_idx;
    return NODE_POOL_OK;
}

int node_pool_get_play(int idx, Path *out_play)
{
    if (!valid_idx(idx))
        return NODE_POOL_ERR_INVALID_INDEX;
    *out_play = node_pool[idx].play;
    return NODE_POOL_OK;
}

int node_pool_get_state(int idx, checkers_t *out_state)
{
    if (!valid_idx(idx))
        return NODE_POOL_ERR_INVALID_INDEX;
    memcpy(out_state, &node_pool[idx].state, sizeof(checkers_t));
    return NODE_POOL_OK;
}

/* Recursively free `idx`'s subtree, leaving the `keep` subtree (a descendant)
 * entirely intact. Recursion depth is the tree height (game plies) — the same
 * bound dump_node/load_node already recurse to. */
static void free_subtree_except(int idx, int keep)
{
    if (idx == keep)
        return;
    pool_node_t *n = &node_pool[idx];
    for (size_t i = 0; i < n->nchildren; ++i)
        free_subtree_except(n->children[i], keep);
    free_node(idx);
}

int node_pool_reroot(int old_root, int new_root)
{
    if (!valid_idx(old_root) || !valid_idx(new_root))
        return NODE_POOL_ERR_INVALID_INDEX;
    /* Free everything hanging off old_root except the retained new_root subtree,
     * then promote new_root to a parentless root. Its own children keep pointing
     * at it, so the retained subtree stays fully wired. */
    free_subtree_except(old_root, new_root);
    node_pool[new_root].parent_idx = -1;
    return NODE_POOL_OK;
}

int node_pool_find_child_by_play(int idx, const Path *play, int *out_child)
{
    if (!valid_idx(idx))
        return NODE_POOL_ERR_INVALID_INDEX;
    pool_node_t *n = &node_pool[idx];
    for (size_t i = 0; i < n->nchildren; ++i)
    {
        int child = n->children[i];
        if (types_path_equal(&node_pool[child].play, play))
        {
            *out_child = child;
            return NODE_POOL_OK;
        }
    }
    return NODE_POOL_ERR_NO_CHILDREN;
}

static int load_node(FILE *fin, int parent_idx, int *out_idx)
{
    int idx = allocate_node();
    if (idx < 0)
        return NODE_POOL_ERR_OUT_OF_CAPACITY;
    pool_node_t *n = &node_pool[idx];
    n->used        = 1;
    n->parent_idx  = parent_idx;
    n->nchildren   = 0;

    size_t visits;
    double rewards;
    int    layer;
    if (fscanf(fin, "%zu %lf %d", &visits, &rewards, &layer) != 3)
        return NODE_POOL_ERR_INVALID_INDEX;
    n->visits  = visits;
    n->rewards = rewards;
    n->layer   = layer;

    int play_len;
    if (fscanf(fin, "%d", &play_len) != 1)
        return NODE_POOL_ERR_INVALID_INDEX;
    types_path_init(&n->play);
    n->play.len = (size_t)play_len;
    for (int i = 0; i < play_len; ++i)
    {
        if (fscanf(fin, "%hd %hd", &n->play.items[i].row, &n->play.items[i].col) != 2)
            return NODE_POOL_ERR_INVALID_INDEX;
    }

    int turn, plies, status, king_walks, winner;
    if (fscanf(fin, "%d %d %d %d %d", &turn, &plies, &status, &king_walks, &winner) != 5)
        return NODE_POOL_ERR_INVALID_INDEX;

    BoardT b;
    mboard_init(&b);

    for (int i = 0; i < DEFAULT_SIZE; ++i)
        for (int j = 0; j < DEFAULT_SIZE; ++j)
            if (fscanf(fin, "%d", &b.a[i][j]) != 1)
                return NODE_POOL_ERR_INVALID_INDEX;

    checkers_init(&n->state, &b, turn);
    n->state.plies      = plies;
    n->state.status     = status;
    n->state.king_walks = king_walks;
    n->state.winner     = winner;

    int nchildren;
    if (fscanf(fin, "%d", &nchildren) != 1)
        return NODE_POOL_ERR_INVALID_INDEX;
    if (nchildren > MAX_CHILDREN)
        return NODE_POOL_ERR_OUT_OF_CAPACITY;

    for (int i = 0; i < nchildren; ++i)
    {
        int child_idx = -1;
        int rc = load_node(fin, idx, &child_idx);
        if (rc != NODE_POOL_OK)
            return rc;
        node_pool[idx].children[node_pool[idx].nchildren++] = child_idx;
    }

    *out_idx = idx;
    return NODE_POOL_OK;
}

int node_pool_load_tree(FILE *fin, int *out_root_idx)
{
    return load_node(fin, -1, out_root_idx);
}

static int dump_node(int idx, FILE *fout)
{
    if (!valid_idx(idx))
        return NODE_POOL_ERR_INVALID_INDEX;
    pool_node_t *n = &node_pool[idx];

    fprintf(fout, "%zu %f %d\n", n->visits, n->rewards, n->layer);

    fprintf(fout, "%zu", n->play.len);
    for (size_t i = 0; i < n->play.len; ++i)
        fprintf(fout, " %d %d", n->play.items[i].row, n->play.items[i].col);
    fprintf(fout, "\n");

    fprintf(fout, "%d %d %d %d %d\n",
            n->state.turn, n->state.plies, n->state.status, n->state.king_walks, n->state.winner);
    for (int i = 0; i < DEFAULT_SIZE; ++i)
    {
        for (int j = 0; j < DEFAULT_SIZE; ++j)
        {
            if (j > 0) fprintf(fout, " ");
            fprintf(fout, "%d", n->state.board.a[i][j]);
        }
        fprintf(fout, "\n");
    }

    fprintf(fout, "%zu\n", n->nchildren);
    for (size_t i = 0; i < n->nchildren; ++i)
    {
        int rc = dump_node(n->children[i], fout);
        if (rc != NODE_POOL_OK)
            return rc;
    }
    return NODE_POOL_OK;
}

int node_pool_dump_tree(int root_idx, FILE *fout)
{
    return dump_node(root_idx, fout);
}

/* Write one node's own fields (everything except its nchildren line and children),
 * matching the per-node layout dump_node writes. Shared by the shallow dump. */
static void dump_node_body(const pool_node_t *n, FILE *fout)
{
    fprintf(fout, "%zu %f %d\n", n->visits, n->rewards, n->layer);

    fprintf(fout, "%zu", n->play.len);
    for (size_t i = 0; i < n->play.len; ++i)
        fprintf(fout, " %d %d", n->play.items[i].row, n->play.items[i].col);
    fprintf(fout, "\n");

    fprintf(fout, "%d %d %d %d %d\n",
            n->state.turn, n->state.plies, n->state.status, n->state.king_walks, n->state.winner);
    for (int i = 0; i < DEFAULT_SIZE; ++i)
    {
        for (int j = 0; j < DEFAULT_SIZE; ++j)
        {
            if (j > 0) fprintf(fout, " ");
            fprintf(fout, "%d", n->state.board.a[i][j]);
        }
        fprintf(fout, "\n");
    }
}

int node_pool_dump_tree_shallow(int root_idx, FILE *fout)
{
    if (!valid_idx(root_idx))
        return NODE_POOL_ERR_INVALID_INDEX;
    pool_node_t *r = &node_pool[root_idx];

    /* Root, with its real child count... */
    dump_node_body(r, fout);
    fprintf(fout, "%zu\n", r->nchildren);

    /* ...then each immediate child, each claiming 0 children so the reader
     * (deserialize_tree / load_node) stops one level down. */
    for (size_t i = 0; i < r->nchildren; ++i)
    {
        int child = r->children[i];
        if (!valid_idx(child))
            return NODE_POOL_ERR_INVALID_INDEX;
        dump_node_body(&node_pool[child], fout);
        fprintf(fout, "0\n");
    }
    return NODE_POOL_OK;
}
