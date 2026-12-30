"""The version of the card and the integration, and checks that none is used twice.

Usage: python3 dev/version.py          shows it
       python3 dev/version.py 0.2.0    sets it everywhere
       python3 dev/version.py check    compares the files with the released versions

The rules are in README.md, under "Releasing".
"""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
FILES = ("package.json", "package-lock.json", "custom_components/circuit_impedance/manifest.json")
# What decides the content of a release
SHIPPED = ("custom_components", "src", "package-lock.json", "vite.config.mjs")
# An example of each version of the installation format
FORMATS = "test/formats"
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta|rc)\.(\d+))?")


def order(version: str) -> tuple:
    """Sorts versions. Those for testing come before the release they lead to."""
    if not (match := _VERSION.fullmatch(version)):
        raise SystemExit(f"{version} is not a version such as 0.2.0 or 0.2.0-beta.1")
    *numbers, stage, count = match.groups()
    return (*map(int, numbers), stage or "stable", int(count or 0))


def current(root: Path = ROOT) -> str:
    """The one version of both parts."""
    found = {}
    for name in FILES:
        data = json.loads((root / name).read_text())
        found[name] = data["version"]
        if "packages" in data:
            found[f"{name}, packages"] = data["packages"][""]["version"]
    if len(set(found.values())) != 1:
        raise SystemExit("The versions differ: " + ", ".join(f"{k} has {v}" for k, v in found.items()))
    return next(iter(found.values()))


def change(new: str, root: Path = ROOT) -> None:
    order(new)
    old = current(root)
    for name in FILES:
        path = root / name
        # Only the first ones in the lock file are ours. The rest are dependencies
        count = 2 if name == "package-lock.json" else 1
        path.write_text(path.read_text().replace(f'"version": "{old}"', f'"version": "{new}"', count))
    if current(root) != new:
        raise SystemExit("The version was not changed everywhere")


def git(*args: str, root: Path = ROOT) -> str:
    return subprocess.run(
        ("git", *args), cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()


def problems(root: Path = ROOT) -> list[str]:
    """Why these files cannot have this version."""
    version, found = current(root), []
    order(version)
    tags = [tag for tag in git("tag", "--list", "v*", root=root).split() if _VERSION.fullmatch(tag[1:])]
    if f"v{version}" in tags:
        changed = git("diff", "--name-only", f"v{version}", "--", *SHIPPED, root=root)
        if changed:
            found.append(
                f"{version} is already released, but these files changed since. "
                f"Set the next version with dev/version.py: {', '.join(changed.split())}"
            )
    elif tags and order(version) < order(newest := max((t[1:] for t in tags), key=order)):
        found.append(f"{version} is older than {newest}, which is already released")
    for tag in tags:
        changed = git("diff", "--name-only", "--diff-filter=a", tag, "--", FORMATS, root=root)
        for name in changed.split():
            found.append(
                f"{name} is part of {tag}, so it must stay as it was. For a change to the "
                "format, see Format versions in docs/schema.md"
            )
    return list(dict.fromkeys(found))


def build(root: Path = ROOT) -> str:
    """The version for a package made outside a release, which names its commit."""
    version = current(root)
    try:
        commit = git("rev-parse", "--short=7", "HEAD", root=root)
        changed = git("status", "--porcelain", "--", *SHIPPED, root=root)
    except (OSError, subprocess.CalledProcessError):
        return f"{version}+local"
    return f"{version}+g{commit}" + (".changed" if changed else "")


if __name__ == "__main__":
    match sys.argv[1:]:
        case []:
            print(current())
        case ["check"]:
            if found := problems():
                raise SystemExit("\n".join(found))
            print(f"{current()} can be used")
        case [new]:
            change(new)
            print(f"The version is now {new}")
        case _:
            raise SystemExit(__doc__)
