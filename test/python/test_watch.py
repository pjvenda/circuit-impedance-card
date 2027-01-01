"""Noticing a circuit without power and an unusual voltage, in a made-up house."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from alone import load  # noqa: E402

installation, watch = load("installation"), load("watch")


def plug(name):
    id = name.lower()
    return {"plug": name, "id": id, "sensors": {"power": f"sensor.{id}_p", "voltage": f"sensor.{id}_v"}}


HOME = {"board": "Main", "id": "main", "sensors": {"voltage": "sensor.main_v"}, "connected": [
    {"grid": "Grid"},
    {"circuit": "Kitchen", "id": "kitchen", "sensors": {"power": "sensor.kitchen_p"},
     "connected": [plug("Kettle"), plug("Fridge")]},
    {"circuit": "Water", "id": "water", "connected": [
        {"appliance": "Heater", "id": "heater", "sensors": {"voltage": "sensor.heater_v"}}]},
    {"circuit": "Office", "id": "office", "connected": [
        {"plug": "Desk", "id": "desk", "sensors": {"power": "sensor.desk_p"}}]},
    {"circuit": "Lights", "id": "lights", "sensors": {"power": "sensor.lights_p", "voltage": "sensor.lights_v"}},
    {"board": "Garage", "id": "garage", "sensors": {"voltage": "sensor.garage_v"}, "connected": [
        {"circuit": "Tools", "id": "tools", "connected": [plug("Saw"), plug("Drill")]}]},
]}


class House:
    """Each value is sent every 5 s, unless it is silent."""

    def __init__(self, home=HOME, margins=(), devices=None):
        self.watch = watch.Watch(
            watch.watched(installation.read(home), watch.Margins(*margins)),
            devices,
        )
        self.time = 0
        self.values = {s: 240.0 if s[0] == "voltage" else 0.0 for s in self.watch.what.signals}
        self.silent = set()

    def set(self, value, *names):
        """All sensors whose name starts so."""
        for signal in self.values:
            if signal[1].split(".")[1].rsplit("_", 1)[0] in names:
                self.values[signal] = value

    def volts(self, name, value):
        self.values["voltage", f"sensor.{name}_v"] = value

    def wait(self, seconds):
        for _ in range(seconds // 5):
            self.time += 5
            for signal, value in self.values.items():
                if signal not in self.silent:
                    self.watch.add(signal, self.time, value)
            self.watch.advance(self.time)

    def no_power(self):
        return {id: state.is_on for id, state in self.watch.no_power.items()}

    def on(self):
        return {id for id, is_on in self.no_power().items() if is_on}

    def voltage(self, item):
        return self.watch.out_of_range[item].is_on


class NoPower(unittest.TestCase):
    def setUp(self):
        self.house = House()
        self.house.wait(60)

    def test_which_can_tell(self):
        # Lights has only a meter at the breaker, so nothing shows what is beyond it
        self.assertEqual(set(self.house.no_power()), {"kitchen", "water", "office", "garage", "tools"})
        self.assertEqual(set(self.house.no_power().values()), {False})
        # Without a voltage before the breaker there is nothing to compare with
        circuit = {"circuit": "A", "connected": [plug("B")]}
        self.assertEqual(House({"board": "Main", "connected": [{"grid": "Grid"}, circuit]}).no_power(), {})
        grid = {"grid": "Grid", "sensors": {"voltage": "sensor.grid_v"}}
        self.assertEqual(len(House({"board": "Main", "connected": [grid, circuit]}).no_power()), 1)

    def test_a_dead_voltage_lasts_a_minute_first(self):
        self.house.volts("heater", 0.0)
        self.house.wait(55)
        self.assertEqual(self.house.on(), set())
        self.house.wait(10)
        self.assertEqual(self.house.on(), {"water"})
        state = self.house.watch.no_power["water"]
        self.assertEqual((state.reason, state.since), ("No voltage at Heater", 65))
        self.house.volts("heater", 239.0)
        self.house.wait(5)
        self.assertEqual(self.house.on(), set())
        self.assertIsNone(state.since)

    def test_a_short_dip_does_not_count(self):
        self.house.volts("heater", 0.0)
        self.house.wait(40)
        self.house.volts("heater", 240.0)
        self.house.wait(5)
        self.house.volts("heater", 0.0)
        self.house.wait(40)
        self.assertEqual(self.house.on(), set())

    def test_devices_that_go_together(self):
        self.house.set(None, "kettle")
        self.house.wait(30)
        self.assertIs(self.house.no_power()["kitchen"], False)  # The fridge still reports
        self.house.set(None, "fridge")
        self.house.wait(70)
        self.assertEqual(self.house.on(), {"kitchen"})
        self.assertIn("2 devices", self.house.watch.no_power["kitchen"].reason)
        self.house.set(0.0, "fridge")
        self.house.volts("fridge", 240.0)
        self.house.wait(5)
        self.assertIs(self.house.no_power()["kitchen"], False)

    def test_devices_that_go_at_different_times(self):
        self.house.set(None, "kettle")
        self.house.wait(300)
        self.house.set(None, "fridge")
        self.house.wait(200)
        self.assertIsNone(self.house.no_power()["kitchen"])

    def test_a_single_device_cannot_tell(self):
        # One plug has two sensors here, but is one device
        self.house.set(None, "desk", "heater")
        self.house.wait(200)
        self.assertIsNone(self.house.no_power()["office"])
        self.assertIsNone(self.house.no_power()["water"])
        one = House({**HOME, "connected": [HOME["connected"][0], {"circuit": "A", "id": "a", "connected": [plug("Kettle")]}]})
        one.wait(60)
        one.set(None, "kettle")
        one.wait(200)
        self.assertIsNone(one.no_power()["a"])

    def test_two_items_on_one_device_cannot_tell(self):
        house = House(devices={"sensor.kettle_p": "meter", "sensor.fridge_v": "meter"})
        house.wait(60)
        house.set(None, "kettle", "fridge")
        house.wait(200)
        self.assertIsNone(house.no_power()["kitchen"])

    def test_a_network_failure(self):
        self.house.set(None, "kettle", "fridge", "desk", "saw", "drill")
        self.house.wait(300)
        self.assertEqual(self.house.on(), set())
        self.assertIsNone(self.house.no_power()["kitchen"])

    def test_something_elsewhere_much_later_changes_nothing(self):
        self.house.set(None, "kettle", "fridge")
        self.house.wait(300)
        self.house.set(None, "desk")
        self.house.wait(100)
        self.assertEqual(self.house.on(), {"kitchen"})

    def test_a_power_cut(self):
        for value in (0.0, None):
            house = House()
            house.wait(60)
            for signal in house.values:
                house.values[signal] = value
            house.wait(200)
            # Office has a plug that only measures power, which still reports in the first case
            self.assertEqual(house.on(), set(), value)
            self.assertIsNone(house.no_power()["kitchen"])

    def test_current_in_the_circuit_shows_that_it_is_on(self):
        self.house.values["power", "sensor.kitchen_p"] = 90.0
        self.house.set(None, "kettle", "fridge")
        self.house.wait(200)
        self.assertIs(self.house.no_power()["kitchen"], False)

    def test_a_board_without_power_is_not_blamed_on_its_circuits(self):
        self.house.volts("garage", 0.0)
        self.house.set(None, "saw", "drill")
        self.house.wait(200)
        self.assertEqual(self.house.on(), {"garage"})
        self.assertIsNone(self.house.no_power()["tools"])

    def test_nothing_is_known_until_it_had_power(self):
        house = House()
        house.volts("heater", 0.0)
        house.set(None, "kettle", "fridge")
        house.wait(300)
        self.assertEqual(house.on(), set())
        self.assertIsNone(house.no_power()["water"])
        self.assertIsNone(house.no_power()["kitchen"])


class OutOfRange(unittest.TestCase):
    def setUp(self):
        self.house = House()
        self.house.wait(30)

    def test_outside_the_margin(self):
        for wrong in (216.1, 253.1, 0.0):
            house = House()
            house.wait(30)
            self.assertIs(house.voltage("main"), False)
            house.volts("main", wrong)
            house.wait(10)
            self.assertIs(house.voltage("main"), False)
            house.wait(10)
            self.assertIs(house.voltage("main"), True, wrong)
            self.assertEqual(house.watch.out_of_range["main"].reason, f"{wrong:.1f} V")
            self.assertIs(house.voltage("garage"), False)
            house.volts("main", 240.0)
            house.wait(20)
            self.assertIs(house.voltage("main"), False)
            self.assertIsNone(house.watch.out_of_range["main"].reason)

    def test_within_the_margin(self):
        for right in (216.3, 252.9):
            self.house.volts("main", right)
            self.house.wait(60)
            self.assertIs(self.house.voltage("main"), False)

    def test_each_limit_can_be_changed(self):
        for volts, expected in ((185.0, False), (183.0, True), (241.0, False), (242.0, True)):
            house = House(margins=(5, 20))
            house.volts("main", volts)
            house.wait(60)
            self.assertIs(house.voltage("main"), expected, volts)

    def test_one_wrong_reading_does_not_count(self):
        signal = ("voltage", "sensor.main_v")
        self.house.silent.add(signal)
        for value in (0.0, 240.0, 400.0, 240.0):
            self.house.watch.add(signal, self.house.time, value)
            self.house.wait(30)
            self.assertIs(self.house.voltage("main"), False)
        # But a sensor that only reports changes means it
        self.house.watch.add(signal, self.house.time, 0.0)
        self.house.wait(65)
        self.assertIs(self.house.voltage("main"), True)

    def test_unavailable_is_unknown(self):
        self.house.volts("main", None)
        self.house.wait(5)
        self.assertIsNone(self.house.voltage("main"))

    def test_uses_the_correction_and_every_sensor(self):
        house = House({"board": "Main", "id": "main", "connected": [{"grid": "Grid"}], "sensors": {
            "voltage": ["sensor.a_v", "sensor.b_v"], "voltage_offset": 10}})
        house.volts("a", 210.0)  # Shown as 220
        house.wait(60)
        self.assertIs(house.voltage("main"), False)
        house.volts("b", 245.0)  # Shown as 255
        house.wait(60)
        self.assertIs(house.voltage("main"), True)


if __name__ == "__main__":
    unittest.main()
