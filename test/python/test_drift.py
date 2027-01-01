import re
import unittest
from math import pi, sin
from pathlib import Path

from alone import load
from house import rng

drift, estimator = load("drift"), load("estimator")
ROOT = Path(__file__).parents[2]
DAY = drift.DAY
State = drift.LearningState


def steps(days, each_day=8, ohms=lambda day: 0.37, seed=1, start=0.0):
    random = rng(seed)
    found = []
    for n in range(int(days * each_day)):
        day = n / each_day
        amps = random.uniform(2, 13)
        found.append(estimator.Step(start + day * DAY, 0.0, amps, amps * ohms(day) + random.gauss(0, 0.1)))
    return found


def learn(found, now, days=28, since=None, is_ok=True):
    return drift.learn(found, since, now * DAY, days, is_ok)


def estimate(found):
    middle, error = estimator.summary(found[-50:])
    return estimator.Estimate(middle, error, None, False, False, False, len(found), found[-1].time, {})


def baseline(found, days=28):
    middle, error = estimator.summary(found)
    return drift.Baseline(middle, error, len(found), found[0].time, found[-1].time, days, 0.0, 30, 2)


class Learning(unittest.TestCase):
    def test_waits_for_the_whole_period(self):
        found = steps(28)
        self.assertEqual((learn(found, 27.9).state, learn(found, 27.9).day), (State.LEARNING, 28))
        ready = learn(found, 28)
        self.assertEqual(ready.state, State.READY)
        self.assertAlmostEqual(ready.resistance, 0.37, delta=0.01)
        self.assertEqual((ready.steps, ready.first), (224, 0.0))

    def test_waits_for_enough_steps(self):
        found = steps(28, each_day=1)
        self.assertEqual(learn(found, 40).state, State.LEARNING)
        self.assertEqual(learn([], 40).day, 1)

    def test_not_while_the_estimate_has_a_problem(self):
        self.assertEqual(learn(steps(28), 28, is_ok=False).state, State.NOT_OK)

    def test_not_if_something_changed_meanwhile(self):
        found = steps(28, ohms=lambda day: 0.37 if day < 14 else 0.47)
        self.assertEqual(learn(found, 28).state, State.UNSTEADY)
        # After learning again, the earlier steps do not count
        again = learn(found + steps(3, each_day=20, ohms=lambda day: 0.47, start=28 * DAY), 31, 3, since=28 * DAY)
        self.assertEqual((again.state, again.steps), (State.READY, 60))
        self.assertAlmostEqual(again.resistance, 0.47, delta=0.02)

    def test_every_build_learns_for_four_weeks(self):
        self.assertEqual(drift.DEFAULT_LEARNING_DAYS, 28)
        card = (ROOT / "src/resistance.ts").read_text()
        self.assertEqual(re.search(r"USUAL_DAYS = (\d+)", card)[1], "28")


class Change(unittest.TestCase):
    def compare(self, ohms, now=60.0, last=60):
        before = steps(28)
        after = steps(8, ohms=lambda day: ohms, seed=2, start=(last - 8) * DAY)
        return drift.change(baseline(before), estimate(before + after), after[-50:], now * DAY)

    def test_size_and_margin(self):
        found = self.compare(0.47)
        self.assertAlmostEqual(found.share, 0.27, delta=0.03)
        self.assertGreater(found.share, found.margin)
        same = self.compare(0.37)
        self.assertLess(abs(same.share), same.margin)
        self.assertLess(self.compare(0.30).share, -0.1)

    def test_unknown_without_a_baseline_result_or_recent_steps(self):
        found = steps(28)
        none = estimator.Estimate(None, None, None, False, False, True, 0, None, {})
        self.assertIsNone(drift.change(None, estimate(found), found[-50:], 28 * DAY))
        self.assertIsNone(drift.change(baseline(found), none, found[-50:], 28 * DAY))
        self.assertIsNone(self.compare(0.37, now=100))


class Warning(unittest.TestCase):
    """Made-up seasons, daily scatter and warming by the load, checked after every step."""

    def follow(self, seed, rise=0.0, until=365, days=28):
        """Yields the day after the baseline, and the watch, for each step."""
        random = rng(seed)
        phase = random.uniform(0, 365)
        found, base, seen = [], None, drift.Watch()
        for n in range((days + until) * 8):
            day = n / 8
            warmer = 10 * sin(2 * pi * (day + phase) / 365) + random.gauss(0, 3) + random.uniform(0, 10)
            ohms = (0.37 + (rise if day >= days + 30 else 0)) * (1 + 0.004 * warmer)
            amps = random.uniform(2, 13)
            found.append(estimator.Step(day * DAY, 0.0, amps, amps * ohms + random.gauss(0, 0.2)))
            if day >= days:
                base = base or baseline(found, days)
                change = drift.change(base, estimate(found), found[-50:], day * DAY)
                seen = drift.watch(seen, change, found[-50:], day * DAY, days)
                yield day - days, seen

    def test_a_year_of_seasons_gives_none(self):
        for seed in range(6):
            self.assertFalse(any(seen.is_high for _, seen in self.follow(seed)), seed)

    def test_finds_a_clear_rise_within_two_weeks(self):
        for seed in range(6):
            day = next(day for day, seen in self.follow(seed, rise=0.10, until=90) if seen.is_high)
            self.assertTrue(30 < day < 44, (seed, day))

    def watch(self, shares, before=None, days=10, steps=True):
        """One change for each half day. A learning period of 10 days makes it last 1 day."""
        seen, result = before or drift.Watch(), []
        for n, share in enumerate(shares):
            now = n * DAY / 2
            latest = [estimator.Step(now - i * 600, 0, 5, 1) for i in range(50)] if steps else []
            seen = drift.watch(seen, None if share is None else drift.Change(share, 0.03), latest, now, days)
            result.append(seen.is_high)
        return result

    def test_has_to_last_and_does_not_flicker(self):
        # Above 12% and the margin, for a day
        self.assertEqual(self.watch([0.14] * 9), [False] * 9)
        self.assertEqual(self.watch([0.16, 0.16, 0.16]), [False, False, True])
        self.assertEqual(self.watch([0.16, 0.16, 0.14, 0.16, 0.16]), [False] * 5)
        high = drift.Watch(True, 0.0)
        self.assertEqual(self.watch([0.14, 0.13, 0.11, 0.13, 0.11, 0.11], high), [True] * 6)
        self.assertEqual(self.watch([0.11, 0.11, 0.11], high), [True, True, False])
        self.assertEqual(self.watch([-0.3] * 9), [False] * 9)

    def test_needs_new_steps(self):
        self.assertEqual(self.watch([0.3] * 9, steps=False), [False] * 9)

    def test_keeps_what_it_knew_while_the_change_is_unknown(self):
        self.assertEqual(self.watch([None] * 9, drift.Watch(True, 0.0)), [True] * 9)
        self.assertEqual(self.watch([0.16, None, 0.16]), [False, False, True])

    def test_allows_for_30_degrees(self):
        self.assertAlmostEqual(drift.ALLOWANCE, 30 * 0.004)


class Keeping(unittest.TestCase):
    """Each day stays represented while there are more steps than are kept."""

    def keep(self, since):
        run = estimator.Estimator(estimator.Settings())
        run.keep_days_since = since
        found = steps(28, each_day=100)
        for step in found:
            run._keep(step)
        return run, found

    def test_all_days_while_learning(self):
        run, found = self.keep(0.0)
        days = [int(step.time // DAY) for step in run.steps]
        self.assertEqual((len(days), run.steps[0], set(days)), (1000, found[0], set(range(28))))
        self.assertGreater(min(days.count(day) for day in range(27)), 20)
        self.assertEqual(run.latest, found[-50:])  # The estimate uses the same steps as ever
        times = [step.time for step in run.steps]
        self.assertEqual(times, sorted(times))

    def test_the_latest_otherwise(self):
        run, found = self.keep(None)
        self.assertEqual(list(run.steps), found[-1000:])

    def test_steps_from_before_go_first(self):
        run, found = self.keep(25 * DAY)
        self.assertEqual(list(run.steps), found[-1000:])


if __name__ == "__main__":
    unittest.main()
