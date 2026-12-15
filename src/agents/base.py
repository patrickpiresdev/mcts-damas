from src.games.checkers.checkers import Checkers


class Agent:
    """Common interface for game-playing agents (local MCTS, remote Chinook, ...).

    The unified game loop only talks to agents through this surface:
      - `team`: -1 for white, +1 for black.
      - `execute(game, last_play, timeout)`: return the next move as a path of
        (i, j) cells, or `[]` to signal no move. Any one-off setup (network
        handshake, entry form) is the agent's own concern, done lazily on the
        first call.
    """

    team: int

    def execute(self, game: Checkers, last_play, timeout: float) -> list[tuple]:
        raise NotImplementedError
