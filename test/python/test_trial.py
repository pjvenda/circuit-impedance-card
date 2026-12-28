import argparse
import csv
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path[:0] = [str(ROOT / "dev"), str(Path(__file__).parent)]

import trial  # noqa: E402
from house import rng, sample, switching, wander  # noqa: E402

START = 1_700_000_000


def write(path, **signals):
    """Writes a made-up export in the format of Home Assistant's History page."""
    with path.open("w", newline="") as file:
        out = csv.writer(file)
        out.writerow(["entity_id", "state", "last_changed"])
        for name, readings in signals.items():
            for time, value in readings:
                stamp = datetime.fromtimestamp(START + time, UTC).isoformat(timespec="milliseconds")
                out.writerow([f"sensor.{name}", value, stamp.replace("+00:00", "Z")])


class Trial(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "history.csv"

    def run_trial(self, *arguments):
        out = io.StringIO()
        with redirect_stdout(out):
            trial.main([str(self.path), *arguments])
        return out.getvalue()

    def export_circuit(self):
        random = rng()
        load, end = switching(random, 60, 3, 13)
        supply = wander(random, end)
        plug = lambda t: supply(t) - 0.37 * load(t)
        write(
            self.path,
            # Reversed and in kW, to check that both are handled
            power=sample(random, lambda t: -plug(t) * load(t) / 1000, end, resolution=0.001, on_change=True),
            plug=sample(random, plug, end, on_change=True),
            incomer=sample(random, supply, end, on_change=True),
        )

    def test_finds_the_resistance_from_an_export(self):
        self.export_circuit()
        text = self.run_trial("--current", "sensor.power:-kW", "--voltage", "sensor.plug",
                              "--upstream", "sensor.incomer", "--report-within", "5")
        # The last step is left out: nothing was reported after it settled
        self.assertIn("Accepted steps: 59", text)
        found = float(text.split("Line-neutral resistance: ")[1].split()[0])
        self.assertAlmostEqual(found, 0.37, delta=0.01)

    def test_guard_allows_for_late_voltage(self):
        random = rng()
        load, end = switching(random, 60, 3, 13)
        plug = lambda t: 240 - 0.37 * load(t)
        write(
            self.path,
            current=sample(random, load, end, resolution=0.01, on_change=True),
            plug=sample(random, plug, end, delay=30),
        )
        arguments = ["--current", "sensor.current:A", "--voltage", "sensor.plug", "--report-within", "30"]
        # Most of the window still holds the old voltage, so no drop is seen
        self.assertNotIn("Line-neutral resistance:", self.run_trial(*arguments, "--window", "40"))
        text = self.run_trial(*arguments, "--window", "40", "--guard", "30")
        found = float(text.split("Line-neutral resistance: ")[1].split()[0])
        self.assertAlmostEqual(found, 0.37, delta=0.01)

    def test_unavailable_states_are_missing_not_zero(self):
        write(self.path, a=[(0, "unavailable"), (1, "unknown"), (2, "3.5"), (3, "on"), (4, "off")])
        readings = trial.read_history([self.path])["sensor.a"]
        self.assertEqual([value for _, value in readings], [None, None, 3.5, 1.0, 0.0])

    def test_overlapping_exports_are_merged(self):
        write(self.path, a=[(5, 2), (0, 1)])
        second = self.path.with_name("second.csv")
        write(second, a=[(5, 2), (9, 3)])
        readings = trial.read_history([self.path, second])["sensor.a"]
        self.assertEqual([(t - START, v) for t, v in readings], [(0, 1), (5, 2), (9, 3)])

    def test_files_inside_the_repo_are_refused(self):
        with self.assertRaisesRegex(ValueError, "inside the repo"):
            trial.read_history([ROOT / "history.csv"])

    def test_wrong_columns_and_missing_sensors_are_explained(self):
        self.path.write_text("time,value\n1,2\n")
        with self.assertRaisesRegex(ValueError, "needs the columns"):
            trial.read_history([self.path])
        self.export_circuit()
        error = io.StringIO()
        with redirect_stderr(error), self.assertRaises(SystemExit):
            self.run_trial("--current", "sensor.power:kW", "--voltage", "sensor.other")
        self.assertIn("not in the export: sensor.other", error.getvalue())

    def test_unit_is_required(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            trial.parse_flow("sensor.power")


if __name__ == "__main__":
    unittest.main()
