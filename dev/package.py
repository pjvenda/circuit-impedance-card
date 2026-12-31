"""Packs the integration with the built card inside, as the Marketplace installs it.

The Marketplace unpacks the file into custom_components/circuit_impedance, so the files are
at its top level. Usage: python3 dev/package.py [tag of the release]

The version in the package is the full one, such as 0.1.0-0ab32c1, or 0.1.0 for a
release with the tag v0.1.0. Either way, "build" in its manifest.json is the full
one. Home Assistant shows it in the diagnostics.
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


def package(output: Path, number: str, build: str) -> None:
    if not CARD.is_file():
        raise SystemExit("Build the card first: npm run build")
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, path in files().items():
            info = zipfile.ZipInfo(name, WHEN)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            content = path.read_bytes()
            if name == "manifest.json":
                content = json.dumps({**json.loads(content), "version": number, "build": build}, indent=2).encode()
            archive.writestr(info, content)


if __name__ == "__main__":
    full = version.build()
    wanted = version.release(sys.argv[1]) if len(sys.argv) > 1 else full
    package(OUTPUT, wanted, full)
    print(f"{OUTPUT.relative_to(ROOT)}, version {wanted}, build {full}")
