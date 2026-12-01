from src.games.checkers.checkers import Checkers
import logging
from src.mab.structures import EGBanditArm, EGBandit

logging.basicConfig(filename='logs/checkers_mcts.log',
                    level=logging.DEBUG,
                    format='%(asctime)s - %(levelname)s - %(message)s')

def reward_func(game: Checkers, team: int) -> float:
    if game.tied():
        return 0
    if game.won() and game.winner() == team:
        return 1
    return -1

class Agent:
    def __init__(self, reward_func):
        self.reward_func = reward_func

    def informed_minimax(self, game: Checkers, T = 1000):
        arm    = EGBanditArm(game, self.reward_func)
        bandit = EGBandit([arm])
        bandit.collect(T)
        return arm.best_play()
