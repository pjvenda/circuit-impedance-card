import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path[:0] = [str(Path(__file__).parent), str(ROOT / "dev")]

from alone import load  # noqa: E402
from card_examples import examples  # noqa: E402

card_config = load("card").card_config
installation = load("installation")


def card(*items, setup=None, **top):
    home = installation.read({"board": "Main", **top, "connected": list(items)})
    config = card_config(home, setup)
    return config, {node["id"]: node for node in config["nodes"] + config["sources"]}


GRID = {"grid": "Grid", "ze": 0.35}


class Card(unittest.TestCase):
    def test_the_shared_examples_are_up_to_date(self):
        written = (ROOT / "test/installations/card.json").read_text(encoding="utf-8")
        self.assertEqual(written, examples(), "run python3 dev/card_examples.py")

    def test_the_cable_from_the_grid_leads_to_the_first_item(self):
        config, nodes = card({**GRID, "cable": "25/16, 3 m"})
        self.assertEqual(nodes["main"]["cable"], {"live": 25, "cpc": 16, "length": 3})
        self.assertNotIn("parent", nodes["main"])
        self.assertEqual(config["supply"], {"voltage": 230, "name": "Grid", "ze": 0.35})

    def test_guesses_and_gaps_are_marked(self):
        config, nodes = card({"grid": "Grid"}, {"circuit": "A", "cable": "2.5 mm², 25 m"}, {"circuit": "B"})
        self.assertEqual(config["supply"]["ze"], 0.64)
        self.assertIn("98% of existing", config["supply"]["guess"])
        self.assertEqual(nodes["a"]["cable"], {"live": 2.5, "cpc": 1.5, "length": 25})
        self.assertEqual(nodes["a"]["inferred"], ["cpc", "ring"])
        self.assertIn("treating it as a radial", nodes["a"]["guess"])
        self.assertTrue(nodes["b"]["missing"] and nodes["main"]["missing"])
        self.assertNotIn("cable", nodes["b"])

    def test_known_parts_of_a_cable_are_kept(self):
        _, nodes = card(GRID, {"circuit": "A", "cable": "ring 2.5/1.5"})
        self.assertEqual(nodes["a"]["known"], "ring 2.5/1.5")

    def test_breakers(self):
        config, nodes = card(
            {**GRID, "breaker": {"device": "fuse", "rating": 80, "max_zs": 0.5}},
            {"circuit": "A", "breaker": "32", "connected": [{"spur": "Spur"}]},
            {"circuit": "B"}, {"circuit": "C", "breaker": {"type": "B"}},
        )
        self.assertEqual(nodes["main"]["protection"], {"rating": 80, "max_zs": 0.5})
        self.assertEqual(nodes["a"]["protection"], {"rating": 32})
        self.assertNotIn("protection", nodes["spur"])
        # The breaker of the grid is not passed on, and a type alone is not enough
        self.assertIsNone(nodes["b"]["protection"])
        self.assertIsNone(nodes["c"]["protection"])

    def test_a_breaker_is_passed_on_past_something_that_can_supply(self):
        charger = {"circuit": "Car", "supply": True, "breaker": "B40", "connected": [{"spur": "Spur"}]}
        _, nodes = card(GRID, {"board": "Garage", "breaker": "B50", "connected": [charger]})
        # As in Installation.breaker: the charger's own one is not passed on
        self.assertEqual(nodes["car"]["protection"]["rating"], 40)
        self.assertEqual(nodes["spur"]["protection"]["rating"], 50)

    def test_guessed_breakers_are_only_words(self):
        _, nodes = card(GRID, {"circuit": "A", "cable": "ring 2.5/1.5, 40 m"})
        self.assertIsNone(nodes["a"]["protection"])
        self.assertTrue(any("Breaker ≈ 32 A" in note for note in nodes["a"]["notes"]))

    def test_sources_and_backup(self):
        home = installation.read(installation.load_yaml((ROOT / "test/installations/partial-backup.yaml").read_text()))
        battery = card_config(home)["sources"][0]
        self.assertEqual((battery["type"], battery["connects_to"]), ("battery", "backup_gateway"))
        self.assertEqual(battery["backup"], ["backup_gateway"])
        self.assertTrue(battery["ze_unknown"])
        _, nodes = card(GRID, {"solar": "Roof"}, {"battery": "Battery"})
        self.assertFalse("backup" in nodes["roof"] or "backup" in nodes["battery"])

    def test_no_grid(self):
        config, nodes = card({"battery": "Battery", "ze": 0.1}, {"solar": "Roof"}, setup={"power": "sensor.a"})
        self.assertEqual(config["supply"], {"voltage": 230, "name": "No grid", "off_grid": True})
        self.assertEqual(nodes["battery"]["backup"], "all")
        self.assertNotIn("backup", nodes["roof"])

    def test_something_that_can_supply(self):
        charger = {"circuit": "Car", "supply": True, "sensors": {"power": "sensor.car"}}
        config, nodes = card(GRID, charger)
        self.assertEqual([s["type"] for s in config["sources"]], ["other"])
        self.assertNotIn("invert", nodes["car"])
        config, nodes = card(GRID, {**charger, "connected": [{"plug": "P"}]})
        self.assertEqual(config["sources"], [])
        self.assertTrue(nodes["car"]["invert"])

    def test_setup_sensors_fill_gaps_only(self):
        setup = {"voltage": "sensor.v", "power": "sensor.p", "invert": True, "grid_status": "binary_sensor.g"}
        config, nodes = card(GRID, setup=setup)
        self.assertEqual((config["supply"]["power"], config["supply"]["invert"]), ("sensor.p", True))
        self.assertEqual((nodes["main"]["voltage"], config["grid_status"]), ("sensor.v", "binary_sensor.g"))
        config, nodes = card({**GRID, "sensors": {"current": "sensor.own"}}, setup=setup,
                             sensors={"voltage": "sensor.board"})
        self.assertEqual(config["supply"]["current"], "sensor.own")
        self.assertFalse({"power", "invert"} & set(config["supply"]))
        self.assertEqual(nodes["main"]["voltage"], "sensor.board")

    def test_discrepancies_and_tests_are_sent(self):
        _, nodes = card(GRID, {"circuit": "A", "cable": "radial 2.5/1.5, 25 m", "breaker": "B32",
                               "tests": [{"date": "2026-05-01", "zs": 0.86}]}, {"plug": "P"})
        self.assertIn("20 A is common", nodes["a"]["discrepancies"][0])
        self.assertEqual(nodes["a"]["measured"], {"zs": 0.86, "date": "2026-05-01"})
        self.assertTrue(nodes["p"]["plug"])
        self.assertNotIn("missing", nodes["p"])


if __name__ == "__main__":
    unittest.main()
