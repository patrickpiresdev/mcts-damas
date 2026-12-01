import numpy as np
import time

class UniformArm:
    def __init__(self, mean):
        self.generator = np.random.default_rng(seed=time.time_ns() % (2**32-1))
        self.mean = mean

    def pull(self):
        return self.generator.random() * 2 * self.mean


class GaussianArm:
    def __init__(self, mean, variance):
        self.desired_mean = mean
        self.variance = variance
        self.mean = mean

    def pull(self):
        r = np.random.normal(self.desired_mean, self.variance)
        if r < 0 or r > 1:
            return 0
        return r