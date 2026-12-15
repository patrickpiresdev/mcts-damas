/* nanosleep / fsync are POSIX; request them under -std=c11. */
#define _POSIX_C_SOURCE 199309L

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define WORKER_EXIT_OK          0
#define WORKER_EXIT_BAD_ARGS    1
#define WORKER_EXIT_OPEN_INPUT  2
#define WORKER_EXIT_OPEN_OUTPUT 3
#define WORKER_EXIT_LOAD_FAILED 4
#define WORKER_EXIT_INIT_FAILED 5

#include "mcts/mcts.h"
#include "mcts/node_pool.h"
#include "mcts/log.h"
#include "games/checkers/checkers.h"

static const char *sim_policy_name(int p)
{
    if (p == MCTS_SIM_HEURISTIC)
        return "heuristic";
    if (p == MCTS_SIM_MINIMAX)
        return "minimax";
    return "random";
}

/* ---- Persistent serve mode (Phase 2): one worker per game, file IPC ---- *
 * The MCTS tree lives in the pool across requests (descended, not reloaded). Each
 * move only a fixed-size message crosses; the 1-level tree top goes back for the
 * Python side's branches.csv + best-child. The legacy one-shot path in main() is
 * retained unchanged. */

#define WORKER_POLL_NS        1000000L /* 1 ms busy-wait poll interval */
/* Upper bound on a single request wait. The gap between our reply and Python's next
 * request spans the opponent's whole turn (up to minutes for a Chinook opponent), so
 * this is a generous "peer is hung" backstop, not a per-move deadline -- it must
 * exceed the longest legitimate opponent think time. On timeout the worker exits
 * non-zero so the Python side surfaces it instead of both sides hanging forever. */
#define WORKER_WAIT_TIMEOUT_S 3600.0
/* Response rc for a worker-side failure (malformed/unexpected request, or a failed
 * mcts_init). Distinct from MCTS_OK (20) and MCTS_ERR_ADJUDICATOR (23) so the Python
 * side treats it as a generic worker error and raises. */
#define WORKER_RC_ERROR    24

/* Request kind: the request's second token, an int on the wire. These values cross
 * to the Python side, so they are fixed and explicit. */
typedef enum
{
    REQ_CONFIG   = 0, /* build + search the first root from the given board */
    REQ_MOVE     = 1, /* descend two plies (prev, opponent) + search */
    REQ_SHUTDOWN = 2  /* ack, destroy the pool, exit */
} request_kind_t;

/* Busy-wait until `path` exists (published by the counterpart via atomic rename), or
 * until WORKER_WAIT_TIMEOUT_S elapses. Returns 0 if it appeared, -1 on timeout. */
static int busy_wait_for(const char *path)
{
    struct timespec ts;
    ts.tv_sec  = 0;
    ts.tv_nsec = WORKER_POLL_NS;

    struct timespec start;
    clock_gettime(CLOCK_MONOTONIC, &start);

    while (access(path, F_OK) != 0)
    {
        struct timespec now;
        clock_gettime(CLOCK_MONOTONIC, &now);
        double elapsed = (now.tv_sec - start.tv_sec)
                       + (now.tv_nsec - start.tv_nsec) / 1e9;
        if (elapsed >= WORKER_WAIT_TIMEOUT_S)
            return -1;
        nanosleep(&ts, NULL);
    }
    return 0;
}

/* Read one play (len + row/col pairs) from `f` into `p`. Returns 0 on success. */
static int read_play(FILE *f, Path *p)
{
    int len;
    if (fscanf(f, "%d", &len) != 1 || len < 0 || len > MAX_PATH_LEN)
        return -1;
    types_path_init(p);
    p->len = (size_t)len;
    for (int i = 0; i < len; ++i)
        if (fscanf(f, "%hd %hd", &p->items[i].row, &p->items[i].col) != 2)
            return -1;
    return 0;
}

/* Descend the retained tree by up to two plays -- this agent's previous move, then
 * the opponent's reply -- re-rooting to the resulting position and freeing the rest
 * via one node_pool_reroot. The previous move is always an immediate child (Python
 * chose it from our own shallow dump), so it reuses; the opponent move reuses if it
 * was expanded during search, else a fresh root is built from checkers_move. Only
 * the opponent (last) play can miss, so at most one fresh root -- it becomes the
 * retained root, so the reroot frees the stale tree with no leak. */
static int serve_descend(int *root_idx, const Path *prev, const Path *opp)
{
    int         entry    = *root_idx;
    int         cur      = entry;
    const Path *plays[2] = { prev, opp };

    for (int k = 0; k < 2; ++k)
    {
        if (plays[k] == NULL)
            continue;

        int child;
        if (node_pool_find_child_by_play(cur, plays[k], &child) == NODE_POOL_OK)
        {
            cur = child; /* reuse the expanded subtree */
        }
        else
        {
            checkers_t st;
            if (node_pool_get_state(cur, &st) != NODE_POOL_OK)
                return NODE_POOL_ERR_INVALID_INDEX;
            Path p = *plays[k];
            if (checkers_move(&st, &p) != CHECKERS_OK)
                return NODE_POOL_ERR_INVALID_INDEX;
            int fresh;
            int rc = node_pool_new_root(&fresh, &st);
            if (rc != NODE_POOL_OK)
                return rc;
            cur = fresh;
        }
    }

    if (cur != entry)
        node_pool_reroot(entry, cur); /* free everything except the retained subtree */
    *root_idx = cur;
    return NODE_POOL_OK;
}

/* Write the offending board payload for an adjudicator error (mirrors the one-shot
 * path): the side the DB was queried for (-turn) then the 8x8 board. */
static void write_adjudicator_payload(FILE *fout, const checkers_t *err_state)
{
    fprintf(fout, "%d\n", -err_state->turn);
    for (int i = 0; i < DEFAULT_SIZE; ++i)
    {
        for (int j = 0; j < DEFAULT_SIZE; ++j)
            fprintf(fout, "%d ", err_state->board.a[i][j]);
        fprintf(fout, "\n");
    }
}

/* Publish a header-only response (`id\n rc\n`, no payload) atomically. Used for the
 * SHUTDOWN ack and protocol-error replies. */
static void write_simple_response(const char *tmp_path, const char *res_path, long id, int rc)
{
    FILE *f = fopen(tmp_path, "w");
    if (!f)
        return;
    fprintf(f, "%ld\n%d\n", id, rc);
    fflush(f);
    (void)fsync(fileno(f));
    fclose(f);
    rename(tmp_path, res_path);
}

/* Serve loop: read a CONFIG (builds+searches the first root), then MOVE requests
 * (descend two plies, search) until SHUTDOWN. Response format: `id\n rc\n payload`,
 * where payload is the shallow tree top (rc OK) or the adjudicator board (rc 23).
 * Publishes atomically via a `.tmp` + rename; consumes each request after reading. */
static int run_serve(const char *req_path, const char *res_path)
{
    int    team = 0, sim_policy = 0, sim_depth = 0, use_adjudicator = 0;
    double timeout_seconds = 0.0;
    int    root_idx = -1;
    int    initialized = 0;
    long   last_id = -1;

    char tmp_path[1024];
    snprintf(tmp_path, sizeof tmp_path, "%s.tmp", res_path);

    MCTS_LOG("serve: start req='%s' res='%s'", req_path, res_path);

    for (;;)
    {
        if (busy_wait_for(req_path) != 0)
        {
            MCTS_LOG("serve: timed out after %.0fs waiting for a request; exiting",
                     WORKER_WAIT_TIMEOUT_S);
            if (initialized)
                node_pool_destroy();
            return WORKER_EXIT_LOAD_FAILED;
        }

        FILE *fin = fopen(req_path, "r");
        if (!fin)
        {
            /* access() saw it but we can't open it: a real error, not something to
             * spin on (retrying would be a tight, sleepless loop). Fail loudly. */
            MCTS_LOG("serve: cannot open request '%s'; exiting", req_path);
            if (initialized)
                node_pool_destroy();
            return WORKER_EXIT_OPEN_INPUT;
        }

        long req_id;
        int  type;
        if (fscanf(fin, "%ld %d", &req_id, &type) != 2)
        {
            /* Can't even read the id, so no id to echo -- exit non-zero and let the
             * Python side's proc-death check surface it. */
            MCTS_LOG("serve: malformed request header; exiting");
            fclose(fin);
            remove(req_path);
            if (initialized)
                node_pool_destroy();
            return WORKER_EXIT_LOAD_FAILED;
        }
        if (req_id <= last_id)
        {
            /* Under strict ping-pong + consume-after-read + Phase-3 startup cleanup,
             * a non-increasing id never happens legitimately -- it's a desync, not a
             * benign leftover, and silently skipping would deadlock the peer (which is
             * blocked on this request's response). Fail loud instead. */
            MCTS_LOG("serve: unexpected request id=%ld (last=%ld); exiting", req_id, last_id);
            fclose(fin);
            remove(req_path);
            write_simple_response(tmp_path, res_path, req_id, WORKER_RC_ERROR);
            if (initialized)
                node_pool_destroy();
            return WORKER_EXIT_LOAD_FAILED;
        }

        if (type == REQ_SHUTDOWN)
        {
            fclose(fin);
            remove(req_path);
            write_simple_response(tmp_path, res_path, req_id, MCTS_OK);
            if (initialized)
                node_pool_destroy();
            MCTS_LOG("serve: shutdown (id=%ld)", req_id);
            return WORKER_EXIT_OK;
        }

        int        rc = MCTS_OK;
        checkers_t err_state;

        if (type == REQ_CONFIG)
        {
            int turn, plies;
            if (fscanf(fin, "%d %d %d %d %lf",
                       &team, &sim_policy, &sim_depth, &use_adjudicator, &timeout_seconds) != 5 ||
                fscanf(fin, "%d %d", &turn, &plies) != 2)
            {
                MCTS_LOG("serve: malformed CONFIG header; exiting");
                fclose(fin);
                remove(req_path);
                write_simple_response(tmp_path, res_path, req_id, WORKER_RC_ERROR);
                if (initialized)
                    node_pool_destroy();
                return WORKER_EXIT_LOAD_FAILED;
            }
            BoardT b;
            mboard_init(&b);
            int ok = 1;
            for (int i = 0; i < DEFAULT_SIZE && ok; ++i)
                for (int j = 0; j < DEFAULT_SIZE && ok; ++j)
                    if (fscanf(fin, "%d", &b.a[i][j]) != 1)
                        ok = 0;
            fclose(fin);
            remove(req_path);
            if (!ok)
            {
                MCTS_LOG("serve: malformed CONFIG board; exiting");
                write_simple_response(tmp_path, res_path, req_id, WORKER_RC_ERROR);
                if (initialized)
                    node_pool_destroy();
                return WORKER_EXIT_LOAD_FAILED;
            }

            if (mcts_init() != 0)
            {
                /* Pool allocation failed (out of memory): not initialized, so
                 * nothing to destroy. Reply an error and exit so Python surfaces it. */
                MCTS_LOG("serve: mcts_init failed; exiting");
                write_simple_response(tmp_path, res_path, req_id, WORKER_RC_ERROR);
                return WORKER_EXIT_INIT_FAILED;
            }
            initialized = 1;
            checkers_t start;
            checkers_init(&start, &b, turn);
            /* checkers_init zeroes the ply count; we start mid-game, so adopt the
             * ply Python sent. Every state descended from this root then carries
             * the game's own index, not one relative to the worker's start. */
            start.plies = plies;
            rc = node_pool_new_root(&root_idx, &start);
            MCTS_LOG("serve: config team=%d policy=%s depth=%d use_adjudicator=%d timeout=%.2fs",
                     team, sim_policy_name(sim_policy), sim_depth, use_adjudicator, timeout_seconds);
            if (rc == NODE_POOL_OK)
                rc = mcts_run(root_idx, team, sim_policy, sim_depth, timeout_seconds, use_adjudicator, &err_state);
        }
        else if (type == REQ_MOVE)
        {
            int  has_prev = 0, has_opp = 0;
            Path prev, opp;
            int  ok = (fscanf(fin, "%lf", &timeout_seconds) == 1) &&
                      (fscanf(fin, "%d", &has_prev) == 1);
            if (ok && has_prev)
                ok = (read_play(fin, &prev) == 0);
            if (ok)
                ok = (fscanf(fin, "%d", &has_opp) == 1);
            if (ok && has_opp)
                ok = (read_play(fin, &opp) == 0);
            fclose(fin);
            remove(req_path);
            if (!ok || !initialized)
            {
                MCTS_LOG("serve: malformed/early MOVE (initialized=%d); exiting", initialized);
                write_simple_response(tmp_path, res_path, req_id, WORKER_RC_ERROR);
                if (initialized)
                    node_pool_destroy();
                return WORKER_EXIT_LOAD_FAILED;
            }

            rc = serve_descend(&root_idx, has_prev ? &prev : NULL, has_opp ? &opp : NULL);
            if (rc == NODE_POOL_OK)
                rc = mcts_run(root_idx, team, sim_policy, sim_depth, timeout_seconds, use_adjudicator, &err_state);
        }
        else
        {
            MCTS_LOG("serve: unknown request type %d; exiting", type);
            fclose(fin);
            remove(req_path);
            write_simple_response(tmp_path, res_path, req_id, WORKER_RC_ERROR);
            if (initialized)
                node_pool_destroy();
            return WORKER_EXIT_LOAD_FAILED;
        }

        last_id = req_id;

        FILE *fout = fopen(tmp_path, "w");
        if (!fout)
        {
            MCTS_LOG("serve: cannot open response tmp '%s'; exiting", tmp_path);
            if (initialized)
                node_pool_destroy();
            return WORKER_EXIT_OPEN_OUTPUT;
        }
        fprintf(fout, "%ld\n%d\n", req_id, rc);
        if (rc == MCTS_ERR_ADJUDICATOR)
            write_adjudicator_payload(fout, &err_state);
        else if (rc == MCTS_OK)
            node_pool_dump_tree_shallow(root_idx, fout);
        fflush(fout);
        (void)fsync(fileno(fout));
        fclose(fout);
        rename(tmp_path, res_path);

        MCTS_LOG("serve: replied id=%ld rc=%d", req_id, rc);
    }
}

int main(int argc, char *argv[])
{
    /* Make stderr line-buffered so logs stream live even when piped. */
    setvbuf(stderr, NULL, _IOLBF, 0);

    /* Serve mode (persistent worker, Phase 2): mcts_worker --serve <req> <res>.
     * The legacy one-shot path below (mcts_worker <in> <out>) is unchanged. */
    if (argc >= 4 && strcmp(argv[1], "--serve") == 0)
        return run_serve(argv[2], argv[3]);

    if (argc < 3)
    {
        fprintf(stderr, "usage: %s <input_file> <output_file>\n"
                        "  or:  %s --serve <req_file> <res_file>\n", argv[0], argv[0]);
        return WORKER_EXIT_BAD_ARGS;
    }

    FILE *fin = fopen(argv[1], "r");
    if (!fin)
    {
        MCTS_LOG("error: cannot open input file '%s'", argv[1]);
        perror("open input");
        return WORKER_EXIT_OPEN_INPUT;
    }

    int    team, sim_policy, sim_depth, use_adjudicator;
    double timeout_seconds;
    if (fscanf(fin, "%d %d %d %lf %d", &team, &sim_policy, &sim_depth, &timeout_seconds, &use_adjudicator) != 5)
    {
        MCTS_LOG("error: failed to read config preamble");
        fclose(fin);
        return WORKER_EXIT_LOAD_FAILED;
    }

    if (mcts_init() != 0)
    {
        MCTS_LOG("error: mcts_init failed (out of memory?)");
        fclose(fin);
        return WORKER_EXIT_INIT_FAILED;
    }
    int root_idx = -1;
    int rc = node_pool_load_tree(fin, &root_idx);
    fclose(fin);
    if (rc != NODE_POOL_OK)
    {
        MCTS_LOG("error: node_pool_load_tree failed rc=%d", rc);
        node_pool_destroy();
        return WORKER_EXIT_LOAD_FAILED;
    }

    size_t loaded_visits = 0, loaded_children = 0;
    node_pool_get_visits(root_idx, &loaded_visits);
    node_pool_get_nchildren(root_idx, &loaded_children);
    MCTS_LOG("loaded tree root_visits=%zu root_children=%zu", loaded_visits, loaded_children);

    MCTS_LOG("start team=%d timeout=%.2fs policy=%s depth=%d use_adjudicator=%d",
             team, timeout_seconds, sim_policy_name(sim_policy), sim_depth, use_adjudicator);

    checkers_t err_state;
    rc = mcts_run(root_idx, team, sim_policy, sim_depth, timeout_seconds, use_adjudicator, &err_state);

    FILE *fout = fopen(argv[2], "w");
    if (!fout)
    {
        MCTS_LOG("error: cannot open output file '%s'", argv[2]);
        perror("open output");
        node_pool_destroy();
        return WORKER_EXIT_OPEN_OUTPUT;
    }

    fprintf(fout, "%d\n", rc);
    if (rc == MCTS_ERR_ADJUDICATOR)
    {
        /* Structured payload so core.py can rebuild the consulted board and raise
         * EndgameAdjudicatorError (same stop/persist path as the Python main
         * game). change_state leaves `turn` as the last mover, so the side the DB
         * was queried for is -turn. */
        fprintf(fout, "%d\n", -err_state.turn);
        for (int i = 0; i < DEFAULT_SIZE; ++i)
        {
            for (int j = 0; j < DEFAULT_SIZE; ++j)
                fprintf(fout, "%d ", err_state.board.a[i][j]);
            fprintf(fout, "\n");
        }
        MCTS_LOG("done rc=%d (adjudicator error: in-domain consult returned no WIN/LOSS/DRAW)", rc);
        fclose(fout);
        node_pool_destroy();
        return WORKER_EXIT_OK;
    }
    if (rc != MCTS_OK)
    {
        MCTS_LOG("done rc=%d (mcts_run failed)", rc);
        fclose(fout);
        node_pool_destroy();
        return WORKER_EXIT_OK;
    }

    int dump_rc = node_pool_dump_tree(root_idx, fout);
    fclose(fout);

    size_t root_visits = 0, nchildren = 0;
    node_pool_get_visits(root_idx, &root_visits);
    node_pool_get_nchildren(root_idx, &nchildren);
    MCTS_LOG("done rc=%d dump_rc=%d root_visits=%zu nchildren=%zu",
             rc, dump_rc, root_visits, nchildren);
    node_pool_destroy();
    return WORKER_EXIT_OK;
}
