"""Classifica os empates das partidas registradas pela forma como terminaram.

Reconstitui cada partida a partir de plays.txt com o banco de finais ligado
(use_adjudicator=True, como no jogo principal) e separa os empates na mesma
ordem de change_state: (a) banco de finais (<= 6 pecas e
sem captura pendente para o jogador da vez) e, se nao, (b) regra dos 60 lances
so de damas. Para (b), mostra o material do MCTS x Chinook. Empates que nao se
encaixam em nenhum dos dois, ou cuja reconstituicao nao termina em empate, sao
listados como inconsistentes. Requer os arquivos do banco (build/DB6).

Uso: python tools/empates_60_lances.py
"""
import ast
import csv
import glob
import sys
from collections import defaultdict

sys.path.insert(0, '.')
from src.games.checkers.checkers import Checkers  # noqa: E402
from src.games.checkers.endgame.adjudicate import ENDGAME_DB_MAX_PIECES  # noqa: E402
from src.games.checkers.mboard import new_board  # noqa: E402


def mcts_team(exp_id: str) -> int:
    """+1 se o MCTS e p1 (pretas), -1 se e p2 (brancas)."""
    with open('data/players.csv') as f:
        kinds = {r['id']: r['kind'] for r in csv.DictReader(f)}
    with open('data/experiments.csv') as f:
        row = next(r for r in csv.DictReader(f) if r['id'] == exp_id)
    return 1 if kinds[row['p1_id']] == 'mcts' else -1


def replay(game_dir: str) -> Checkers:
    moves = [ast.literal_eval(l) for l in open(f'{game_dir}/plays.txt') if l.strip()]
    board = new_board()
    i, j = moves[0][0]
    game = Checkers(board, 1 if board[i][j] > 0 else -1, use_adjudicator=True)
    for m in moves:
        game.move(m)
    return game


def main() -> None:
    por_exp = defaultdict(lambda: {'banco': 0, 'regra60': [], 'inconsistente': []})
    for status in glob.glob('data/experiment_*/game_*/status.txt'):
        if open(status).read().strip() != 'draw':
            continue
        game_dir = status.rsplit('/', 1)[0]
        exp_id = game_dir.split('/')[1].split('_')[1]
        game = replay(game_dir)
        pecas = [x for linha in game.board for x in linha if x]
        # Com o banco ligado, a reconstituicao termina como a partida real. Se
        # nao terminar em empate, algo diverge do registro.
        if not game.tied():
            por_exp[exp_id]['inconsistente'].append(game_dir)
            continue
        # Partida encerrada: `turn` fica com quem fez o ultimo lance, entao o
        # jogador da vez e o adversario (mesma convencao de change_state).
        tipo, _ = game.get_possible_movements(-game.turn)
        sem_captura = tipo == 'walk'
        if len(pecas) <= ENDGAME_DB_MAX_PIECES and sem_captura:
            por_exp[exp_id]['banco'] += 1
        elif game.king_walks >= game.get_max_king_walks():
            t = mcts_team(exp_id)
            mcts = sum(1 for x in pecas if x * t > 0)
            por_exp[exp_id]['regra60'].append((mcts, len(pecas) - mcts))
        else:
            por_exp[exp_id]['inconsistente'].append(game_dir)

    print('exp  banco  regra60  material MCTS x Chinook (regra60)')
    for exp_id in sorted(por_exp, key=int):
        d = por_exp[exp_id]
        mat = ' '.join(f'{a}x{b}' for a, b in d['regra60'])
        print(f'{exp_id:>3}  {d["banco"]:>5}  {len(d["regra60"]):>7}  {mat}')

    inconsistentes = [g for d in por_exp.values() for g in d['inconsistente']]
    print(f'\ninconsistentes: {len(inconsistentes)}')
    for g in sorted(inconsistentes):
        print(f'  {g}')


if __name__ == '__main__':
    main()
