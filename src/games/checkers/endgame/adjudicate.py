"""Standalone endgame adjudicator (Python mirror of endgame/adjudicate.c).

The 6-piece perfect-play consult, extracted out of `Checkers.change_state` so the
game itself is governed only by its rules. This module answers exactly one
question -- "what is the perfect-play verdict for this position?" -- as a pure
query. The complementary "...so should the game stop?" decision belongs to the
CALLER (a future analysis tool, an adjudicating experiment runner, a
Chinook-style oracle), not here and not to the game loop.

The side to move is `side_to_move`. The DB result is only valid with no capture
pending for that side, so `adjudicate` DERIVES the pending-capture check itself
and returns None when a capture is pending -- callers cannot forget it.

Liveness (Phase 3, decided): there is deliberately **no in-tree importer or test**
for this module yet -- a CLI/harness was considered and deferred. Python has no
linker to keep it honest the way `adjudicate.c` is kept honest by being compiled
and linked, so until a real caller lands this file can silently drift. The C
`adjudicate.c` is the authoritative reference; keep this mirror in sync with it by
hand until an importer/test exists. Intended future callers: analysis tooling, an
adjudicating experiment runner, a Chinook-style oracle.
"""

from src.games.checkers.endgame import db

# Largest piece count the endgame database covers (it holds every position with
# this many pieces or fewer). Relocated from checkers.py.
ENDGAME_DB_MAX_PIECES = 6


def adjudicate(board, side_to_move: int) -> tuple[str, int | None] | None:
    """Perfect-play verdict for `board` with `side_to_move` to play. Returns
    ('draw', None) or ('won', winning_team), or None when the position is out of
    the database's domain: more than ENDGAME_DB_MAX_PIECES pieces, a capture
    pending for the side to move, or the database returns UNKNOWN / is
    unavailable."""
    pieces = sum(1 for row in board for cell in row if cell != 0)
    if pieces > ENDGAME_DB_MAX_PIECES:
        return None

    # The DB result is only valid with no capture pending for the side to move.
    # Derive it here so the query is total. Import locally to avoid an import
    # cycle (checkers imports this module).
    from src.games.checkers.checkers import Checkers
    if len(Checkers(board, turn=side_to_move).get_possible_captures(side_to_move)) > 0:
        return None

    result = db.lookup_for(side_to_move, board)

    if result == db.DRAW:
        return ('draw', None)
    if result == db.WIN:
        return ('won', side_to_move)
    if result == db.LOSS:
        return ('won', -side_to_move)
    return None  # UNKNOWN
