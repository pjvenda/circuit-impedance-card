"""Versions of the installation format. The rules are in docs/schema.md."""

import sys
import unittest
from copy import deepcopy
from dataclasses import fields
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(Path(__file__).parent))

from alone import load  # noqa: E402

installation, editing = load("installation"), load("editing")
read, write = installation.read, installation.write
SAMPLES = ROOT / "test/formats"


def sample(number):
    return installation.load_yaml((SAMPLES / f"{number}.yaml").read_text())


def names(data):
    """Every name used in a file, at any depth."""
    if isinstance(data, dict):
        return set(data).union(*map(names, data.values()))
    return set().union(*map(names, data)) if isinstance(data, list) else set()


class Samples(unittest.TestCase):
    def test_every_format_can_still_be_read(self):
        found = sorted(int(path.stem) for path in SAMPLES.glob("*.yaml"))
        self.assertEqual(found, list(range(1, installation.FORMAT + 1)))
        self.assertEqual(sorted(installation.UPGRADES), found[:-1])
        for number in found:
            with self.subTest(number):
                data = sample(number)
                self.assertEqual(data["format"], number)
                home = read(data)
                self.assertEqual(read(write(home, sensors=True)), home)

    def test_format_1_keeps_its_meaning(self):
        home = read(sample(1))
        self.assertEqual(len(home.items), 13)
        self.assertEqual(home.item("grid").sensors["power"], "sensor.grid_power")
        self.assertEqual(home.item("sockets").cable.length, 60)
        self.assertEqual(home.item("immersion_heater").parent, "immersion_circuit")

    def test_the_newest_sample_has_every_field(self):
        """If this fails after a release, a new field needs a new format."""
        known = {*installation.KINDS, *installation._TOP, *installation._FIELDS, *installation._SENSORS}
        for part in (installation.Cable, installation.Breaker, installation.Test):
            known |= {f.name for f in fields(part)}
        self.assertEqual(names(sample(installation.FORMAT)), known)


class Upgrade(unittest.TestCase):
    """As if format 3 were the current one, with fields renamed on the way."""

    def setUp(self):
        def second(data):
            data["voltage"] = data.pop("volts")

        def third(data):
            data["board"] = data.pop("box")

        for change in (
            mock.patch.object(installation, "FORMAT", 3),
            mock.patch.dict(installation.UPGRADES, {1: second, 2: third}, clear=True),
        ):
            change.start()
            self.addCleanup(change.stop)

    def test_each_step_in_turn(self):
        old = {"format": 1, "box": "A", "volts": 240}
        before = deepcopy(old)
        home = read(old)
        self.assertEqual((home.root.name, home.voltage), ("A", 240))
        self.assertEqual(old, before)
        self.assertEqual(write(home)["format"], 3)
        self.assertEqual(read({"format": 2, "box": "A", "voltage": 240}), home)

    def test_without_a_number_it_is_format_1(self):
        self.assertEqual(read({"box": "A", "volts": 240}).voltage, 240)

    def test_part_of_an_installation(self):
        home = read({"format": 3, "board": "Main"})
        whole = editing.insert(home, "main", {"format": 1, "box": "Garage", "volts": 240})
        self.assertEqual([i.name for i in whole.items], ["Main", "Garage"])
        with self.assertRaisesRegex(installation.InvalidInstallation, "format 4, but only 3"):
            editing.insert(home, "main", {"format": 4, "board": "Garage"})


if __name__ == "__main__":
    unittest.main()
