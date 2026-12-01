"""Python wrapper around the compiled Chinook 6-piece WLD endgame database.

The `build/endgamedbaccess` binary (built from `dbaccess.c`) reads commands on stdin
and prints to stdout. We drive it non-interactively: select the side to move, set
up the position, ask for the win/loss/draw result, and quit. See `dbaccess.c` for
the raw protocol; the relevant pieces are:

  * first char `B`/`W` picks the side to move;
  * `s` sets up a position, reading rows 8->1 (top->bottom), four dark squares
    per row, left to right, with `b`/`B` black man/king, `w`/`W` white man/king
    and `.` (or space) empty; a newline ends a row early;
  * `R` prints `This position is WIN /LOSS/DRAW/UNKNOWN`;
  * `q` quits.

Board coordinates line up with the rest of the project (see
`chinook_protocol.CTOM`): project row `i=0` is db row 8 (top), column `j` is the
file, and the playable dark squares are those where `i + j` is odd.

Caveat from `dbaccess.c`: the result is only correct when the side to move has no
capture pending, and when switching the turn would not make a capture legal.
Callers that may hit those positions should filter them out first.
"""

import re
import subprocess
from pathlib import Path
from src.games.checkers import mstone

# WLD result is reported from the perspective of the side to move.
WIN     = 'WIN'
LOSS    = 'LOSS'
DRAW    = 'DRAW'
UNKNOWN = 'UNKNOWN'

# dbaccess.c reads ./build/DB6 and ./build/DB6.idx relative to the working
# directory, so the binary must be run from the project root (this file is at
# src/games/checkers/endgame/db.py -> parents[4] is the repo root).
_ROOT   = Path(__file__).resolve().parents[4]
_BINARY = _ROOT / 'build' / 'endgamedbaccess'

_RESULT_RE = re.compile(r'This position is (\w+)')


class EndgameDBError(RuntimeError):
    """The db binary failed to run or returned no parseable result."""


def _turn_char(turn: int) -> str:
    # +1 black, -1 white (mstone convention)
    return 'B' if turn > 0 else 'W'


def _setup_rows(board) -> str:
    """Render the 8 setup rows (db row 8 -> 1 == project row 0 -> 7). Each row
    is the four dark squares (where i + j is odd) in increasing column order,
    followed by a newline."""
    dim = len(board)
    rows = []
    for i in range(dim):
        row = ''
        for j in range(dim):
            stone = board[i][j]
            if (i + j) % 2 == 0:
                continue

            row += mstone.stone_char(stone)
        rows.append(row.rstrip())
    return '\n'.join(rows) + '\n'


def build_input(game) -> str:
    """Build the full stdin string for one position query from a game."""
    return build_input_for(game.turn, game.board)


def build_input_for(turn, board) -> str:
    """Build the full stdin string for one position query from `turn` and
    `board` (useful when the side to move differs from a game's `turn`)."""
    return (
        _turn_char(turn) + '\n'
        + 's\n'
        + _setup_rows(board)
        + 'R\n'
        + 'q\n'
    )


def lookup(game) -> str:
    """Return the WLD result (`WIN`/`LOSS`/`DRAW`/`UNKNOWN`) for `game`,
    from the perspective of the side to move (`game.turn`)."""
    return lookup_for(game.turn, game.board)


def lookup_for(turn, board) -> str:
    """Return the WLD result (`WIN`/`LOSS`/`DRAW`/`UNKNOWN`) for `board` with
    `turn` to move, from that side's perspective."""
    stdin = build_input_for(turn, board)
    try:
        out = subprocess.run(
            [str(_BINARY)],
            input=stdin,
            capture_output=True,
            text=True,
            cwd=_ROOT
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise EndgameDBError(f'failed to run {_BINARY}: {exc}') from exc

    match = _RESULT_RE.search(out.stdout)
    if not match:
        raise EndgameDBError(
            f'no result in db output (returncode={out.returncode})\n'
            f'--- stdin ---\n{stdin}\n--- stdout ---\n{out.stdout}\n'
            f'--- stderr ---\n{out.stderr}'
        )
    return match.group(1)
