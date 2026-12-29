import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "dev"))

import package  # noqa: E402


class Package(unittest.TestCase):
    def test_both_parts_have_the_same_version(self):
        self.assertTrue(package.version())

    def test_hacs_finds_the_integration_with_the_card_in_it(self):
        with tempfile.TemporaryDirectory() as folder:
            card, output = Path(folder, "circuit-impedance-card.js"), Path(folder, "out.zip")
            card.write_text("built")
            with mock.patch.object(package, "CARD", card):
                package.package(output)
                again = output.read_bytes()
                package.package(output)
            self.assertEqual(output.read_bytes(), again)
            with zipfile.ZipFile(output) as archive:
                names = archive.namelist()
                self.assertEqual(archive.read("frontend/circuit-impedance-card.js"), b"built")
                domain = json.loads(archive.read("manifest.json"))["domain"]
        self.assertEqual(domain, "circuit_impedance")
        for name in ("__init__.py", "reference.json", "translations/en.json", "brand/icon.png"):
            self.assertIn(name, names)
        self.assertFalse([n for n in names if "__pycache__" in n or n.endswith((".pyc", ".gitkeep"))])
        hacs = json.loads((ROOT / "hacs.json").read_text())
        self.assertEqual((hacs["zip_release"], hacs["filename"]), (True, package.OUTPUT.name))

    def test_refuses_without_a_built_card(self):
        with mock.patch.object(package, "CARD", Path("nowhere.js")), self.assertRaises(SystemExit):
            package.package(Path("unused.zip"))


if __name__ == "__main__":
    unittest.main()
