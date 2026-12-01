import numpy as np
from math import log, e, sqrt

ln = lambda x: log(x, e)

# UCB1 exploration weight, hardcoded (~sqrt(2)). Not a tunable — the same value
# is baked into the C side (policies.h MAB_UCB1_C).
UCB1_C = 1.41421356237

def epsilon_greedy(arms: list, average_rewards: list, visits: list, epsilon = 0.1):
    p  = epsilon / len(arms) # probability of choice of all arms
    ps = [] # probability opf choice of each arm
    biggest_reward = -1
    idx = None # index of the arm with biggest estimated average reward

    for i in range(len(arms)):
        # ensures each arm will be played at least once
        if visits[i] == 0:
            return arms[i]

        ps.append(p)

        if average_rewards[i] >= biggest_reward:
            biggest_reward = average_rewards[i]
            idx = i

    try:
        ps[idx] += 1 - epsilon
    except Exception as e:
        raise e

    return np.random.choice(arms, p=ps)

def ucb1(v: float, n: int, N: int) -> float:
    """
    v: estimated average arm reward
    n: number of arm visits
    N: total number of parent's plays
    (exploration weight is the hardcoded module constant UCB1_C)
    """
    if (n == 0):
        return 0

    return v + UCB1_C * sqrt(ln(N) / n)

def ucb1_select(arms: list, v: float, n: int, N: int):
    """
    arms: arms list
    v: estimated average reward of each arm
    n: number of visits of each arm
    N: total number of parent's plays
    (exploration weight is the hardcoded module constant UCB1_C)
    """

    biggest_ucb = -1
    idx = None # index of the arm with biggest ucb

    for i in range(len(arms)):
        # ensures each arm will be played at least once
        if n[i] == 0:
            return arms[i]

        p = ucb1(v[i], n[i], N)

        if p > biggest_ucb:
            biggest_ucb = p
            idx = i

    return arms[idx]
