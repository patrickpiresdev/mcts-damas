_STONE_CHAR = ['W', 'w', ' ', 'b', 'B']

def is_king(stone: int) -> bool:
    return abs(stone) == 2

def is_black(stone: int) -> bool:
    return stone > 0

def is_white(stone: int) -> bool:
    return stone < 0

def team(stone: int):
    return abs(stone) / stone

def team_str(stone: int) -> str | None:
        if stone == 0:
            return None

        if is_black(stone):
            return 'black'

        return 'white'

def opponent(team1: int, team2: int) -> bool:
    return (team1 * team2) < 0

def stone_char(stone: int) -> str:
    return _STONE_CHAR[stone + 2]
