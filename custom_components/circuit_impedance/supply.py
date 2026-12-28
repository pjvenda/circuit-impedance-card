"""Works out where the supply estimate gets its readings from.

Every sensor belongs to an item of the installation, so this only chooses
between them. No Home Assistant code belongs here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .const import (
    CONF_CURRENT,
    CONF_GRID_STATUS,
    CONF_INVERT,
    CONF_MIN_STEP,
    CONF_POWER,
    CONF_UPDATE_INTERVAL,
    CONF_VOLTAGE,
    DEFAULT_MIN_STEP,
    DEFAULT_UPDATE_INTERVAL,
)
from .installation import Installation, Item

# The same words as in src/live.ts
GRID_OFF = ("off", "false", "disconnected", "off_grid", "off-grid", "island")
NO_READING = ("unavailable", "unknown", "")


@dataclass(frozen=True)
class Supply:
    """The sensors and settings of the supply estimate."""

    voltage: str
    flow: str
    """Grid power or current."""
    is_power: bool
    invert: bool = False
    grid_status: str | None = None
    update_interval: float = DEFAULT_UPDATE_INTERVAL
    min_step: float = DEFAULT_MIN_STEP

    @property
    def measured(self) -> dict[str, Any]:
        """What the stored steps describe. Changing any of it starts again."""
        return {
            CONF_VOLTAGE: self.voltage,
            CONF_POWER: self.flow if self.is_power else None,
            CONF_CURRENT: None if self.is_power else self.flow,
            CONF_INVERT: self.invert,
        }


def single(value: Any) -> str | None:
    """The sensor, if there is exactly one.

    Several that are added up change at different moments, which looks like
    load steps that did not happen.
    """
    if isinstance(value, list):
        return value[0] if len(value) == 1 else None
    return value


def grid_of(home: Installation) -> Item | None:
    return next((item for item in home.items if item.kind == "grid"), None)


def grid_status(home: Installation) -> str | None:
    """The grid's own sensor, or else the gateway's."""
    items = sorted(home.items, key=lambda item: item.kind != "grid")
    return next(
        (i.sensors[CONF_GRID_STATUS] for i in items if i.sensors.get(CONF_GRID_STATUS)), None
    )


def grid_connected(state: str) -> bool | None:
    """What a grid status says. None when there is no reading."""
    state = state.strip().lower()
    return None if state in NO_READING else state not in GRID_OFF


def supply(home: Installation | None) -> Supply | str:
    """The supply's sensors, or why its resistance cannot be estimated."""
    if home is None:
        return "the installation has not been described"
    grid = grid_of(home)
    if grid is None:
        return "there is no grid"
    flows = {key: grid.sensors[key] for key in (CONF_POWER, CONF_CURRENT) if grid.sensors.get(key)}
    if not flows:
        return "the grid has no power or current sensor"
    key = next((key for key in flows if single(flows[key])), None)
    if key is None:
        return "the grid has several power or current sensors, and only one can be used"
    volts = grid.sensors.get(CONF_VOLTAGE) or home.root.sensors.get(CONF_VOLTAGE)
    if not volts:
        return "neither the first item nor the grid has a voltage sensor"
    voltage = single(volts)
    if voltage is None:
        return "there are several voltage sensors, and only one can be used. Put that one on the grid"
    return Supply(
        voltage=voltage,
        flow=single(flows[key]),
        is_power=key == CONF_POWER,
        invert=bool(grid.sensors.get(CONF_INVERT)),
        grid_status=grid_status(home),
        update_interval=grid.sensors.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL),
        min_step=grid.sensors.get(CONF_MIN_STEP, DEFAULT_MIN_STEP),
    )
