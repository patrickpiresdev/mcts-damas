#ifndef SRC_GAMES_CHECKERS_ENDGAME_DB_H
#define SRC_GAMES_CHECKERS_ENDGAME_DB_H

#include "../checkers.h"

/* Wrapper around the compiled Chinook 6-piece WLD endgame database.
 *
 * Like db.py, this drives the build/endgamedbaccess binary over its text protocol
 * rather than linking dbaccess.c: it writes the side to move and board to a
 * temp file, feeds it to the binary via input redirection, and parses the
 * win/loss/draw result from stdout. The bitboard packing stays in dbaccess.c.
 *
 * Board coordinates line up with the rest of the project: board row i=0 is db
 * row 8 (top), column j is the file, and the playable dark squares are those
 * where i + j is odd.
 *
 * Caveat from dbaccess.c: the result is only correct when the side to move has
 * no capture pending, and when switching the turn would not make a capture
 * legal. Callers that may hit those positions should filter them out first.
 *
 * The binary reads ./build/DB6 and ./build/DB6.idx relative to the working
 * directory, so the process must run from the project root.
 */

/* WLD result, reported from the perspective of the side to move. */
typedef enum
{
    DB_WIN,
    DB_LOSS,
    DB_DRAW,
    DB_UNKNOWN
} db_result_t;

/* Return the WLD result for `game`, from the perspective of the side to move
 * (game->turn). */
db_result_t db_lookup(const checkers_t *game);

/* Return a static string for a result ("WIN"/"LOSS"/"DRAW"/"UNKNOWN"). */
const char *db_result_str(db_result_t result);

#endif /* SRC_GAMES_CHECKERS_ENDGAME_DB_H */
