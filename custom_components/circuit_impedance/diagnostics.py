"""Settings and stored steps, for choosing thresholds. Leaves out entity names."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from . import CircuitImpedanceEntry
from .collector import Collector
from .const import CONF_CURRENT, CONF_POWER
from .estimates import Supply, supply
from .saving import stored


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CircuitImpedanceEntry
) -> dict[str, Any]:
    home = stored(entry)
    found: dict[str, Any] = {
        "note": "The steps are readings from a real house. Do not post them publicly.",
        "estimates": [
            {"of": home.item(item).kind if item else "supply", **_describe(collector)}
            for item, collector in entry.runtime_data.items()
        ],
    }
    if isinstance(reason := supply(home), str):
        found["no_supply_estimate"] = reason
    return found


def _describe(collector: Collector) -> dict[str, Any]:
    source = collector.source
    if isinstance(source, Supply):
        more = {"has_grid_status": source.grid_status is not None}
    else:
        more = {"items_between": len(source.between), "has_check_meter": source.check is not None}
    return {
        "uses": CONF_POWER if source.is_power else CONF_CURRENT,
        "invert": source.invert,
        **more,
        "settings": asdict(collector.estimator.settings),
        "status": str(collector.status),
        "drift": {"change": collector.change_percent, **collector.drift},
        "results": collector.estimator.dump(),
    }
