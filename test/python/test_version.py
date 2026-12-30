import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "dev"))

import version  # noqa: E402


class Order(unittest.TestCase):
    def test_numbers_sort_as_numbers(self):
        right = ["0.0.1", "0.0.9", "0.0.10", "0.1.0", "1.0.0"]
        self.assertEqual(sorted(reversed(right), key=version.order), right)

    def test_refuses_anything_else(self):
        for wrong in ("0.1", "v0.1.0", "0.1.0-beta.1", "0.1.0-0ab32c1", "latest"):
            with self.subTest(wrong), self.assertRaises(SystemExit):
                version.order(wrong)


class Released(unittest.TestCase):
    """In a small repo of its own, with one published build."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write("package.json", json.dumps({"version": "0.1.0"}))
        self.write("package-lock.json", json.dumps({
            "version": "0.1.0",
            "packages": {"": {"version": "0.1.0"}, "other": {"version": "0.1.0"}},
        }))
        self.write(version.FILES[2], json.dumps({"version": "0.1.0"}))
        self.write("src/card.ts", "1")
        self.write("test/formats/1.yaml", "format: 1")
        self.git("init", "-q")
        self.commit()
        self.assertEqual(version.problems(self.root), [])
        self.first = version.build(self.root)
        self.git("tag", f"v{self.first}")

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
        self.assertIn("already published", version.problems(self.root)[0])
        version.change("0.1.1", self.root)
        self.assertEqual(version.problems(self.root), [])
        # A dependency that happened to have the same version
        lock = json.loads((self.root / "package-lock.json").read_text())
        self.assertEqual(lock["packages"]["other"]["version"], "0.1.0")

    def test_a_version_never_goes_back(self):
        version.change("0.0.9", self.root)
        self.assertIn("older than 0.1.0", version.problems(self.root)[0])

    def test_a_released_format_stays_as_it_was(self):
        version.change("0.1.1", self.root)
        self.write("test/formats/2.yaml", "format: 2")
        self.commit()
        self.assertEqual(version.problems(self.root), [])
        self.write("test/formats/1.yaml", "changed")
        self.assertIn("test/formats/1.yaml is part of v0.1.0-", version.problems(self.root)[0])

    def test_a_release_is_another_name_for_a_build(self):
        self.assertRegex(self.first, r"^0\.1\.0-[0-9a-f]{7,}$")
        self.assertEqual(version.release(f"v{self.first}", self.root), self.first)
        self.assertEqual(version.release("v0.1.0", self.root), "0.1.0")
        for wrong in ("v0.1.1", "v0.1.0-abcdef0"):
            with self.subTest(wrong), self.assertRaises(SystemExit):
                version.release(wrong, self.root)
        self.git("tag", "v0.1.0")
        self.assertEqual(version.problems(self.root), [])

    def test_every_build_has_a_version_of_its_own(self):
        found = {self.first}
        for text in ("2", "3"):
            self.write("src/card.ts", text)
            found.add(changed := version.build(self.root))
            self.assertRegex(changed, r"^0\.1\.0-[0-9a-f]{7,}\.changed-[0-9a-f]{7}$")
            with self.assertRaises(SystemExit):
                version.release("v0.1.0", self.root)
        self.commit()
        found.add(version.build(self.root))
        self.assertEqual(len(found), 4)

    def test_a_commit_is_never_only_digits(self):
        real = version.git
        answer = lambda *a, **k: "0123456789ab" if a[0] == "rev-parse" else real(*a, **k)
        with mock.patch.object(version, "git", answer):
            self.assertEqual(version.build(self.root), "0.1.0-0123456789a")

    def test_every_file_has_the_same_version(self):
        self.write("package.json", json.dumps({"version": "0.2.0"}))
        with self.assertRaises(SystemExit):
            version.current(self.root)


class Current(unittest.TestCase):
    def test_this_repo_has_one_version(self):
        version.order(version.current())


if __name__ == "__main__":
    unittest.main()
