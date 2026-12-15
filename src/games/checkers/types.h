#ifndef SRC_GAMES_CHECKERS_TYPES_H
#define SRC_GAMES_CHECKERS_TYPES_H

#include <stddef.h>

#define MAX_PATH_LEN 13 // max pieces plus one extra

/* Types push return codes (6X) */
#define TYPES_PUSH_OK       60
#define TYPES_PUSH_ERR_FULL 61
#define MAX_PLAYS 32
#define MAX_GAMES 32

typedef struct
{
    short int row;
    short int col;
} Position;

typedef struct
{
    Position from;
    Position to;
} Move;

typedef struct
{
    Position items[MAX_PATH_LEN];
    size_t len;
} Path;

typedef struct
{
    Path items[MAX_PLAYS];
    size_t len;
} PathList;

void types_path_init(Path *p);
int types_path_push(Path *p, Position *pos);

void types_pathlist_init(PathList *pl);
int types_pathlist_push(PathList *pl, Path *p);

/* Compare two paths for equality */
int types_path_equal(const Path *a, const Path *b);

#endif
