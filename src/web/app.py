"""Flask web UI: the game replay viewer (`/games`) and the minimax tree viewer
(`/minimax`). Replaces the old Streamlit `vg`/`vmt` views. Launch via
`python manage.py web`.

Pages are plain server-rendered HTML driven by query params (no session state).
Checkers boards are the existing matplotlib PNGs, served over HTTP; the minimax
tree is an embedded vis.js network built from JSON we emit.
"""
import ast
import json
from pathlib import Path

import pandas as pd
from flask import Flask, abort, redirect, render_template, request, send_file, url_for

from src.games.checkers import mboard
from src.mcts.minimax_trace import run_minimax_trace
from src.ui import draw_checkers
from src.web import render

BASE_DIR = Path('data')


def create_app() -> Flask:
    app = Flask(__name__)

    @app.route('/')
    def index():
        return redirect(url_for('games'))

    @app.route('/games')
    def games():
        experiments_df  = pd.read_csv(BASE_DIR / 'experiments.csv')
        max_experiments = len(experiments_df)

        experiment_id = request.args.get('experiment', 1, type=int)
        game_id       = request.args.get('game', 0, type=int)
        state_idx     = request.args.get('state', 0, type=int)
        substate      = request.args.get('substate', 0, type=int)

        ctx = dict(experiment_id=experiment_id, game_id=game_id, state_idx=state_idx,
                   substate=substate, max_experiments=max_experiments, max_state=0,
                   num_substates=0, error=None)

        experiment_row = experiments_df[experiments_df['id'] == experiment_id]
        if experiment_row.empty:
            ctx['error'] = 'experiment not found in csv.'
            return render_template('games.html', **ctx)

        EXPERIMENT_DIR = BASE_DIR / f'experiment_{experiment_id}'
        GAME_DIR       = EXPERIMENT_DIR / f'game_{game_id}'
        if not GAME_DIR.exists():
            ctx['error'] = 'game not found.'
            return render_template('games.html', **ctx)

        try:
            states = draw_checkers.build_game_states(experiment_id, game_id)
        except FileNotFoundError:
            ctx['error'] = 'branches.csv not found for this game.'
            return render_template('games.html', **ctx)

        if not states:
            ctx['error'] = 'No states found for selected game.'
            return render_template('games.html', **ctx)

        max_state = len(states) - 1
        state_idx = max(0, min(state_idx, max_state))
        state     = states[state_idx]
        num_substates = 1 + len(state.moves)
        substate  = max(0, min(substate, num_substates - 1))
        selected_move = state.moves[substate - 1] if substate >= 1 else None

        # Images are no longer drawn on navigation. A game whose PNGs are missing
        # shows a "generate" button that renders them all up front (see
        # `games_generate_images`); once present, navigation just serves files.
        has_images = draw_checkers.game_has_images(experiment_id, game_id)

        exp_row = experiment_row.fillna('').iloc[0]
        p1, p2  = draw_checkers.resolve_players(exp_row)   # p1 black, p2 white
        status_count, status_per_game = render.read_game_statuses(EXPERIMENT_DIR)

        ctx.update(state_idx=state_idx, substate=substate, max_state=max_state,
                   num_substates=num_substates)
        return render_template(
            'games.html', **ctx,
            p1_info=draw_checkers.player_info(p1, exp_row),
            p2_info=draw_checkers.player_info(p2, exp_row),
            level=exp_row['level'], play_choice=exp_row['play_choice'],
            description=exp_row['description'], observations=exp_row['observations'],
            status_count=status_count, status_per_game=status_per_game,
            selected_move=selected_move, has_images=has_images,
        )

    @app.route('/games/generate-images', methods=['POST'])
    def games_generate_images():
        experiment_id = request.form.get('experiment', type=int)
        game_id       = request.form.get('game', type=int)
        state_idx     = request.form.get('state', 0, type=int)
        substate      = request.form.get('substate', 0, type=int)
        if None in (experiment_id, game_id):
            abort(400)

        GAME_DIR = BASE_DIR / f'experiment_{experiment_id}' / f'game_{game_id}'
        if not GAME_DIR.exists():
            abort(404)

        draw_checkers.ensure_all_game_images(experiment_id, game_id)
        return redirect(url_for('games', experiment=experiment_id, game=game_id,
                                state=state_idx, substate=substate))

    @app.route('/games/board-image')
    def games_board_image():
        experiment_id = request.args.get('experiment', type=int)
        game_id       = request.args.get('game', type=int)
        state_idx     = request.args.get('state', type=int)
        substate      = request.args.get('substate', 0, type=int)
        if None in (experiment_id, game_id, state_idx):
            abort(400)

        state_dir = (BASE_DIR / f'experiment_{experiment_id}' / f'game_{game_id}'
                     / 'images' / f'board_state_{state_idx:03d}')
        img_path = state_dir / f'{substate:02d}.png'

        # The `/games` route renders the PNGs for the requested state up front,
        # so by the time the browser fetches them they already exist on disk.
        if not img_path.exists():
            abort(404)

        return send_file(img_path.resolve(), mimetype='image/png')

    @app.route('/minimax')
    def minimax():
        default_board = render.format_board(mboard.new_board())
        board_text = request.args.get('board', default_board)
        side       = request.args.get('side', 'black')
        depth      = request.args.get('depth', 2, type=int)
        has_run    = 'board' in request.args

        payload = None
        error   = None
        if has_run:
            try:
                board = ast.literal_eval(board_text)
                render.validate_board(board)
            except Exception as e:
                error = f'Invalid board: {e}'
            else:
                turn = 1 if side == 'black' else -1
                try:
                    root = run_minimax_trace(board, turn=turn, depth=int(depth))
                except Exception as e:
                    error = str(e)
                else:
                    if root is None:
                        error = 'Search produced no tree (no legal moves from this position?).'
                    else:
                        payload = render.build_tree_payload(root)

        return render_template(
            'minimax.html', board_text=board_text, side=side, depth=depth,
            has_run=has_run, error=error,
            payload_json=json.dumps(payload) if payload else None,
            node_count=payload['count'] if payload else 0,
        )

    return app
