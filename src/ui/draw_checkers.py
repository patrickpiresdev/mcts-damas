from dataclasses import dataclass, field
from pathlib import Path

import matplotlib
matplotlib.use('Agg')   # headless backend: we only render PNGs to disk, never a GUI
                        # window. Required because the Flask dev server draws boards
                        # on worker threads, where the default Tk backend crashes.
import matplotlib.pyplot as plt
import pandas as pd

from src.games.checkers.checkers import Checkers
from src.games.checkers import mboard, mstone
from src.metrics import PlaysMetrifier
from src.mab.policies import ucb1


def draw_checkers_board(state, select=None, save_path=None):
    """Draw only the checkers board for `state` (squares + pieces).

    `select` is an optional iterable of (row, col) cells to highlight (e.g. the
    squares a move touches). If `save_path` is given the image is written there,
    otherwise it is shown. Nothing else is drawn — titles, legends and any
    surrounding info are the caller's responsibility.
    """
    n = len(state)
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.set_aspect('equal')
    ax.axis('off')

    for i in range(n):
        for j in range(n):
            x, y = j, n - 1 - i
            if select and (i, j) in select:
                facecolor = "lightgreen"
            else:
                facecolor = "saddlebrown" if (i + j) % 2 else "burlywood"
            ax.add_patch(plt.Rectangle((x, y), 1, 1, facecolor=facecolor))

            # small corner index showing row/col concatenated (e.g. 3,6 -> '36')
            corner_color = 'white' if facecolor == 'saddlebrown' else 'black'
            ax.text(x + 0.04, y + 0.86, f"{i}{j}", fontsize=6, color=corner_color,
                    verticalalignment='top', horizontalalignment='left')

            val = state[i][j]
            if val != 0:
                cx, cy = x + 0.5, y + 0.5
                piece_color = mstone.team_str(val)
                ax.add_patch(plt.Circle((cx, cy), 0.35, facecolor=piece_color, edgecolor="gray"))
                if abs(val) == 2:
                    edgecolor = mstone.team_str(val * -1)
                    ax.add_patch(plt.Circle((cx, cy), 0.18, facecolor="none",
                                            edgecolor=edgecolor, linewidth=2))

    plt.xlim(0, n)
    plt.ylim(0, n)

    if save_path:
        plt.savefig(save_path)
        plt.close(fig)
    else:
        plt.show()


# --- Shared board-state model + lazy image rendering ------------------------
# The web games viewer (src/web) gathers each board state and its associated
# info once, then renders board-only images on demand into the
# `.../images/board_state_NNN/NN.png` layout. The info travels as data and is
# shown as text next to the board rather than baked into the image.

@dataclass
class MoveInfo:
    """One candidate move (MCTS branch) explored from a board state."""
    idx: int
    movement: list
    average_reward: float
    visits: int
    parent_visits: int
    ucb1: float
    is_future: bool          # True if this is the move actually played next


@dataclass
class BoardState:
    """A board position and the MCTS branches explored from it."""
    board: list              # 2D snapshot of the position
    moves: list = field(default_factory=list)   # list[MoveInfo]


def make_move_info(idx, movement, average_reward, visits, parent_visits, is_future) -> MoveInfo:
    return MoveInfo(
        idx=idx,
        movement=movement,
        average_reward=average_reward,
        visits=visits,
        parent_visits=parent_visits,
        ucb1=ucb1(average_reward, visits, parent_visits),
        is_future=is_future,
    )


def ensure_state_images(state_dir, state: BoardState):
    """Lazily render the board-only PNGs for one `BoardState` into `state_dir`.

    `00.png` is the base board; `NN.png` (N>=1) is the board with move N-1's
    squares highlighted. Existing files are kept — only missing ones are drawn —
    so this doubles as a cheap cache. Returns the ordered list of image Paths.
    """
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)

    paths = []
    base = state_dir / '00.png'
    if not base.exists():
        draw_checkers_board(state.board, save_path=str(base))
    paths.append(base)

    for move in state.moves:
        path = state_dir / f'{move.idx + 1:02d}.png'
        if not path.exists():
            draw_checkers_board(state.board, select=move.movement, save_path=str(path))
        paths.append(path)

    return paths


def game_images_dir(experiment_id, game_id) -> Path:
    """Location of one game's rendered board PNGs (`board_state_NNN/NN.png`)."""
    return Path('data') / f'experiment_{experiment_id}' / f'game_{game_id}' / 'images'


def state_image_dir(experiment_id, game_id, state_idx) -> Path:
    return game_images_dir(experiment_id, game_id) / f'board_state_{state_idx:03d}'


def game_has_images(experiment_id, game_id) -> bool:
    """True once the game's images have been generated. Naive on purpose: the
    button renders every state's PNGs in one shot, so the images dir existing
    means the whole game was generated."""
    return game_images_dir(experiment_id, game_id).exists()


def ensure_all_game_images(experiment_id, game_id) -> int:
    """Render (and disk-cache) the board PNGs for every state of one game up front.
    Returns the number of states rendered. Idempotent — existing files are kept."""
    states = build_game_states(experiment_id, game_id)
    for idx, state in enumerate(states):
        ensure_state_images(state_image_dir(experiment_id, game_id, idx), state)
    return len(states)


# --- players ----------------------------------------------------------------

def resolve_players(experiment):
    """Return the (p1, p2) player rows for an experiment, looking up
    `data/players.csv` by the experiment's `p1_id` / `p2_id` references. p1 is
    black (team +1), p2 is white (team -1), matching the executor. Each is a
    string-typed pandas Series (`kind`, `simulation_policy`, `simulation_depth`,
    `backend`)."""
    players = pd.read_csv('./data/players.csv', dtype=str).fillna('').set_index('id')
    p1 = players.loc[str(experiment['p1_id'])]
    p2 = players.loc[str(experiment['p2_id'])]
    return p1, p2


def is_chinook(player) -> bool:
    return str(player['kind']).lower() == 'chinook'


def player_info(player, experiment) -> str:
    """Human-readable summary of one player slot for the replay/Details panels.
    Chinook shows its level; an MCTS player shows its simulation + play params."""
    if is_chinook(player):
        level = experiment['level'].lower()
        return f'Chinook\nNível: {level}'

    parts = ['MCTS', f"Política de Simulação: {player['simulation_policy']}"]
    depth = str(player['simulation_depth']).strip()
    if depth.isdigit() and int(depth) > 0:
        parts.append(f"Profundidade: {int(depth)}")
    return '\n'.join(parts)


# --- English replay: gather states + batch (eager) image generation ---------

def initial_game(experiment) -> Checkers:
    """Reconstruct a game's starting position exactly as the executor did, so a
    replay applies the recorded plays from the same initial state."""
    board = eval(experiment['board']) if str(experiment['board']) else mboard.new_board()
    turn  = int(experiment['turn'] or 1)
    return Checkers(board=board, turn=turn)


def build_game_states(experiment_id, game_id):
    """Replay one English game and return its list of `BoardState`s (board
    snapshot + the explored MCTS branches for whichever side moved).
    Works for any pairing — MCTS-vs-MCTS or MCTS-vs-Chinook — because branches
    are keyed by the team to move, so a Chinook ply simply contributes none."""
    base_dir        = './data'
    experiments_dir = f'{base_dir}/experiment_{experiment_id}'
    experiments_df  = pd.read_csv(f'{base_dir}/experiments.csv')
    experiment      = experiments_df[experiments_df['id'] == experiment_id].fillna('').iloc[0]

    branches_metrics = pd.read_csv(f'{experiments_dir}/game_{game_id}/branches.csv')
    branches_metrics = branches_metrics[branches_metrics['game_id'] == game_id]

    plays = PlaysMetrifier(experiment_id, game_id).read_plays()

    game = initial_game(experiment)

    states = []
    for i in range(len(plays) + 1):
        ply_branches = branches_metrics[branches_metrics['ply'] == game.plies]
        bot_branches = ply_branches[ply_branches['team'] == game.turn]

        state = BoardState(
            board=[list(row) for row in game.board],
        )

        if i < len(plays) and not bot_branches.empty:
            branch_plays    = bot_branches['play'].tolist()
            average_rewards = bot_branches['average_reward'].tolist()
            visits          = bot_branches['visits'].tolist()
            parent_visits   = bot_branches['parent_visits'].tolist()
            for idx in range(len(branch_plays)):
                movement = eval(branch_plays[idx])
                state.moves.append(make_move_info(
                    idx, movement, average_rewards[idx], visits[idx],
                    parent_visits[idx], movement == plays[i],
                ))

        states.append(state)
        if i < len(plays):
            game.move(plays[i])

    return states
