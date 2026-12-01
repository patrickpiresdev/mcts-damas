#ifndef SRC_MCTS_LOG_H
#define SRC_MCTS_LOG_H

#include <stdio.h>
#include <unistd.h>

#include "node_pool.h"

#define MCTS_LOG(fmt, ...) \
    do { \
        fprintf(stderr, "[mcts pid=%d] " fmt "\n", (int)getpid(), ##__VA_ARGS__); \
    } while (0)

static inline void mcts_log_path(const char *label, const Path *p)
{
    fprintf(stderr, "[mcts pid=%d] %s=[", (int)getpid(), label);
    if (p != NULL)
    {
        for (size_t i = 0; i < p->len; i++)
        {
            fprintf(stderr, "(%d,%d)%s",
                    p->items[i].row, p->items[i].col,
                    (i + 1 < p->len) ? "," : "");
        }
    }
    fprintf(stderr, "]\n");
}

#endif /* SRC_MCTS_LOG_H */
