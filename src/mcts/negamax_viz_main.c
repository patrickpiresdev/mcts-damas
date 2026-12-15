/* Standalone harness that runs the real negamax search (minimax_trace) on a
 * single, caller-supplied position and dumps the whole search tree. Isolated
 * from MCTS: it reads one game state, calls the actual policy code, and writes
 * one record per visited node. The Python/Streamlit tooling parses the dump to
 * visualize the tree, the leaf evaluations, and how values are backed up.
 *
 * Input file:
 *   <depth>
 *   <turn>
 *   <8 rows of 8 ints>      (board, top to bottom)
 *
 * Output file: one node per record, streamed in postorder.
 *   NODE <id> <parent_id> <depth> <turn> <kind> <value> <move_len> [r c ...]
 *   <8 rows of 8 ints>      (this node's board)
 */
#include <stdio.h>

#include "mcts/simulation_policies.h"
#include "games/checkers/checkers.h"
#include "games/checkers/mboard.h"

#define VIZ_EXIT_OK         0
#define VIZ_EXIT_BAD_ARGS   1
#define VIZ_EXIT_OPEN_INPUT 2
#define VIZ_EXIT_OPEN_OUT   3
#define VIZ_EXIT_BAD_INPUT  4

typedef struct
{
    FILE *out;
} viz_ctx;

static void emit_node(void *ctx, int node_id, int parent_id, int depth,
                      int turn, const BoardT *board, int kind, int value,
                      const Path *move_from_parent)
{
    FILE *out = ((viz_ctx *)ctx)->out;
    size_t move_len = move_from_parent ? move_from_parent->len : 0;

    fprintf(out, "NODE %d %d %d %d %d %d %zu",
            node_id, parent_id, depth, turn, kind, value, move_len);
    for (size_t k = 0; k < move_len; ++k)
        fprintf(out, " %d %d", move_from_parent->items[k].row,
                move_from_parent->items[k].col);
    fputc('\n', out);

    for (int r = 0; r < DEFAULT_SIZE; ++r)
    {
        for (int c = 0; c < DEFAULT_SIZE; ++c)
            fprintf(out, c ? " %d" : "%d", board->a[r][c]);
        fputc('\n', out);
    }
}

int main(int argc, char *argv[])
{
    if (argc < 3)
    {
        fprintf(stderr, "usage: %s <input_file> <output_file>\n", argv[0]);
        return VIZ_EXIT_BAD_ARGS;
    }

    FILE *fin = fopen(argv[1], "r");
    if (!fin)
    {
        perror("open input");
        return VIZ_EXIT_OPEN_INPUT;
    }

    int depth;
    if (fscanf(fin, "%d", &depth) != 1)
    {
        fprintf(stderr, "error: failed to read depth\n");
        fclose(fin);
        return VIZ_EXIT_BAD_INPUT;
    }

    int turn;
    if (fscanf(fin, "%d", &turn) != 1)
    {
        fprintf(stderr, "error: failed to read turn\n");
        fclose(fin);
        return VIZ_EXIT_BAD_INPUT;
    }

    BoardT board;
    for (int r = 0; r < DEFAULT_SIZE; ++r)
    {
        for (int c = 0; c < DEFAULT_SIZE; ++c)
        {
            if (fscanf(fin, "%d", &board.a[r][c]) != 1)
            {
                fprintf(stderr, "error: failed to read board cell (%d,%d)\n", r, c);
                fclose(fin);
                return VIZ_EXIT_BAD_INPUT;
            }
        }
    }
    fclose(fin);

    /* plies/status/king_walks are left at their init defaults (fresh, ongoing
     * game): the search only depends on the board and side to move. */
    checkers_t game;
    checkers_init(&game, &board, turn);

    FILE *fout = fopen(argv[2], "w");
    if (!fout)
    {
        perror("open output");
        return VIZ_EXIT_OPEN_OUT;
    }

    viz_ctx ctx = { .out = fout };
    minimax_trace(&game, depth, emit_node, &ctx);

    fclose(fout);
    return VIZ_EXIT_OK;
}
