import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from alone import load  # noqa: E402

installation, editing, matching = load("installation"), load("editing"), load("matching")
read = installation.read


def home(*items):
    return read({"board": "Main", "connected": [{"grid": "Grid"}, *items]})


SOLAR = {"solar": "Solar", "sensors": {"power": ["sensor.a", "sensor.b"], "invert": True}}
KITCHEN = {"circuit": "Kitchen", "sensors": {"power": "sensor.a", "voltage": "sensor.v", "voltage_offset": 2}}


class Matching(unittest.TestCase):
    def setUp(self):
        self.home = home(SOLAR, KITCHEN)
        self.ids = {"solar", "kitchen"}

    def match(self, **chosen):
        chosen = {("voltage" if k == "v" else "power", f"sensor.{k}"): v for k, v in chosen.items()}
        new, signs = matching.match(self.home, self.ids, chosen)
        return new.item("solar").sensors, new.item("kitchen").sensors, signs

    def test_each_is_listed_once_with_its_items(self):
        found = [(r.field, r.entity, r.items) for r in matching.references(self.home, self.ids)]
        self.assertEqual(found, [
            ("power", "sensor.a", ("Solar", "Kitchen")), ("power", "sensor.b", ("Solar",)),
            ("voltage", "sensor.v", ("Kitchen",))])
        self.assertEqual(matching.references(self.home, set()), [])

    def test_the_same_names_change_nothing(self):
        solar, kitchen, signs = self.match(a="sensor.a", b="sensor.b", v="sensor.v")
        self.assertEqual((solar, kitchen, signs), (SOLAR["sensors"], KITCHEN["sensors"], []))

    def test_another_sensor(self):
        solar, kitchen, signs = self.match(a="sensor.x", v="sensor.w")
        self.assertEqual(solar, {"power": "sensor.x", "invert": True})
        self.assertEqual(kitchen, {"power": "sensor.x", "voltage": "sensor.w"})
        self.assertEqual(signs, ["Solar"])

    def test_leaving_one_out_is_not_another_meter(self):
        solar, _, signs = self.match(a="sensor.a")
        self.assertEqual((solar, signs), ({"power": "sensor.a", "invert": True}, []))

    def test_left_out(self):
        self.assertEqual(self.match(), ({}, {}, []))

    def test_only_sensors_from_the_file_are_matched(self):
        file = home({"solar": "Solar"}, {"circuit": "Kitchen", "sensors": {"power": "sensor.new"}})
        merged = editing.merge(self.home, file)
        ids = editing.with_own_sensors(merged, file)
        self.assertEqual(ids, {"kitchen"})
        new, _ = matching.match(merged, ids, {})
        self.assertEqual(new.item("solar").sensors, SOLAR["sensors"])
        self.assertEqual(new.item("kitchen").sensors, {})


if __name__ == "__main__":
    unittest.main()
