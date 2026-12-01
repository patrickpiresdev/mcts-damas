"""Python bridge to the `negamax_viz` C harness.

Runs the real C negamax search (`minimax_trace` in simulation_policies.c) on a
single position and parses the dumped search tree into `TraceNode` objects, so
the web minimax viewer can show every explored state, the leaf evaluations, and
how values are backed up to choose the root move. Isolated from MCTS.
"""
import os
import pathlib
import subprocess

# must match NEGAMAX_NODE_* in src/mcts/simulation_policies.h
KIND_INTERNAL = 0  # expanded node; value = max(-child values)
KIND_LEAF     = 1  # depth cutoff; value = material_count
KIND_TERMINAL = 2  # finished game; value = ±WIN_SCORE or 0

_KIND_NAMES = {KIND_INTERNAL: 'internal', KIND_LEAF: 'leaf', KIND_TERMINAL: 'terminal'}

_ROOT    = pathlib.Path(__file__).parents[2]
_VIZ_BIN = _ROOT / 'build' / 'negamax_viz'


def kind_name(kind: int) -> str:
    return _KIND_NAMES.get(kind, 'unknown')


class TraceNode:
    """One node of the negamax search tree."""

    def __init__(self, node_id, parent_id, depth, turn, board, kind, value, move):
        self.id        = node_id
        self.parent_id = parent_id
        self.depth     = depth
        self.turn      = turn            # side to move at this node (1 black, -1 white)
        self.board     = board           # 8x8 list of lists
        self.kind      = kind
        self.value     = value           # backed-up negamax value from `turn`'s view
        self.move      = move            # path [(r, c), ...] that produced this state
        self.children  = []
        self.is_best   = False           # achieves the parent's backed-up value

    @property
    def is_leaf(self) -> bool:
        return self.kind in (KIND_LEAF, KIND_TERMINAL)


def run_minimax_trace(board, turn: int, depth: int) -> TraceNode:
    """Execute the C negamax search (English checkers) on `board`/`turn` to
    `depth` and return the root `TraceNode` (children linked, best children
    flagged)."""
    if not _VIZ_BIN.exists():
        raise FileNotFoundError(
            f'{_VIZ_BIN} not found; build it with `make negamax_viz`'
        )

    pid  = os.getpid()
    fin  = _ROOT / f'negamax_viz_{pid}_in.txt'
    fout = _ROOT / f'negamax_viz_{pid}_out.txt'

    with open(fin, 'w') as f:
        f.write(f'{depth}\n')
        f.write(f'{turn}\n')
        for row in board:
            f.write(' '.join(str(int(v)) for v in row) + '\n')

    try:
        proc = subprocess.run(
            [str(_VIZ_BIN), str(fin), str(fout)],
            stderr=subprocess.PIPE,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f'negamax_viz exited with code {proc.returncode}\n'
                f'--- stderr ---\n{proc.stderr}'
            )
        text = fout.read_text()
    finally:
        for p in (fin, fout):
            if p.exists():
                p.unlink()

    return _parse_tree(text)


def _parse_tree(text: str) -> TraceNode:
    lines = text.splitlines()
    nodes: dict[int, TraceNode] = {}

    i, n = 0, len(lines)
    while i < n:
        line = lines[i].strip()
        if not line.startswith('NODE'):
            i += 1
            continue

        # NODE <id> <parent> <depth> <turn> <kind> <value> <move_len> [r c ...]
        parts     = line.split()
        node_id   = int(parts[1])
        parent_id = int(parts[2])
        depth     = int(parts[3])
        turn      = int(parts[4])
        kind      = int(parts[5])
        value     = int(parts[6])
        move_len  = int(parts[7])
        coords    = list(map(int, parts[8:8 + 2 * move_len]))
        move      = [(coords[2 * k], coords[2 * k + 1]) for k in range(move_len)]

        board = []
        for _ in range(8):
            i += 1
            board.append(list(map(int, lines[i].split())))
        i += 1

        nodes[node_id] = TraceNode(node_id, parent_id, depth, turn, board, kind, value, move)

    # Link children in id order; ids are assigned preorder, so increasing id
    # preserves the move-generation order among siblings.
    for nid in sorted(nodes):
        node = nodes[nid]
        if node.parent_id >= 0 and node.parent_id in nodes:
            nodes[node.parent_id].children.append(node)

    # A child is "best" when its negated value equals the parent's backed-up
    # value -- i.e. it is (one of) the move(s) negamax would pick.
    for node in nodes.values():
        for child in node.children:
            if -child.value == node.value:
                child.is_best = True

    return nodes.get(0)
