import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from alone import load  # noqa: E402

installation, editing, forms = load("installation"), load("editing"), load("forms")
Invalid = installation.InvalidInstallation
ROOT = Path(__file__).parents[2]


def home(*items):
    return installation.read({"board": "Main", "connected": [{"grid": "Grid"}, *items]})


def order(house):
    return [i.name for i in house.items]


class Fields(unittest.TestCase):
    def test_saving_only_the_fields_of_a_form_changes_nothing(self):
        for path in (ROOT / "test/installations").glob("*.yaml"):
            house = installation.read(installation.load_yaml(path.read_text()))
            for item in house.items:
                with self.subTest(path.stem, item=item.id):
                    values = forms.shown_values(item)
                    form = {}
                    for section, names in forms.form_fields(item).items():
                        found = values if section == "" else values.get(section, {})
                        entered = {name: found[name] for name in names if name in found}
                        form |= entered if section == "" else {section: entered}
                    self.assertEqual(editing.put(house, forms.changed(item, form)), house)

    def test_the_diagram_can_show_every_field_and_kind(self):
        source = (ROOT / "src/edit.ts").read_text()
        for kind in installation.KINDS:
            self.assertRegex(source, rf"\n  {kind}: {{ name:")
            for parent in (None, "any"):
                item = installation.Item(id="x", kind=kind, name="X", parent=parent)
                for section, names in forms.form_fields(item).items():
                    start = source.index(f'\n  {section or chr(34) * 2}: {{\n', source.index("const FIELDS"))
                    shown = source[start : source.index("\n  },", start)]
                    for name in names:
                        self.assertIn(f"\n    {name}: {{", shown, (kind, section))

    def test_the_diagram_offers_every_size(self):
        source = (ROOT / "src/edit.ts").read_text()
        offered = re.search(r'unit: "mm²",\s+options: same\(\[(.*?)\]', source)[1]
        self.assertEqual([float(size) for size in re.findall(r'"(.+?)"', offered)], list(installation.SIZES))

    def test_only_a_valid_place_and_kind(self):
        house = home(
            {"circuit": "A", "connected": [{"spur": "B"}]}, {"circuit": "C"}, {"plug": "P"}
        )
        house = editing.remove(house, "p", with_connected=False)
        item = house.item("a")
        forms.check_place(house, item, {"kind": "spur", "connected_to": "c"})
        for form in (
            {"kind": "grid"},
            {"connected_to": "a"},
            {"connected_to": "b"},
            {"connected_to": "grid"},
            {"connected_to": "gone"},
        ):
            with self.subTest(form), self.assertRaises(Invalid):
                forms.check_place(house, item, form)
        with self.assertRaises(Invalid):
            forms.check_place(house, house.root, {"connected_to": "a"})


class Move(unittest.TestCase):
    def test_what_is_connected_comes_along(self):
        house = home({"circuit": "A", "connected": [{"spur": "S"}]}, {"circuit": "B"})
        moved = editing.move(house, "a", 1)
        self.assertEqual(order(moved), ["Main", "Grid", "B", "A", "S"])
        self.assertEqual(moved.item("s").parent, "a")
        self.assertEqual(editing.move(moved, "a", -1), house)

    def test_circuits_and_supplies_are_apart(self):
        house = home({"circuit": "A"}, {"battery": "X"}, {"circuit": "B"}, {"solar": "Y"})
        self.assertEqual(order(editing.move(house, "a", 1)), ["Main", "Grid", "B", "X", "A", "Y"])
        self.assertEqual(order(editing.move(house, "y", -1)), ["Main", "Grid", "A", "Y", "B", "X"])

    def test_not_past_the_ends(self):
        house = home({"circuit": "A"}, {"circuit": "B"})
        for id, by in (("a", -1), ("b", 1), ("grid", 1), ("main", 1)):
            self.assertFalse(editing.can_move(house, id, by))
            self.assertEqual(editing.move(house, id, by), house)
        self.assertTrue(editing.can_move(house, "a", 1))


if __name__ == "__main__":
    unittest.main()
