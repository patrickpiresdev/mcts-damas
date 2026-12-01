import os
import pathlib
import subprocess
import sys
import threading
import time

from src.agents.base import Agent
from src.games.checkers.checkers import Checkers, EndgameAdjudicatorError
from src.mab import policies
from src.mcts.node import Node, serialize_tree, deserialize_tree
import src.mcts.simulation_policies as sp

_WORKER_BIN = pathlib.Path(__file__).parents[2] / 'build' / 'mcts_worker'
_MCTS_OK    = 20  # must match MCTS_OK in mcts.h
_MCTS_ERR_ADJUDICATOR = 23  # must match MCTS_ERR_ADJUDICATOR in mcts.h
_SIM_MAP    = {'random': 0, 'heuristic': 1, 'minimax': 2}

# Persistent-worker file IPC (must match worker_main.c's request_kind_t + protocol).
_REQ_CONFIG   = 0
_REQ_MOVE     = 1
_REQ_SHUTDOWN = 2
_POLL_INTERVAL = 0.001          # 1 ms busy-wait poll (matches the worker side)
_RESPONSE_GRACE_SECONDS = 120   # extra wait beyond the search timeout before declaring the worker hung

class MCTS(Agent):
    def __init__(self, team: int, play_choice: str, simulation_policy='random', metrifiers={}, backend='python', simulation_depth=0, use_adjudicator=False):
        self.tree: Node        = None
        self.simulation_policy = simulation_policy
        self.simulation_depth  = simulation_depth
        self.team              = team
        self.metrifiers        = metrifiers
        self.play_choice       = play_choice
        self.backend           = backend
        # Per-player: whether this agent's search games consult the endgame
        # adjudicator. Applied to the search root (below) / the C preamble, so ML
        # rollouts follow the player config independent of the main game's flag.
        self.use_adjudicator   = use_adjudicator
        # Persistent C worker (backend == 'c'): one process per agent, started lazily
        # on the first execute() and kept for the whole game. See _execute_c / close().
        self._proc                    = None
        self._req_path                = None
        self._res_path                = None
        self._req_id                  = 0
        self._stderr_buf: list[str]   = []
        self._tee_thread              = None

    def execute(self, game: Checkers, last_play: list[tuple], timeout: float) -> list[tuple]:
        if self.backend == 'c':
            # The persistent C worker owns the tree and its descent; drive it over IPC.
            return self._execute_c(game, last_play, timeout)

        self._advance_or_init_tree(game, last_play)

        start = time.monotonic()
        while time.monotonic() - start < timeout:
            self._search_iteration()

        branches_metrifier = self.metrifiers.get('branches')
        if branches_metrifier:
            branches_metrifier.add(self.tree)

        self.tree = self.best_child() # go down on tree to the play that will be made and keep memory to next plays
        return self.tree.play

    def _search_iteration(self) -> None:
        node   = self.select()
        child  = node.expand()
        reward = self.simulate(child)
        self.backprop(reward, child)

    def _advance_or_init_tree(self, game: Checkers, last_play: list[tuple]) -> None:
        """Advance self.tree to the child matching last_play, or build a fresh
        root from the current game state if there is no match."""
        if self.tree is not None:
            for child in self.tree.children:
                if child.play == last_play:
                    self.tree        = child
                    self.tree.parent = None
                    return

        # Fresh root: build it from a copy carrying THIS agent's adjudicator flag,
        # so the search games follow the player config independent of the main
        # game's flag. copy() then propagates the flag to every rollout/sub-state.
        # (Reused subtree children already carry the flag from when they were
        # generated, so only the fresh-init path needs to set it.)
        root_game = game.copy()
        root_game.use_adjudicator = self.use_adjudicator
        self.tree = Node(root_game)

    def _execute_c(self, game: Checkers, last_play: list[tuple], timeout: float) -> list[tuple]:
        """Persistent-worker C path. One mcts_worker per agent per game holds the tree
        across moves; here we only send the opponent's move(s) and receive the 1-level
        tree top, then pick the move Python-side (best_child) and feed branches.csv."""
        if self._proc is None:
            # First move: start the worker and send CONFIG with the current board+turn
            # (any opponent move so far is already reflected in `game`); the worker
            # builds and searches the first root. Nothing to descend yet.
            self._start_worker()
            rc, payload = self._request(_REQ_CONFIG, self._config_payload(game, timeout), timeout)
        else:
            # Later moves: send [our previously-chosen play, the opponent's reply]; the
            # worker descends its retained tree two plies and searches from there.
            prev_play = self.tree.play if self.tree is not None else None
            rc, payload = self._request(_REQ_MOVE, self._move_payload(prev_play, last_play, timeout), timeout)

        if rc == _MCTS_ERR_ADJUDICATOR:
            # A rollout consulted the endgame adjudicator for an in-domain position and
            # got no WIN/LOSS/DRAW. The worker wrote the offending side-to-move + board;
            # raise the same error the Python main game raises, so play_game persists it
            # and skips retries (invalid board / DB bug).
            lines = payload.splitlines()
            side  = int(lines[0])
            board = [[int(x) for x in row.split()] for row in lines[1:] if row.strip()]
            raise EndgameAdjudicatorError(board, side, 'UNKNOWN')
        if rc != _MCTS_OK:
            raise RuntimeError(
                f'mcts_worker returned error code {rc}\n'
                f'--- worker stderr ---\n{"".join(self._stderr_buf)}'
            )

        # The worker sent the root + its immediate children (each with 0 children), so
        # deserialize_tree yields a shallow 2-level tree -- exactly what branches.csv and
        # best_child read (neither recurses deeper). The full tree never crosses in.
        self.tree = deserialize_tree(payload)

        branches_metrifier = self.metrifiers.get('branches')
        if branches_metrifier:
            branches_metrifier.add(self.tree)

        self.tree = self.best_child()
        return self.tree.play

    # ---- persistent C worker: process lifecycle + file IPC ----

    def _start_worker(self) -> None:
        base = _WORKER_BIN.parents[1]
        pid  = os.getpid()
        # Per-agent file pair (team in the name) so two C agents in one process
        # (MCTS vs MCTS) never collide.
        self._req_path = str(base / f'mcts_{pid}_{self.team}_req.txt')
        self._res_path = str(base / f'mcts_{pid}_{self.team}_res.txt')
        for p in (self._req_path, self._req_path + '.tmp',
                  self._res_path, self._res_path + '.tmp'):
            try:
                os.unlink(p)  # clear leftovers from a prior crashed run
            except FileNotFoundError:
                pass

        self._proc = subprocess.Popen(
            [str(_WORKER_BIN), '--serve', self._req_path, self._res_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        # Tee the worker's stderr for its whole lifetime: live to our terminal and
        # captured so it can be attached to any error raised below.
        self._stderr_buf = []
        self._tee_thread = threading.Thread(target=self._tee_stderr, daemon=True)
        self._tee_thread.start()

    def _tee_stderr(self) -> None:
        for line in self._proc.stderr:
            sys.stderr.write(line)
            sys.stderr.flush()
            self._stderr_buf.append(line)

    def _publish(self, path: str, body: str) -> None:
        """Write `body` atomically (tmp then rename) so the reader never sees a
        half-written file."""
        tmp = path + '.tmp'
        with open(tmp, 'w') as f:
            f.write(body)
        os.replace(tmp, path)

    def _request(self, req_type: int, payload: str, search_timeout: float) -> tuple[int, str]:
        self._req_id += 1
        self._publish(self._req_path, f'{self._req_id} {req_type}\n{payload}')
        return self._await_response(self._req_id, search_timeout)

    def _await_response(self, expected_id: int, search_timeout: float) -> tuple[int, str]:
        # The worker searches for ~search_timeout then replies; wait that plus a grace
        # margin. Watching proc.poll() turns a worker crash into a raise (feeding the
        # retry machinery); the deadline stops us hanging if it is alive but stuck.
        deadline = time.monotonic() + search_timeout + _RESPONSE_GRACE_SECONDS
        while not os.path.exists(self._res_path):
            if self._proc.poll() is not None:
                raise RuntimeError(
                    f'mcts_worker exited with code {self._proc.returncode}\n'
                    f'--- worker stderr ---\n{"".join(self._stderr_buf)}'
                )
            if time.monotonic() > deadline:
                self._kill_worker()
                raise RuntimeError(
                    f'mcts_worker did not respond within '
                    f'{search_timeout + _RESPONSE_GRACE_SECONDS:.0f}s\n'
                    f'--- worker stderr ---\n{"".join(self._stderr_buf)}'
                )
            time.sleep(_POLL_INTERVAL)

        with open(self._res_path) as f:
            text = f.read()
        os.unlink(self._res_path)

        nl1     = text.index('\n')
        nl2     = text.index('\n', nl1 + 1)
        res_id  = int(text[:nl1])
        rc      = int(text[nl1 + 1:nl2])
        payload = text[nl2 + 1:]
        if res_id != expected_id:
            raise RuntimeError(
                f'mcts_worker response id {res_id} != request id {expected_id} (desync)'
            )
        return rc, payload

    def _config_payload(self, game: Checkers, timeout: float) -> str:
        board = '\n'.join(' '.join(str(v) for v in row) for row in game.board)
        # The ply travels with the turn: the worker starts mid-game (this agent's
        # first move), so without it its states would count plies from its own
        # start rather than the game's, and every state it reports back would
        # carry an index shifted by however many plies preceded it.
        return (f'{self.team} {_SIM_MAP[self.simulation_policy]} {self.simulation_depth} '
                f'{int(self.use_adjudicator)} {timeout}\n'
                f'{game.turn} {game.plies}\n'
                f'{board}\n')

    def _move_payload(self, prev_play, opp_play, timeout: float) -> str:
        return (f'{timeout}\n'
                f'{self._play_line(prev_play)}\n'
                f'{self._play_line(opp_play)}\n')

    @staticmethod
    def _play_line(play) -> str:
        # `<has>` then, if present, `<len> r0 c0 r1 c1 ...` -- matches the worker's
        # read_play(). Empty/None play -> just `0`.
        if not play:
            return '0'
        coords = ' '.join(f'{r} {c}' for r, c in play)
        return f'1 {len(play)} {coords}'

    def close(self) -> None:
        """Shut the persistent worker down (SHUTDOWN request, then reap) and remove its
        IPC files. Safe to call more than once, and a no-op on the python backend."""
        if self.backend != 'c' or self._proc is None:
            return
        try:
            if self._proc.poll() is None:
                self._req_id += 1
                self._publish(self._req_path, f'{self._req_id} {_REQ_SHUTDOWN}\n')
                try:
                    self._proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self._kill_worker()
        finally:
            self._cleanup_worker()

    def _kill_worker(self) -> None:
        try:
            self._proc.kill()
            self._proc.wait(timeout=5)
        except Exception:
            pass

    def _cleanup_worker(self) -> None:
        for p in (self._req_path, self._req_path + '.tmp',
                  self._res_path, self._res_path + '.tmp'):
            try:
                os.unlink(p)
            except FileNotFoundError:
                pass
        self._proc = None

    def _execute_c_oneshot(self, timeout: float) -> list[tuple]:
        """Legacy one-shot C path: spawn a fresh mcts_worker per move and ship the whole
        tree in and out via files. Superseded by the persistent-worker _execute_c;
        retained (uncalled) per the never-delete rule.
        Requires self.tree to be populated first, as the old execute() did via
        _advance_or_init_tree; the worker still supports this mode (`mcts_worker <in> <out>`)."""
        pid  = os.getpid()
        fin  = str(_WORKER_BIN.parents[1] / f'mcts_{pid}_in.txt')
        fout = str(_WORKER_BIN.parents[1] / f'mcts_{pid}_out.txt')

        with open(fin, 'w') as f:
            # Preamble fields (must match worker_main.c's fscanf order): team,
            # sim_policy, sim_depth, timeout, use_adjudicator. The UCB1 C weight is
            # hardcoded worker-side (MAB_UCB1_C), so it is no longer passed here.
            # use_adjudicator is NOT in the serialized tree, so it travels here.
            f.write(f'{self.team} {_SIM_MAP[self.simulation_policy]} '
                    f'{self.simulation_depth} {timeout} {int(self.use_adjudicator)}\n')
            f.write(serialize_tree(self.tree))

        # Tee stderr: stream live to the parent's terminal while also capturing
        # it so the text can be attached to errors raised below — callers can
        # then persist the worker's diagnostic output for investigation.
        proc = subprocess.Popen(
            [str(_WORKER_BIN), fin, fout],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        stderr_buf: list[str] = []
        def _tee():
            for line in proc.stderr:
                sys.stderr.write(line)
                sys.stderr.flush()
                stderr_buf.append(line)
        t = threading.Thread(target=_tee, daemon=True)
        t.start()
        proc.wait()
        t.join()
        stderr_text = ''.join(stderr_buf)

        if proc.returncode != 0:
            os.unlink(fin)
            if os.path.exists(fout):
                os.unlink(fout)
            raise RuntimeError(
                f'mcts_worker exited with code {proc.returncode}\n'
                f'--- worker stderr ---\n{stderr_text}'
            )

        with open(fout) as f:
            text = f.read()

        os.unlink(fin)
        os.unlink(fout)

        first_nl = text.index('\n')
        rc       = int(text[:first_nl])
        if rc == _MCTS_ERR_ADJUDICATOR:
            # A rollout consulted the endgame adjudicator for an in-domain
            # position and got no WIN/LOSS/DRAW. The worker wrote the offending
            # side-to-move + board after the rc; rebuild them and raise the same
            # error the Python main game raises, so play_game persists it and
            # skips retries (invalid board / DB bug).
            payload    = text[first_nl + 1:].splitlines()
            side       = int(payload[0])
            board      = [[int(x) for x in row.split()] for row in payload[1:] if row.strip()]
            raise EndgameAdjudicatorError(board, side, 'UNKNOWN')
        if rc != _MCTS_OK:
            raise RuntimeError(
                f'mcts_worker returned error code {rc}\n'
                f'--- worker stderr ---\n{stderr_text}'
            )

        self.tree = deserialize_tree(text[first_nl + 1:])

        branches_metrifier = self.metrifiers.get('branches')
        if branches_metrifier:
            branches_metrifier.add(self.tree)

        self.tree = self.best_child()
        return self.tree.play

    def best_child(self) -> Node:
        if not self.tree.children:
            return None

        choice = None
        if self.play_choice == 'best_reward':
            choice = lambda child: child.average_reward()
        elif self.play_choice == 'most_visited':
            choice = lambda child: child.visits

        return max(self.tree.children, key=choice)

    def select(self) -> Node:
        node = self.tree
        while len(node.children) > 0: # leaf node
            average_rewards = []
            visits   = []

            for f in node.children:
                average_rewards.append(f.average_reward())
                visits.append(f.visits)

            node = policies.ucb1_select(node.children, average_rewards, visits, node.visits)
        return node

    def simulate(self, child: Node) -> float:
        game = child.game

        while not game.finished():
            if self.simulation_policy == 'random':
                game = sp.random(game)
            elif self.simulation_policy == 'heuristic':
                game = sp.heuristic(game)
            elif self.simulation_policy == 'minimax':
                game = sp.minimax(game, self.simulation_depth)

        return self.reward(game)

    def reward(self, game: Checkers) -> float:
        if game.tied():
            return 0.5
        if game.won() and game.winner() == self.team:
            return 1
        return 0

    def backprop(self, result: float, node: Node) -> None:
        while node != None:
            node.update_result(result, self.team)
            node = node.parent
