"""Settings and stored steps, for choosing thresholds. Leaves out entity names."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from . import CircuitImpedanceEntry
from .const import CONF_GRID_STATUS, CONF_INVERT, CONF_POWER


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CircuitImpedanceEntry
) -> dict[str, Any]:
    collector = entry.runtime_data
    return {
        "note": "The steps are readings from a real house. Do not post them publicly.",
        "uses": CONF_POWER if CONF_POWER in entry.data else "current",
        "invert": entry.data[CONF_INVERT],
        "has_grid_status": CONF_GRID_STATUS in entry.data,
        "settings": asdict(collector.estimator.settings),
        "status": str(collector.status),
        "results": collector.estimator.dump(),
    }
