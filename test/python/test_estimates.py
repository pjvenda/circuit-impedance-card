import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(Path(__file__).parent))

from alone import load  # noqa: E402

installation, supply, migration, overview = (
    load("installation"), load("estimates"), load("migration"), load("overview")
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
        self.assertIn("Not estimated, because there is no grid", said(home(None, volts))["Supply"])

    def test_grid_status_words(self):
        card = re.search(r"GRID_OFF = \[(.*?)\]", (ROOT / "src/live.ts").read_text(), re.S)[1]
        self.assertEqual(tuple(re.findall(r'"([^"]+)"', card)), supply.GRID_OFF)
        states = ("off", "Disconnected", "on", "connected", "unavailable", "unknown")
        self.assertEqual([supply.grid_connected(s) for s in states], [False, False, True, True, None, None])

    def test_limits(self):
        for field, value in (("update_interval", 4), ("update_interval", 61), ("min_step", 1), ("min_step", 21)):
            with self.assertRaisesRegex(installation.InvalidInstallation, "must be from"):
                home({"power": "sensor.p", field: value})


def said(house):
    """What is said about each estimate, by name."""
    return {each["name"]: each["text"] for each in overview.overview(house)["estimates"]}


VOLTS = {"voltage": "sensor.v"}
METERS = {"power": "sensor.p", "voltage": "sensor.far"}


def wired(*items, root=VOLTS):
    return supply.estimates(home(None, root, *items))


class Wiring(unittest.TestCase):
    def test_the_example(self):
        text = (ROOT / "test/installations/appliances.yaml").read_text()
        house = read(installation.load_yaml(text))
        found = supply.estimates(house)
        heater, charger, kettle, garage = (
            found[id] for id in ("immersion_heater", "car_charger", "kettle_plug", "garage"))
        # The only load on its circuit, so the circuit's meter is its own
        self.assertEqual((heater.flow, heater.voltage, heater.upstream, heater.check),
                         ("sensor.water_heating_power", "sensor.immersion_voltage", "sensor.board_voltage", None))
        # It can supply the house, so positive is supplying
        self.assertEqual((charger.flow, charger.invert), ("sensor.charger_power", True))
        self.assertEqual((kettle.check.entity, kettle.min_step, kettle.between),
                         ("sensor.kitchen_power", 3, ("kitchen_radial",)))
        self.assertEqual((garage.flow, garage.min_step, garage.upstream_name, garage.between),
                         ("sensor.garage_power", 2, "Consumer unit", ()))
        self.assertEqual(found["toaster_plug"], supply.TURNED_OFF)
        self.assertEqual(set(supply.running(house)),
                         {None, "immersion_heater", "car_charger", "kettle_plug", "garage"})
        text = said(house)
        self.assertEqual(text["Toaster plug"], "Not estimated, because it is turned off.")
        self.assertIn("compared with sensor.board_voltage at Consumer unit. Checked against sensor.kitchen_power", text["Kettle plug"])

    def test_what_is_on_by_default(self):
        found = wired({"plug": "A", "sensors": METERS}, {"appliance": "B", "sensors": METERS},
                      {"board": "C", "sensors": METERS}, {"plug": "D", "estimate": True, "sensors": METERS},
                      {"appliance": "E", "estimate": False, "sensors": METERS})
        on = [id for id, each in found.items() if isinstance(each, supply.Wiring)]
        self.assertEqual(on, ["b", "c", "d"])
        self.assertNotIn("main", found)

    def test_the_nearest_board_with_one_voltage_sensor(self):
        def end(shed, circuit=None):
            return wired({"board": "Shed", "sensors": shed, "connected": [
                {"circuit": "C", "sensors": circuit, "connected": [{"appliance": "A", "sensors": METERS}]}]})["a"]
        self.assertEqual(end({"voltage": "sensor.shed"}).upstream_id, "shed")
        for shed in (None, {"voltage": ["sensor.x", "sensor.y"]}):
            self.assertEqual(end(shed).upstream_id, "main")
            self.assertEqual(end(shed).between, ("c", "shed"))
        # A meter at the breaker shows the board's voltage, so it is never an end
        self.assertEqual(end(None, {"voltage": "sensor.c"}).upstream_id, "main")

    def test_the_nearest_meter_is_the_check(self):
        def check(spur, circuit):
            return wired({"circuit": "C", "sensors": circuit, "connected": [
                {"spur": "S", "sensors": spur, "connected": [{"appliance": "A", "sensors": METERS}]}]})["a"].check
        self.assertEqual(check({"current": "sensor.s"}, {"power": "sensor.c"}), supply.Meter("sensor.s", False))
        self.assertEqual(check({"power": ["sensor.s", "sensor.t"]}, {"power": "sensor.c", "invert": True}),
                         supply.Meter("sensor.c", True, True))
        self.assertIsNone(check(None, {"power": "sensor.p"}))  # Its own meter proves nothing

    def test_says_why_there_is_none(self):
        volts = {"voltage": "sensor.far"}

        def on_circuit(own, *others, **circuit):
            return wired({"circuit": "C", **circuit, "connected": [{"appliance": "A", "sensors": own}, *others]})["a"]
        flow = {"power": "sensor.c"}
        for reason, found in (
            ("no voltage sensor", on_circuit({"power": "sensor.p"})),
            ("several voltage", on_circuit({**METERS, "voltage": ["sensor.a", "sensor.b"]})),
            ("several power", on_circuit({**METERS, "power": ["sensor.a", "sensor.b"]})),
            ("same voltage sensor as Main", on_circuit({**METERS, "voltage": "sensor.v"})),
            ("marked so", on_circuit(volts, sensors=flow)),
            ("neither it nor C", on_circuit(volts, single_load=True)),
            ("more connected", on_circuit(volts, {"plug": "P"}, single_load=True, sensors=flow)),
            ("Add one to Main", wired({"appliance": "A", "sensors": METERS}, root=None)["a"]),
            # The far end has a sensor, so the one missing is on what feeds it
            ("Add one to Main", wired({"board": "A", "sensors": METERS}, root=None)["a"]),
            ("neither it nor its circuit", wired({"plug": "A", "estimate": True, "sensors": volts})["a"]),
            ("no power or current", wired({"board": "A", "sensors": volts})["a"]),
            ("where along it", wired({"circuit": "A", "sensors": METERS})["a"]),
        ):
            with self.subTest(reason):
                self.assertIn(reason, found)
        self.assertNotIn("c", wired({"circuit": "C", "sensors": flow}))

    def test_a_plug_with_only_voltage_uses_the_meter_of_its_circuit(self):
        def probe(own, circuit, spur=None):
            return wired({"circuit": "C", "sensors": circuit, "connected": [{"spur": "S", "sensors": spur,
                "connected": [{"plug": "A", "estimate": True, "sensors": own}]}]})["a"]
        volts, flow = {"voltage": "sensor.far"}, {"power": "sensor.c", "invert": True}
        found = probe(volts, flow)
        self.assertEqual((found.flow, found.is_power, found.invert, found.check), ("sensor.c", True, True, None))
        self.assertTrue(found.at_least and found.measured["at_least"])
        found = probe(volts, flow, {"current": "sensor.s"})
        self.assertEqual((found.flow, found.check), ("sensor.s", supply.Meter("sensor.c", True, True)))
        found = probe({**volts, "power": "sensor.p"}, flow)
        self.assertFalse(found.at_least)
        self.assertNotIn("at_least", found.measured)  # Steps from earlier versions still count
        self.assertIn("neither", probe(volts, {"power": ["sensor.a", "sensor.b"]}))

    def test_a_battery_on_the_way_could_feed_the_load(self):
        def shed(kind, sensors=None):
            return wired({"board": "Shed", "sensors": sensors, "connected": [
                {kind: "Source"}, {"appliance": "A", "sensors": METERS}]})["a"]
        self.assertIn("Source is connected on the way to Main", shed("battery"))
        self.assertIsInstance(shed("solar"), supply.Wiring)
        self.assertIsInstance(shed("battery", {"voltage": "sensor.shed"}), supply.Wiring)

    def test_what_the_steps_describe(self):
        def measured(circuit="C", **changes):
            sensors = {**METERS, **changes}
            return wired({"circuit": circuit, "breaker": "B32", "connected": [
                {"appliance": "A", "sensors": sensors}]})["a"].measured
        same = measured()
        self.assertEqual(measured(update_interval=10, min_step=5, voltage_offset=1), same)
        for other in (measured("D"), measured(power="sensor.q"), measured(voltage="sensor.w"), measured(invert=True)):
            self.assertNotEqual(other, same)

    def test_where_the_fields_apply(self):
        for item in ({"circuit": "A", "estimate": True}, {"plug": "A", "single_load": True},
                     {"appliance": "A", "cable": "2.5/1.5"}, {"appliance": "A", "connected": [{"plug": "B"}]}):
            with self.subTest(item), self.assertRaises(installation.InvalidInstallation):
                home(None, None, item)
        with self.assertRaises(installation.InvalidInstallation):
            read({"board": "A", "estimate": True})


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
