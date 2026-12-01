CC = gcc
CFLAGS = -std=c11 -Wall -Werror -Isrc
BUILD_DIR = build
PYTHON ?= python3

# Source dirs
CHECKERS_SRC_DIR = src/games/checkers
MAB_SRC_DIR = src/mab
ENDGAME_SRC_DIR = src/games/checkers/endgame

# Checkers library sources (single English ruleset). The game itself is now
# rule-governed and does NOT consult the endgame database. endgame/adjudicate.c
# is the standalone perfect-play adjudicator extracted out of checkers.c: it
# consults the DB wrapper (endgame/db.c) and is built and linked with no in-tree
# caller (kept for future use) so it cannot silently rot. Both binaries pull
# db.c + adjudicate.c through CHECKERS_SRCS.
CHECKERS_SRCS = $(wildcard $(CHECKERS_SRC_DIR)/*.c) $(ENDGAME_SRC_DIR)/db.c $(ENDGAME_SRC_DIR)/adjudicate.c

# Binaries in build/
WORKER_BIN = $(BUILD_DIR)/mcts_worker
VIZ_BIN = $(BUILD_DIR)/negamax_viz

# Chinook endgame database: vendored third-party access program + data files.
# dbaccess.c is now built as a native 64-bit binary (the three width fixes that
# made this possible are documented in endgame/DBACCESS_64BIT_PORT.md); it still
# needs its own compile flags because the K&R code would not survive the project
# CFLAGS, so it is built separately from the rest of the C layer.
ENDGAME_BIN = $(BUILD_DIR)/endgamedbaccess
ENDGAME_DB = $(BUILD_DIR)/DB6
ENDGAME_ZIP = $(ENDGAME_SRC_DIR)/DB6.zip
ENDGAME_CFLAGS = -D"u_int=unsigned int" -D"u_char=unsigned char" -w

# In-process wrapper that drives the endgamedbaccess binary over its text protocol.
DB_OBJ = $(BUILD_DIR)/db.o

# dbaccess_lib.c: the in-process copy of dbaccess.c (no main, quiet, 64-bit
# safe). Vendored K&R code, so it uses the same -w and u_int/u_char defines as
# the original target — never the project CFLAGS.
DBACCESS_LIB_SRC = $(ENDGAME_SRC_DIR)/dbaccess_lib.c
DBACCESS_LIB_OBJ = $(BUILD_DIR)/dbaccess_lib.o

.PHONY: all worker negamax_viz endgamedbaccess db clean

all: worker

# worker: compile the Python-callable MCTS worker binary. db.c (in CHECKERS_SRCS)
# now calls the in-process endgame database, so dbaccess_lib.o is linked in and
# the DB6 data files must be present (the lookup reads ./build/DB6[.idx] at
# runtime, from the project root). dbaccess_lib.o is built separately because it
# cannot compile under the project CFLAGS.
worker: $(DBACCESS_LIB_OBJ) $(ENDGAME_DB)
	mkdir -p $(BUILD_DIR)
	$(CC) $(CFLAGS) -o $(WORKER_BIN) \
	    src/mcts/worker_main.c \
	    $(CHECKERS_SRCS) $(wildcard $(MAB_SRC_DIR)/*.c) \
	    src/mcts/node_pool.c src/mcts/mcts.c src/mcts/simulation_policies.c \
	    $(DBACCESS_LIB_OBJ) -lm

# worker-debug: same as worker but with debug symbols and no optimisation
worker-debug: $(DBACCESS_LIB_OBJ) $(ENDGAME_DB)
	mkdir -p $(BUILD_DIR)
	$(CC) $(CFLAGS) -g -O0 -o $(WORKER_BIN) \
	    src/mcts/worker_main.c \
	    $(CHECKERS_SRCS) $(wildcard $(MAB_SRC_DIR)/*.c) \
	    src/mcts/node_pool.c src/mcts/mcts.c src/mcts/simulation_policies.c \
	    $(DBACCESS_LIB_OBJ) -lm

# negamax_viz: standalone harness that dumps the negamax search tree for one
# position (drives the minimax tree visualizer). Also links the endgame database
# via db.c, so it needs dbaccess_lib.o and the DB6 data too.
negamax_viz: $(DBACCESS_LIB_OBJ) $(ENDGAME_DB)
	mkdir -p $(BUILD_DIR)
	$(CC) $(CFLAGS) -o $(VIZ_BIN) \
	    src/mcts/negamax_viz_main.c \
	    $(CHECKERS_SRCS) src/mcts/simulation_policies.c \
	    $(DBACCESS_LIB_OBJ) -lm

# endgamedbaccess: unpack the Chinook 6-piece WLD database into build/ and build
# its (now 64-bit) access binary. Run build/endgamedbaccess from the project root
# so it finds the ./build/DB6 and ./build/DB6.idx data files referenced by dbaccess.c.
endgamedbaccess: $(ENDGAME_BIN) $(ENDGAME_DB)

$(ENDGAME_BIN): $(ENDGAME_SRC_DIR)/dbaccess.c
	mkdir -p $(BUILD_DIR)
	$(CC) $(ENDGAME_CFLAGS) -o $(ENDGAME_BIN) $(ENDGAME_SRC_DIR)/dbaccess.c

$(ENDGAME_DB): $(ENDGAME_ZIP)
	mkdir -p $(BUILD_DIR)
	$(PYTHON) -m zipfile -e $(ENDGAME_ZIP) $(BUILD_DIR)

# db: compile the wrapper (no main of its own) under the project flags to an
# object file. It calls the endgamedbaccess binary at runtime, so building it
# also needs the `endgamedbaccess` target and a project-root working directory.
db: $(DB_OBJ)

$(DB_OBJ): $(ENDGAME_SRC_DIR)/db.c $(ENDGAME_SRC_DIR)/db.h
	mkdir -p $(BUILD_DIR)
	$(CC) $(CFLAGS) -c -o $(DB_OBJ) $(ENDGAME_SRC_DIR)/db.c

# dbaccess_lib.o: the in-process endgame database, compiled 64-bit with the
# vendored flags (NOT the project CFLAGS — the K&R code won't survive
# -Wall -Werror), linked into the worker/viz binaries. Keep the u_int/u_char
# defines in sync with the endgamedbaccess target.
$(DBACCESS_LIB_OBJ): $(DBACCESS_LIB_SRC) $(ENDGAME_SRC_DIR)/dbaccess.h
	mkdir -p $(BUILD_DIR)
	$(CC) -c -w -D"u_int=unsigned int" -D"u_char=unsigned char" \
	    -o $(DBACCESS_LIB_OBJ) $(DBACCESS_LIB_SRC)

clean:
	rm -rf $(BUILD_DIR)
