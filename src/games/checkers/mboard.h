#ifndef SRC_GAMES_CHECKERS_MBOARD_H
#define SRC_GAMES_CHECKERS_MBOARD_H

#include <stddef.h>
#include "mstone.h"

/* Fixed board dimension (matches Python DEFAULT_SIZE) */
#define DEFAULT_SIZE 8

typedef struct
{
    int a[DEFAULT_SIZE][DEFAULT_SIZE];
} BoardT;

/* Initialize and return a new board with starting position */
void mboard_init(BoardT *board);

/* Print board to stdout (text) */
void mboard_draw_board(const BoardT *board);

/* Return non-zero if (i,j) is inside the board */
int mboard_inside_board(int i, int j);

/* Return 0 for black endline, DEFAULT_SIZE-1 for white endline, -1 otherwise */
int mboard_endline(int team);

#endif /* SRC_GAMES_CHECKERS_MBOARD_H */
