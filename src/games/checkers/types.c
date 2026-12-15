#include "types.h"
#include <stdlib.h>

void types_path_init(Path *p)
{
    p->len = 0;
}

int types_path_push(Path *p, Position *pos)
{
    if (p->len == MAX_PATH_LEN)
        return TYPES_PUSH_ERR_FULL;
    p->items[p->len++] = *pos;
    return TYPES_PUSH_OK;
}

void types_pathlist_init(PathList *pl)
{
    pl->len = 0;
}

int types_pathlist_push(PathList *pl, Path *p)
{
    if (pl->len == MAX_PLAYS)
        return TYPES_PUSH_ERR_FULL;
    pl->items[pl->len++] = *p;
    return TYPES_PUSH_OK;
}

int types_path_equal(const Path *a, const Path *b)
{
    if (a->len != b->len)
        return 0;
    for (size_t i = 0; i < a->len; ++i)
    {
        if (a->items[i].row != b->items[i].row || a->items[i].col != b->items[i].col)
            return 0;
    }
    return 1;
}
