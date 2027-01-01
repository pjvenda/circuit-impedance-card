import json
import re
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path[:0] = [str(ROOT / "custom_components/circuit_impedance")]

from installation import (  # noqa: E402
    SIZES, Breaker, Cable, InvalidInstallation, check, load_yaml, read, write,
)

EXAMPLES = sorted((ROOT / "test/installations").glob("*.yaml"))


def example(name):
    return read(load_yaml((ROOT / f"test/installations/{name}.yaml").read_text()))


def summary(installation):
    """What other readers of the format must agree on."""
    backed_up = installation.backed_up()
    result = []
    for item in installation.items:
        breaker = installation.breaker(item.id)
        result.append({
            "id": item.id,
            "kind": item.kind,
            "parent": item.parent,
            "cable": item.cable and [item.cable.live, item.cable.cpc, item.cable.length, item.cable.ring],
            "breaker": breaker and [breaker.type, breaker.rating],
            "lighting": installation.lighting(item.id),
            "load": item.can_load,
            "supply": item.can_supply,
            "backed_up": item.id in backed_up,
        })
    return result


class Examples(unittest.TestCase):
    def test_every_example_matches_the_expected_result(self):
        expected = json.loads((ROOT / "test/installations/expected.json").read_text())
        self.assertEqual(sorted(expected), [path.stem for path in EXAMPLES])
        for path in EXAMPLES:
            with self.subTest(path.stem):
                self.assertEqual(summary(example(path.stem)), expected[path.stem])

    def test_written_out_and_read_back(self):
        for path in EXAMPLES:
            with self.subTest(path.stem):
                first = example(path.stem)
                nested = json.loads(json.dumps(write(first, sensors=True)))
                again = read(nested)
                self.assertEqual(again, first)
                self.assertFalse(any(item.new_id for item in again.items))
                self.assertEqual(write(again, sensors=True), nested)

    def test_sensors_are_left_out_unless_asked(self):
        written = json.dumps(write(example("gateway")))
        self.assertNotIn("sensor.", written)
        self.assertNotIn("sensors", written)


class Meaning(unittest.TestCase):
    def test_other_names_for_an_islanding_switch(self):
        for name in ("islanding_switch", "gateway", "sdfi"):
            house = read({name: "G", "connected": [{"grid": "Grid"}, {"battery": "B"}]})
            self.assertEqual(house.root.kind, "islanding_switch")
            self.assertIn("islanding_switch", write(house))
            self.assertEqual(house.backed_up(), {"g", "b"})
        with self.assertRaises(InvalidInstallation):
            read({"gateway": "G", "islanding_switch": "H"})

    def test_a_battery_without_an_islanding_switch_stops_with_the_grid(self):
        house = read({"board": "A", "connected": [
            {"grid": "G"}, {"battery": "B"}, {"solar": "S"}, {"circuit": "C"}]})
        self.assertTrue(house.item("b").can_supply)  # While the grid is connected
        self.assertFalse(house.runs_without_grid("b") or house.runs_without_grid("s"))
        self.assertEqual(house.backed_up(), set())

    def test_breaker_and_lighting_pass_down_but_not_from_a_supply(self):
        house = example("gateway")
        self.assertEqual(house.breaker("utility_room"), Breaker("B", 32))
        self.assertEqual(house.breaker("freezer_plug"), Breaker("B", 32))
        self.assertIsNone(house.breaker("consumer_unit"))
        self.assertIsNone(house.breaker("grid"))
        self.assertTrue(house.lighting("lights"))
        self.assertFalse(house.lighting("kitchen_radial"))

    def test_latest_test(self):
        self.assertEqual(example("gateway").item("kitchen_radial").latest_test.zs, 0.86)
        undated = read({"board": "A", "tests": [{"zs": 2}, {"date": "2020-01-01", "zs": 1}]})
        self.assertEqual(undated.root.latest_test.zs, 1)

    def test_backup_follows_the_wiring(self):
        partial = example("partial-backup")
        self.assertIn("lights", partial.backed_up())
        self.assertNotIn("car_charger", partial.backed_up())
        self.assertNotIn("main_board", partial.backed_up())
        self.assertEqual(example("nested-boards").backed_up(), set())

    def test_solar_alone_does_not_keep_the_house_supplied(self):
        def house(battery):
            return read({"gateway": "G", "connected": [
                {"grid": "Grid"}, {"solar": "S"}, {"battery": "B", "backup": battery}, {"circuit": "C"},
            ]})
        self.assertEqual(house(True).backed_up(), {"g", "s", "b", "c"})
        self.assertEqual(house(False).backed_up(), set())

    def test_generator_behind_a_gateway_has_to_be_asked_for(self):
        for given, supplied in ((None, False), ("yes", True)):
            house = read({"gateway": "G", "connected": [
                {"grid": "Grid"}, {"generator": "Gen", "backup": given}, {"circuit": "C"},
            ]})
            self.assertEqual("c" in house.backed_up(), supplied)

    def test_ids(self):
        split = example("split-tails")
        self.assertEqual([i.id for i in split.items if i.name == "Sockets"], ["sockets", "sockets_2"])
        self.assertEqual(split.item("sockets_2").parent, "annexe")
        # A made-up id gives way to one in the file, even when that comes later
        given = read({"board": "A", "connected": [{"circuit": "B"}, {"circuit": "C", "id": "b"}]})
        self.assertEqual([(i.id, i.new_id) for i in given.items], [("a", True), ("b_2", True), ("b", False)])
        self.assertEqual(read({"board": "厨房"}).root.id, "board")

    def test_sizes_match_the_card(self):
        table = (ROOT / "src/model.ts").read_text().split("COPPER_MOHM_PER_M")[1].split("}")[0]
        self.assertEqual({float(s) for s in re.findall(r'"([\d.]+)":', table)}, set(SIZES))


class Short(unittest.TestCase):
    def link(self, **fields):
        return read({"board": "A", "connected": [{"circuit": "B", **fields}]}).item("b")

    def test_cable(self):
        for text, cable in {
            "2.5/1.5, 25 m": Cable(2.5, 1.5, length=25),
            "2.5/1.5 25m": Cable(2.5, 1.5, length=25),
            "2.5 / 1.5 mm², 25.5 m": Cable(2.5, 1.5, length=25.5),
            "Ring 2.5/1.5, 60 m": Cable(2.5, 1.5, length=60, ring=True),
            "2.5/1.5": Cable(2.5, 1.5),
            "25 m": Cable(length=25),
            "ring": Cable(ring=True),
            "radial 2.5/1.5": Cable(2.5, 1.5, ring=False),
            "radial": Cable(ring=False),
            "2.5 mm², 25 m": Cable(2.5, length=25),
            "6mm": Cable(6),
        }.items():
            with self.subTest(text):
                self.assertEqual(self.link(cable=text).cable, cable)

    def test_breaker(self):
        for text in ("B32", "b 32", "B32.0"):
            self.assertEqual(self.link(breaker=text).breaker, Breaker("B", 32))
        for value in (32, "32", "32A", "32 A"):
            self.assertEqual(self.link(breaker=value).breaker, Breaker(rating=32))

    def test_unknown_is_the_same_as_leaving_it_out(self):
        for value in ("?", "unknown", "", None):
            item = self.link(breaker=value, cable=value)
            self.assertEqual((item.breaker, item.cable), (None, None))
        self.assertEqual(self.link(cable={"live": 2.5, "cpc": "?"}).cable, Cable(2.5))

    def test_every_cable_and_breaker_survives_writing(self):
        for cable in (Cable(2.5), Cable(cpc=1.5), Cable(length=5), Cable(ring=False), Cable(ring=True),
                      Cable(4, 1.5, 2.5, 9, False), Cable(2.5, length=3, ring=True)):
            house = replace(self.house(), items=(self.house().root, replace(self.house().items[1], cable=cable)))
            self.assertEqual(check(house).items[1].cable, cable)
        for breaker in (Breaker(rating=32), Breaker("B"), Breaker("C", 6), Breaker(device="fuse")):
            house = replace(self.house(), items=(self.house().root, replace(self.house().items[1], breaker=breaker)))
            self.assertEqual(check(house).items[1].breaker, breaker)

    def test_yes_and_no_as_text(self):
        self.assertIs(self.link(lighting="yes").lighting, True)
        self.assertIs(self.link(lighting="No").lighting, False)

    def house(self):
        return read({"board": "A", "connected": [{"circuit": "B"}]})


class Fixes(unittest.TestCase):
    def test_near_misses_are_put_right_and_reported(self):
        fixes = []
        house = read({"board": "A", "conected": [{"Circuit": "B", "braeker": {"tpye": "B", "rating": 6}}]}, fixes)
        self.assertEqual(house.item("b").breaker, Breaker("B", 6))
        self.assertEqual(len(fixes), 4)
        self.assertIn("read braeker as breaker", " ".join(fixes))

    def test_a_list_of_names_is_enough(self):
        fixes = []
        house = read(["Lights", {"circuit": "Sockets"}], fixes)
        self.assertEqual([i.name for i in house.items], ["Consumer unit", "Lights", "Sockets"])
        self.assertEqual(len(fixes), 2)

    def test_two_fields_are_never_merged(self):
        with self.assertRaisesRegex(InvalidInstallation, "braeker"):
            read(circuit(breaker="B6", braeker="B32"), [])

    def test_something_unrecognisable_is_still_refused(self):
        with self.assertRaisesRegex(InvalidInstallation, "colour"):
            read(circuit(colour="red"), [])


def circuit(**fields):
    return {"board": "A", "connected": [{"circuit": "B", **fields}]}


def listed(*items):
    return {"board": "A", "connected": list(items)}


class Refused(unittest.TestCase):
    CASES = [
        ("Start with a board", []),
        ("format 3, but only 2", {"format": 3, "board": "A"}),
        ("format must be a whole number", {"format": "one", "board": "A"}),
        ("start with a board, islanding switch or junction, not a circuit", {"circuit": "A"}),
        ("cable does not apply to the first item", {"board": "A", "cable": "25/16"}),
        ("no cable of its own to measure", {"board": "A", "sensors": {"power": "sensor.a"}}),
        ("voltage must be a number above 0", {"board": "A", "voltage": 0}),
        ("under A needs one kind", listed({"socket": "B"})),
        ("circuit and board together", listed({"circuit": "B", "board": "C"})),
        ("must start with its kind and name", listed("Lights")),
        ("A circuit under A needs a name", listed({"circuit": None})),
        ("connected must be a list", {"board": "A", "connected": {"circuit": "B"}}),
        ("nothing can be connected to a plug", listed({"plug": "P", "connected": [{"spur": "S"}]})),
        ("B: unknown field braeker. Did you mean breaker?", circuit(braeker="B32")),
        ("should look like B32, not True", circuit(breaker=True)),
        ("should look like B32, not E32", circuit(breaker="E32")),
        ("breaker.type must be one of: B, C, D", circuit(breaker={"type": "K", "rating": 6})),
        ("breaker: unknown field amps", circuit(breaker={"amps": 6})),
        ("should look like 2.5/1.5, 25 m, not 25", circuit(cable=25)),
        ("should look like 2.5/1.5, 25 m, not long", circuit(cable="long")),
        ("unknown size 3 mm²", circuit(cable="3/1.5, 5 m")),
        ("cable.length must be a number above 0", circuit(cable="2.5/1.5, 0 m")),
        ("cable is empty", circuit(cable={})),
        ("lighting must be yes or no", circuit(lighting="maybe")),
        ("load and supply cannot both be no", circuit(load=False)),
        ("ze only applies to something that can supply", circuit(ze=1)),
        ("load does not apply to a board", listed({"board": "B", "load": True})),
        ("lighting only applies to a circuit", listed({"board": "B", "lighting": True})),
        ("tests does not apply to a solar", listed({"solar": "S", "tests": [{"zs": 1}]})),
        ("each test needs zs", circuit(tests=[{"date": "2026-01-01"}])),
        ("date should look like 2026-05-01, not 1/5/26", circuit(tests=[{"date": "1/5/26", "zs": 1}])),
        ("earthing only applies to the grid", circuit(earthing="TT")),
        ("earthing must be one of", listed({"grid": "G", "earthing": "PME"})),
        ("Only one grid is supported", listed({"grid": "G"}, {"grid": "H"})),
        ("Only one islanding switch is supported", listed({"islanding_switch": "G"}, {"gateway": "H"})),
        ("the grid must be connected to the first item", listed({"board": "B", "connected": [{"grid": "G"}]})),
        ("backup does not apply to the grid", {"gateway": "A", "connected": [{"grid": "G", "backup": True}]}),
        ("backup needs an islanding switch", listed({"grid": "G"}, {"battery": "B", "backup": True})),
        ("id same is used twice", listed({"circuit": "B", "id": "same"}, {"circuit": "C", "id": "same"})),
        ("id can only have", circuit(id="Not good")),
        ("cable does not apply to a plug", listed({"plug": "P", "cable": "1.5/1"})),
        ("sensors.power must be an entity", circuit(sensors={"power": "kitchen"})),
        ("voltage_offset needs a voltage sensor", circuit(sensors={"voltage_offset": 1})),
        ("invert needs a power or current sensor", circuit(sensors={"invert": True})),
        ("grid_status only applies", circuit(sensors={"grid_status": "binary_sensor.g"})),
    ]

    def test_each_problem_is_explained(self):
        for expected, data in self.CASES:
            with self.subTest(expected), self.assertRaises(InvalidInstallation) as caught:
                read(data)
            self.assertEqual(len(caught.exception.problems), 1, caught.exception.problems)
            self.assertIn(expected, caught.exception.problems[0])

    def test_all_problems_are_listed_at_once(self):
        with self.assertRaises(InvalidInstallation) as caught:
            read(listed({"circuit": "B", "breaker": "E6"}, {"circuit": "C", "cable": "x"}))
        self.assertEqual(len(caught.exception.problems), 2)

    def test_yaml_problems_give_the_line(self):
        for text, expected in (
            ("board: A\nconnected:\n  - circuit: B\n    breaker: B6\n    breaker: B32\n", "Line 3: breaker is written twice"),
            ("board: A\nconnected: [\n", "Line 3: this is not valid YAML"),
            ("board: !!python/object:os.system A\n", "not valid YAML"),
        ):
            with self.subTest(expected), self.assertRaises(InvalidInstallation) as caught:
                load_yaml(text)
            self.assertIn(expected, str(caught.exception))

    def test_a_file_that_refers_to_itself_is_refused_quickly(self):
        with self.assertRaisesRegex(InvalidInstallation, "not valid YAML"):
            load_yaml("&a\nboard: A\nconnected: [*a, *a]\n")
        loop = {"board": "A"}
        loop["connected"] = [loop] * 4
        with self.assertRaisesRegex(InvalidInstallation, "More than"):
            read(loop)


if __name__ == "__main__":
    unittest.main()
