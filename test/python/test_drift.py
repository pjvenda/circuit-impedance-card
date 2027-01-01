import re
import unittest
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
