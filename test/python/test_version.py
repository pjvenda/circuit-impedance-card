import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "dev"))

import version  # noqa: E402


class Order(unittest.TestCase):
    def test_versions_for_testing_come_before_their_release(self):
        right = ["0.1.0-alpha.1", "0.1.0-beta.2", "0.1.0-beta.10", "0.1.0-rc.1", "0.1.0", "0.1.1-beta.1", "0.2.0"]
        self.assertEqual(sorted(reversed(right), key=version.order), right)

    def test_refuses_anything_else(self):
        for wrong in ("0.1", "v0.1.0", "0.1.0-beta", "0.1.0+local", "latest"):
            with self.subTest(wrong), self.assertRaises(SystemExit):
                version.order(wrong)


class Released(unittest.TestCase):
    """In a small repo of its own, with one release."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write("package.json", json.dumps({"version": "0.1.0-beta.1"}))
        self.write("package-lock.json", json.dumps({
            "version": "0.1.0-beta.1",
            "packages": {"": {"version": "0.1.0-beta.1"}, "other": {"version": "0.1.0-beta.1"}},
        }))
        self.write(version.FILES[2], json.dumps({"version": "0.1.0-beta.1"}))
        self.write("src/card.ts", "1")
        self.write("test/formats/1.yaml", "format: 1")
        self.git("init", "-q")
        self.commit()
        self.assertEqual(version.problems(self.root), [])
        self.git("tag", "v0.1.0-beta.1")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def git(self, *args):
        version.git("-c", "user.name=Test", "-c", "user.email=test@example.com", *args, root=self.root)

    def commit(self):
        self.git("add", ".")
        self.git("-c", "commit.gpgsign=false", "commit", "-qm", "Change")

    def test_changed_code_needs_a_new_version(self):
        self.assertEqual(version.problems(self.root), [])
        self.write("README.md", "Not in a release")
        self.commit()
        self.assertEqual(version.problems(self.root), [])
        self.write("src/card.ts", "2")
        self.commit()
        self.assertIn("already released", version.problems(self.root)[0])
        version.change("0.1.0-beta.2", self.root)
        self.assertEqual(version.problems(self.root), [])
        # A dependency that happened to have the same version
        lock = json.loads((self.root / "package-lock.json").read_text())
        self.assertEqual(lock["packages"]["other"]["version"], "0.1.0-beta.1")

    def test_a_version_never_goes_back(self):
        version.change("0.0.9", self.root)
        self.assertIn("older than 0.1.0-beta.1", version.problems(self.root)[0])

    def test_a_released_format_stays_as_it_was(self):
        version.change("0.1.0-beta.2", self.root)
        self.write("test/formats/2.yaml", "format: 2")
        self.commit()
        self.assertEqual(version.problems(self.root), [])
        self.write("test/formats/1.yaml", "changed")
        self.assertIn("test/formats/1.yaml is part of v0.1.0-beta.1", version.problems(self.root)[0])

    def test_a_test_build_names_its_commit(self):
        self.assertRegex(version.build(self.root), r"^0\.1\.0-beta\.1\+g[0-9a-f]{7}$")
        self.write("src/card.ts", "2")
        self.assertRegex(version.build(self.root), r"^0\.1\.0-beta\.1\+g[0-9a-f]{7}\.changed$")

    def test_every_file_has_the_same_version(self):
        self.write("package.json", json.dumps({"version": "0.2.0"}))
        with self.assertRaises(SystemExit):
            version.current(self.root)


class Current(unittest.TestCase):
    def test_this_repo_has_one_version(self):
        version.order(version.current())


if __name__ == "__main__":
    unittest.main()
