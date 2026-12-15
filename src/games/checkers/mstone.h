#ifndef SRC_GAMES_CHECKERS_MSTONE_H
#define SRC_GAMES_CHECKERS_MSTONE_H

#include <stddef.h>

/* Checkers stone utilities
 * Stone encoding: positive = black, negative = white, zero = empty
 */

int mstone_is_king(int stone);
int mstone_is_black(int stone);
int mstone_is_white(int stone);

/* Returns 1 for black, -1 for white, 0 for empty/none */
int mstone_team(int stone);

/* Returns a pointer to a static string literal ("black"/"white") or NULL for empty */
const char *mstone_team_str(int stone);

/* Returns non-zero if the two arguments are from opposing teams.
 * Accepts either raw stone values (e.g. 2, -3) or normalized team signs (1, -1, 0).
 */
int mstone_opponent(int team1, int team2);

char mstone_stone_char(int stone);

#endif /* SRC_GAMES_CHECKERS_MSTONE_H */
