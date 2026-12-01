from src.games.checkers.checkers import Checkers
from src.games.checkers import mstone
import random as rnd

WIN_SCORE = 12*2  # dwarfs any material_count; magnitude of a terminal win

def random(game: Checkers) -> Checkers:
    possible_games, _, _type = game.generate_possible_games()
    return rnd.choice(possible_games)

def minimax(game: Checkers, depth: int) -> Checkers:
    possible_games, _, _type = game.generate_possible_games()

    best_score = float('-inf')
    best_games = []

    for possible_game in possible_games:
        # possible_game.turn is the opponent, so flip the sign (negamax).
        score = -_negamax(possible_game, depth - 1)

        if score > best_score:
            best_score = score
            best_games = [possible_game]
        elif score == best_score:
            best_games.append(possible_game)

    return rnd.choice(best_games)

def _negamax(game: Checkers, depth: int) -> int:
    """Best achievable score for the side to move in `game`, searching `depth`
    plies. Each child's turn is the opponent, hence the sign flip."""
    if game.finished():
        # A finished game does not flip turn, so `turn` is the side that just
        # moved. A win for that side is good for it (negative here, since the
        # parent negates); a win for the other side -- which the endgame database
        # can declare even though `turn` just moved -- is bad. A draw is neutral.
        if not game.won():
            return 0
        return -WIN_SCORE if game.winner() == game.turn else WIN_SCORE

    possible_games, _, _type = game.generate_possible_games()

    if depth <= 0:
        return material_count(game.board, game.turn)

    return max(-_negamax(g, depth - 1) for g in possible_games)

def material_count(board: list[list[int]], current_player: int) -> int:
    """Net material from `current_player`'s perspective: (mine - opponent's),
    counting pawn = 1, king = 2."""
    total_score = 0
    for row in board:
        for stone in row:
            if stone == 0:
                continue
            total_score += stone

    return total_score * current_player

def heuristic(game: Checkers) -> Checkers:
    possible_games, _, _type = game.generate_possible_games()

    best_score = float('-inf')
    best_games = []

    for possible_game in possible_games:
        turn = possible_game.turn
        score = evaluate_board(possible_game.board, turn)

        if score > best_score:
            best_score = score
            best_games = [possible_game]
        elif score == best_score:
            best_games.append(possible_game)

    return rnd.choice(best_games)

def evaluate_board(board: list[list[int]], current_player: int) -> int:
    """
    Evaluate board based on:
    White: -1 (Pawn), -2 (King)
    Black:  1 (Pawn),  2 (King)

    :param board: list of lists (6x6 or 8x8)
    :param current_player: -1 to White, 1 to Black
    """
    N = len(board)

    # Weights
    PAWN_VALUE = 10
    KING_VALUE = 30
    CENTER_BONUS = 2
    DEFFENSE_BONUS = 5
    
    total_score = 0
    min_center, max_center = N // 4, N - (N // 4) - 1

    for r in range(N):
        for c in range(N):
            stone = board[r][c]
            if stone == 0:
                continue
            
            stone_team = mstone.team(stone)
            is_king = abs(stone) == 2

            position_value = 0

            # 1. Material Value
            position_value += KING_VALUE if is_king else PAWN_VALUE
            
            if not is_king:
                # 2. Progression
                # Black (1) start from r=0 and want to reach r=N-1
                # White (-1) start from r=N-1 and want to reach r=0
                advanced_distance = r if stone_team == 1 else (N - 1 - r)
                position_value += advanced_distance
                
                # 3. Deffense Bonus (start line)
                base_line = 0 if stone_team == 1 else (N - 1)
                if r == base_line:
                    position_value += DEFFENSE_BONUS
            
            # 4. Center Control
            if min_center <= r <= max_center and min_center <= c <= max_center:
                position_value += CENTER_BONUS
                
            # Accumulate value respecting stone signal (positive/negative)
            total_score += (position_value * stone_team)

    # 5. Current player's perspective
    # If current_player is -1 (White), multiply by -1 so that white advantage
    # (that is negative in total_score) turn a positive value.
    return total_score * current_player