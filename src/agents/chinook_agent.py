import pathlib
import re
import requests

from src.games.checkers.mstone import team_str

from src.agents.base import Agent
from src.games.checkers.checkers import Checkers
from src.metrics import ChinookAnalysisMetrifier
from src.agents.chinook_protocol import (
    CHINOOK_POST_URL,
    chinook_to_path,
    parse_game_page,
    path_to_chinook,
)

NAME  = 'Patrick Pires'
EMAIL = 'patrick.piresp@gmail.com'

# Chinook's hard per-move ceilings by level (seconds). A local MCTS "thought"
# budget must stay under these minus OVERHEAD, which reserves time for the
# C->Python handoff and the HTTP round-trip that run after search finishes.
LEVEL_TIME_LIMITS = {'novice': 3 * 60, 'amateur': 4 * 60, 'intermediate': 6 * 60}
OVERHEAD = 30  # seconds


class GameDiverged(Exception):
    pass


def _normalize(s: str) -> str:
    return re.sub(r'[-x]', '-', re.sub(r'\s+', '', s))


def _assert_chinook_move_legal(game, chinook_path, chinook_move_str: str) -> None:
    mtype, possible = game.get_possible_movements(game.turn)
    if chinook_path not in possible:
        raise GameDiverged(
            f"Chinook move {chinook_move_str!r} -> {chinook_path} is not a legal "
            f"local {mtype}; turn={game.turn}, possible={possible}"
        )


# The local game is authoritative for game-over: the endgame database can end it
# early (at a <=6-piece position) while Chinook would play on. We therefore do not
# cross-check the two views; when the local game finishes, the loop tells this
# agent to quit (see ChinookAgent.quit), which closes the remote session.


def submit_entry(sess: requests.Session, color: str, level: str) -> requests.Response:
    return sess.post(CHINOOK_POST_URL, data={
        'u_gametype': 'nodemo',
        'u_name':     NAME,
        'u_email':    EMAIL,
        'u_screen':   'small',
        'u_color':    color,
        'u_level':    level,
        'u_opening':  'GAYP',
    }, timeout=120)


def make_save_page(pages_dir: pathlib.Path):
    counter = {'n': 0}
    def save(html: str, label: str) -> None:
        counter['n'] += 1
        fname = pages_dir / f'{counter["n"]:03d}_{label}.html'
        fname.write_text(html, encoding='utf-8')
    return save


class ChinookAgent(Agent):
    """Wraps the remote Chinook engine as an Agent. Owns the HTTP session,
    the page archive, and the chinook-only analysis metrifier.

    Chinook's protocol is interleaved: its reply arrives in the HTTP response
    to the opponent's submitted move, and when Chinook plays black it has
    already moved in the entry response. The entry form is submitted lazily on
    the first `execute()` call: if Chinook opened the game its bootstrap move is
    returned straight away, otherwise `execute()` falls through and submits the
    opponent's move as usual.
    """

    def __init__(self, team: int, level: str,
                 experiment_id: int, game_id: int, game_dir: pathlib.Path):
        self.team          = team
        self.mcts_team     = -team
        self.experiment_id = experiment_id
        self.game_id       = game_id
        self.game_dir      = game_dir
        self.u_color       = team_str(-team) # must have the opponents color to select on interface
        self.u_level       = level

        pages_dir = game_dir / 'chinook_pages'
        pages_dir.mkdir(parents=True, exist_ok=True)
        self._save_page = make_save_page(pages_dir)

        self.sess = requests.Session()
        self.sess.headers.update({'User-Agent': 'Mozilla/5.0 (mcts-vs-chinook)'})

        self.analysis_metrifier = ChinookAnalysisMetrifier(self.experiment_id, game_id)

        self.page: dict | None = None

    def _enter(self, game: Checkers) -> list[tuple]:
        """Submit the entry form on the first `execute` call. Returns Chinook's
        bootstrap move when it opened the game (it is black), or `[]` when the
        opponent moves first."""
        r = submit_entry(self.sess, self.u_color, self.u_level)
        r.raise_for_status()

        self._save_page(r.text, 'entry')
        self.page = parse_game_page(r.text)

        if self.page['analysis']:
            self.analysis_metrifier.add(game.plies, self.page['analysis'])

        bootstrap = []
        if self.page['chinook_move']:
            bootstrap = chinook_to_path(self.page['chinook_move'])
            _assert_chinook_move_legal(game, bootstrap, self.page['chinook_move'])
        return bootstrap

    def assert_move_in_options(self, opponent_path: list[tuple]) -> str:
        """Validate that the opponent's move is among Chinook's offered
        options. Returns the matched option string (for re-use in POST).
        Raises GameDiverged if not present — used by the loop as a side='mcts'
        attribution guard before transitioning to the chinook POST phase."""
        chinook_move_str = path_to_chinook(opponent_path)
        target  = _normalize(chinook_move_str)
        matched = next((opt for opt in self.page['options'] if _normalize(opt) == target), None)
        if not matched:
            raise GameDiverged(
                f'MCTS move {chinook_move_str} not in Chinook options {self.page["options"]}'
            )
        return matched

    def execute(self, game: Checkers, last_play: list[tuple], timeout: float | None = None) -> list[tuple]:
        """Submit `last_play` (opponent's move, already applied to `game`)
        to Chinook and return Chinook's reply path, or `[]` if Chinook did
        not move (endgame on the reply page). On the very first call the entry
        form is submitted first; if Chinook opened the game (black) its
        bootstrap move is returned and `last_play` is ignored."""
        if self.page is None:
            bootstrap = self._enter(game)
            if bootstrap:
                return bootstrap

        chinook_move_str = self.assert_move_in_options(last_play)

        form_data = dict(self.page['hidden'])
        form_data['u_move']    = chinook_move_str
        form_data['u_comment'] = ''

        r = self.sess.post(self.page['action'], data=form_data, timeout=300)
        r.raise_for_status()

        self._save_page(r.text, f'after_{chinook_move_str.replace("-", "_").replace("x", "j")}')
        self.page = parse_game_page(r.text)

        if self.page['analysis']:
            self.analysis_metrifier.add(game.plies, self.page['analysis'])

        chinook_path = []
        if self.page['chinook_move']:
            chinook_path = chinook_to_path(self.page['chinook_move'])
            _assert_chinook_move_legal(game, chinook_path, self.page['chinook_move'])
        return chinook_path

    def assert_thought_timeout(self, timeout: float) -> None:
        """Fail fast if the opponent's per-move thought budget risks blowing
        Chinook's deadline for this level once post-search overhead is added."""
        ceiling = LEVEL_TIME_LIMITS[self.u_level.lower()]
        if timeout > ceiling - OVERHEAD:
            raise ValueError(
                f'timeout {timeout}s exceeds Chinook {self.u_level} budget '
                f'({ceiling}s - {OVERHEAD}s overhead)'
            )

    def quit(self) -> None:
        """Tell Chinook the game is over by submitting its "Quit" option, so the
        remote session closes. Called by the loop once the local game finishes
        (the endgame database may have ended it while Chinook would still play on).
        Best-effort: the local game already owns the recorded outcome."""
        # `options` holds only move strings, so an empty list means Chinook is no
        # longer offering moves (it already ended the game) -- nothing to quit.
        if self.page is None or not self.page.get('options'):
            return

        form_data = dict(self.page['hidden'])
        form_data['u_move']    = 'Quit'   # the literal "Quit" <option> in the form
        form_data['u_comment'] = ''

        r = self.sess.post(self.page['action'], data=form_data, timeout=120)
        self._save_page(r.text, 'quit')
        self.page = parse_game_page(r.text)
