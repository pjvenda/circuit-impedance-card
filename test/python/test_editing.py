import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(Path(__file__).parent))

from alone import load  # noqa: E402

installation, editing, overview = load("installation"), load("editing"), load("overview")
read, write = installation.read, installation.write
Invalid = installation.InvalidInstallation


def example(name):
    return read(installation.load_yaml((ROOT / f"test/installations/{name}.yaml").read_text()))


def home(*items):
    return read({"board": "Main", "connected": [{"grid": "Grid"}, *items]})


def names(house):
    return [(i.name, i.parent) for i in house.items]


class Merge(unittest.TestCase):
    def test_same_file_without_ids_changes_nothing(self):
        for path in (ROOT / "test/installations").glob("*.yaml"):
            with self.subTest(path.stem):
                now = example(path.stem)
                result = editing.changes(now, editing.merge(now, example(path.stem)))
                self.assertEqual((result.added, result.changed, result.removed), ([], [], []))

    def test_sensors_and_ids_are_kept(self):
        now = home({"circuit": "Lights", "id": "l1", "sensors": {"power": "sensor.a"}})
        new = editing.merge(now, home({"circuit": "lights", "breaker": "B6"}))
        self.assertEqual(new.item("l1").sensors, {"power": "sensor.a"})
        self.assertEqual(editing.changes(now, new).changed, ["lights"])

    def test_renamed_with_its_id(self):
        now = home({"circuit": "Lights", "id": "l1", "sensors": {"power": "sensor.a"}})
        new = editing.merge(now, home({"circuit": "Upstairs", "id": "l1"}))
        self.assertEqual(new.item("l1").name, "Upstairs")
        self.assertEqual(new.item("l1").sensors, {"power": "sensor.a"})

    def test_a_different_item_never_takes_over_an_id(self):
        now = home({"circuit": "Sockets", "sensors": {"power": "sensor.a"}}, {"board": "Shed"})
        # The same name, but on another board
        new = editing.merge(now, home({"board": "Shed", "connected": [{"circuit": "Sockets"}]}))
        self.assertEqual([(i.id, i.sensors) for i in new.items if i.name == "Sockets"], [("sockets_2", {})])
        self.assertEqual(editing.changes(now, new).removed, ["Sockets"])

    def test_two_with_the_same_name_and_place_are_not_matched(self):
        now = home({"circuit": "Sockets", "sensors": {"power": "sensor.a"}})
        new = editing.merge(now, home({"circuit": "Sockets"}, {"circuit": "Sockets"}))
        self.assertEqual([i.sensors for i in new.items if i.name == "Sockets"], [{}, {}])
        self.assertNotIn("sockets", [i.id for i in new.items])


class Parts(unittest.TestCase):
    def test_insert_a_board(self):
        now = home({"circuit": "Lights"})
        new = editing.insert(now, "main", {"board": "Shed", "connected": [{"circuit": "Lights", "id": "lights"}]})
        self.assertEqual(names(new)[-2:], [("Shed", "main"), ("Lights", "shed")])
        self.assertEqual(new.items[-1].id, "lights_2")
        self.assertEqual(new.items[:3], now.items)

    def test_insert_names_only(self):
        fixes = []
        new = editing.insert(home(), "main", ["Lights", "Oven"], fixes)
        self.assertEqual(names(new)[-2:], [("Lights", "main"), ("Oven", "main")])
        self.assertEqual(len(fixes), 2)

    def test_insert_is_checked_as_a_whole(self):
        with self.assertRaisesRegex(Invalid, "Only one grid"):
            editing.insert(home(), "main", {"board": "Shed", "connected": [{"grid": "Other"}]})
        with self.assertRaisesRegex(Invalid, "nothing can be connected to a grid"):
            editing.insert(home(), "grid", {"circuit": "A"})

    def test_part_keeps_its_meaning(self):
        part = editing.extract(example("gateway"), "utility_room")
        self.assertEqual(part["breaker"], "B32")
        self.assertNotIn("voltage", part)
        board = editing.extract(example("gateway"), "consumer_unit", sensors=True)
        moved = editing.insert(home(), "main", board)
        self.assertEqual(moved.item("consumer_unit").parent, "main")
        self.assertEqual(moved.item("freezer_plug").sensors["power"], "sensor.freezer_power")

    def test_text_can_be_imported_again(self):
        for path in (ROOT / "test/installations").glob("*.yaml"):
            now = example(path.stem)
            text = installation.to_yaml(editing.extract(now, now.root.id, sensors=True))
            self.assertEqual(read(installation.load_yaml(text)), now)

    def test_remove(self):
        now = home({"board": "Shed", "connected": [{"circuit": "A"}, {"circuit": "B"}]})
        self.assertEqual(names(editing.remove(now, "shed", with_connected=True))[1:], [("Grid", "main")])
        kept = editing.remove(now, "shed", with_connected=False)
        self.assertEqual(names(kept)[2:], [("A", "main"), ("B", "main")])
        with self.assertRaisesRegex(Invalid, "cannot be removed"):
            editing.remove(now, "main", with_connected=True)


def words(house):
    """Each item in words, by name."""
    return {item["name"]: item["text"] for item in overview.overview(house)["items"]}


class Words(unittest.TestCase):
    def test_guesses_are_marked(self):
        text = words(read({"board": "Main", "connected": [
            {"grid": "Grid", "ze": 0.8, "cable": "25/16, 3 m"},
            {"circuit": "Known", "cable": "radial 2.5/1.5, 25 m", "breaker": "B20"},
            {"circuit": "Unsaid", "cable": "2.5/1.5, 25 m"},
            {"circuit": "Partly", "cable": "radial 2.5 mm²", "r1_r2": 0.48775},
        ]}))
        self.assertEqual(text["Known"], "B20 · radial 2.5/1.5, 25 m · Zs (L-E) 1.39 Ω")
        self.assertEqual(text["Unsaid"], "2.5/1.5, 25 m · Zs (L-E) ≈ 1.39 Ω")
        self.assertTrue(text["Partly"].startswith(
            "breaker unknown, perhaps ≈ 20 A · radial 2.5 mm² · ≈ 1.5 mm² earth · ≈ 25 m"))

    def test_discrepancies_are_listed(self):
        found = overview.overview(home({"circuit": "A", "cable": "radial 2.5/1.5", "breaker": "B32"}))
        (one,) = found["discrepancies"]
        self.assertEqual(one["name"], "A")
        self.assertTrue(one["text"].startswith("The breaker is entered as 32 A"))

    def test_sources_are_named(self):
        now = home({"circuit": "A", "cable": "ring 2.5 mm²"})
        self.assertIn("which do not replace BS 7671", overview.overview(now)["source"])
        found = overview.infer(now)["a"]
        self.assertIn("[NAPIT, 2006](https://", " ".join(overview.explain(found)))

    def test_calculated_zs_says_what_it_rests_on(self):
        now = read({"board": "Main", "connected": [
            {"grid": "Grid", "ze": 0.8, "cable": "25/16, 3 m"},
            {"circuit": "A", "cable": "2.5/1.5, 25 m"}, {"board": "B", "connected": [
                {"circuit": "C", "cable": "radial 2.5/1.5, 25 m"}]},
        ]})
        found = overview.infer(now)
        calculated, basis = overview.calculated(now.item("a"), found["a"])
        self.assertEqual(calculated, "Calculated Zs (line-earth): ≈ 1.39 Ω")
        self.assertTrue(basis.startswith("That rests on a guess: "))
        (least,) = overview.calculated(now.item("c"), found["c"])
        self.assertIn("at least 1.39 Ω. Cable not known for B", least)
        self.assertEqual(overview.calculated(now.item("grid"), found["grid"]), [])

    def test_each_ze_guess_names_its_own_source(self):
        for earthing, source in (("TN-S", "IET, 2018"), ("TN-C-S", "NICEIC, 2026"), (None, "IET, 2018")):
            now = read({"board": "Main", "connected": [{"grid": "Grid", "earthing": earthing}]})
            text = overview.explain(overview.infer(now)["grid"])[0]
            self.assertIn(f"Source: [{source}]", text)

    def test_missing_cables_give_a_least_value(self):
        text = words(read({"board": "Main", "connected": [
            {"grid": "Grid", "earthing": "TT"}, {"circuit": "A", "cable": "radial 2.5/1.5, 25 m"}]}))
        self.assertIn("cables add at least 0.59 Ω", text["A"])

    def test_a_guess_is_never_called_the_least(self):
        text = words(read({"board": "Main", "connected": [
            {"grid": "Grid", "ze": 0.8}, {"circuit": "A", "cable": "2.5/1.5, 25 m"}, {"circuit": "B"},
        ]}))
        self.assertIn("Zs (L-E) ≈ 1.39 Ω plus unknown cables", text["A"])
        self.assertEqual(text["B"], "cable resistance unknown")


if __name__ == "__main__":
    unittest.main()
