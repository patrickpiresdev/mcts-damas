import copy as cp
from src.games.checkers import mstone, mboard
from src.games.checkers.mboard import BoardT
from src.games.checkers.types import PathT, MoveT, PositionT
# Per-player adjudicator work: the game may consult the endgame adjudicator again,
# per instance and only for in-domain positions. Re-import the pure query and the
# domain bound (both live in endgame/adjudicate.py). The DB wrapper `db` stays
# out -- the game talks to the adjudicator, not the DB directly.
from src.games.checkers.endgame.adjudicate import adjudicate, ENDGAME_DB_MAX_PIECES


class EndgameAdjudicatorError(Exception):
    """Raised when an adjudicator-enabled game consults the endgame DB for an
    in-domain position (flag set, <= ENDGAME_DB_MAX_PIECES pieces, no capture
    pending) but gets back no WIN/LOSS/DRAW. That means the board is out of the
    DB's valid input or the DB has a bug, so the game stops loudly for later
    evaluation. Carries the consulted board, the side to move, and the result."""

    def __init__(self, board, side_to_move, result):
        self.board        = board
        self.side_to_move = side_to_move
        self.result       = result
        super().__init__(
            f'endgame adjudicator returned no WIN/LOSS/DRAW (result={result!r}) for an '
            f'in-domain position (side_to_move={side_to_move}); board={board!r}'
        )

class Checkers:
    def __init__(self, board: BoardT, turn=1, use_adjudicator: bool = False):
        self.turn       = turn
        # Plies (half-moves) completed so far. The unambiguous counter: one move by
        # one side == one ply, whoever starts. `round_number()` derives the round.
        self.plies      = 0
        self.status     = 'started'
        self.king_walks = 0
        self.board      = board
        # Per-instance opt-in: when True, change_state consults the endgame
        # adjudicator for in-domain positions (<= ENDGAME_DB_MAX_PIECES pieces, no
        # capture pending). Default False (rules-only); propagated by copy() to
        # sub-states/rollouts. Set from the player config; the game never toggles it.
        self.use_adjudicator = use_adjudicator
        # A side with no legal move loses, so the winner is always the last mover.
        # Kept as an explicit team (+1/-1) rather than overloading `turn`, which
        # keeps flipping as play advances.
        self.winner_team: int | None = None

    def copy(self):
        new_game                 = Checkers(board=cp.deepcopy(self.board))
        new_game.turn            = self.turn
        new_game.plies           = self.plies
        new_game.status          = self.status
        new_game.king_walks      = self.king_walks
        new_game.winner_team     = self.winner_team
        new_game.use_adjudicator = self.use_adjudicator
        return new_game

    def capture(self, i: int, j: int) -> None:
        stone = self.board[i][j]
        if stone == 0:
            raise Exception("there is no stone to be captured.")

        self.board[i][j] = 0

    def change_state(self) -> None:
        # change_state runs exactly once per completed move, so this is where the
        # ply count advances. Counted before the terminal checks below: the move
        # that ends the game is a ply like any other.
        self.plies += 1

        # change_state runs after a move with self.turn still the player who just
        # moved, so the side about to move is its opponent.
        side_to_move = -self.turn
        # move_type feeds both the no-move loss check and the adjudicator gate
        # below ('walk' == no capture pending for the side to move).
        move_type, moves = self.get_possible_movements(side_to_move)

        # The side to move cannot move (no pieces, or fully blocked): it loses, so
        # the player who just moved wins. This is an irreducible terminal rule.
        # `turn` stays the last mover; the winner is recorded separately.
        if len(moves) == 0:
            self.status      = 'won'
            self.winner_team = self.turn
            return

        # Per-player adjudicator gate: consult the endgame adjudicator iff this
        # instance is opted in AND the position is in the DB's domain -- <= MAX
        # pieces AND no capture pending. Short-circuit so a rules-only game never
        # pays the piece-count scan. A >6-piece position never reaches a DB lookup.
        if self.use_adjudicator and move_type == 'walk' \
                and sum(1 for row in self.board for cell in row if cell != 0) <= ENDGAME_DB_MAX_PIECES:
            verdict = adjudicate(self.board, side_to_move)
            if verdict is None:
                # Gated in (<= MAX pieces, no capture) yet no WIN/LOSS/DRAW: the DB
                # was asked and gave nothing (UNKNOWN / invalid board / bug). Not a
                # fall-through to the rules -- stop loudly so it can be evaluated.
                raise EndgameAdjudicatorError(self.board, side_to_move, verdict)
            kind, winner = verdict
            if kind == 'draw':
                self.status = 'draw'
            else:  # 'won'
                self.status      = 'won'
                self.winner_team = winner
            return

        # King-walk draw (re-enabled rule): too many successive king-only moves
        # with no capture is a draw. A natural-termination rule; no database.
        if self._tied_by_king_walks():
            self.status = 'draw'
            return

        # Not terminal here: advance the turn.
        self.turn *= -1 # change turn

    def round_number(self) -> int:
        """The round this game is on: one round == one ply per side. Derived from
        `plies` rather than counted, so the stored counter stays unambiguous (it
        used to be bumped only on black's ply, a legacy Brazilian-checkers rule)."""
        return self.plies // 2 + 1

    # _endgame_db_verdict relocated to endgame/adjudicate.py as the module-level
    # adjudicate(board, side_to_move) (Phase 1 extraction). Original preserved
    # commented-out:
    #
    # def _endgame_db_verdict(self, side_to_move: int) -> tuple[str, int | None] | None:
    #     """Consult the endgame database for the position with `side_to_move` to
    #     play. Returns ('draw', None) or ('won', winning_team), or None when the
    #     position is not covered (more than ENDGAME_DB_MAX_PIECES pieces, or the
    #     database returns UNKNOWN / is unavailable). The caller must ensure no
    #     capture is pending (the result is only valid otherwise)."""
    #     pieces = sum(1 for row in self.board for cell in row if cell != 0)
    #     if pieces > ENDGAME_DB_MAX_PIECES:
    #         return None
    #
    #     result = db.lookup_for(side_to_move, self.board)
    #
    #     if result == db.DRAW:
    #         return ('draw', None)
    #     if result == db.WIN:
    #         return ('won', side_to_move)
    #     if result == db.LOSS:
    #         return ('won', -side_to_move)
    #     return None  # UNKNOWN

    def check_promotion(self, i: int, j: int) -> None:
        stone     = self.board[i][j]
        el        = mboard.endline(self.board, stone)

        if i != el: # did not reached endline
            return

        self.board[i][j] += stone # promote to king

    def finished(self) -> bool:
        return self.status != 'started'

    def get_max_king_walks(self) -> int:
        # Sized as a non-termination guard, not a tournament rule — in a Chinook
        # game Chinook decides game-over; this just bounds runaway king endgames.
        return 60

    def generate_possible_games(self) -> tuple[list, list[PathT], str]:
        moves_type, possible_plays = self.get_possible_movements(self.turn)

        possible_games = []
        for play in possible_plays:
            new_game = self.copy()
            new_game.move(play)
            possible_games.append(new_game)

        return possible_games, possible_plays, moves_type

    def get_possible_captures(self, team: str) -> list[PathT]:
        captures                 = []
        dim = len(self.board) # board dimension

        for i in range(dim):
            for j in range(dim):
                stone = self.board[i][j]

                # skip empty houses and opponent stones
                if stone == 0 or mstone.opponent(stone, team):
                    continue

                current_captures = self.get_possible_captures_pos(i, j, start_house=(i, j))

                for capture in current_captures:
                    captures.append([(i, j)] + capture)

        return captures

    def get_possible_captures_pos(self, i: int, j: int, start_house: PositionT, pre_captured: list[PositionT] = []) -> list[PathT]:
        directions = None

        black_directions = [(1, 1), (1, -1)]
        white_directions = [(-1, 1), (-1, -1)]

        captures = []

        i0, j0 = start_house
        stone0  = self.board[i0][j0]

        if mstone.is_king(stone0):
            directions = [(-1, 1), (1, 1), (-1, -1), (1, -1)]
        else:
            if mstone.is_black(stone0):
                directions = black_directions
            else:
                directions = white_directions

        for di, dj in directions:
            houses = self._scan_direction(i, j, di, dj)
            house_capture = houses[-1]

            if house_capture is None:
                # scanned direction and is off the board without finding stone to capture -> go to the next direction
                continue

            i2, j2 = house_capture
            stone2 = self.board[i2][j2]

            if not mstone.opponent(stone0, stone2) or house_capture in pre_captured:
                # scanned direction and found stone blocking path (same team or pre captured) -> go to the next direction
                # or scanned direction, only one house forward for pawns, and the house is empty
                continue

            houses = self._scan_direction(i2, j2, di, dj)

            for house in houses:
                if house is None:
                    break

                i3, j3 = house
                stone3 = self.board[i3][j3]

                if stone3 != 0: # house has stone
                    break

                other_captures = []

                if mboard.endline(self.board, stone3) != i3: # continue capture if did not reached endline
                    other_captures = self.get_possible_captures_pos(i3, j3, start_house, pre_captured = pre_captured + [house_capture])

                if len(other_captures) == 0:
                    captures.append([(i3, j3)])
                else:
                    for other_capture in other_captures:
                        captures.append([(i3, j3)] + other_capture)

        return captures

    def get_possible_king_walks(self, i: int, j: int) -> list[PathT]:
        diagonals = [(-1, 1), (1, 1), (-1, -1), (1, -1)]
        walks     = []

        for di, dj in diagonals:
            i2, j2 = i + di, j + dj

            if not mboard.inside_board(self.board, i2, j2):
                continue

            if self.board[i2][j2] != 0:
                continue

            walks.append([(i, j), (i2, j2)])

        return walks

    def _scan_direction(self, i: int, j: int, di: int, dj: int) -> PathT:
        # i, j -> scanning start position
        # di, dj -> define scanning direction
        # start_house -> define a house to be ignored, considered.
        # that's useful when scanning a diagonal that contains the stone doing successive capture.

        houses = []
        i, j   = i + di, j + dj

        if mboard.inside_board(self.board, i, j):
            houses.append((i, j))
        else:
            houses.append(None)

        return houses

    def get_possible_movements(self, team: str) -> tuple[str, list[PathT]]:
        # return movement type (capture or walk) and the possible paths for turn team
        captures = self.get_possible_captures(team)

        if len(captures) > 0:
            return ('capture', captures)

        return ('walk', self.get_possible_walks(team))

    def get_possible_pawn_walks(self, i: int, j: int) -> list[PathT]:
        stone = self.board[i][j]

        directions = None
        if mstone.is_black(stone):
            directions = [(1, 1), (1, -1)]
        else:
            directions = [(-1, 1), (-1, -1)]

        walks = []

        for di, dj in directions:
            i2, j2 = i + di, j + dj
            if not mboard.inside_board(self.board, i2, j2):
                continue

            # house with stone, check next
            if self.board[i2][j2] != 0:
                continue

            walks.append([(i, j), (i2, j2)])

        return walks

    def get_possible_walks(self, team: str) -> list[PathT]:
        walks = []
        dim   = len(self.board) # board dimension

        for i in range(dim):
            for j in range(dim):
                stone = self.board[i][j]

                # skip empty houses and opponent stones
                if stone == 0 or mstone.opponent(stone, team):
                    continue

                possible_walks = None
                if mstone.is_king(stone):
                    possible_walks = self.get_possible_king_walks(i, j)
                else:
                    possible_walks = self.get_possible_pawn_walks(i ,j)

                walks.extend(possible_walks)

        return walks

    def get_status(self) -> str:
        # turn is the last mover, not the winner, so report winner_team instead.
        if self.status == 'won':
            return mstone.team_str(self.winner_team) + ' won'

        return self.status

    def move(self, path: PathT) -> None:
        if self.finished():
            raise Exception("game is finished.")

        if not path:
            raise Exception("empty path")

        i, j = path[0]
        stone = self.board[i][j]

        if stone == 0:
            raise Exception("there is no stone in the house: " + str(path[0]) + ' from path ' + str(path))

        if mstone.opponent(self.turn, stone):
            raise Exception("it is not your turn.")

        movement_type, possible_movements = self.get_possible_movements(self.turn)

        if path not in possible_movements:
            raise Exception("invalid movement: " + str(path) + f' is not between the possible {movement_type}s ' + str(possible_movements))

        movements = list(zip(path[:-1], path[1:]))

        if mstone.is_king(stone):
            self.move_king(movements)
        else:
            self.move_pawn(movements)

        # count successive king movements without capture to decide tie
        is_king_walk = movement_type == 'walk' and mstone.is_king(stone)
        if is_king_walk:
            self.king_walks += 1
        else:
            self.king_walks = 0

        self.change_state()

    def move_king(self, movements: list[MoveT]) -> None:
        for (i, j), (i2, j2) in movements:
            self.board[i2][j2] = self.board[i][j]
            self.board[i][j]   = 0

            di, dj = i2 - i, j2 - j
            vi, vj = int(di/abs(di)), int(dj/abs(dj))

            pi, pj = i + vi, j + vj

            # capture stones in the middle of the path
            while (pi, pj) != (i2, j2):
                next_stone = self.board[pi][pj]
                if next_stone == 0:
                    pi += vi
                    pj += vj
                    continue
                self.capture(pi, pj)
                break

    def move_pawn(self, movements: list[MoveT]) -> None:
        for (i, j), (i2, j2) in movements:
            self.board[i2][j2] = self.board[i][j]
            self.board[i][j]   = 0

            di, dj = i2 - i, j2 - j

            # capture
            if abs(di) == 2: # advanced 2 houses
                di_norm, dj_norm = di // 2, dj // 2
                i_op, j_op       = i + di_norm, j + dj_norm

                self.capture(i_op, j_op)

        self.check_promotion(i2, j2)

    def tied(self) -> bool:
        return self.status == 'draw'

    def to_dict(self) -> dict:
        return {
            'turn': self.turn,
            'plies': self.plies,
            'status': self.status,
            'king_walks': self.king_walks,
            'use_adjudicator': self.use_adjudicator,
            'board': self.board
        }

    def winner(self) -> int | None:
        return self.winner_team if self.status == 'won' else None

    def won(self) -> bool:
        return self.status == 'won'

    # King-walk draw rule (live again): get_max_king_walks() successive king-only
    # moves with no capture is a draw. change_state calls this; the king_walks
    # counter feeds it.
    def _tied_by_king_walks(self) -> bool:
        return self.king_walks == self.get_max_king_walks()
