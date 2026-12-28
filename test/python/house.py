"""A made-up house with known resistances, for testing the estimator."""

import random
from bisect import bisect_right


class Trace:
    """A value that changes at given times."""

    def __init__(self, start=0.0):
        self.times, self.values = [float("-inf")], [start]

    def set(self, time, value):
        self.times.append(time)
        self.values.append(value)

    def __call__(self, time):
        return self.values[bisect_right(self.times, time) - 1]


def switching(rng, count, low, high, gap=120.0, start=100.0):
    """A load that switches on and off, with a different size each time."""
    trace, time = Trace(), start
    for i in range(count):
        trace.set(time, 0.0 if i % 2 else rng.uniform(low, high))
        time += gap + rng.uniform(0, 20)
    return trace, time


def wander(rng, end, sigma=0.3, every=60.0):
    """Supply voltage moving with the neighbours' loads."""
    trace, time = Trace(240.0), 0.0
    while time < end:
        trace.set(time, 240 + rng.gauss(0, sigma))
        time += rng.expovariate(1 / every)
    return trace


def sample(rng, value, end, *, period=2.0, delay=0.0, resolution=0.1, noise=0.0, on_change=False):
    """What a meter reports: polled, late, rounded, and maybe only on change."""
    readings, last, time = [], None, rng.uniform(0, period)
    while time < end:
        actual = value(time)
        if actual is not None:
            actual = round((actual + rng.gauss(0, noise)) / resolution) * resolution
        if not on_change or actual != last:
            readings.append((time + delay, actual))
        last = actual
        time += period
    return readings


def feed(estimator, **signals):
    merged = [(t, name, v) for name, readings in signals.items() for t, v in readings]
    for time, name, value in sorted(merged, key=lambda r: r[0]):
        estimator.add(name, time, value)
    if merged:
        estimator.advance(max(r[0] for r in merged) + 60)
    return estimator.estimate()


def rng(seed=1):
    return random.Random(seed)
