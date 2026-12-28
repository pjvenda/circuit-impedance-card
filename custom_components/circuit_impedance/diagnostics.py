"""Settings and stored steps, for choosing thresholds. Leaves out entity names."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from . import CircuitImpedanceEntry, installation_of
from .const import CONF_CURRENT, CONF_POWER
from .supply import supply


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CircuitImpedanceEntry
) -> dict[str, Any]:
    collector = entry.runtime_data
    if collector is None:
        return {"note": f"No estimate: {supply(installation_of(entry))}"}
    return {
        "note": "The steps are readings from a real house. Do not post them publicly.",
        "uses": CONF_POWER if collector.supply.is_power else CONF_CURRENT,
        "invert": collector.supply.invert,
        "has_grid_status": collector.supply.grid_status is not None,
        "settings": asdict(collector.estimator.settings),
        "status": str(collector.status),
        "results": collector.estimator.dump(),
    }
