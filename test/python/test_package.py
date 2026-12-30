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
    def test_hacs_finds_the_integration_with_the_card_in_it(self):
        with tempfile.TemporaryDirectory() as folder:
            card, output = Path(folder, "circuit-impedance-card.js"), Path(folder, "out.zip")
            card.write_text("built")
            with mock.patch.object(package, "CARD", card):
                package.package(output, "9.9.9", "9.9.9-abc1234")
                again = output.read_bytes()
                package.package(output, "9.9.9", "9.9.9-abc1234")
            self.assertEqual(output.read_bytes(), again)
            with zipfile.ZipFile(output) as archive:
                names = archive.namelist()
                self.assertEqual(archive.read("frontend/circuit-impedance-card.js"), b"built")
                manifest = json.loads(archive.read("manifest.json"))
        self.assertEqual((manifest["domain"], manifest["version"]), ("circuit_impedance", "9.9.9"))
        self.assertEqual(manifest["build"], "9.9.9-abc1234")
        for name in ("__init__.py", "reference.json", "translations/en.json", "brand/icon.png"):
            self.assertIn(name, names)
        self.assertFalse([n for n in names if "__pycache__" in n or n.endswith((".pyc", ".gitkeep"))])
        hacs = json.loads((ROOT / "hacs.json").read_text())
        self.assertEqual((hacs["zip_release"], hacs["filename"]), (True, package.OUTPUT.name))

    def test_refuses_without_a_built_card(self):
        with mock.patch.object(package, "CARD", Path("nowhere.js")), self.assertRaises(SystemExit):
            package.package(Path("unused.zip"), "9.9.9", "9.9.9-abc1234")


if __name__ == "__main__":
    unittest.main()
