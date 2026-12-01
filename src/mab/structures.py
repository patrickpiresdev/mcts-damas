import numpy as np
from src.mab import policies

class Arm:
    def play(self) -> float:
        # returns play reward
        raise NotImplementedError

class Bandit:
    def collect(self, T: int = 1) -> float:
        # collect T rewards from different arms
        raise NotImplementedError

class EGBandit(Bandit):
    # multi-armed bandit using epsilon greedy

    def __init__(self, arms: Arm) -> None:
        self.arms            = arms
        self.average_rewards = [0] * len(arms)
        self.plays_per_arm   = [0] * len(arms)

    def collect(self, T: int = 1) -> float:
        total_average = 0

        for _ in range(T):
            try:
                chosen_arm = policies.epsilon_greedy(
                    self.arms,
                    self.average_rewards,
                    self.plays_per_arm
                )
            except Exception as e:
                raise e

            reward = 1 - chosen_arm.play()
            i      = self.arms.index(chosen_arm)

            n              = self.plays_per_arm[i]
            average_reward = self.average_rewards[i]

            self.average_rewards[i] =\
                (average_reward * n / (n + 1)) + \
                (reward / (n + 1))

            self.plays_per_arm[i] += 1
            total_average += reward

        return total_average

class EGBanditArm(Arm):
    # arm for multi-armed bandit using epsilon-greedy

    def __init__(self, game, reward_func) -> None:
        self.game                 = game
        self.possible_plays: list = None
        self.bandit: EGBandit     = None
        self.reward_func          = reward_func

    def play(self) -> float:
        if self.game.finished():
            return self.reward_func(self.game)

        if self.bandit == None:
            possible_games, possible_plays, _type = self.game.generate_possible_games()
            arms = []

            for possible_game in possible_games:
                braco = EGBanditArm(possible_game, self.reward_func)
                arms.append(braco)

            self.bandit         = EGBandit(arms)
            self.possible_plays = possible_plays

        return self.bandit.collect()

    def best_play(self) -> tuple:
        i = np.argmax(self.bandit.average_rewards)
        return self.possible_plays[i]

class EGMABandit(Bandit):
    # bandit from multi-armed bandit using epsilon-greedy and moving average

    def __init__(self, arms: Arm, gama: float):
        self.arms            = arms
        self.average_rewards = [0] * len(arms)
        self.plays_per_arm   = [0] * len(arms)
        self.sums            = [0] * len(arms)
        self.gama            = gama

    def collect(self, T: int = 1) -> float:
        average_reward = 0

        for _ in range(T):
            chosen_arm = policies.epsilon_greedy(
                self.arms,
                self.average_rewards,
                self.plays_per_arm
            )

            reward = 1 - chosen_arm.play()
            i      = self.arms.index(chosen_arm)

            gama   = self.gama
            S      = self.sums[i]
            S_line = ((S * (1 - gama) - 1) * gama + 1) / (1 - gama)

            M = self.average_rewards[i]
            M = (M * S * gama + reward) / S_line

            self.average_rewards[i] = M
            self.sums[i]            = S_line

            self.plays_per_arm[i] += 1
            average_reward        += reward

        return average_reward

class EGMABanditArm(Arm):
    def __init__(self, game, gama: float):
        self.game                 = game
        self.possible_plays: list = None
        self.bandit: EGMABandit   = None
        self.gama                 = gama

    def play(self) -> float:
        if self.game.finished():
            if self.game.tied():
                return 0.5
            if self.game.won() and self.game.winner() == self.game.player2:
                return 1
            return 0

        if self.bandit == None:
            possible_games, possible_plays, _type = self.game.generate_possible_games()

            arms = []
            for possible_game in possible_games:
                arm = EGMABanditArm(possible_game, self.gama)
                arms.append(arm)

            self.bandit         = EGMABandit(arms, self.gama)
            self.possible_plays = possible_plays

        return self.bandit.collect()

    def best_play(self) -> tuple:
        i = np.argmax(self.bandit.average_rewards)
        return self.possible_plays[i]
