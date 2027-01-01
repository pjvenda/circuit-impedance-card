"""Comparing voltage sensors while little current flows, in a made-up house."""

import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from alone import load  # noqa: E402

installation, calibration = load("installation"), load("calibration")
Limits = calibration.Limits
DAY = 86400


def home(trusted=("main",), kitchen=True, offset=None, more=()):
    def volts(name, **sensors):
        mark = {"voltage_trusted": True} if name in trusted else {}
        return {"voltage": f"sensor.{name}_v", **mark, **sensors}
    return installation.read({"format": 2, "board": "Main", "id": "main", "sensors": volts("main"), "connected": [
        {"grid": "Grid"},
        {"circuit": "Kitchen", "id": "kitchen", "sensors": {"power": "sensor.kitchen_p"} if kitchen else None,
         "connected": [{"plug": "Plug", "id": "plug", "sensors": volts(
             "plug", power="sensor.plug_p", **({"voltage_offset": offset} if offset is not None else {}))}]},
        {"board": "Shed", "id": "shed", "sensors": volts("shed", power="sensor.shed_p"), "connected": [
            {"circuit": "Tools", "id": "tools", "sensors": {"current": "sensor.tools_a"}, "connected": [
                {"appliance": "Saw", "id": "saw", "sensors": volts("saw")}]}]},
        *more,
    ]})


def found(house, periods, limits=Limits()):
    return {r.item: r for r in calibration.results(house, periods, limits)}


def periods(difference, count=30, every=3 * 3600, amps=0.1):
    return [[n * every, difference + 0.05 * (n % 3 - 1), amps] for n in range(count)]


class Pairs(unittest.TestCase):
    def test_outwards_from_the_trusted_one(self):
        pairs = calibration.pairs(home())
        self.assertEqual({id: p.other for id, p in pairs.items()}, {"plug": "main", "shed": "main", "saw": "shed"})
        self.assertEqual([m.entity for m in pairs["plug"].meters], ["sensor.kitchen_p"])
        self.assertEqual([m.entity for m in pairs["saw"].meters], ["sensor.tools_a"])
        pairs = calibration.pairs(home(("saw",)))
        self.assertEqual({id: p.other for id, p in pairs.items()}, {"plug": "main", "main": "shed", "shed": "saw"})
        # All of the current on the way counts, in both directions
        self.assertEqual([m.entity for m in pairs["main"].meters], ["sensor.shed_p"])

    def test_trusted_ones_are_compared_with_each_other(self):
        pairs = calibration.pairs(home(("main", "saw")))
        self.assertEqual(pairs["saw"].other, "main")  # Although the shed is between them
        self.assertEqual([m.entity for m in pairs["saw"].meters], ["sensor.tools_a", "sensor.shed_p"])
        self.assertEqual(pairs["shed"].other, "main")

    def test_every_load_on_the_way_has_to_be_seen(self):
        self.assertIn("cable to Kitchen", calibration.pairs(home(kitchen=False))["plug"])
        only = {"circuit": "Water", "single_load": True, "connected": [{"appliance": "Heater", "id": "heater",
                "sensors": {"power": "sensor.h_p", "voltage": "sensor.h_v"}}]}
        self.assertEqual(calibration.pairs(home(more=[only]))["heater"].meters[0].entity, "sensor.h_p")
        solar = {"circuit": "Loft", "sensors": {"power": "sensor.loft"}, "connected": [
            {"plug": "P", "id": "p", "sensors": {"voltage": "sensor.p_v"}}, {"solar": "Panels"}]}
        self.assertIn("cable to Loft", calibration.pairs(home(more=[solar]))["p"])  # It could cancel a load out

    def test_two_places_on_one_circuit(self):
        two = {"circuit": "C", "connected": [{"plug": n, "id": n, "sensors": {
            "voltage": f"sensor.{n}_v", "power": f"sensor.{n}_p", **({"voltage_trusted": True} if n == "a" else {})}}
            for n in ("a", "b")]}
        self.assertIn("cable to C", calibration.pairs(home((), more=[two]))["b"])

    def test_the_same_sensor_twice(self):
        again = {"board": "Again", "id": "again", "sensors": {"voltage": "sensor.main_v", "power": "sensor.a"}}
        self.assertIn("same sensor as Main", calibration.pairs(home(more=[again]))["again"])
        self.assertEqual(calibration.pairs(None), {})


class Periods(unittest.TestCase):
    def idle(self, hours, load=lambda t: 0.05, offset=-1.8, coarse=0.1, silent=False, guard=30.0, **options):
        """The far sensor is off, and the cable has 0.5 ohm."""
        meter = calibration.Meter("sensor.p", True)
        follower = calibration.Idle(calibration.Pair("a", "b", "v", "w", (meter,), guard=guard), **options)
        rng = random.Random(2)
        for time in range(0, hours * 3600, 10):
            supply, amps = 240 + rng.uniform(-3, 3), load(time)
            read = lambda volts: round((volts + rng.gauss(0, 0.2)) / coarse) * coarse
            follower.add(0, time, amps * 230)
            follower.add(calibration.THERE, time, read(supply))
            if not silent or time == 0:
                follower.add(calibration.HERE, time, read(supply - 0.5 * amps + offset))
            follower.advance(time)
        return follower.periods

    def test_one_an_hour(self):
        for coarse in (0.1, 1.0):
            kept = self.idle(6, coarse=coarse)
            self.assertEqual(len(kept), 6)
            for _, difference, amps in kept:
                self.assertAlmostEqual(difference, 1.8, delta=0.6 if coarse == 1 else 0.3)
                self.assertAlmostEqual(amps, 0.05)

    def test_not_with_a_load(self):
        self.assertEqual(len(self.idle(3, load=lambda t: 0.5)), 0)
        self.assertEqual(len(self.idle(3, load=lambda t: 0.5, idle_amps=0.6)), 3)
        # On for 1 minute in every 6, so there are never 5 quiet ones with the time allowed for late readings
        self.assertEqual(len(self.idle(3, load=lambda t: 5 if t % 360 < 60 else 0)), 0)
        # Nothing of the load is in a period that follows it
        for _, difference, _ in self.idle(12, load=lambda t: 10 if t % 3600 < 1800 else 0):
            self.assertAlmostEqual(difference, 1.8, delta=0.3)

    def test_not_with_a_sensor_that_says_nothing(self):
        self.assertEqual(len(self.idle(3, silent=True)), 0)

    def test_not_without_a_reading_or_the_grid(self):
        pair = calibration.Pair("a", "b", "v", "w", (calibration.Meter("sensor.a", False),), "binary_sensor.grid")
        for missing in (0, calibration.HERE, calibration.GRID_ON, None):
            follower = calibration.Idle(pair)
            for time in range(0, 1000, 10):
                for signal, value in ((0, 0.0), (calibration.HERE, 239.0), (calibration.THERE, 240.0),
                                      (calibration.GRID_ON, 1.0)):
                    gone = signal == missing and time % 200 == 100
                    follower.add(signal, time, (0.0 if signal == calibration.GRID_ON else None) if gone else value)
                follower.advance(time)
            self.assertEqual(len(follower.periods), missing is None, missing)


class Suggestion(unittest.TestCase):
    def test_the_whole_correction(self):
        plug = found(home(), {"plug": periods(1.8)})["plug"]
        self.assertEqual(plug.correction, 1.8)
        self.assertRegex(plug.text, r"^Reads 1.8 V low against Main, from 24 idle periods on \d days$")
        plug = found(home(offset=1.2), {"plug": periods(1.8)})["plug"]
        self.assertEqual(plug.correction, 1.8)
        self.assertIn("Reads 0.6 V low against Main, with its correction of +1.2 V", plug.text)
        self.assertEqual(found(home(offset=1.2), {"plug": periods(0)})["plug"].correction, 0)

    def test_not_if_it_agrees_or_is_too_far(self):
        for offset, difference, said in ((None, 0.2, "Agrees"), (1.8, 1.7, "Agrees"), (None, 7, "Too far apart"),
                                         (None, -7, "7.0 V high")):
            result = found(home(offset=offset), {"plug": periods(difference)})["plug"]
            self.assertIsNone(result.correction)
            self.assertIn(said, result.text)
        self.assertEqual(found(home(), {"plug": periods(7)}, Limits(correction_max=8))["plug"].correction, 7)
        self.assertEqual(found(home(), {"plug": periods(0.2)}, Limits(correction_min=0.1))["plug"].correction, 0.2)

    def test_enough_periods_from_enough_days(self):
        for given in (periods(1.8, count=23), periods(1.8, count=30, every=3600), periods(1.8, amps=0.3)):
            result = found(home(), {"plug": given})["plug"]
            self.assertIsNone(result.correction)
            self.assertIn("Comparing with Main", result.text)
        self.assertEqual(found(home(), {"plug": periods(1.8, count=100, every=3600)})["plug"].correction, 1.8)
        self.assertEqual(found(home(), {"plug": periods(1.8, count=5, every=3600)}, Limits(idle_periods=5))["plug"].correction, 1.8)
        self.assertEqual(found(home(), {"plug": periods(1.8, amps=0.3)}, Limits(idle_amps=0.5))["plug"].correction, 1.8)

    def test_a_sensor_that_drifts(self):
        moved = periods(1.8, count=12) + [[t + 2 * DAY, d, a] for t, d, a in periods(3.0, count=12)]
        result = found(home(), {"plug": moved})["plug"]
        self.assertIsNone(result.correction)
        self.assertIn("Not steady", result.text)
        later = periods(1.8) + [[t + 9 * DAY, d, a] for t, d, a in periods(3.0)]
        self.assertEqual(found(home(offset=1.8), {"plug": later})["plug"].correction, 3.0)

    def test_the_nearer_one_comes_first(self):
        both = {"shed": periods(1.0), "saw": periods(0.5)}
        result = found(home(), both)
        self.assertEqual((result["shed"].correction, result["saw"].correction), (1.0, None))
        self.assertIn("Shed has to agree or be corrected first", result["saw"].text)
        house = home()
        shed = house.item("shed")
        house = installation.Installation(tuple(
            calibration.Item(**{**vars(i), "sensors": {**i.sensors, "voltage_offset": 1.0}}) if i is shed else i
            for i in house.items))
        # Its own correction is then against the corrected one
        self.assertEqual(found(house, both)["saw"].correction, 1.5)

    def test_only_against_a_trusted_one(self):
        result = found(home(trusted=()), {"plug": periods(1.8)})
        self.assertIsNone(result["plug"].correction)
        self.assertIn("No sensor is marked as trusted", result["plug"].text)
        self.assertIn("compared with it", result["main"].text)

    def test_trusted_ones_that_disagree(self):
        house = home(("main", "saw"))
        result = found(house, {"saw": periods(1.0), "plug": periods(1.8)})
        self.assertIsNone(result["plug"].correction)
        self.assertIn("trusted sensors disagree: Saw and Main", result["plug"].text)
        self.assertEqual(found(house, {"saw": periods(0.1), "plug": periods(1.8)})["plug"].correction, 1.8)


if __name__ == "__main__":
    unittest.main()
