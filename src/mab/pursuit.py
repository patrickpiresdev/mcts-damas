import time
import src.mab.arms as arms
import numpy as np
import matplotlib.pyplot as plt

np.random.seed(time.time_ns() % (2**32-1))

beta = 0.7
def select_arm_pursuit(probabilities, empirical_means):
    # find the arm with the highest empirical mean
    new_probabilities = probabilities + beta*(0 - probabilities)
    i = np.argmax(empirical_means)
    new_probabilities[i] = probabilities[i] + beta*(1 - probabilities[i])
    probabilities = new_probabilities
    return np.random.choice(len(empirical_means), p=probabilities)

if __name__ == '__main__':
    arm1 = arms.RegularArm()
    arm2 = arms.GaussianArm(mean=0.58, variance=0.2)
    arm3 = arms.GaussianArm(mean=0.46, variance=0.3)

    arms = [arm1, arm2, arm3]
    epsilon = 0.1
    T = 10_000 # number of turns

    rounds_results = []
    x_axis = 100

    empirical_means = [0, 0, 0]
    plays = [0, 0, 0] # number of times each arm was played
    total_reward = 0
    k = len(arms)
    probabilities = np.array([1/k]*k) # probability of selecting each arm

    for t in range(1, T+1):
        i = select_arm_pursuit(probabilities, empirical_means)
        reward = arms[i].pull()
        plays[i] += 1
        n = plays[i]
        empirical_means[i] = (empirical_means[i]*(n-1) + reward)/n
        total_reward += reward
        if t % x_axis == 0 or t == T:
            rounds_results.append({
                'total_reward': total_reward,
                'empirical_means': [m for m in empirical_means],
                'plays': [p for p in plays],
                'regret': (t*arm2.real_mean - total_reward) * 100 / (t*arm2.real_mean),
                't': t
            })

    # plot regrets per turn
    # plot percentage of optimal arm plays
    plt.subplot(121)
    plt.plot([r['regret'] for r in rounds_results])
    plt.xlabel('turns')
    plt.legend('regret')

    plt.subplot(122)
    v = [r['plays'][1]*100/r['t'] for r in rounds_results]
    plt.plot(v)
    plt.xlabel('turns')
    plt.legend('optimal arm plays (%)')

    print(f'emprical means: {empirical_means}')
    print(f'plays: {plays}')
    plt.savefig(f'results_{time.time_ns()}.png')

    print(sum([arm2.pull() for _ in range(100_000)]) / 100_000)