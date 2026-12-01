/* popen/pclose/mkstemp/fdopen are POSIX; request them under -std=c11. */
#define _POSIX_C_SOURCE 200809L

#include "db.h"
#include "dbaccess.h"
#include "../mboard.h"
#include "../mstone.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* Was: path to the build/endgamedbaccess binary, driven as a subprocess. The
 * in-process path (endgame_db_query in dbaccess_lib.c) replaces it, so the
 * binary is no longer invoked from here. Kept commented per no-delete. */
/* #define ENDGAME_BINARY "build/endgamedbaccess" */

/* Render `game`'s board into `board` as the 8 setup rows endgame_db_query()
 * expects: 8 rows top->bottom (db row 8 first == project row 0), each row its
 * four dark squares (where i + j is odd) left to right via mstone_stone_char
 * ('b'/'B', 'w'/'W', ' ' empty), terminated by '\n', then a NUL.
 *
 * Adapted from the old build_script: the turn/'s' prefix and 'R'/'q' suffix that
 * framed the subprocess stdin protocol are dropped — endgame_db_query() takes
 * the side to move separately and needs no commands, just the raw board rows.
 * `board` must hold at least DEFAULT_SIZE * (DEFAULT_SIZE/2 + 1) + 1 bytes
 * (41 for the 8x8 board). */
static void build_board(const checkers_t *game, char *board)
{
    size_t n = 0;

    for (int i = 0; i < DEFAULT_SIZE; i++)
    {
        for (int j = 0; j < DEFAULT_SIZE; j++)
            if ((i + j) % 2 != 0)
                board[n++] = mstone_stone_char(game->board.a[i][j]);
        board[n++] = '\n';
    }

    board[n] = '\0';
}

db_result_t db_lookup(const checkers_t *game)
{
    /* In-process lookup: render the board and query the linked database copy
     * (dbaccess_lib.c) directly — no temp file, no subprocess. endgame_db_query
     * returns an int in db_result_t order (0=WIN, 1=LOSS, 2=DRAW, 3=UNKNOWN),
     * so the cast is exact. */
    char board[64];
    build_board(game, board);
    char turn_char = game->turn > 0 ? 'B' : 'W';
    /* DISABLED DIAGNOSTIC — uncomment the two fprintf lines below to trace every
     * DB consult to stderr: board+turn BEFORE the query, mapped result AFTER. A
     * consult with no following "[db] result" line is the one that crashed the
     * engine (exit(-1)/segfault); paired prints at the exit(-1) sites in
     * dbaccess_lib.c (search "[db]") then say which internal check tripped. Left
     * in (commented) after the Phase 5 64-bit sentinel fix so a future endgame
     * crash during a full run can be pinpointed by simply re-enabling these. */
    /* fprintf(stderr, "[db] consult turn=%c board=\n%s", turn_char, board); */
    db_result_t r = (db_result_t) endgame_db_query(turn_char, board);
    /* fprintf(stderr, "[db] result=%s\n", db_result_str(r)); */
    return r;

#if 0 /* Former subprocess implementation, replaced by the in-process call
       * above. Disabled with #if 0 (not a block comment) because its body
       * contains block comments. Kept for reference per no-delete; note it
       * called the old build_script (now build_board) and ENDGAME_BINARY. */
    /* Write the protocol script to a temp file and feed it to the binary via
     * input redirection, then scan stdout for "This position is <result>". */
    char script[128];
    build_script(game, script, sizeof script);

    char path[] = "/tmp/endgamedbXXXXXX";
    int fd = mkstemp(path);
    if (fd < 0)
        return DB_UNKNOWN;

    FILE *in = fdopen(fd, "w");
    if (in == NULL)
    {
        close(fd);
        remove(path);
        return DB_UNKNOWN;
    }
    fputs(script, in);
    fclose(in);

    char command[256];
    snprintf(command, sizeof command, ENDGAME_BINARY " < %s", path);

    FILE *out = popen(command, "r");
    if (out == NULL)
    {
        remove(path);
        return DB_UNKNOWN;
    }

    db_result_t result = DB_UNKNOWN;
    char line[256];
    while (fgets(line, sizeof line, out) != NULL)
    {
        char word[16];
        if (sscanf(line, "This position is %15s", word) == 1)
        {
            if (strcmp(word, "WIN") == 0)
                result = DB_WIN;
            else if (strcmp(word, "LOSS") == 0)
                result = DB_LOSS;
            else if (strcmp(word, "DRAW") == 0)
                result = DB_DRAW;
            break;
        }
    }

    pclose(out);
    remove(path);
    return result;
#endif
}

const char *db_result_str(db_result_t result)
{
    switch (result)
    {
    case DB_WIN:
        return "WIN";
    case DB_LOSS:
        return "LOSS";
    case DB_DRAW:
        return "DRAW";
    default:
        return "UNKNOWN";
    }
}
