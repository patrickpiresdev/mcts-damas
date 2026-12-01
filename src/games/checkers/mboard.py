from src.games.checkers import mstone
from typing import List

DEFAULT_SIZE = 8
BoardT       = List[List[int]]

def new_board() -> BoardT:
    dim = DEFAULT_SIZE
    board = [[0 for _i in range(dim)] for _j in range(dim)]

    for i in range(3):
        k = 1 if i % 2 == 0 else 0
        for j in range(k, dim, 2):
            i2 = dim - i - 1
            j2 = dim - j - 1
            board[i][j]   =  1 # black stone
            board[i2][j2] = -1 # white stone

    return board

def draw_board(board: BoardT) -> None:
    dim = len(board)
    header = '   ' + ' '.join(f'{i:2d}' for i in range(dim))
    print(header)
    for i, linha in enumerate(board):
        row = f'{i:2d} '
        for c in linha:
            if c == 0:
                row += ' . '
            else:
                simbolo = 'b' if mstone.is_black(c) else 'w'
                if abs(c) == 2:
                    simbolo = simbolo.upper()
                row += f' {simbolo} '
        print(row)
    print()

def inside_board(board: BoardT, i: int, j:int) -> bool:
    dim = len(board)
    return (0 <= i < dim) and (0 <= j < dim)

def endline(board: BoardT, team: int) -> int:
    if mstone.is_black(team):
        return len(board) - 1

    if mstone.is_white(team):
        return 0

    return None
