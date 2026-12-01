#ifndef SRC_GAMES_CHECKERS_ENDGAME_ADJUDICATE_H
#define SRC_GAMES_CHECKERS_ENDGAME_ADJUDICATE_H

#include "../checkers.h"

/* Standalone endgame adjudicator: the 6-piece perfect-play consult, extracted
 * out of checkers_change_state so the game itself is governed only by its rules.
 *
 * This unit answers exactly one question: "what is the perfect-play verdict for
 * this position?" It is a pure query -- it takes a `const checkers_t *` and
 * RETURNS a verdict; it never mutates status/winner and it is never called by
 * the game loop. The complementary decision -- "...so should the game stop?" --
 * belongs to the CALLER (a future analysis tool, an adjudicating experiment
 * runner, a Chinook-style oracle), not to this function and not to the game.
 *
 * Kept built and linked (see the Makefile) with no in-tree caller, so it cannot
 * silently rot: it must keep compiling against checkers_t and db.h.
 *
 * The side to move is `game->turn`. The DB result is only valid with no capture
 * pending for that side, so this function DERIVES the pending-capture check
 * itself and returns NONE when a capture is pending -- callers cannot forget it.
 */

/* Largest piece count the endgame database covers (it holds every position with
 * this many pieces or fewer). Exposed in the header (was a private #define in
 * adjudicate.c) so a caller that pre-gates a consult -- e.g. checkers_change_state
 * deciding "is this position in the DB's domain?" -- uses the same bound. */
#define CHECKERS_ENDGAME_DB_MAX_PIECES 6

typedef enum
{
    CHECKERS_ADJUDICATION_NONE, /* out of the DB's domain (too many pieces,
                                 * capture pending, or DB returned UNKNOWN) */
    CHECKERS_ADJUDICATION_DRAW,
    CHECKERS_ADJUDICATION_WIN
} checkers_adjudication_kind_t;

typedef struct
{
    checkers_adjudication_kind_t kind;
    int winner; /* the winning team (+1/-1); meaningful only when kind == WIN */
} checkers_adjudication_t;

/* Perfect-play verdict for `game`'s position, from the side-to-move's
 * (game->turn) view. Returns CHECKERS_ADJUDICATION_NONE when out of the DB's
 * domain. Never called by the game itself. */
checkers_adjudication_t checkers_endgame_adjudicate(const checkers_t *game);

/* Count occupied squares on `board`. Exposed (was static in adjudicate.c) so the
 * game's own domain gate can reuse it instead of duplicating the scan (DRY). */
int checkers_count_pieces(const BoardT *board);

#endif /* SRC_GAMES_CHECKERS_ENDGAME_ADJUDICATE_H */
