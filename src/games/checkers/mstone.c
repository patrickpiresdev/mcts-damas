#include "mstone.h"
#include <stdlib.h>

int mstone_is_king(int stone)
{
    return abs(stone) == 2;
}

int mstone_is_black(int stone)
{
    return stone > 0;
}

int mstone_is_white(int stone)
{
    return stone < 0;
}

int mstone_team(int stone)
{
    if (stone == 0)
        return 0;
    return stone > 0 ? 1 : -1;
}

const char *mstone_team_str(int stone)
{
    if (stone == 0)
        return NULL;
    return mstone_is_black(stone) ? "black" : "white";
}

int mstone_opponent(int team1, int team2)
{
    return (team1 * team2) < 0;
}

char mstone_stone_char(int stone)
{
    char _STONE_CHAR[6] = "Ww bB";
    return _STONE_CHAR[stone + 2];
}
