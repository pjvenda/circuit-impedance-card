import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(Path(__file__).parent))

from alone import load  # noqa: E402

installation = load("installation")
inference = load("inference")
Source = inference.Source

# 2.5/1.5 is 7.41 + 12.1 = 19.51 mΩ/m, so 25 m is 0.48775 Ω at 20 °C
RADIAL = 0.35 + 0.48775


def house(*items, grid=None, **top):
    grid = {"grid": "Grid", "ze": 0.35} if grid is None else grid
    return installation.read({"board": "Main", **top, "connected": [grid, *items]})


def one(grid=None, **fields):
    """Findings for a single circuit called C."""
    return inference.infer(house({"circuit": "C", **fields}, grid=grid))["c"]


class Impedance(unittest.TestCase):
    def test_complete_circuit_is_calculated(self):
        text = (ROOT / "test/installations/gateway.yaml").read_text()
        found = inference.infer(installation.read(installation.load_yaml(text)))
        # 3 m and 5 m of 25/16, then 25 m of 2.5/1.5
        cold = 8 * (0.727 + 1.15) / 1000 + 0.48775
        kitchen = found["kitchen_radial"]
        self.assertAlmostEqual(kitchen.zs.value, 0.35 + 1.2 * cold, places=6)
        # Its shape is not entered, whatever its name says
        self.assertIs(kitchen.zs.source, Source.ESTIMATED)
        self.assertEqual(kitchen.tested.value, 0.86)
        self.assertEqual((kitchen.missing, kitchen.inferred), ([], {}))
        ring = found["ground_floor_sockets"]
        self.assertAlmostEqual(ring.r1_r2.value, 60 * 19.51 / 4000, places=6)
        self.assertIs(ring.zs.source, Source.CALCULATED)
        self.assertIsNone(found["freezer_plug"].zs)

    def test_without_ze_the_cables_are_still_shown(self):
        found = one({"grid": "Grid", "earthing": "TT"}, cable="2.5/1.5, 25 m", breaker="B20")
        self.assertIsNone(found.zs)
        self.assertAlmostEqual(found.added.value, 1.2 * 0.48775, places=6)

    def test_earthing_gives_a_marked_ze(self):
        found = one({"grid": "Grid", "earthing": "TN-S"}, cable="radial 2.5/1.5, 25 m")
        self.assertTrue(found.zs.guess)
        self.assertTrue(found.zs.guess)
        self.assertIn("can be lower or higher", found.zs.basis)
        self.assertFalse(found.added.guess)
        self.assertAlmostEqual(found.zs.value, 0.8 + 1.2 * 0.48775, places=6)
        unknown = one({"grid": "Grid"}, cable="radial 2.5/1.5, 25 m")
        self.assertAlmostEqual(unknown.zs.value, 0.64 + 1.2 * 0.48775, places=6)
        self.assertTrue(unknown.zs.guess)
        self.assertIn("98% of existing", unknown.zs.basis)

    def test_the_network_operator_is_named_only_without_a_ze(self):
        for grid, said in (({"grid": "G"}, True), ({"grid": "G", "earthing": "TT"}, True), ({"grid": "G", "ze": 0.2}, False)):
            notes = inference.infer(house(grid=grid))["g"].notes
            self.assertEqual(any("network operator has to state" in note for note in notes), said)

    def test_missing_cables_are_named_and_not_guessed(self):
        found = one(breaker="B20")
        self.assertEqual(found.missing, ["Grid", "C"])
        self.assertEqual(found.zs.value, 0.35)
        self.assertIsNone(found.r1_r2)

    def test_tails_are_never_sized(self):
        home = installation.read({"junction": "Tails", "connected": [
            {"grid": "Grid", "ze": 0.35, "cable": "3 m"}, {"board": "CU"},
        ]})
        for id in ("grid", "cu"):
            found = inference.infer(home)[id]
            self.assertEqual(found.inferred, {})
            self.assertIn("so no size is assumed", found.notes[0])

    def test_unknown_shape_is_taken_as_a_radial_and_marked(self):
        found = one(cable="2.5/1.5, 25 m")
        self.assertAlmostEqual(found.r1_r2.value, 0.48775, places=6)
        self.assertTrue(found.zs.guess)
        self.assertIn("treating it as a radial", found.r1_r2.basis)
        # Neither the breaker nor the use settles it
        for unsaid in ({"breaker": "B16"}, {"lighting": True}):
            self.assertTrue(one(**{"cable": "2.5/1.5, 25 m", **unsaid}).zs.guess)
        self.assertFalse(one(cable="radial 2.5/1.5, 25 m").zs.guess)

    def test_an_estimate_marks_everything_beyond_it(self):
        home = house({"board": "Shed", "cable": "6 mm², 10 m", "connected": [
            {"circuit": "Light", "cable": "radial 1.5/1, 5 m", "lighting": True},
        ]})
        found = inference.infer(home)
        self.assertEqual(found["shed"].inferred["cpc"].value, 2.5)
        self.assertFalse(found["light"].r1_r2.guess)
        self.assertTrue(found["light"].zs.guess)

    def test_off_grid_has_no_grid_figures(self):
        home = installation.read({"board": "A", "connected": [
            {"battery": "B", "ze": 0.1}, {"circuit": "C", "cable": "2.5/1.5, 9 m"}]})
        self.assertIsNone(inference.infer(home)["c"].zs)


class Cables(unittest.TestCase):
    def test_length_from_a_test(self):
        found = one(cable="radial 2.5/1.5", tests=[{"zs": RADIAL}])
        self.assertAlmostEqual(found.inferred["length"].value, 25, places=2)
        self.assertTrue(found.inferred["length"].guess)

    def test_length_from_r1_r2_and_only_the_line_size(self):
        found = one(cable="radial 2.5 mm²", r1_r2=0.48775)
        self.assertAlmostEqual(found.inferred["length"].value, 25, places=2)
        self.assertEqual(found.inferred["cpc"].value, 1.5)
        self.assertIs(found.r1_r2.source, Source.ENTERED)

    def test_length_of_a_ring_is_the_whole_loop(self):
        found = one(cable="ring 2.5/1.5", r1_r2=0.29265)
        self.assertAlmostEqual(found.inferred["length"].value, 60, places=2)

    def test_both_lengths_are_given_when_the_shape_is_unknown(self):
        found = one(cable="2.5/1.5", r1_r2=0.48775)
        self.assertNotIn("length", found.inferred)
        self.assertIn("25 m long if this is a radial, or a 100 m loop", found.notes[0])

    def test_size_from_length(self):
        for live, cpc in ((2.5, 1.5), (4, 1.5), (6, 2.5)):
            r = 25 * (inference.COPPER[live] + inference.COPPER[cpc]) / 1000
            found = one(cable="radial 25 m", r1_r2=r).inferred
            self.assertEqual((found["live"].value, found["cpc"].value), (live, cpc))

    def test_size_between_two_choices_is_not_guessed(self):
        # Halfway between 2.5/1.5 and 4/1.5
        self.assertEqual(one(cable="radial 25 m", r1_r2=25 * 0.0181).inferred, {})

    def test_size_needs_to_know_the_shape(self):
        found = one(cable="25 m", r1_r2=0.48775)
        self.assertEqual(found.inferred, {})
        self.assertIn("ring or a radial", found.notes[0])

    def test_nothing_is_inferred_from_a_guess(self):
        grid = {"grid": "Grid", "earthing": "TN-C-S"}
        self.assertEqual(one(grid, cable="radial 2.5/1.5", breaker="B20", tests=[{"zs": RADIAL}]).inferred, {})
        shed = {"board": "Shed", "cable": "6 mm², 10 m", "connected": [
            {"circuit": "Light", "cable": "radial 1.5/1", "tests": [{"zs": 0.9}]}]}
        self.assertEqual(inference.infer(house(shed))["light"].inferred, {})

    def test_small_differences_are_ignored(self):
        for zs in (0.40, 0.30):
            self.assertEqual(one(cable="radial 2.5/1.5", breaker="B20", tests=[{"zs": zs}]).inferred, {})


METER = {"power": "sensor.p", "voltage": "sensor.v"}


def measured(cable, ohms, kind="appliance", error=0.002, circuit=None, **top):
    """A circuit C to an item X that measures its own voltage, and the live resistance to there."""
    home = house({"circuit": "C", "cable": cable, "connected": [
        {kind: "X", "estimate": True, "sensors": METER}], **({"single_load": True} if circuit is None else circuit)},
        sensors={"voltage": "sensor.main"}, **top)
    return inference.infer(home, {"x": (ohms, error)})["c"]


class LiveResistance(unittest.TestCase):
    """25 m of 2.5 mm² is 2 x 7.41 x 25 / 1000 = 0.3705 Ω, line plus neutral."""

    def test_length_from_the_size(self):
        found = measured("radial 2.5/1.5", 0.3705)
        length = found.inferred["length"]
        self.assertAlmostEqual(length.value, 25, places=3)
        self.assertTrue(length.guess and length.live and found.r1_r2.guess and found.zs.guess)
        self.assertIn("between Main and X", length.basis)
        self.assertIn("too long", length.basis)
        self.assertAlmostEqual(found.r1_r2.value, 0.48775, places=5)
        # The earth does not matter for the length, but does for Zs
        odd = measured({"live": 25, "ring": False}, 2 * 0.727 * 0.025)
        self.assertEqual((round(odd.inferred["length"].value), odd.r1_r2), (25, None))
        thin = measured({"live": 2.5, "neutral": 1.5, "cpc": 1.5, "ring": False}, 0.025 * (7.41 + 12.1))
        self.assertAlmostEqual(thin.inferred["length"].value, 25, places=3)

    def test_size_from_the_length(self):
        for size, cold in inference.COPPER.items():
            for warmer in (1, 1.1, 1.19):
                found = measured("radial 25 m", 2 * cold * 0.025 * warmer, error=0.0001).inferred
                self.assertEqual(found["live"].value, size)
                self.assertTrue(found["live"].live)
        found = measured("radial 25 m", 0.3705)
        self.assertEqual(found.inferred["cpc"].value, 1.5)
        self.assertAlmostEqual(found.r1_r2.value, 0.48775, places=5)
        # Between two sizes, neither is picked
        self.assertEqual(measured("radial 25 m", 0.3705 * 1.35).inferred, {})

    def test_part_of_a_cable_is_only_described(self):
        for cable, said in (("radial 2.5/1.5", "about 25 m long up to X and can go on beyond it"),
                            ("ring 2.5/1.5", "a loop of 100 m or more")):
            found = measured(cable, 0.3705, kind="plug", circuit={})
            self.assertNotIn("length", found.inferred)
            self.assertIn(said, found.notes[0])
            self.assertIsNone(found.r1_r2)
        self.assertEqual(measured("radial 25 m", 0.3705, kind="plug", circuit={}).inferred, {})

    def test_an_unknown_shape_is_not_decided(self):
        found = measured("2.5/1.5", 0.3705)
        self.assertNotIn("length", found.inferred)
        self.assertIn("25 m long if this is a radial, or a loop of 100 m or more if it is a ring", found.notes[0])
        found = measured("25 m", 0.3705)
        self.assertNotIn("live", found.inferred)
        self.assertIn("ring or a radial", found.notes[0])

    def test_entered_values_and_tests_come_first(self):
        self.assertEqual(measured("radial 2.5/1.5, 30 m", 0.3705).inferred.keys() & {"live", "cpc", "length"}, set())
        found = measured("radial 2.5/1.5", 0.9, circuit={"single_load": True, "r1_r2": 0.48775})
        self.assertAlmostEqual(found.inferred["length"].value, 25, places=2)
        self.assertFalse(found.inferred["length"].live)
        self.assertEqual(measured(None, 0.3705).inferred, {})  # Nothing known, so nothing guessed

    def test_an_uncertain_result_is_not_used(self):
        self.assertEqual(measured("radial 2.5/1.5", 0.3705, error=0.03).inferred.get("length"), None)

    def board(self, shed, ohms):
        home = house({"board": "Garage", "cable": "6 mm², 20 m" if shed else "6/2.5", **({} if shed else {"sensors": METER}),
                      "connected": [{"board": "Shed", "cable": "2.5/1.5", "sensors": METER}] if shed else []},
                     sensors={"voltage": "sensor.main"})
        return inference.infer(home, {"shed" if shed else "garage": (ohms, 0.001)})["shed" if shed else "garage"]

    def test_boards_and_the_cables_before_them(self):
        self.assertAlmostEqual(self.board(False, 2 * 3.08 * 0.02).inferred["length"].value, 20, places=3)
        # 20 m of 6 mm² comes first, and is known
        self.assertAlmostEqual(self.board(True, 2 * 3.08 * 0.02 + 2 * 7.41 * 0.01).inferred["length"].value, 10, places=3)
        self.assertNotIn("length", self.board(True, 0.1).inferred)

    def test_the_furthest_point_counts(self):
        home = house({"circuit": "C", "cable": "radial 2.5/1.5", "connected": [
            {"plug": n, "estimate": True, "sensors": {"power": f"sensor.p{n}", "voltage": f"sensor.v{n}"}} for n in "xy"]},
            sensors={"voltage": "sensor.main"})
        notes = inference.infer(home, {"x": (0.1482, 0.001), "y": (0.2964, 0.001)})["c"].notes
        self.assertEqual(len([n for n in notes if "Perhaps" in n]), 1)
        self.assertIn("20 m", notes[0])


class Breakers(unittest.TestCase):
    def common(self, **fields):
        return one(**fields).inferred.get("breaker")

    def test_guess_from_the_cable(self):
        self.assertEqual(self.common(cable="radial 2.5/1.5").value, 20)
        self.assertEqual(self.common(cable="ring 2.5/1.5").value, 32)
        self.assertEqual(self.common(cable="radial 4/1.5").value, 32)
        self.assertEqual(self.common(cable="radial 25 m", r1_r2=0.48775).value, 20)
        self.assertIn("what is fitted may differ", self.common(cable="ring 2.5/1.5").basis)
        for unknown in ({"cable": "4/1.5"}, {"cable": "ring 4/1.5"}, {"cable": "radial 10/4"},
                        {"cable": "radial 2.5/1.5", "lighting": True}):
            self.assertIsNone(self.common(**unknown))

    def test_both_are_given_when_the_shape_is_unknown(self):
        found = one(cable="2.5/1.5")
        self.assertNotIn("breaker", found.inferred)
        self.assertIn("20 A is common for a radial and 32 A for a ring", found.notes[0])

    def test_cable_is_never_inferred_from_the_breaker(self):
        self.assertEqual(one(breaker="B32", r1_r2=0.4).inferred, {})

    def test_discrepancies_between_entered_values(self):
        for cable, breaker, common in (("radial 2.5/1.5", "B32", 20), ("ring 2.5/1.5", "B40", 32),
                                       ("2.5/1.5", "B40", 32), ("4/1.5", "B40", 32)):
            text = one(cable=cable, breaker=breaker).discrepancies[0]
            self.assertIn(f"{common} A is common", text)
            self.assertIn("qualified electrician", text)
            self.assertIn("[NAPIT, 2006](https://", text)
        for fine in ({"cable": "ring 2.5/1.5", "breaker": "B32"}, {"cable": "2.5/1.5", "breaker": "B20"},
                     {"cable": "10/4", "breaker": "B40"}, {"cable": "radial 2.5/1.5"},
                     {"cable": "ring 4/1.5", "breaker": "B40"}):
            self.assertEqual(one(**fine).discrepancies, [])

    def test_an_unstated_shape_is_not_a_discrepancy(self):
        found = one(cable="2.5/1.5", breaker="B32")
        self.assertEqual(found.discrepancies, [])
        self.assertIn("Ring or radial is not entered", found.notes[0])

    def test_a_guess_is_never_a_discrepancy(self):
        found = one(cable="radial 25 m", r1_r2=0.48775, breaker="B32")
        self.assertEqual(found.inferred["live"].value, 2.5)
        self.assertEqual(found.discrepancies, [])


class Examples(unittest.TestCase):
    def test_every_example_can_be_worked_out(self):
        for path in sorted((ROOT / "test/installations").glob("*.yaml")):
            with self.subTest(path.stem):
                home = installation.read(installation.load_yaml(path.read_text()))
                self.assertEqual(set(inference.infer(home)), {item.id for item in home.items})


if __name__ == "__main__":
    unittest.main()
