import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(Path(__file__).parent))

from alone import load  # noqa: E402

installation, supply, migration, overview = (
    load("installation"), load("supply"), load("migration"), load("overview")
)
read = installation.read
SETUP = {"name": "Supply", "voltage": "sensor.v", "power": "sensor.p", "invert": False,
         "update_interval": 30.0, "min_step": 4.0}


def home(grid=None, root=None, *others, kind="board"):
    items = [] if grid is None else [{"grid": "Grid", "sensors": grid}]
    return read({kind: "Main", "sensors": root, "connected": [*items, *others]})


class Sensors(unittest.TestCase):
    def test_from_the_grid_and_the_first_item(self):
        found = supply.supply(home(
            {"power": "sensor.p", "invert": True, "min_step": 6}, {"voltage": ["sensor.v"]}))
        self.assertEqual(found, supply.Supply("sensor.v", "sensor.p", True, True, None, 30, 6))

    def test_the_grid_comes_first(self):
        found = supply.supply(home(
            {"power": "sensor.p", "voltage": "sensor.meter", "grid_status": "sensor.own"},
            {"voltage": "sensor.v", "grid_status": "sensor.gateway"}, kind="gateway"))
        self.assertEqual((found.voltage, found.grid_status), ("sensor.meter", "sensor.own"))
        found = supply.supply(home(
            {"power": "sensor.p"}, {"voltage": "sensor.v", "grid_status": "sensor.gateway"}, kind="gateway"))
        self.assertEqual(found.grid_status, "sensor.gateway")

    def test_power_comes_before_current_and_lists_are_not_used(self):
        volts = {"voltage": "sensor.v"}
        both = supply.supply(home({"power": "sensor.p", "current": "sensor.a"}, volts))
        only = supply.supply(home({"power": "sensor.p"}, volts))
        self.assertEqual(both.measured, only.measured)
        one = supply.supply(home({"power": ["sensor.p", "sensor.q"], "current": "sensor.a"}, volts))
        self.assertEqual((one.flow, one.is_power), ("sensor.a", False))

    def test_says_why_there_is_no_estimate(self):
        volts = {"voltage": "sensor.v"}
        for house, reason in (
            (None, "described"),
            (home(None, volts), "no grid"),
            (home({"voltage": "sensor.v"}), "no power or current"),
            (home({"power": ["sensor.p", "sensor.q"]}, volts), "several power"),
            (home({"power": "sensor.p"}), "voltage sensor"),
            (home({"power": "sensor.p"}, {"voltage": ["sensor.v", "sensor.w"]}), "several voltage"),
        ):
            with self.subTest(reason):
                self.assertIn(reason, supply.supply(house))
        self.assertIn("not estimated, because there is no grid", overview.overview(home(None, volts)))

    def test_grid_status_words(self):
        card = re.search(r"GRID_OFF = \[(.*?)\]", (ROOT / "src/live.ts").read_text(), re.S)[1]
        self.assertEqual(tuple(re.findall(r'"([^"]+)"', card)), supply.GRID_OFF)
        states = ("off", "Disconnected", "on", "connected", "unavailable", "unknown")
        self.assertEqual([supply.grid_connected(s) for s in states], [False, False, True, True, None, None])

    def test_limits(self):
        for field, value in (("update_interval", 4), ("update_interval", 61), ("min_step", 1), ("min_step", 21)):
            with self.assertRaisesRegex(installation.InvalidInstallation, "must be from"):
                home({"power": "sensor.p", field: value})


class Migration(unittest.TestCase):
    def move(self, before, **changes):
        setup = {k: v for k, v in {**SETUP, **changes}.items() if v is not None}
        stored = installation.write(before, sensors=True) if before else None
        moved, replaced = migration.move_sensors(stored, setup)
        after = read(moved)
        # Whatever was there, the steps must still belong to the same sensors
        self.assertEqual(supply.supply(after).measured, {
            "voltage": setup["voltage"], "power": setup.get("power"),
            "current": setup.get("current"), "invert": setup["invert"]})
        return after, supply.supply(after), replaced

    def test_nothing_described(self):
        after, found, replaced = self.move(None, invert=True, grid_status="binary_sensor.g", update_interval=5.0)
        self.assertEqual([i.kind for i in after.items], ["board", "grid"])
        self.assertEqual(after.root.sensors, {"voltage": "sensor.v"})
        self.assertEqual((found.grid_status, found.update_interval, replaced), ("binary_sensor.g", 5, []))

    def test_no_grid(self):
        after, _, replaced = self.move(home(None, None, {"circuit": "Grid"}))
        self.assertEqual([(i.id, i.kind) for i in after.items], [("main", "board"), ("grid", "circuit"), ("grid_2", "grid")])
        self.assertEqual(replaced, [])

    def test_no_grid_with_a_backup_that_needs_a_gateway(self):
        after, _, replaced = self.move(home(None, None, {"battery": "Battery", "backup": True}))
        self.assertIsNone(after.item("battery").backup)
        self.assertIn("Battery: backup was yes", replaced[0])

    def test_empty_or_the_same(self):
        for before in (home({"power": "sensor.p"}),
                       home({"power": "sensor.p"}, {"voltage": "sensor.v"}),
                       home({"power": "sensor.p", "current": "sensor.a"}, {"voltage": ["sensor.v"]})):
            after, _, replaced = self.move(before)
            self.assertEqual(replaced, [])
            self.assertNotIn("voltage", after.item("grid").sensors)
            self.assertEqual(after.item("grid").sensors.get("current"), before.item("grid").sensors.get("current"))

    def test_another_voltage_stays_and_the_setup_one_goes_on_the_grid(self):
        after, _, replaced = self.move(home({"power": "sensor.p"}, {"voltage": "sensor.board", "voltage_offset": 1}))
        self.assertEqual(after.root.sensors, {"voltage": "sensor.board", "voltage_offset": 1})
        self.assertEqual(after.item("grid").sensors["voltage"], "sensor.v")
        self.assertEqual(replaced, [])

    def test_the_setup_form_wins_on_the_grid(self):
        before = home({"power": "sensor.x", "invert": True, "voltage": "sensor.y", "voltage_offset": 2,
                       "grid_status": "binary_sensor.x", "min_step": 8})
        _, found, replaced = self.move(before, power=None, current="sensor.a", grid_status="binary_sensor.g")
        self.assertEqual((found.grid_status, found.min_step), ("binary_sensor.g", 4))
        self.assertEqual(len(replaced), 5)
        self.assertTrue(any("sensor.x" in r for r in replaced))

    def test_values_outside_the_new_limits(self):
        stored = {"board": "Main", "id": "main", "connected": [
            {"grid": "Grid", "id": "grid"},
            {"circuit": "A", "id": "a", "sensors": {"power": "sensor.a", "update_interval": 300}}]}
        for setup in (SETUP, {}):
            moved, replaced = migration.move_sensors(stored, setup)
            self.assertEqual(read(moved).item("a").sensors["update_interval"], 60)
            self.assertIn("was 300, now 60", replaced[0])

    def test_nothing_to_move(self):
        self.assertEqual(migration.move_sensors(None, {}), (None, []))

    def test_every_example(self):
        for path in sorted((ROOT / "test/installations").glob("*.yaml")):
            with self.subTest(path.stem):
                before = read(installation.load_yaml(path.read_text()))
                after, _, _ = self.move(before)
                self.assertLessEqual({i.id for i in before.items}, {i.id for i in after.items})


if __name__ == "__main__":
    unittest.main()
