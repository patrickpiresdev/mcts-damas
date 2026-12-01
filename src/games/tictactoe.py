import os
import time
from enum import Enum

class Status(Enum):
    ACTIVE = 1
    WON    = 2
    DRAW   = 3

class TicTacToe:
    def __init__(self, player1: str):
        self.board   = [[None]*3 for _ in range(3)]
        self.player1 = player1
        self.player2 = 'X' if player1 == 'O' else 'O'
        self.turn    = 'X'
        self.status  = Status.ACTIVE

    def play(self, i: int, j: int) -> None:
        if self.finished():
            return

        if i not in range(3) or j not in range(3) or self.board[i][j]:
            raise 'invalid play'

        self.board[i][j] = self.turn
        if self.won():
            self.status = Status.WON
            return # early return to not change turn player

        if self.tied():
            self.status = Status.DRAW
            return # early return to not change turn player

        self.turn = self.player2 if self.turn == self.player1 else self.player1

    def won(self) -> bool:
        if self.status == Status.WON:
            return True

        if self.finished():
            return False

        diagonal1, diagonal2 = [], []
        for i in range(3):
            line, column = [], []
            for j in range(3):
                column.append(self.board[j][i])
                e = self.board[i][j]
                line.append(e)

                if i - j == 0:
                    diagonal1.append(e)
                if i + j == 2:
                    diagonal2.append(e)

            if line.count('X') == 3 or line.count('O') == 3:
                return True
            if column.count('X') == 3 or column.count('O') == 3:
                return True

        if diagonal1.count('X') == 3 or diagonal1.count('O') == 3:
            return True

        if diagonal2.count('X') == 3 or diagonal2.count('O') == 3:
            return True

        return False

    def tied(self) -> bool:
        if self.status == Status.DRAW:
            return True

        if self.finished():
            return False

        for i in range(3):
            for j in range(3):
                if self.board[i][j] == None:
                    return False

        return True

    def winner(self) -> str | None:
        if self.status != Status.WON:
            return None
        return 'player1' if self.turn == self.player1 else 'player2'

    def finished(self) -> bool:
        return self.status != Status.ACTIVE

    def generate_possible_games(self) -> tuple:
        possible_games = []
        possible_plays = []

        for i in range(3):
            for j in range(3):
                if not self.board[i][j]:
                    new_game = self.copy()
                    new_game.play(i, j)
                    possible_games.append(new_game)
                    possible_plays.append((i, j))

        return possible_games, possible_plays

    def copy(self):
        new_game        = TicTacToe(self.player1)
        new_game.board  = [l.copy() for l in self.board]
        new_game.turn   = self.turn
        new_game.status = self.status
        return new_game

def draw_board(board: list[list]) -> None:
    print('    0   1   2 ')
    for i, l in enumerate(board):
        print(f' {i} ', end='')
        for j, c in enumerate(l):
            print(f' {c} ' if c != None else '   ', end='')
            if j != 2:
                print('|', end='')
        if i != 2:
            print('\n   ---+---+---')
    print()


def obtain_input(turn: str) -> tuple:
    p = input(f'{turn} position: ')
    return int(p[0]), int(p[1])

if __name__ == '__main__':
    print("=== TIC TAC TOE ===")
    input('click "enter" to start.\n')

    player1 = input('player 1 symbol (X or O): ').upper()
    game    = TicTacToe(player1)

    while True:
        os.system('clear')
        draw_board(game.board)
        i, j = obtain_input(game.turn)
        try:
            game.play(i, j)
            if game.finished():
                print('the game is over!')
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
        print('thats\'s a tie! :/')
