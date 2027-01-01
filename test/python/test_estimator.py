import json
import sys
import unittest
from pathlib import Path
from statistics import median

ROOT = Path(__file__).parents[2]
# Loaded on its own, so that it cannot come to depend on Home Assistant
sys.path[:0] = [str(ROOT / "custom_components/circuit_impedance"), str(Path(__file__).parent)]

from estimator import Estimator, Reject, Settings, Step, highest_group  # noqa: E402
from house import Trace, feed, rng, sample, switching, wander  # noqa: E402

SUPPLY, CIRCUIT = 0.10, 0.37


def circuit(seed=1, count=60, r=lambda t: CIRCUIT, offset=0.0, other=None, load=None,
            volts=None, amps=None, settings=None, **options):
    """A plug on a circuit. `other` is a load halfway along the same cable."""
    random = rng(seed)
    if load is None:
        load, end = switching(random, count, 2.5, 13)
    else:
        load, end = load
    other = other or Trace()
    supply = wander(random, end)
    incomer = lambda t: supply(t) - SUPPLY * (load(t) + other(t))
    plug = lambda t: incomer(t) - r(t) * (load(t) + other(t) / 2) + offset
    volts, amps = volts or {}, amps or {}
    signals = {
        "current": sample(random, load, end, **{"resolution": 0.01, **amps}),
        "voltage": sample(random, plug, end, **volts),
        "upstream": sample(random, incomer, end, **volts),
    }
    if options.get("breaker"):
        signals["breaker"] = sample(random, lambda t: load(t) + other(t), end, resolution=0.01)
    estimator = Estimator(settings, upstream=True, **options)
    return estimator, feed(estimator, **signals)


class Noise(unittest.TestCase):
    """What the voltage sensors show while nothing changes."""

    def quiet(self, noise=0.3, hours=60, load=lambda t: 1.0, **settings):
        random = rng(4)
        estimator = Estimator(Settings(guard=5, **settings), upstream=True)
        for time in range(0, hours * 3600, 10):
            supply = 240 + random.uniform(-0.5, 0.5)
            estimator.add("current", time, load(time))
            estimator.add("upstream", time, round(supply + random.gauss(0, noise), 1))
            estimator.add("voltage", time, round(supply - 2 - CIRCUIT * load(time) + random.gauss(0, noise), 1))
        return estimator

    def test_measured_once_an_hour(self):
        error, count = self.quiet().noise
        self.assertGreaterEqual(count, 58)
        self.assertLessEqual(count, 60)
        # The median of 3 readings, before and after, from two sensors
        self.assertAlmostEqual(error, 0.3 * 0.67 * 2, delta=0.08)
        self.assertEqual(self.quiet(hours=40).noise[0], None)

    def test_not_while_loads_switch(self):
        self.assertEqual(self.quiet(hours=10, load=lambda t: 5.0 if t % 120 < 60 else 1.0).noise[1], 0)
        self.assertEqual(self.quiet(hours=10, load=lambda t: 1 + t / 3600 * 15).noise[1], 0)

    def test_it_is_stored_and_replaces_what_is_assumed(self):
        noisy, calm = self.quiet(noise=0.5), self.quiet(noise=0.01)
        again = Estimator(noisy.settings, upstream=True)
        again.restore(json.loads(json.dumps(noisy.dump())))
        self.assertEqual(again.noise, noisy.noise)
        self.assertEqual(again._drop_error(), noisy.noise[0])
        self.assertLess(calm.noise[0], 0.1)
        self.assertGreater(calm._drop_error(), 0.2)  # Never less than is assumed
        old = noisy.dump()
        del old["noise"]  # As stored before 0.0.5
        again.restore(old)
        self.assertEqual(again.noise, (None, 0))


class WholeCircuit(unittest.TestCase):
    """The circuit's meter shows that a load switched, but not where."""

    SETTINGS = Settings(at_least=True, min_steps=50, use_steps=200)

    def probe(self, places, offset=0.0, sign=1, noise=0.15, coarse=0.1, count=150):
        """A radial. The probe is at 0.6 of it, and loads switch at these places."""
        random, estimator = rng(3), Estimator(self.SETTINGS, upstream=True)
        rounded = lambda volts: round(volts / coarse) * coarse
        steps = []
        for n in range(count):
            amps, supply = random.uniform(3, 13) * (-1) ** n, 240 + random.uniform(-3, 3)
            drop = amps * CIRCUIT * min(random.choice(places), 0.6)
            read = lambda volts: rounded(volts + random.gauss(0, noise))
            there = read(supply + offset) - read(supply + offset - drop)
            steps.append([float(n * 100), max(-amps, 0), max(amps, 0), sign * (there - read(supply) + read(supply))])
        estimator.restore({"steps": steps, "accepted": count, "rejected": {},
                           "resolution": {"voltage": coarse, "upstream": coarse}})
        for name in ("current", "voltage", "upstream"):
            estimator.add(name, 1e6, 230.0)
        return estimator.estimate()

    def test_loads_before_the_probe_do_not_pull_it_down(self):
        for coarse in (0.1, 1.0):
            found = self.probe((0.2, 0.4, 0.6, 0.8, 1.0), coarse=coarse)
            self.assertAlmostEqual(found.resistance, 0.6 * CIRCUIT, delta=0.1 * 0.6 * CIRCUIT)
            self.assertIsNone(found.proportional)
            self.assertLess(found.agreeing, found.compared)

    def test_it_is_too_low_and_never_high_without_loads_beyond(self):
        found = self.probe((0.2, 0.4))
        self.assertLess(found.resistance, 0.45 * CIRCUIT)
        self.assertGreater(found.resistance, 0.3 * CIRCUIT)

    def test_only_changes_of_a_probe_count(self):
        """A probe that reads low or high gives the same result."""
        true = self.probe((0.2, 0.6)).resistance
        for offset in (-7.0, 4.0):
            self.assertAlmostEqual(self.probe((0.2, 0.6), offset=offset).resistance, true, places=3)

    def test_a_few_high_steps_are_noise(self):
        steps = [Step(n, 0, 10, 2.0 + 0.1 * (n % 3)) for n in range(40)]
        high = [Step(n, 0, 10, 6.0) for n in range(9)]
        self.assertAlmostEqual(highest_group(steps + high, 0.3).resistance, 0.21, delta=0.01)
        self.assertAlmostEqual(highest_group(steps + high + high[:1], 0.3).resistance, 0.6, delta=0.01)
        self.assertIsNone(highest_group(high, 0.3))

    def test_no_result_to_rely_on(self):
        self.assertIsNone(self.probe((0.6,), count=49).resistance)
        found = self.probe((0.6,), sign=-1)
        self.assertEqual((found.resistance, found.reversed), (None, True))
        # Too small for readings in whole volts
        self.assertIsNone(self.probe((0.1,), coarse=1.0).resistance)


class Circuit(unittest.TestCase):
    def test_finds_the_resistance(self):
        _, result = circuit()
        self.assertAlmostEqual(result.resistance, CIRCUIT, delta=0.01)
        self.assertTrue(result.proportional)
        self.assertEqual(result.steps, 60)

    def test_coarse_voltage(self):
        _, result = circuit(count=100, volts={"resolution": 1.0})
        self.assertAlmostEqual(result.resistance, CIRCUIT, delta=0.03)

    def test_noisy_readings(self):
        _, result = circuit(volts={"noise": 0.3}, amps={"noise": 0.05})
        self.assertAlmostEqual(result.resistance, CIRCUIT, delta=0.02)

    def test_probe_offset_cancels_out(self):
        self.assertAlmostEqual(circuit(offset=-3)[1].resistance, circuit()[1].resistance, places=6)

    def test_late_voltage(self):
        _, result = circuit(volts={"delay": 4.0})
        self.assertAlmostEqual(result.resistance, CIRCUIT, delta=0.02)

    def test_slow_separate_polling(self):
        _, result = circuit(volts={"period": 15.0}, amps={"period": 10.0})
        self.assertAlmostEqual(result.resistance, CIRCUIT, delta=0.03)

    def test_polling_too_slow_to_pair_is_reported(self):
        _, result = circuit(volts={"period": 300.0})
        self.assertIsNone(result.resistance)
        self.assertGreater(result.rejected[Reject.NOT_ALIGNED], 30)

    def test_voltage_reported_only_on_change(self):
        _, result = circuit(volts={"on_change": True}, settings=Settings(report_within=5))
        self.assertAlmostEqual(result.resistance, CIRCUIT, delta=0.01)
        self.assertEqual(result.steps, 60)

    def test_frozen_voltage_sensor(self):
        # The upstream sensor stops reporting half way through
        random = rng(8)
        load, end = switching(random, 100, 4, 13)
        upstream = lambda t: 240 - SUPPLY * load(t)
        signals = {
            "current": sample(random, load, end, resolution=0.01),
            "voltage": sample(random, lambda t: upstream(t) - CIRCUIT * load(t), end),
            "upstream": [r for r in sample(random, upstream, end) if r[0] < end / 2],
        }
        frozen = Estimator(Settings(report_within=5), upstream=True)
        feed(frozen, **signals)
        checked = Estimator(Settings(report_within=5, max_silence=300), upstream=True)
        result = feed(checked, **signals)
        self.assertGreater(median(s.resistance for s in frozen.steps[-20:]), CIRCUIT + 0.05)
        self.assertAlmostEqual(median(s.resistance for s in checked.steps), CIRCUIT, delta=0.01)
        self.assertGreater(result.rejected[Reject.MISSING], 40)
        self.assertTrue(result.missing)
        self.assertIsNone(result.resistance)

    def test_silent_current_sensor_is_missing(self):
        estimator = Estimator(Settings(max_silence=60))
        for t in range(0, 200, 2):
            if t < 100:
                estimator.add("current", t, 5.0)
            estimator.add("voltage", t, 240.0)
        self.assertTrue(estimator.estimate().missing)
        estimator.add("current", 200, 15.0)
        self.assertFalse(estimator.estimate().missing)
        estimator.advance(300)
        self.assertEqual(estimator.estimate().steps, 0)

    def test_a_load_that_was_idle_for_hours(self):
        # Its meter says nothing at 0 A, as some do not write unchanged values
        load = lambda t: 13.0 if t > 20000 and int(t // 100) % 2 else 0.0
        random, end = rng(4), 23000
        incomer = lambda t: 240 - SUPPLY * load(t)
        for quiet in (True, False):
            estimator = Estimator(
                Settings(report_within=5, max_silence=600, quiet_when_idle=quiet), upstream=True)
            feed(
                estimator,
                current=sample(random, load, 20101, on_change=True),
                voltage=sample(random, lambda t: incomer(t) - CIRCUIT * load(t), 20101),
                upstream=sample(random, incomer, 20101),
            )
            # The first step after hours of silence
            self.assertEqual(len(estimator.steps), 1 if quiet else 0)
        estimator = Estimator(Settings(max_silence=600, quiet_when_idle=True))
        estimator.add("current", 0, 0.0)
        estimator.add("voltage", 0, 240.0)
        estimator.advance(700)
        self.assertTrue(estimator.estimate().missing)  # The voltage still has to report

    def test_a_check_meter_may_be_quiet_but_not_unavailable(self):
        estimator = Estimator(
            Settings(max_silence=600, quiet_when_idle=True), upstream=True, breaker=True)
        estimator.add("breaker", 0, 0.0)
        for t in range(0, 7200, 60):
            for name, value in (("current", 0.0), ("voltage", 240.0), ("upstream", 240.0)):
                estimator.add(name, t, value)
        self.assertFalse(estimator.estimate().missing)
        estimator.add("breaker", 7200, None)
        self.assertTrue(estimator.estimate().missing)

    def test_slow_rise(self):
        random = rng(3)
        load = switching(random, 400, 4, 13)
        rising = lambda t: CIRCUIT + 0.10 * t / load[1]
        estimator, result = circuit(load=load, r=rising)
        self.assertGreater(result.resistance, CIRCUIT + 0.08)
        self.assertLess(result.resistance, CIRCUIT + 0.10)
        self.assertEqual(len(estimator.steps), 400)

    def test_power_instead_of_current(self):
        random = rng()
        load, end = switching(random, 60, 2.5, 13)
        incomer = lambda t: 240 - SUPPLY * load(t)
        plug = lambda t: incomer(t) - CIRCUIT * load(t)
        estimator = Estimator(upstream=True, watts=["current"])
        result = feed(
            estimator,
            current=sample(random, lambda t: plug(t) * load(t), end, resolution=1),
            voltage=sample(random, plug, end),
            upstream=sample(random, incomer, end),
        )
        self.assertAlmostEqual(result.resistance, CIRCUIT, delta=0.01)


class OtherLoads(unittest.TestCase):
    def test_load_elsewhere_on_the_circuit_is_ignored(self):
        other, _ = switching(rng(7), 60, 5, 10, gap=97)
        _, result = circuit(count=100, other=other)
        self.assertAlmostEqual(result.resistance, CIRCUIT, delta=0.03)

    def test_loads_switching_together_need_a_breaker_meter(self):
        random = rng(5)
        load = switching(random, 60, 3, 10)
        together = Trace()
        for time, value in zip(load[0].times[1:], load[0].values[1:]):
            together.set(time, value)
        _, without = circuit(load=load, other=together)
        _, checked = circuit(load=load, other=together, breaker=True)
        self.assertGreater(without.resistance, CIRCUIT * 1.3)
        self.assertIsNone(checked.resistance)
        self.assertEqual(checked.rejected[Reject.BREAKER_MISMATCH], 60)

    def test_breaker_meter_accepts_clean_steps(self):
        _, result = circuit(breaker=True)
        self.assertEqual(result.steps, 60)

    def test_disagreement_between_small_and_large_steps_is_flagged(self):
        # A second load of fixed size switches with the plug every time
        load = switching(rng(5), 90, 3, 13)
        fixed = Trace()
        for time, value in zip(load[0].times[1:], load[0].values[1:]):
            fixed.set(time, 8.0 if value else 0.0)
        _, result = circuit(load=load, other=fixed)
        self.assertIs(result.proportional, False)


def incomer(seed=1, count=100, sigma=0.3, low=10, high=40, battery=None, load=None,
            volts=None, supply=None, grid=None, use_sources=True):
    random = rng(seed)
    load, end = load or switching(random, count, low, high)
    supply = supply or wander(random, end, sigma)
    battery = battery or Trace()
    current = lambda t: load(t) - battery(t)
    options = {"sources": ["battery"]} if use_sources else {}
    signals = {
        "current": sample(random, current, end, resolution=0.01),
        "voltage": sample(random, lambda t: supply(t) - SUPPLY * current(t), end, **(volts or {})),
    }
    if use_sources:
        signals["battery"] = sample(random, battery, end, resolution=0.01)
    if grid:
        signals["grid"] = sample(random, grid, end, resolution=1)
        options["grid"] = True
    return feed(Estimator(**options), **signals)


class Incomer(unittest.TestCase):
    def test_finds_the_resistance(self):
        self.assertAlmostEqual(incomer().resistance, SUPPLY, delta=0.01)

    def test_neighbours_step_does_not_move_the_median(self):
        random = rng(2)
        load, end = switching(random, 100, 10, 40)
        supply = Trace(240.0)
        for i, time in enumerate(load.times[1:]):
            if i % 10 == 0:
                supply.set(time + 1, 240 + random.choice([-3, 3]))
        result = incomer(load=(load, end), supply=supply)
        self.assertAlmostEqual(result.resistance, SUPPLY, delta=0.01)

    def test_export_uses_the_same_formula(self):
        battery, end = switching(rng(4), 100, 10, 20)
        result = incomer(load=(Trace(2.0), end), battery=battery)
        self.assertAlmostEqual(result.resistance, SUPPLY, delta=0.015)

    def test_battery_answering_part_way_is_rejected(self):
        load, end = switching(rng(6), 60, 20, 40)
        battery = Trace()
        for time, value in zip(load.times[1:], load.values[1:]):
            battery.set(time + 4, value / 2)
        result = incomer(load=(load, end), battery=battery)
        self.assertEqual(result.steps, 0)
        self.assertEqual(result.rejected[Reject.SOURCE_CHANGED], 60)

    def test_battery_covering_the_load_leaves_no_steps(self):
        load, end = switching(rng(6), 60, 20, 40)
        battery = Trace()
        for time, value in zip(load.times[1:], load.values[1:]):
            battery.set(time + 4, value)
        result = incomer(load=(load, end), battery=battery)
        self.assertIsNone(result.resistance)
        self.assertEqual(result.steps, 0)

    def test_reversed_sign_is_reported(self):
        random = rng(9)
        load, end = switching(random, 60, 10, 40)
        supply = wander(random, end)
        estimator = Estimator()
        result = feed(
            estimator,
            current=sample(random, lambda t: -load(t), end, resolution=0.01),
            voltage=sample(random, lambda t: supply(t) - SUPPLY * load(t), end),
        )
        self.assertTrue(result.reversed)
        self.assertIsNone(result.resistance)
        self.assertFalse(incomer().reversed)

    def test_no_voltage_change_is_too_coarse_not_reversed(self):
        load, end = switching(rng(9), 60, 10, 40)
        result = feed(
            Estimator(), current=sample(rng(), load, end), voltage=sample(rng(), lambda t: 240, end)
        )
        self.assertTrue(result.too_coarse)
        self.assertFalse(result.reversed)

    def test_ramp_is_not_a_step(self):
        ramp = Trace()
        for i in range(60):
            ramp.set(100 + i * 2, i * 0.6)
        result = incomer(load=(ramp, 400), sigma=0)
        self.assertEqual(result.steps, 0)

    def test_grid_off(self):
        result = incomer(grid=Trace(0))
        self.assertEqual(result.steps, 0)
        self.assertEqual(result.rejected[Reject.GRID_OFF], 100)

    def test_noise_does_not_push_small_steps_upwards(self):
        # Steps so small that noise makes some of them negative. Dropping
        # those would give a result well above the true value.
        results = [incomer(seed=s, low=3, high=6, sigma=0.5) for s in range(20)]
        found = [r.resistance for r in results if r.resistance is not None]
        self.assertEqual(len(found), 20)
        self.assertAlmostEqual(sum(found) / len(found), SUPPLY, delta=0.01)

    def test_change_too_small_for_the_meter_is_not_reported(self):
        # About 0.45 V on a meter that shows whole volts
        for seed in range(20):
            with self.subTest(seed=seed):
                result = incomer(seed=seed, low=3, high=6, volts={"resolution": 1.0})
                self.assertIsNone(result.resistance)
                self.assertTrue(result.too_coarse)


class Storing(unittest.TestCase):
    def test_continues_after_a_restart(self):
        estimator, result = circuit()
        restored = Estimator(upstream=True)
        restored.restore(json.loads(json.dumps(estimator.dump())))
        self.assertEqual(restored.steps, estimator.steps)
        self.assertIsNone(restored.estimate().resistance)  # no readings yet
        restored.add("voltage", 1e6, 240.0)
        restored.add("upstream", 1e6, 240.0)
        after = restored.estimate()
        self.assertEqual(after.resistance, result.resistance)
        self.assertEqual((after.steps, after.rejected), (result.steps, result.rejected))

    def test_total_includes_steps_no_longer_kept(self):
        settings = Settings(use_steps=30, keep_steps=40)
        estimator, result = circuit(settings=settings)
        self.assertEqual(len(estimator.steps), 40)
        self.assertEqual(result.steps, 60)


class Gaps(unittest.TestCase):
    def test_unknown_until_there_are_enough_steps(self):
        _, result = circuit(count=19)
        self.assertEqual(result.steps, 19)
        self.assertIsNone(result.resistance)

    def test_missing_or_dead_voltage_makes_the_result_unknown(self):
        for value in (None, float("nan"), 0.0):
            with self.subTest(value=value):
                estimator, result = circuit()
                self.assertIsNotNone(result.resistance)
                estimator.add("upstream", 1e6, value)
                self.assertIsNone(estimator.estimate().resistance)
                estimator.add("upstream", 1e6 + 5, 240.0)
                self.assertIsNotNone(estimator.estimate().resistance)

    def test_dropout_during_a_step(self):
        estimator = Estimator()
        for t in range(0, 200, 2):
            estimator.add("current", t, 10.0 if t >= 100 else 0.0)
            estimator.add("voltage", t, None if t == 110 else 240.0)
        self.assertEqual(estimator.estimate().rejected, {Reject.MISSING: 1})

    def test_small_steps_are_counted(self):
        estimator = Estimator()
        for t in range(0, 200, 2):
            estimator.add("current", t, 1.0 if t >= 100 else 0.0)
            estimator.add("voltage", t, 240.0)
        self.assertEqual(estimator.estimate().rejected, {Reject.TOO_SMALL: 1})

    def test_invalid_use(self):
        estimator = Estimator()
        estimator.add("current", 10, 1.0)
        with self.assertRaises(ValueError):
            estimator.add("current", 9, 1.0)
        with self.assertRaises(ValueError):
            estimator.add("upstream", 11, 240.0)
        with self.assertRaises(ValueError):
            Estimator(watts=["voltage"])
        with self.assertRaises(ValueError):
            Settings(report_within=60)
        with self.assertRaises(ValueError):
            Settings(max_silence=30)


if __name__ == "__main__":
    unittest.main()
