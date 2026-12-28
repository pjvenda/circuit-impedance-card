"""Loads parts of the integration that do not need Home Assistant."""

import importlib
import sys
import types
from pathlib import Path

ROOT = Path(__file__).parents[2]


def load(name):
    package = "circuit_impedance_alone"
    if package not in sys.modules:
        # A stand-in, because the real package imports Home Assistant
        module = types.ModuleType(package)
        module.__path__ = [str(ROOT / "custom_components/circuit_impedance")]
        sys.modules[package] = module
    return importlib.import_module(f"{package}.{name}")
