"""The version of the card and the integration, and checks that none is used twice.

The files have a number, such as 0.1.0. Every build adds its commit to it, such as
0.1.0-0ab32c1. A release is another name for one build: its number alone.

Usage: python3 dev/version.py          shows the full version of these files
       python3 dev/version.py 0.2.0    sets the number everywhere
       python3 dev/version.py check    compares the files with the published versions

The rules are in docs/development.md, under "Releasing".
"""

import json
import re
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).parents[1]
FILES = ("package.json", "package-lock.json", "custom_components/circuit_impedance/manifest.json")
# What decides the content of a release
SHIPPED = ("custom_components", "src", "package-lock.json", "vite.config.mjs")
# An example of each version of the installation format
FORMATS = "test/formats"
_NUMBER = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_TAG = re.compile(r"v(\d+\.\d+\.\d+)(?:-[0-9a-f]{7,40})?")


def order(number: str) -> tuple[int, ...]:
    if not (match := _NUMBER.fullmatch(number)):
        raise SystemExit(f"{number} is not a number such as 0.2.0")
    return tuple(map(int, match.groups()))


def current(root: Path = ROOT) -> str:
    """The one number of both parts, without the commit."""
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
    number, found = current(root), []
    order(number)
    tags = {tag: m[1] for tag in git("tag", "--list", "v*", root=root).split() if (m := _TAG.fullmatch(tag))}
    if tags and order(number) < order(newest := max(tags.values(), key=order)):
        found.append(f"{number} is older than {newest}, which is already published")
    # A build and the release named after it have the same number and the same code
    for tag in (tag for tag, used in tags.items() if used == number):
        changed = git("diff", "--name-only", tag, "--", *SHIPPED, root=root)
        if changed:
            found.append(
                f"{number} is already published as {tag}, but these files changed since. "
                f"Set the next number with dev/version.py: {', '.join(changed.split())}"
            )
    for tag in tags:
        changed = git("diff", "--name-only", "--diff-filter=a", tag, "--", FORMATS, root=root)
        for name in changed.split():
            found.append(
                f"{name} is part of {tag}, so it must stay as it was. For a change to the "
                "format, see Format versions in docs/schema.md"
            )
    return list(dict.fromkeys(found))


def build(root: Path = ROOT) -> str:
    """The full version, which no other code has."""
    commit, length = git("rev-parse", "HEAD", root=root), 7
    # Home Assistant would read digits alone as a number
    while commit[:length].isdigit():
        length += 1
    full = f"{current(root)}-{commit[:length]}"
    if not git("status", "--porcelain", "--", *SHIPPED, root=root):
        return full
    # Not in any commit, so named after the content
    content = sha256()
    for name in git("ls-files", "-co", "--exclude-standard", "--", *SHIPPED, root=root).splitlines():
        path = root / name
        content.update(f"{name}\0".encode() + (path.read_bytes() if path.is_file() else b"") + b"\0")
    return f"{full}.changed-{content.hexdigest()[:7]}"


def release(tag: str, root: Path = ROOT) -> str:
    """The version to publish under a tag: the full one, or its number alone."""
    wanted, full = tag.removeprefix("v"), build(root)
    if ".changed-" in full:
        raise SystemExit(f"Commit the changes first. This is {full}")
    if wanted not in (full, current(root)):
        raise SystemExit(f"The tag is {tag}, but this is {full}")
    return wanted


if __name__ == "__main__":
    match sys.argv[1:]:
        case []:
            print(build())
        case ["check"]:
            if found := problems():
                raise SystemExit("\n".join(found))
            print(f"{build()} can be used")
        case [new]:
            change(new)
            print(f"The number is now {new}")
        case _:
            raise SystemExit(__doc__)
