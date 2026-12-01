#include "mboard.h"
#include <stdio.h>
#include <ctype.h>

void mboard_init(BoardT *board)
{
    int dim = DEFAULT_SIZE;
    for (int i = 0; i < dim; ++i)
    {
        for (int j = 0; j < dim; ++j)
        {
            board->a[i][j] = 0;
        }
    }

    for (int i = 0; i < 3; ++i)
    {
        int k = (i % 2 == 0) ? 1 : 0;
        for (int j = k; j < dim; j += 2)
        {
            int i2 = dim - i - 1;
            int j2 = dim - j - 1;
            board->a[i][j] = 1;    /* black stone */
            board->a[i2][j2] = -1; /* white stone */
        }
    }
}

void mboard_draw_board(const BoardT *board)
{
    int dim = DEFAULT_SIZE;
    printf("   ");
    for (int i = 0; i < dim; ++i)
    {
        printf("%2d ", i);
    }
    printf("\n");

    for (int i = 0; i < dim; ++i)
    {
        printf("%2d ", i);
        for (int j = 0; j < dim; ++j)
        {
            int c = board->a[i][j];
            if (c == 0)
            {
                printf(" . ");
            }
            else
            {
                int black = mstone_is_black(c);
                char s = black ? 'b' : 'w';
                if (mstone_is_king(c))
                    s = (char)toupper((unsigned char)s);
                printf(" %c ", s);
            }
        }
        printf("\n");
    }
    printf("\n");
}

int mboard_inside_board(int i, int j)
{
    return (i >= 0 && i < DEFAULT_SIZE && j >= 0 && j < DEFAULT_SIZE);
}

int mboard_endline(int team)
{
    if (mstone_is_black(team))
        return DEFAULT_SIZE - 1;
    if (mstone_is_white(team))
        return 0;
    return -1;
}
