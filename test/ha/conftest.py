import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[2]))


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Lets Home Assistant load custom_components/ from this repo."""


@pytest.fixture(scope="session", autouse=True)
def mock_bluetooth_adapters():
    """Replaces the test package's version, which breaks when the Bluetooth
    library it patches changes. Nothing here uses Bluetooth."""
