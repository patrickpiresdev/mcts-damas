from src.games.checkers.checkers import Checkers
import random

_STATUS_TO_INT = {'started': 0, 'won': 1, 'draw': 2}
_INT_TO_STATUS = {v: k for k, v in _STATUS_TO_INT.items()}

class Node:
    def __init__(self, game: Checkers, parent=None, play=None, layer=1):
        self.game         = game
        self.children     = []
        self.play: tuple  = play # play that generated the game state of this node
        self.parent: Node = parent
        self.visits       = 0
        self.rewards      = 0
        self.layer        = layer

    def expand(self) -> None:
        if self.game.finished():
            return self

        possible_games, possible_plays, _type = self.game.generate_possible_games()

        for game, play in zip(possible_games, possible_plays):
            child = Node(
                game=game,
                parent=self,
                play=play,
                layer=self.layer + 1
            )
            self.children.append(child)

        return random.choice(self.children)

    def update_result(self, result: float, team: int) -> None:
        self.visits += 1

        if not self.parent:
            return

        if self.parent.game.turn == team:
            self.rewards += result
        else:
            self.rewards += 1 - result

    def average_reward(self) -> float:
        if self.visits == 0:
            return 0
        return self.rewards / self.visits

    def to_dict(self) -> dict:
        return {
            'game': self.game.to_dict(),
            'children': [f.to_dict() for f in self.children],
            'play': self.play,
            'visits': self.visits,
            'rewards': self.rewards,
            'layer': self.layer
        }


def serialize_tree(root: 'Node') -> str:
    """Serialize a Node tree (DFS preorder) to the worker IPC text format.

    Layout per node:
        visits rewards layer
        play_len r0 c0 r1 c1 ...
        turn plies status king_walks
        <8 lines of 8 ints each: board>
        nchildren
        <children recursively>
    """
    lines = []
    _serialize_node(root, lines)
    return '\n'.join(lines) + '\n'


def _serialize_node(node: 'Node', lines: list) -> None:
    lines.append(f'{node.visits} {node.rewards} {node.layer}')

    if node.play:
        coords = ' '.join(f'{r} {c}' for r, c in node.play)
        lines.append(f'{len(node.play)} {coords}')
    else:
        lines.append('0')

    g = node.game
    # winner crosses to the worker: a reused subtree can hold a terminal endgame
    # node, which the worker re-simulates and reads the winner from. 0 when none.
    winner = g.winner_team or 0
    lines.append(f'{g.turn} {g.plies} {_STATUS_TO_INT[g.status]} {g.king_walks} {winner}')
    for row in g.board:
        lines.append(' '.join(str(v) for v in row))

    lines.append(f'{len(node.children)}')
    for child in node.children:
        _serialize_node(child, lines)


def deserialize_tree(text: str) -> 'Node':
    """Inverse of serialize_tree. Builds a tree of Node objects with parent
    links wired up."""
    tokens = text.split()
    pos = [0]
    return _deserialize_node(tokens, pos, parent=None)


def _deserialize_node(tokens: list, pos: list, parent) -> 'Node':
    def take_int():
        v = int(tokens[pos[0]]); pos[0] += 1
        return v
    def take_float():
        v = float(tokens[pos[0]]); pos[0] += 1
        return v

    visits  = take_int()
    rewards = take_float()
    layer   = take_int()

    play_len = take_int()
    play = None
    if play_len > 0:
        play = []
        for _ in range(play_len):
            r = take_int(); c = take_int()
            play.append((r, c))

    turn       = take_int()
    plies      = take_int()
    status_int = take_int()
    king_walks = take_int()
    winner     = take_int()

    board = [[take_int() for _ in range(8)] for _ in range(8)]

    game             = Checkers(board, turn)
    game.plies       = plies
    game.status      = _INT_TO_STATUS[status_int]
    game.king_walks  = king_walks
    game.winner_team = winner if winner != 0 else None

    node         = Node(game=game, parent=parent, play=play, layer=layer)
    node.visits  = visits
    node.rewards = rewards

    nchildren = take_int()
    for _ in range(nchildren):
        child = _deserialize_node(tokens, pos, parent=node)
        node.children.append(child)

    return node
