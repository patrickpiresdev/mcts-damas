#include "checkers.h"
#include "mstone.h"
#include "mboard.h"
#include "endgame/adjudicate.h"
#include <string.h>
#include <stdlib.h>
#include <stdio.h>

/* Per-player adjudicator work: the game may now consult the endgame adjudicator
 * again, but only per instance (use_adjudicator) and only for in-domain
 * positions. So endgame/adjudicate.h is included again (it provides
 * checkers_endgame_adjudicate, CHECKERS_ENDGAME_DB_MAX_PIECES and
 * checkers_count_pieces). endgame/db.h stays out -- the game talks to the
 * adjudicator, not the DB wrapper. */

/* Internal status codes for the capture-generation recursion. */
#define CAPGEN_OK            0
#define CAPGEN_ERR_NULL_ARG  1
#define CAPGEN_ERR_OVERFLOW  2

/* Move generation for the single English ruleset (no flying kings, no
 * majority-capture rule). Defined at the end of the file. */
static int compute_captures(checkers_t *c, int team, PathList *out);
static int compute_captures_pos(checkers_t *c, int i, int j, Position start_house, const Position *pre_captured, size_t pre_len, PathList *out);
static int compute_king_walks(checkers_t *c, int i, int j, PathList *out);
static int scan_direction(int i, int j, int di, int dj, Position *out_house);
static int pos_in_list(const Position *list, size_t len, const Position *pos);
static int tied_by_king_walks(checkers_t *c); /* king-walk draw rule, live again (Phase 2) */
/* checkers_count_pieces relocated to endgame/adjudicate.c (Phase 1 extraction);
 * it was used only by the consult that moved there. Original decl commented-out:
 *   static int checkers_count_pieces(const BoardT *board); */

void checkers_gamelist_init(GameList *gl)
{
    gl->len = 0;
}

int checkers_gamelist_push(GameList *gl, checkers_t *c)
{
    if (gl->len == MAX_GAMES) return TYPES_PUSH_ERR_FULL;
    gl->items[gl->len++] = *c;
    return TYPES_PUSH_OK;
}


void checkers_init(checkers_t *c, BoardT *board, int turn)
{
    c->board           = *board;
    c->turn            = turn;
    c->plies           = 0;
    c->status          = CHECKERS_STATUS_STARTED;
    c->king_walks      = 0;
    c->winner          = 0;
    /* Rules-only by default; a caller (the worker, from the player config) opts
     * a search state in. Zeroing here also covers loaded worker states, which go
     * through checkers_init (node_pool load_node). */
    c->use_adjudicator = 0;
}

int checkers_capture(checkers_t *c, int i, int j)
{
    int stone = c->board.a[i][j];
    if (stone == 0)
    {
        return CHECKERS_ERR_NO_STONE_TO_CAPTURE;
    }
    c->board.a[i][j] = 0;
    return CHECKERS_ERR_NO_ERROR;
}

void checkers_change_state(checkers_t *c)
{
    /* change_state runs exactly once per completed move, so this is where the ply
     * count advances. Counted before the terminal checks below: the move that ends
     * the game is a ply like any other. */
    c->plies += 1;

    /* change_state runs after a move with c->turn still the player who just
     * moved, so the side about to move is its opponent. */
    int side_to_move = -c->turn;

    int move_type;
    PathList moves;
    types_pathlist_init(&moves);
    if (checkers_get_possible_movements(c, side_to_move, &move_type, &moves) == CHECKERS_OK)
    {
        /* The side to move cannot move (no pieces, or fully blocked): it loses,
         * so the player who just moved wins. This is an irreducible terminal
         * rule. `turn` stays the last mover; the winner goes in c->winner. */
        if (moves.len == 0)
        {
            c->winner = c->turn;
            c->status = CHECKERS_STATUS_WON;
            return;
        }

        /* Per-player adjudicator gate: consult the endgame adjudicator iff this
         * instance is opted in AND the position is in the DB's domain -- <= 6
         * pieces AND no capture pending (move_type == WALK; move_type is already
         * in hand from the no-move check above). A >6-piece position never
         * reaches a db_lookup. When the gate is not satisfied, fall through to
         * the rule path (king-walk draw / advance) untouched. */
        if (c->use_adjudicator
            && move_type == MOVETYPE_WALK
            && checkers_count_pieces(&c->board) <= CHECKERS_ENDGAME_DB_MAX_PIECES)
        {
            /* The adjudicator keys on game->turn, so query from side-to-move's view. */
            checkers_t probe = *c;
            probe.turn = side_to_move;

            checkers_adjudication_t verdict = checkers_endgame_adjudicate(&probe);
            switch (verdict.kind)
            {
            case CHECKERS_ADJUDICATION_DRAW:
                c->status = CHECKERS_STATUS_DRAW;
                return;
            case CHECKERS_ADJUDICATION_WIN:
                c->winner = verdict.winner;
                c->status = CHECKERS_STATUS_WON;
                return;
            case CHECKERS_ADJUDICATION_NONE:
                /* Gated in (<= 6 pieces, no capture) yet no WIN/LOSS/DRAW: the DB
                 * was asked and gave nothing (UNKNOWN / invalid board / bug). This
                 * is NOT a fall-through to the rules -- it is a hard error. Set the
                 * sentinel status so the search halts and the worker can report the
                 * offending board and exit non-zero (finished in the worker phase).
                 * `turn` is left as-is so the board can be dumped verbatim. */
                c->status = CHECKERS_STATUS_ADJUDICATOR_ERROR;
                return;
            }
        }
    }

    /* King-walk draw (re-enabled rule): too many successive king-only moves with
     * no capture is a draw. This is a natural-termination game rule -- it does
     * not consult the database. */
    if (tied_by_king_walks(c))
    {
        c->status = CHECKERS_STATUS_DRAW;
        return;
    }

    /* Not terminal here: advance the turn. */
    c->turn *= -1;
}

/* The round this game is on: one round == one ply per side. Derived from plies
 * rather than counted, so the stored counter stays unambiguous (it used to be
 * bumped only on black's ply, a legacy Brazilian-checkers rule). */
int checkers_round(const checkers_t *c)
{
    return c->plies / 2 + 1;
}

int checkers_check_promotion(checkers_t *c, int i, int j)
{
    int stone = c->board.a[i][j];
    int el = mboard_endline(stone);

    if (i != el)
        return CHECKERS_NO_PROMOTION;

    c->board.a[i][j] += stone; // promote to king
    return CHECKERS_PROMOTED;
}

int checkers_finished(checkers_t *c)
{
    return c->status != CHECKERS_STATUS_STARTED;
}

int checkers_generate_possible_games(checkers_t *c, GameList *out_games, PathList *out_plays, int* out_moves_type)
{
    PathList possible_plays;
    int result = checkers_get_possible_movements(c, c->turn, out_moves_type, &possible_plays);

    if (result != CHECKERS_OK)
        return CHECKERS_ERR;

    for (size_t i = 0; i < possible_plays.len; ++i)
    {
        Path play = possible_plays.items[i];
        checkers_t new_game = *c; // copy
        checkers_move(&new_game, &play);
        checkers_gamelist_push(out_games, &new_game);
    }

    *out_plays = possible_plays;
    return CHECKERS_OK;
}

int checkers_get_possible_movements(checkers_t *c, int team, int *out_type, PathList *out)
{
    if (out == NULL || out_type == NULL)
        return CHECKERS_ERR;

    PathList captures;
    types_pathlist_init(&captures);

    int rc = compute_captures(c, team, &captures);
    if (rc != CHECKERS_OK)
        return CHECKERS_ERR;

    if (captures.len > 0)
    {
        *out_type = MOVETYPE_CAPTURE;
        *out = captures;
        return CHECKERS_OK;
    }

    PathList walks;
    types_pathlist_init(&walks);
    if (checkers_get_possible_walks(c, team, &walks) != CHECKERS_OK)
        return CHECKERS_ERR;

    *out_type = MOVETYPE_WALK;
    *out = walks;
    return CHECKERS_OK;
}

int checkers_get_possible_pawn_walks(checkers_t *c, int i, int j, PathList *out)
{
    if (out == NULL) return CHECKERS_ERR;
    int stone = c->board.a[i][j];

    int dirs[2][2];
    if (mstone_is_black(stone))
    {
        dirs[0][0] = 1;
        dirs[0][1] = 1;
        dirs[1][0] = 1;
        dirs[1][1] = -1;
    }
    else
    {
        dirs[0][0] = -1;
        dirs[0][1] = 1;
        dirs[1][0] = -1;
        dirs[1][1] = -1;
    }

    types_pathlist_init(out);

    for (int d = 0; d < 2; ++d)
    {
        int i2 = i + dirs[d][0];
        int j2 = j + dirs[d][1];
        if (mboard_inside_board(i2, j2) && c->board.a[i2][j2] == 0)
        {
            Path p;
            types_path_init(&p);
            Position from = {.row = i, .col = j};
            Position to = {.row = i2, .col = j2};
            types_path_push(&p, &from);
            types_path_push(&p, &to);
            types_pathlist_push(out, &p);
        }
    }

    return CHECKERS_OK;
}

int checkers_get_possible_walks(checkers_t *c, int team, PathList *out)
{
    if (out == NULL) return CHECKERS_ERR;
    types_pathlist_init(out);

    for (int i = 0; i < DEFAULT_SIZE; ++i)
    {
        for (int j = 0; j < DEFAULT_SIZE; ++j)
        {
            int stone = c->board.a[i][j];

            if (stone == 0 || mstone_opponent(stone, team))
                continue;

            PathList p_list;
            types_pathlist_init(&p_list);

            if (mstone_is_king(stone))
            {
                if (compute_king_walks(c, i, j, &p_list) != CHECKERS_OK)
                    return CHECKERS_ERR;
            }
            else
            {
                if (checkers_get_possible_pawn_walks(c, i, j, &p_list) != CHECKERS_OK)
                    return CHECKERS_ERR;
            }

            for (size_t k = 0; k < p_list.len; ++k)
            {
                types_pathlist_push(out, &p_list.items[k]);
            }
        }
    }

    return CHECKERS_OK;
}

const char *checkers_get_status(int status)
{
    if (status == CHECKERS_STATUS_STARTED)
        return "started";
    if (status == CHECKERS_STATUS_WON)
        return "won";
    if (status == CHECKERS_STATUS_DRAW)
        return "draw";
    return "unknown";
}

int checkers_move(checkers_t *c, Path *p)
{
    if (checkers_finished(c))
        return CHECKERS_ERR_GAME_FINISHED;
        
    if (!p || p->len < 2)
        return CHECKERS_ERR_INVALID_MOVE;
        
    int i = p->items[0].row;
    int j = p->items[0].col;
    int stone = c->board.a[i][j];

    if (stone == 0)
        return CHECKERS_ERR_NO_STONE_TO_MOVE;

    if (mstone_opponent(stone, c->turn))
        return CHECKERS_ERR_NOT_YOUR_TURN;

    int move_type;
    PathList possible_plays;
    int res = checkers_get_possible_movements(c, c->turn, &move_type, &possible_plays);

    if (res != CHECKERS_OK)
        return CHECKERS_ERR_INTERNAL;

    
    /* Check if the provided path is in possible_plays */
    int valid_move = 0;
    for (size_t k = 0; k < possible_plays.len; ++k)
    {
        if (possible_plays.items[k].len == p->len)
        {
            int match = 1;
            for (size_t m = 0; m < p->len; ++m)
            {
                if (possible_plays.items[k].items[m].row != p->items[m].row ||
                    possible_plays.items[k].items[m].col != p->items[m].col)
                {
                    match = 0;
                    break;
                }
            }
            if (match)
            {
                valid_move = 1;
                break;
            }
        }
    }

    if (!valid_move)
        return CHECKERS_ERR_INVALID_MOVE;

    PathList movements;
    types_pathlist_init(&movements);

    for (int k = 0; k < p->len - 1; ++k)
    {
        Position from = p->items[k];
        Position to = p->items[k + 1];

        Path move_path;
        types_path_init(&move_path);
        types_path_push(&move_path, &from);
        types_path_push(&move_path, &to);

        types_pathlist_push(&movements, &move_path);
    }

    if (mstone_is_king(stone))
    {
        checkers_move_king(c, &movements);
    }
    else
    {
        checkers_move_pawn(c, &movements);
    }

    int is_king_walk = (move_type == MOVETYPE_WALK && mstone_is_king(stone));
    if (is_king_walk)
    {
        c->king_walks += 1;
    }
    else
    {
        c->king_walks = 0;
    }

    checkers_change_state(c);

    return CHECKERS_ERR_NO_ERROR;
}

void checkers_move_king(checkers_t *c, PathList *movements)
{
    for (int k = 0; k < movements->len; ++k)
    {
        Path move = movements->items[k];
        Position p0 = move.items[0];
        Position p1 = move.items[1];

        int i = p0.row;
        int j = p0.col;
        int i2 = p1.row;
        int j2 = p1.col;

        int stone = c->board.a[i][j];
        c->board.a[i][j] = 0;
        c->board.a[i2][j2] = stone;

        int di = i2 - i;
        int dj = j2 - j;

        int vi = di/abs(di);
        int vj = dj/abs(dj);

        int pi = i + vi;
        int pj = j + vj;

        // capture stones in the path
        while (pi != i2 && pj != j2)
        {
            int next_stone = c->board.a[pi][pj];
            if (next_stone != 0)
            {
                c->board.a[pi][pj] = 0;
                break;
            }
            pi += vi;
            pj += vj;
        }
    }
}

int checkers_move_pawn(checkers_t *c, PathList *movements)
{
    for (int k = 0; k < movements->len; ++k)
    {
        Path move = movements->items[k];
        Position p0 = move.items[0];
        Position p1 = move.items[1];

        int i = p0.row;
        int j = p0.col;
        int i2 = p1.row;
        int j2 = p1.col;

        int stone = c->board.a[i][j];
        c->board.a[i][j] = 0;
        c->board.a[i2][j2] = stone;

        int di = i2 - i;
        int dj = j2 - j;

        // capture
        if (abs(di) == 2) // advanced 2 houses
        {
            int di_norm = di / 2;
            int dj_norm = dj / 2;
            int i_op = i + di_norm;
            int j_op = j + dj_norm;
            int result = checkers_capture(c, i_op, j_op);
            if (result != CHECKERS_ERR_NO_ERROR)
            {
                return result;
            }
        }

        checkers_check_promotion(c, i2, j2);
    }

    return CHECKERS_ERR_NO_ERROR;
}

int checkers_tied(checkers_t *c)
{
    return c->status == CHECKERS_STATUS_DRAW;
}

int checkers_winner(checkers_t *c)
{
    return checkers_won(c) ? c->winner : 0;
}

int checkers_won(checkers_t *c)
{
    return c->status == CHECKERS_STATUS_WON;
}

/* King-walk draw rule (live again): CHECKERS_MAX_KING_WALKS successive king-only
 * moves with no capture is a draw. checkers_change_state calls this; the
 * king_walks counter feeds it. */
static int tied_by_king_walks(checkers_t *c)
{
    return c->king_walks == CHECKERS_MAX_KING_WALKS;
}

/* Top-level captures collector. Iterates allied stones and collects every
 * recursive capture sequence. English rules do NOT enforce the
 * majority-capture rule, so all paths are kept regardless of length.
 */
static int compute_captures(checkers_t *c, int team, PathList *out)
{
    if (out == NULL) return CHECKERS_ERR_INTERNAL;
    types_pathlist_init(out);

    for (int i = 0; i < DEFAULT_SIZE; ++i)
    {
        for (int j = 0; j < DEFAULT_SIZE; ++j)
        {
            int stone = c->board.a[i][j];
            if (stone == 0 || mstone_opponent(stone, team)) continue;

            Position start = {.row = i, .col = j};

            PathList captures;
            types_pathlist_init(&captures);

            int cap_rc = compute_captures_pos(c, i, j, start, NULL, 0, &captures);
            if (cap_rc != CAPGEN_OK)
                return CHECKERS_ERR_INTERNAL;

            for (size_t ci = 0; ci < captures.len; ++ci)
            {
                Path *cap = &captures.items[ci];

                Path full;
                types_path_init(&full);
                Position origin = {.row = i, .col = j};
                if (types_path_push(&full, &origin) != TYPES_PUSH_OK) return CHECKERS_ERR_INTERNAL;
                for (size_t k = 0; k < cap->len; ++k)
                {
                    if (types_path_push(&full, &cap->items[k]) != TYPES_PUSH_OK) return CHECKERS_ERR_INTERNAL;
                }
                if (types_pathlist_push(out, &full) != TYPES_PUSH_OK) return CHECKERS_ERR_INTERNAL;
            }
        }
    }

    return CHECKERS_OK;
}

/* Recursive capture explorer: builds capture sequences of landing positions
 * (does not include origin). Men capture only forward diagonals; kings capture
 * in all four diagonals. Single-step scans only — no flying king.
 */
static int compute_captures_pos(checkers_t *c, int i, int j, Position start_house, const Position *pre_captured, size_t pre_len, PathList *out)
{
    if (!out)
        return CAPGEN_ERR_NULL_ARG;
    types_pathlist_init(out);

    int stone0 = c->board.a[start_house.row][start_house.col];

    const int king_diags[4][2]  = {{-1, 1}, {1, 1}, {-1, -1}, {1, -1}};
    const int black_diags[2][2] = {{1, 1}, {1, -1}};
    const int white_diags[2][2] = {{-1, 1}, {-1, -1}};

    const int (*diags)[2];
    size_t n_diags;

    if (mstone_is_king(stone0))
    {
        diags = king_diags;
        n_diags = 4;
    }
    else if (mstone_is_black(stone0))
    {
        diags = black_diags;
        n_diags = 2;
    }
    else
    {
        diags = white_diags;
        n_diags = 2;
    }

    for (size_t d = 0; d < n_diags; ++d)
    {
        int di = diags[d][0];
        int dj = diags[d][1];

        Position cand;
        int scan_rc = scan_direction(i, j, di, dj, &cand);
        if (scan_rc != CAPGEN_OK)
            return scan_rc;

        if (cand.row == -1 && cand.col == -1)
            continue; /* left board without finding candidate */

        int stone2 = c->board.a[cand.row][cand.col];
        if (stone2 == 0 || !mstone_opponent(stone0, stone2))
            continue;

        if (pre_len > 0 && pos_in_list(pre_captured, pre_len, &cand))
            continue;

        /* find landing square after candidate */
        Position landing;
        int land_rc = scan_direction(cand.row, cand.col, di, dj, &landing);
        if (land_rc != CAPGEN_OK)
            return land_rc;

        if (landing.row == -1 && landing.col == -1)
            continue; /* off board */

        if (c->board.a[landing.row][landing.col] != 0)
            continue; /* blocked */

        /* build new pre_captured list */
        Position new_pre[MAX_PATH_LEN];
        size_t new_pre_len = pre_len;
        for (size_t k = 0; k < pre_len; ++k)
            new_pre[k] = pre_captured[k];
        if (new_pre_len < MAX_PATH_LEN)
            new_pre[new_pre_len++] = cand;
        else
            return CAPGEN_ERR_OVERFLOW;

        int stone3 = c->board.a[landing.row][landing.col];

        PathList other;
        types_pathlist_init(&other);

        /* Mirror Python guard: continue capture only if landing square is not
         * on the endline (compares mboard_endline(stone3) to landing row).
         * stone3 is 0 here, so mboard_endline returns -1 — recursion always
         * proceeds. Kept for parity with the Python source. */
        if (mboard_endline(stone3) != landing.row)
        {
            int sub_rc = compute_captures_pos(c, landing.row, landing.col, start_house, new_pre, new_pre_len, &other);
            if (sub_rc != CAPGEN_OK)
                return sub_rc;
        }

        if (other.len == 0)
        {
            Path p;
            types_path_init(&p);
            if (types_path_push(&p, &landing) != TYPES_PUSH_OK)
                return CAPGEN_ERR_OVERFLOW;
            if (types_pathlist_push(out, &p) != TYPES_PUSH_OK)
                return CAPGEN_ERR_OVERFLOW;
        }
        else
        {
            for (size_t oc = 0; oc < other.len; ++oc)
            {
                Path p;
                types_path_init(&p);
                if (types_path_push(&p, &landing) != TYPES_PUSH_OK)
                    return CAPGEN_ERR_OVERFLOW;
                Path *rest = &other.items[oc];
                for (size_t r = 0; r < rest->len; ++r)
                {
                    if (types_path_push(&p, &rest->items[r]) != TYPES_PUSH_OK)
                        return CAPGEN_ERR_OVERFLOW;
                }
                if (types_pathlist_push(out, &p) != TYPES_PUSH_OK)
                    return CAPGEN_ERR_OVERFLOW;
            }
        }
    }

    return CAPGEN_OK;
}

/* Generate king walks (single-square diagonal moves) for a king at (i,j). */
static int compute_king_walks(checkers_t *c, int i, int j, PathList *out)
{
    if (out == NULL)
        return CHECKERS_ERR_INTERNAL;
    types_pathlist_init(out);

    const int diags[4][2] = {{-1, 1}, {1, 1}, {-1, -1}, {1, -1}};

    for (size_t d = 0; d < 4; ++d)
    {
        int di = diags[d][0];
        int dj = diags[d][1];
        int i2 = i + di;
        int j2 = j + dj;

        if (!mboard_inside_board(i2, j2))
            continue;

        if (c->board.a[i2][j2] != 0)
            continue;

        Path p;
        types_path_init(&p);
        Position from = {.row = i, .col = j};
        Position to = {.row = i2, .col = j2};
        types_path_push(&p, &from);
        types_path_push(&p, &to);
        types_pathlist_push(out, &p);
    }

    return CHECKERS_OK;
}

/* Scan one square along the diagonal (di,dj) starting at (i,j). Writes the
 * resulting square to `out_house`, or {-1,-1} if it leaves the board.
 */
static int scan_direction(int i, int j, int di, int dj, Position *out_house)
{
    if (!out_house)
        return CAPGEN_ERR_NULL_ARG;

    int i2 = i + di;
    int j2 = j + dj;

    if (mboard_inside_board(i2, j2))
    {
        out_house->row = i2;
        out_house->col = j2;
    }
    else
    {
        out_house->row = -1;
        out_house->col = -1;
    }

    return CAPGEN_OK;
}

/* Helper: compare positions */
static int pos_eq(const Position *a, const Position *b)
{
    return a->row == b->row && a->col == b->col;
}

/* Helper: return non-zero if pos appears in list */
static int pos_in_list(const Position *list, size_t len, const Position *pos)
{
    if (list == NULL || len == 0)
        return 0;
    for (size_t k = 0; k < len; ++k)
    {
        if (pos_eq(&list[k], pos))
            return 1;
    }
    return 0;
}

/* Count occupied squares on the board. Relocated to endgame/adjudicate.c
 * (Phase 1 extraction) with the consult that was its only caller. Original
 * definition preserved commented-out:
 *
 * static int checkers_count_pieces(const BoardT *board)
 * {
 *     int count = 0;
 *     for (int i = 0; i < DEFAULT_SIZE; ++i)
 *         for (int j = 0; j < DEFAULT_SIZE; ++j)
 *             if (board->a[i][j] != 0)
 *                 ++count;
 *     return count;
 * }
 */
