"""Pure rendering helpers for the Flask web UI (no Flask/Streamlit imports).

Extracted from the old Streamlit minimax viewer: board PNG bytes, base64
data-URI node images for vis.js, node info/tooltip strings, the tree walk, and
the vis.js node/edge graph builder. Also the per-game `status.txt` aggregation
used by the games viewer.
"""
import base64
import io

from PIL import Image, ImageDraw, ImageFont

from src.games.checkers import mstone
from src.ui.draw_checkers import draw_checkers_board
from src.mcts.minimax_trace import kind_name, KIND_LEAF, KIND_TERMINAL


# --- board / textarea helpers ----------------------------------------------

def format_board(board) -> str:
    return '[\n' + ',\n'.join('  ' + repr(row) for row in board) + '\n]'


def validate_board(board):
    if not isinstance(board, list) or len(board) != 8:
        raise ValueError('board must be a list of 8 rows')
    for row in board:
        if not isinstance(row, list) or len(row) != 8:
            raise ValueError('each row must have 8 columns')
        for v in row:
            if v not in (-2, -1, 0, 1, 2):
                raise ValueError(f'invalid cell value {v!r} (expected -2..2)')


# --- board images ----------------------------------------------------------

def board_png(board, select) -> bytes:
    """Render a board to PNG bytes. `select` is an optional iterable of (r, c)."""
    buf = io.BytesIO()
    draw_checkers_board(
        [list(r) for r in board],
        select=[tuple(s) for s in select] if select else None,
        save_path=buf,
    )
    return buf.getvalue()


def node_png(node) -> bytes:
    return board_png(node.board, node.move)


def node_image_data_url(node) -> str:
    """The node's board image with `v=value` rendered to its right, encoded as a
    data URL for use as the vis.js node image (vis.js can't place a label beside
    an image node, so it is composited into the image)."""
    board = Image.open(io.BytesIO(node_png(node))).convert('RGBA')
    bw, bh = board.size

    pad       = max(8, bh // 14)
    font_size = max(16, bh // 6)
    font      = ImageFont.load_default(size=font_size)
    label_w   = max(bw // 2, font_size * 5)

    canvas = Image.new('RGBA', (bw + pad + label_w, bh), (255, 255, 255, 0))
    canvas.paste(board, (0, 0), board)

    draw = ImageDraw.Draw(canvas)
    draw.text((bw + pad, bh // 2), f'v={node.value}', font=font, fill=(20, 20, 20), anchor='lm')

    buf = io.BytesIO()
    canvas.save(buf, format='PNG')
    b64 = base64.b64encode(buf.getvalue()).decode('ascii')
    return f'data:image/png;base64,{b64}'


# --- node text -------------------------------------------------------------

def node_info_html(node, level: int) -> str:
    """HTML detail block for the node inspector panel."""
    side = mstone.team_str(node.turn)
    # A terminal node stores `turn` as the winner, not a side to move.
    state_desc = 'game over' if node.kind == KIND_TERMINAL else f'{side} to move'
    lines = [f'<strong>Level {level}</strong> &middot; {state_desc} &middot; <code>{kind_name(node.kind)}</code>']

    if node.move:
        mover = mstone.team_str(-node.turn)
        lines.append(f'Reached by {mover} move <code>{node.move}</code>')

    if node.kind == KIND_LEAF:
        lines.append(f"Evaluation (material) = <strong>{node.value}</strong> <em>(from {side}'s view)</em>")
    elif node.kind == KIND_TERMINAL:
        outcome = 'win/loss' if node.value != 0 else 'draw'
        lines.append(f'Terminal ({outcome}) = <strong>{node.value}</strong>')
    else:
        lines.append(f'Backed-up value = max(&minus;child) = <strong>{node.value}</strong>')
        kids = ', '.join(
            f'{"&starf; " if c.is_best else ""}<code>{c.move}</code>&rarr;{-c.value}'
            for c in node.children
        )
        lines.append(f'Children: {kids}')

    return ''.join(f'<p>{line}</p>' for line in lines)


def node_hover_title(node, level: int) -> str:
    """Plain-text tooltip shown when hovering a node in the canvas."""
    side = mstone.team_str(node.turn)
    state = 'game over' if node.kind == KIND_TERMINAL else f'{side} to move'
    lines = [f'node {node.id} · level {level} · {kind_name(node.kind)}', state]
    if node.move:
        mover = mstone.team_str(-node.turn)
        lines.append(f'reached by {mover} move {node.move}')
    if node.kind == KIND_LEAF:
        lines.append(f'eval (material) = {node.value} (from {side})')
    elif node.kind == KIND_TERMINAL:
        lines.append(f'terminal = {node.value}')
    else:
        lines.append(f'backed-up value = {node.value}')
    return '\n'.join(lines)


# --- tree graph ------------------------------------------------------------

# Node-link diagram colors.
_BEST_COLOR  = '#2e7d32'        # principal (best) line: edges + node frames
_PLAIN_COLOR = '#888888'        # ordinary edges
_FRAME_PLAIN = '#444444'        # ordinary node frames
_SELECT_COLOR = '#e65100'       # frame of the node selected for inspection

_TREE_OPTIONS = {
    'layout': {'hierarchical': {'enabled': True, 'direction': 'UD',
                                'sortMethod': 'directed',
                                'levelSeparation': 120, 'nodeSpacing': 150}},
    'physics': {'enabled': False},
    'interaction': {'hover': True, 'zoomView': True, 'dragView': True,
                    'navigationButtons': True},
    'nodes': {'shape': 'image', 'size': 44, 'borderWidth': 2,
              'borderWidthSelected': 4},
}


def walk_tree(node, level=0):
    yield level, node
    for child in node.children:
        yield from walk_tree(child, level + 1)


def build_tree_payload(root) -> dict:
    """Build the JSON payload for the client-side vis.js network: image nodes
    laid out top-down, best line highlighted, plus a node-id -> info-HTML map for
    the inspector panel."""
    items = list(walk_tree(root))
    nodes_by_id = {node.id: node for _, node in items}
    levels = {node.id: level for level, node in items}

    nodes = []
    for nid, node in nodes_by_id.items():
        border = _BEST_COLOR if node.is_best else _FRAME_PLAIN
        nodes.append({
            'id': nid,
            'level': levels[nid],
            'shape': 'image',
            'image': node_image_data_url(node),
            'title': node_hover_title(node, levels[nid]),
            'color': {'border': border, 'background': '#ffffff',
                      'highlight': {'border': _SELECT_COLOR, 'background': '#ffffff'}},
        })

    edges = []
    for node in nodes_by_id.values():
        for child in node.children:
            color, width = (_BEST_COLOR, 3) if child.is_best else (_PLAIN_COLOR, 1)
            edges.append({'from': node.id, 'to': child.id, 'arrows': 'to',
                          'color': color, 'width': width})

    info = {nid: node_info_html(node, levels[nid]) for nid, node in nodes_by_id.items()}

    return {'nodes': nodes, 'edges': edges, 'options': _TREE_OPTIONS,
            'info': info, 'count': len(nodes_by_id)}


# --- games: status aggregation ---------------------------------------------

def read_game_statuses(experiment_dir):
    """Read each game's `status.txt` under `experiment_dir`, returning
    (status_count, status_per_game) where status_per_game is keyed by folder
    name (e.g. 'game_0')."""
    status_count = {}
    status_per_game = {}
    for game_folder in experiment_dir.iterdir():
        if not game_folder.is_dir():
            continue
        status_file = game_folder / 'status.txt'
        if status_file.exists():
            status = status_file.read_text().strip()
            status_count[status] = status_count.get(status, 0) + 1
            status_per_game[game_folder.name] = status
    return status_count, status_per_game
