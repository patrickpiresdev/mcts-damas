#ifndef SRC_GAMES_CHECKERS_CHECKERS_H
#define SRC_GAMES_CHECKERS_CHECKERS_H

#include "mboard.h"
#include "types.h"

#define CHECKERS_STATUS_STARTED 0
#define CHECKERS_STATUS_WON     1
#define CHECKERS_STATUS_DRAW    2
/* Sentinel: an adjudicator-enabled instance consulted the endgame DB for an
 * in-domain position (<= 6 pieces, no capture pending) but got no WIN/LOSS/DRAW.
 * That is an invalid board / DB bug, not a game outcome -- change_state sets this
 * so the search loop halts and the worker can report it (see the per-player
 * adjudicator plan). Never produced by a rules-only game. */
#define CHECKERS_STATUS_ADJUDICATOR_ERROR 3

/* Maximum successive king-only moves before a draw is declared. A
 * non-termination guard, not a tournament rule. */
#define CHECKERS_MAX_KING_WALKS 60

/* Checkers return codes (3X) */
#define CHECKERS_OK                      30
#define CHECKERS_ERR_NO_ERROR            30
#define CHECKERS_ERR_NO_STONE_TO_CAPTURE 31
#define CHECKERS_ERR_GAME_FINISHED       32
#define CHECKERS_ERR_INVALID_MOVE        33
#define CHECKERS_ERR_NO_STONE_TO_MOVE    34
#define CHECKERS_ERR_NOT_YOUR_TURN       35
#define CHECKERS_ERR_INTERNAL            36
#define CHECKERS_ERR                     36
#define CHECKERS_NO_PROMOTION            37
#define CHECKERS_PROMOTED                38

#define MOVETYPE_WALK    0
#define MOVETYPE_CAPTURE 1

typedef struct checkers_t checkers_t;

struct checkers_t
{
    int turn;
    /* Plies (half-moves) completed so far. The unambiguous counter: one move by one
     * side == one ply, whoever starts. checkers_round() derives the round. */
    int plies;
    int status;
    int king_walks;
    int winner;
    /* Per-instance opt-in: when non-zero, change_state consults the endgame
     * adjudicator for in-domain positions (<= 6 pieces, no capture pending).
     * Default 0 (rules-only); propagated by struct-copy to sub-states/rollouts.
     * Set from the player config (C worker preamble); the game never toggles it. */
    int use_adjudicator;
    BoardT board;
};

typedef struct
{
    checkers_t items[MAX_GAMES];
    size_t len;
} GameList;

void checkers_gamelist_init(GameList *gl);
int checkers_gamelist_push(GameList *gl, checkers_t *c);

void checkers_init(checkers_t *c, BoardT *board, int turn);
int checkers_capture(checkers_t *c, int i, int j);
void checkers_change_state(checkers_t *c);
int checkers_round(const checkers_t *c);
int checkers_check_promotion(checkers_t *c, int i, int j);
int checkers_finished(checkers_t *c);
int checkers_generate_possible_games(checkers_t *c, GameList *out_games, PathList *out_plays, int* out_moves_type);
int checkers_get_possible_movements(checkers_t *c, int team, int *out_type, PathList *out);
int checkers_get_possible_pawn_walks(checkers_t *c, int i, int j, PathList *out);
int checkers_get_possible_walks(checkers_t *c, int team, PathList *out);
const char *checkers_get_status(int status);
int checkers_move(checkers_t *c, Path *p);
void checkers_move_king(checkers_t *c, PathList *movements);
int checkers_move_pawn(checkers_t *c, PathList *movements);
int checkers_tied(checkers_t *c);
int checkers_winner(checkers_t *c);
int checkers_won(checkers_t *c);

#endif /* SRC_GAMES_CHECKERS_CHECKERS_H */
