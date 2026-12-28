"""Writes docs/reference.md from the library of published figures."""

import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "test/python"))

from alone import load  # noqa: E402

(ROOT / "docs/reference.md").write_text(load("reference").document(), encoding="utf-8")
