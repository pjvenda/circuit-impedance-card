"""Packs the integration with the built card inside, as HACS installs it.

HACS unpacks the file into custom_components/circuit_impedance, so the files are
at its top level. Usage: python3 dev/package.py [version the release must have]

Without a version it is a test build. Its version then ends with the commit, such
as 0.1.0-beta.1+g1a2b3c4, so it cannot be mistaken for a release.
"""

import json
import sys
import zipfile
from pathlib import Path

import version

ROOT = Path(__file__).parents[1]
INTEGRATION = ROOT / "custom_components/circuit_impedance"
CARD = ROOT / "dist/circuit-impedance-card.js"
OUTPUT = ROOT / "dist/circuit_impedance.zip"
# The same content always gives the same file
WHEN = (2020, 1, 1, 0, 0, 0)


def files() -> dict[str, Path]:
    """What goes in the package, by its name there."""
    found = {
        path.relative_to(INTEGRATION).as_posix(): path
        for path in sorted(INTEGRATION.rglob("*"))
        if path.is_file()
        and not {"__pycache__", "frontend"} & set(path.relative_to(INTEGRATION).parts)
    }
    return {**found, f"frontend/{CARD.name}": CARD}


def package(output: Path, number: str) -> None:
    if not CARD.is_file():
        raise SystemExit("Build the card first: npm run build")
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, path in files().items():
            info = zipfile.ZipInfo(name, WHEN)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            content = path.read_bytes()
            if name == "manifest.json":
                content = json.dumps({**json.loads(content), "version": number}, indent=2).encode()
            archive.writestr(info, content)


if __name__ == "__main__":
    wanted = sys.argv[1].removeprefix("v") if len(sys.argv) > 1 else version.build()
    if len(sys.argv) > 1 and wanted != version.current():
        raise SystemExit(f"The release is {wanted}, but the files have version {version.current()}")
    package(OUTPUT, wanted)
    print(f"{OUTPUT.relative_to(ROOT)}, version {wanted}")
