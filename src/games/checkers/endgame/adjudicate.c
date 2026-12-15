#include "adjudicate.h"
#include "db.h"

/* CHECKERS_ENDGAME_DB_MAX_PIECES now lives in adjudicate.h so callers that
 * pre-gate a consult share the bound. Original left commented-out here:
 *   #define CHECKERS_ENDGAME_DB_MAX_PIECES 6 */

/* Count occupied squares on the board. Declared in adjudicate.h and now
 * non-static so the game's domain gate (checkers_change_state) can reuse it
 * without duplicating the scan (DRY). */
int checkers_count_pieces(const BoardT *board)
{
    int count = 0;
    for (int i = 0; i < DEFAULT_SIZE; ++i)
        for (int j = 0; j < DEFAULT_SIZE; ++j)
            if (board->a[i][j] != 0)
                ++count;
    return count;
}

checkers_adjudication_t checkers_endgame_adjudicate(const checkers_t *game)
{
    checkers_adjudication_t none = { CHECKERS_ADJUDICATION_NONE, 0 };

    /* Only positions the database covers (<= CHECKERS_ENDGAME_DB_MAX_PIECES
     * pieces) are in its domain. */
    if (checkers_count_pieces(&game->board) > CHECKERS_ENDGAME_DB_MAX_PIECES)
        return none;

    /* The DB result is only valid with no capture pending for the side to move
     * (game->turn). Derive it here so the query is total -- a caller cannot
     * forget the precondition. checkers_get_possible_movements returns
     * MOVETYPE_CAPTURE whenever a capture exists, so a WALK type means no
     * capture is pending. It reads the board but does not mutate the game;
     * probe over a local copy to honour the const contract. */
    checkers_t probe = *game;
    int move_type;
    PathList moves;
    types_pathlist_init(&moves);
    if (checkers_get_possible_movements(&probe, probe.turn, &move_type, &moves) != CHECKERS_OK)
        return none;
    if (move_type != MOVETYPE_WALK)
        return none;

    /* db_lookup reads only turn and board and reports from game->turn's view.
     * ---- consult body relocated verbatim from checkers.c:96-111, reshaped
     *      only to RETURN a verdict instead of assigning c->status / c->winner. */
    switch (db_lookup(game))
    {
    case DB_DRAW:
    {
        checkers_adjudication_t v = { CHECKERS_ADJUDICATION_DRAW, 0 };
        return v;
    }
    case DB_WIN:
    {
        checkers_adjudication_t v = { CHECKERS_ADJUDICATION_WIN, game->turn };
        return v;
    }
    case DB_LOSS:
    {
        checkers_adjudication_t v = { CHECKERS_ADJUDICATION_WIN, -game->turn };
        return v;
    }
    default: /* DB_UNKNOWN: not covered */
        return none;
    }
}
