#ifndef SRC_GAMES_CHECKERS_ENDGAME_DBACCESS_H
#define SRC_GAMES_CHECKERS_ENDGAME_DBACCESS_H

/* In-process entry point into the Chinook 6-piece WLD endgame database.
 *
 * Implemented in dbaccess_lib.c — a specialized copy of the vendored dbaccess.c
 * with its interactive main() disabled and its index math made 64-bit safe — so
 * the database can be linked into the worker and called directly instead of
 * driving build/endgamedbaccess as a subprocess (as db.py / the old db.c did).
 *
 * `turn`  is 'B' (black to move) or 'W' (white to move).
 * `board` is the 8 setup rows the REPL's 's' command would read: db row 8 (top)
 *         first == project row 0, each row up to 4 dark-square chars from
 *         "wWbB. " terminated by '\n' (exactly what db.c's board renderer emits).
 *
 * Returns the win/loss/draw result from the side-to-move's perspective, as an
 * int in db_result_t order: 0 = WIN, 1 = LOSS, 2 = DRAW, 3 = UNKNOWN.
 *
 * Deliberately a plain int rather than db_result_t: dbaccess_lib.c includes this
 * header, and db.h's `DB_UNKNOWN` enumerator would clash with dbaccess.c's
 * `#define DB_UNKNOWN -9999`. db.c casts the returned int to db_result_t.
 */
int endgame_db_query(char turn, const char *board);

#endif /* SRC_GAMES_CHECKERS_ENDGAME_DBACCESS_H */
