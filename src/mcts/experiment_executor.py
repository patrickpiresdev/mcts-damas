import csv
import pathlib
import shutil
import time
import traceback
from dataclasses import dataclass

from src.agents.base import Agent
from src.agents.chinook_agent import ChinookAgent
from src.games.checkers.checkers import Checkers, EndgameAdjudicatorError
from src.games.checkers.mboard import new_board, BoardT
from src.games.checkers.mstone import team_str
from src.mcts.core import MCTS
from src.metrics import BranchesMetrifier, ExperimentStorage, PlaysMetrifier, PlyTimesMetrifier


PLAYERS_FILE = pathlib.Path('data') / 'players.csv'

# A failed game is retried up to MAX_ATTEMPTS times in total (the initial run
# counts as attempt 1), waiting RETRY_WAIT_SECONDS between attempts.
MAX_ATTEMPTS = 3
RETRY_WAIT_SECONDS = 5 * 60


@dataclass
class PlayerSpec:
    kind: str                       # 'mcts' | 'chinook'
    simulation_policy: str = 'random'
    simulation_depth: int = 0
    backend: str = 'c'
    # When True, this player's MCTS search games consult the endgame adjudicator
    # for in-domain positions (<= 6 pieces, no capture). Default False = rules
    # only. Irrelevant for `chinook` players (build_agent ignores it).
    use_adjudicator: bool = False


def _parse_bool(value: str | None) -> bool:
    """Tolerant CSV truthiness: blank/missing → False (the mcts default), like the
    other mcts-only columns default for a chinook row."""
    return str(value or '').strip().lower() in ('1', 'true', 'yes', 'y', 'on')


def get_board(board_repr: str | None) -> BoardT:
    """A board literal (the same 2D-list the CSV `board` column holds, parsed
    with `eval`) or the default English starting board when empty."""
    if board_repr:
        return eval(board_repr)
    return new_board()


def load_players() -> dict[int, PlayerSpec]:
    """Player definitions from `data/players.csv`, keyed by id. The mcts-only
    fields default for a `chinook` player (build_agent ignores them)."""
    players = {}
    with open(PLAYERS_FILE, newline='') as f:
        for row in csv.DictReader(f):
            players[int(row['id'])] = PlayerSpec(
                kind=row['kind'],
                simulation_policy=row.get('simulation_policy'),
                simulation_depth=row.get('simulation_depth'),
                backend=row.get('backend'),
                use_adjudicator=_parse_bool(row.get('use_adjudicator')),
            )
    return players


def player_specs(experiment: dict) -> tuple[PlayerSpec, PlayerSpec]:
    """The white (p1, team -1) and black (p2, team 1) specs for an experiment,
    resolved from `players.csv` via the row's `p1_id` / `p2_id` references."""
    players = load_players()
    p1_id = int(experiment['p1_id'])
    p2_id = int(experiment['p2_id'])
    return players[p1_id], players[p2_id]


def build_agent(spec: PlayerSpec, team: int, experiment: dict,
                game_id: int, game_dir: pathlib.Path) -> Agent:
    """Build a player from its spec. `team` is positional: -1 white, +1 black."""
    eid = int(experiment['id'])
    if spec.kind == 'mcts':
        return MCTS(
            team=team,
            simulation_policy=spec.simulation_policy,
            simulation_depth=spec.simulation_depth,
            play_choice=experiment['play_choice'],
            backend=spec.backend,
            use_adjudicator=spec.use_adjudicator,
            metrifiers={'branches': BranchesMetrifier(eid, game_id, team)},
        )
    if spec.kind == 'chinook':
        level = experiment.get('level').capitalize()
        return ChinookAgent(team, level, eid, game_id, game_dir)
    raise ValueError(f'unknown player kind {spec.kind!r}')


def make_game_dir(eid: int, gid: int) -> pathlib.Path:
    # eid -> experiment id | gid -> game id
    game_dir = pathlib.Path('data') / f'experiment_{eid}' / f'game_{gid}'
    game_dir.mkdir(parents=True, exist_ok=True)
    return game_dir


def save_failure(game_dir: pathlib.Path, side: str, exc: BaseException, attempt: int) -> None:
    """Persist full failure context (side, exception, traceback) to disk so any
    game's failure — regardless of which agent was playing — can be investigated
    long after the run. One file per attempt (`failure_attempt_{attempt}.txt`) so
    retries never overwrite an earlier attempt's diagnostics."""
    (game_dir / f'failure_attempt_{attempt}.txt').write_text(
        f'side: {side}\n'
        f'type: {type(exc).__name__}\n'
        f'error: {exc}\n\n'
        f'{traceback.format_exc()}',
        encoding='utf-8',
    )


def save_adjudicator_error(game_dir: pathlib.Path, exc: EndgameAdjudicatorError) -> None:
    """Persist the consulted board + result of an invalid endgame-adjudicator
    consult so the scenario can be evaluated later. Written once per game (the
    game stops on the first such error) to `adjudicator_error.txt`, alongside the
    generic `failure_attempt_*.txt`. Non-transient by nature, so this game is not
    retried (see play_game_with_retries)."""
    board_lines = '\n'.join(' '.join(str(cell) for cell in row) for row in exc.board)
    (game_dir / 'adjudicator_error.txt').write_text(
        f'side_to_move: {exc.side_to_move}\n'
        f'result: {exc.result!r}\n'
        f'pieces: {sum(1 for row in exc.board for cell in row if cell != 0)}\n'
        f'board (repr): {exc.board!r}\n\n'
        f'board (grid):\n{board_lines}\n',
        encoding='utf-8',
    )


def archive_failed_attempt(game_dir: pathlib.Path, attempt: int) -> None:
    """Move a failed attempt's outputs into `game_dir/attempt_{attempt}/` so the
    retry starts from a clean top-level folder while the failed run's artifacts
    (`plays.txt`, `branches.csv`, `ply_times.csv`, and the rest) stay available for
    later inspection. Everything is moved except the per-attempt
    `failure_attempt_*.txt` diagnostics and any earlier `attempt_*` archives, which
    stay at the top level. Nothing is deleted or overwritten (append-only)."""
    dest = game_dir / f'attempt_{attempt}'
    dest.mkdir(parents=True, exist_ok=True)
    for item in game_dir.iterdir():
        if item == dest:
            continue
        if item.is_dir() and item.name.startswith('attempt_'):
            continue
        if item.name.startswith('failure_attempt_') and item.suffix == '.txt':
            continue
        shutil.move(str(item), str(dest / item.name))


def play_game(game_id: int, experiment: dict, experiment_storage: ExperimentStorage, attempt: int = 1) -> str:
    """One English game between two agents, driven purely through the `Agent`
    interface — agnostic to whether each side is local MCTS or remote Chinook."""
    eid = int(experiment['id'])
    game_dir = make_game_dir(eid, game_id)

    board = get_board(experiment['board'])
    turn  = int(experiment['turn'] or 1)

    # The main (recorded) game always uses the endgame adjudicator: its <= 6-piece
    # endgames resolve by the DB's perfect-play verdict. This is independent of each
    # player's search flag (players.csv `use_adjudicator`), which governs only that
    # agent's ML rollouts. Original construction commented-out per the standing rule:
    #   game = Checkers(board, turn)
    game      = Checkers(board, turn, use_adjudicator=True)
    timeout   = int(experiment['timeout'])
    max_plays = float(experiment['max_plays'] or 'inf')

    p1s, p2s = player_specs(experiment)
    p1 = build_agent(p1s, team=+1, experiment=experiment, game_id=game_id, game_dir=game_dir)  # black
    p2 = build_agent(p2s, team=-1, experiment=experiment, game_id=game_id, game_dir=game_dir)  # white

    # A Chinook opponent caps per-move time by level; make sure the shared thought
    # budget stays under that ceiling before any move is played.
    for a in (p1, p2):
        if isinstance(a, ChinookAgent):
            a.assert_thought_timeout(timeout)

    agents    = {p1.team: p1, p2.team: p2}
    plays     = PlaysMetrifier(eid, game_id)
    ply_times = PlyTimesMetrifier(eid, game_id)

    print(f'starting game {game_id} (experiment {eid}), attempt {attempt}')
    game_start = time.time()
    status     = None
    side       = 'setup'   # which slot was active when an exception fired
    agent      = None

    try:
        last_play = None
        i = 0
        while not game.finished() and i < max_plays:
            agent = agents[game.turn]

            t0 = time.time()
            last_play = agent.execute(game, last_play, timeout=timeout)
            ply_times.add(game.plies, team_str(agent.team), time.time() - t0)

            game.move(last_play)
            plays.add(last_play)
            i += 1

        # The local game owns game-over (the endgame database can end it early);
        # tell a remote Chinook opponent to quit so its session closes cleanly.
        for a in (p1, p2):
            if isinstance(a, ChinookAgent):
                a.quit()

        status = game.get_status()
    except Exception as e:
        side  = 'p1' if agent is p1 else 'p2'
        save_failure(game_dir, side, e, attempt=attempt)
        # An invalid endgame-adjudicator consult is a non-transient bug (invalid
        # board / DB), not a flaky failure: persist the board+result and mark the
        # status so play_game_with_retries skips the retry loop.
        if isinstance(e, EndgameAdjudicatorError):
            save_adjudicator_error(game_dir, e)
            status = f'failed (adjudicator error, no retry): {side}: {e}'
        else:
            status = f'failed (attempt {attempt}): {side}: {type(e).__name__}: {e}'
        print(f'game {game_id} (experiment {eid}) attempt {attempt} failed during {side}: {type(e).__name__}: {e}')
    finally:
        # Reap any persistent C MCTS worker (backend='c') on every exit path — normal
        # end, early game-over, or exception — mirroring the Chinook teardown above but
        # crash-safe. isinstance-gated: a single agent's capability handled locally.
        for a in (p1, p2):
            if isinstance(a, MCTS) and a.backend == 'c':
                a.close()

    experiment_storage.save_game_status(eid, game_id, status)

    game_seconds = time.time() - game_start
    (game_dir / 'game_time.txt').write_text(f'{game_seconds}\n')

    print(f'finished game {game_id} (experiment {eid}) in {game_seconds:.2f}s — status: {status}')
    return status


def wait_before_retry(eid: int, game_id: int, attempt: int) -> None:
    """Between a failed attempt and the next, pause RETRY_WAIT_SECONDS so transient
    failures (a busy worker, a flaky Chinook request) get time to clear. Prints a
    start and a resume line so the wait is visible on the terminal."""
    minutes = RETRY_WAIT_SECONDS // 60
    print(f'game {game_id} (experiment {eid}) attempt {attempt} failed; '
          f'waiting {minutes} minutes before attempt {attempt + 1}…')
    time.sleep(RETRY_WAIT_SECONDS)
    print(f'resuming game {game_id} (experiment {eid}): starting attempt {attempt + 1}…')


def play_game_with_retries(game_id: int, experiment: dict, experiment_storage: ExperimentStorage) -> str:
    """Run one game, retrying on failure up to MAX_ATTEMPTS total attempts. Before
    each retry the failed attempt's artifacts are archived under
    `game_dir/attempt_{k}/` and we wait RETRY_WAIT_SECONDS. Returns the first
    successful status, or the last attempt's failed status if every attempt fails."""
    eid = int(experiment['id'])
    status = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        status = play_game(game_id, experiment, experiment_storage, attempt=attempt)
        if 'failed' not in status.lower():
            return status
        # A gated-in invalid adjudicator consult is deterministic — retrying cannot
        # help. Stop retrying this game (the experiment still continues to the next).
        if 'adjudicator error' in status.lower():
            return status
        if attempt < MAX_ATTEMPTS:
            archive_failed_attempt(make_game_dir(eid, game_id), attempt)
            wait_before_retry(eid, game_id, attempt)
    return status


def execute_games(experiment: dict, experiment_storage: ExperimentStorage) -> None:
    eid = int(experiment['id'])
    n   = int(experiment['number_of_games'])

    exp_start = time.time()
    failed_games = []
    for i in range(n):
        status = play_game_with_retries(i, experiment, experiment_storage)
        if 'failed' in status.lower():
            # The game exhausted its MAX_ATTEMPTS retries; keep its failed status
            # and move on to the next game rather than aborting the experiment.
            failed_games.append(i)
    exp_seconds = time.time() - exp_start

    exp_dir = pathlib.Path('data') / f'experiment_{eid}'
    exp_dir.mkdir(parents=True, exist_ok=True)
    (exp_dir / 'experiment_time.txt').write_text(f'{exp_seconds}\n')

    avg = exp_seconds / n if n else 0.0
    print(f'Executed {n} games in {exp_seconds:.2f}s. Average: {avg:.2f}s per game.')
    if failed_games:
        print(f'Experiment {eid}: {len(failed_games)}/{n} games failed after '
              f'{MAX_ATTEMPTS} attempts: {failed_games}')


def execute_experiment(experiment: dict, experiment_storage: ExperimentStorage) -> None:
    experiment_id = experiment['id']

    if not experiment:
        print('there are no experiments.')
        return

    print(f'selected games to play for experiment {experiment_id}.')
    try:
        experiment_storage.save_status(experiment_id, status='running')
        execute_games(experiment, experiment_storage)
        experiment_storage.save_status(experiment_id, status='done')
    except Exception as e:
        # change experiment status to 'failed' in case of any error during execution
        experiment_storage.save_status(experiment_id, status='failed')
        raise e


def main():
    experiment_storage = ExperimentStorage()
    pending = experiment_storage.list_not_started()

    if not pending:
        print('there are no experiments to run (no not_started entries).')
        exit(0)

    for experiment in pending:
        print(f"Executing experiment {experiment['id']} (status: not_started)")
        execute_experiment(experiment, experiment_storage)
