import numpy as np
import matplotlib.pyplot as plt
import time
import src.mab.arms as arms
import random

np.random.seed(time.time_ns() % (2**32-1))
def select_arm_epsilon_greedy(empirical_means, epsilon):
    k = len(empirical_means)
    probabilities = np.array([epsilon/k]*k)
    i = np.argmax(empirical_means)
    probabilities[i] += 1 - epsilon
    return np.random.choice(len(empirical_means), p=probabilities)

def select_arm_uniformly(empirical_means):
    return random.randint(0, len(empirical_means) - 1)

if __name__ == '__main__':
    arm1 = arms.UniformArm(mean=2)
    arm2 = arms.UniformArm(mean=3)
    arm3 = arms.UniformArm(mean=7)
    mi_star=7
    # arm2 = arms.GaussianArm(mean=0.58, variance=0.2)
    # arm3 = arms.GaussianArm(mean=0.46, variance=0.3)

    arms = [arm1, arm2, arm3]
    epsilon = 0.1
    T = 100 # number of turns
    N = 100 # number of experiments

    rounds_results = []
    x_axis = 1

    for ne in range(N):
        empirical_means = [0, 0, 0]
        plays = [0, 0, 0] # number of times each arm was played
        total_reward = 0

        for t in range(1, T+1):
            # i = select_arm_epsilon_greedy(empirical_means, epsilon)
            i = select_arm_uniformly(empirical_means)
            reward = arms[i].pull()
            plays[i] += 1
            n = plays[i]
            empirical_means[i] = (empirical_means[i]*(n-1) + reward)/n
            total_reward += reward

            if t % x_axis == 0 or t == T:

                r = 0
                for i in range(len(arms)):
                    r += arms[i].mean * plays[i]

                if ne == 0:
                    rounds_results.append({
                        # 'total_reward': total_reward,
                        # 'empirical_means': [m for m in empirical_means],
                        # 'plays': [p for p in plays],
                        'regret': (t*mi_star - r),
                        't': t
                    })
                else:
                    previous_regret = rounds_results[t // x_axis - 1]['regret']
                    rounds_results[t // x_axis - 1]['regret'] = \
                        (previous_regret * ne + (t*mi_star - r)) / (ne + 1)

    # plot regrets per turn
    # plot percentage of optimal arm plays
    # plt.subplot(121)
    plt.plot([r['regret'] for r in rounds_results])
    plt.xlabel('turns')
    plt.legend('regret')

    """ plt.subplot(122)
    v = [r['plays'][1]*100/r['t'] for r in rounds_results]
    plt.plot(v)
    plt.xlabel('turns')
    plt.legend('optimal arm plays (%)') """

    print(f'emprical means: {empirical_means}')
    print(f'plays: {plays}')
    plt.savefig(f'results_{time.time_ns()}.png')

    print(sum([arm2.pull() for _ in range(100_000)]) / 100_000)