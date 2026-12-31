import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(Path(__file__).parent))

from alone import load  # noqa: E402

reference = load("reference")
inference = load("inference")
installation = load("installation")
CARD = (ROOT / "src/model.ts").read_text()


def card(name):
    """The numbers in a constant of the card, by key."""
    text = re.search(rf"const {name}\b[^=]*= \{{(.*?)\}}", CARD, re.S)[1]
    return {key: float(value) for key, value in re.findall(r'"?([\w.]+)"?: ([\d.]+)', text)}


def number(name):
    return float(re.search(rf"const {name} = ([\d.]+)", CARD)[1])


class Library(unittest.TestCase):
    def test_everything_has_a_source_and_a_status(self):
        used = set()
        for name, topic in reference.LIBRARY["topics"].items():
            with self.subTest(name):
                self.assertIn(topic["status"], reference.STATUSES)
                self.assertTrue(topic["sources"] and topic["note"] and topic["values"])
                self.assertIn("](https://", reference.cite(name))
                used.update(topic["sources"])
        self.assertEqual(used, set(reference.LIBRARY["sources"]))

    def test_the_document_is_up_to_date(self):
        written = (ROOT / "docs/reference.md").read_text(encoding="utf-8")
        self.assertEqual(written, reference.document(), "run python3 dev/reference.py")

    def test_the_card_uses_the_same_figures(self):
        self.assertEqual(card("COPPER_MOHM_PER_M"), reference.values("copper_resistance"))
        self.assertEqual(card("TRIP_MULTIPLE"), reference.values("trip_multiple"))
        self.assertEqual(number("C_MIN"), reference.values("minimum_voltage_factor")["c_min"])
        self.assertEqual(number("MEASURED_LIMIT_FACTOR"), reference.values("measured_zs_factor")["factor"])
        drop = {use: 100 * share for use, share in card("DROP_LIMIT").items()}
        self.assertEqual(drop, reference.values("voltage_drop"))

    def test_the_editor_offers_the_same_twin_and_earth(self):
        editor = (ROOT / "src/edit.ts").read_text()
        text = re.search(r"const TWIN_AND_EARTH\b[^=]*= \{(.*?)\}", editor, re.S)[1]
        offered = {live: float(cpc) for live, cpc in re.findall(r'"([\d.]+)": "([\d.]+)"', text)}
        self.assertEqual(offered, reference.values("twin_and_earth"))

    def test_the_integration_uses_the_same_figures(self):
        self.assertEqual(set(inference.COPPER), set(installation.SIZES))
        self.assertEqual(inference.COMMON_BREAKER, {(2.5, False): 20, (2.5, True): 32, (4, False): 32})
        self.assertEqual(reference.values("ze_tn_c_s")["TN-C-S"], reference.values("ze_by_earthing")["TN-C-S"])
        self.assertLessEqual(set(reference.values("ze_by_earthing")), set(installation.EARTHING))
        warming = reference.values("warming")
        self.assertAlmostEqual(1 + warming["per_degree"] * (warming["operating"] - 20), warming["factor"])
        home = installation.read({"board": "Main"})
        self.assertEqual(home.temperature_factor, warming["factor"])


if __name__ == "__main__":
    unittest.main()
