from src.games.tictactoe import TicTacToe, draw_board
import os
import time
from src.mab.structures import EGBanditArm, EGBandit, EGMABanditArm, EGMABandit

def is_machine_turn(game: TicTacToe) -> bool:
    return game.turn == game.player2

def reward(game: TicTacToe) -> float:
    if game.tied():
        return 0
    if game.won() and game.winner() == game.player2:
        return 1
    return -1

def informed_minimax1(game: TicTacToe, T = 1000) -> tuple:
    # informed minimax using multi armed bandit epsilon greedy
    arm    = EGBanditArm(game, reward)
    bandit = EGBandit([arm])
    bandit.collect(T)
    return arm.best_play()

def informed_minimax2(game: TicTacToe, gama: float, T = 1000) -> tuple:
    # informed minimax using multi armed bandit with epsilon greedy and moving average
    arm    = EGMABanditArm(game, gama)
    bandit = EGMABandit([arm], gama=arm.gama)
    bandit.collect(T)
    return arm.best_play()

def obtain_input_experiment1(game: TicTacToe) -> tuple:
    if is_machine_turn(game):
        print('machine thinking...')
        return informed_minimax1(game, T=25_000)

    p = input(f'{game.turn} position: ')
    return int(p[0]), int(p[1])

def obtain_input_experiment2(game: TicTacToe, gama: float) -> tuple:
    if is_machine_turn(game):
        print('machine thinking...')
        return informed_minimax2(game, gama, T=500)

    p = input(f'{game.turn} position: ')
    return int(p[0]), int(p[1])

def obtain_input(game: TicTacToe, experiment: str) -> tuple:
    if experiment == '1': # total average
        return obtain_input_experiment1(game)
    if experiment == '2': # moving average
        return obtain_input_experiment2(game, gama=0.8)

def obtain_experiment() -> str:
    return input('1) total average\n2) moving average\n>>>')

def main():
    experiment = obtain_experiment()
    experiment_name = 'total average' if experiment == '1' else 'moving average'

    print(f"=== TIC TAC TOE | {experiment_name} ===")
    input('click "enter" to start\n')
    os.system('clear')

    player1 = input('choose your symbol (X ou O): ').upper()
    game    = TicTacToe(player1)

    while True:
        os.system('clear')
        draw_board(game.board)
        i, j = obtain_input(game, experiment)

        try:
            game.play(i, j)
            if game.finished():
                print('the game has finished')
                break
        except Exception as e:
            if str(e) != 'invalid play': raise e
            print('invalid play')
            time.sleep(1.5)
            continue

    if game.won():
        os.system('clear')
        draw_board(game.board)
        print(f'congrats {game.winner()}!')

    if game.tied():
        print('that\'s a tie! :/')
