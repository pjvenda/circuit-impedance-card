"""Moves the sensors of the first setup form into the installation.

Version 1 of an entry asked for the supply's sensors when it was added, apart
from those of the installation. No Home Assistant code belongs here.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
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
from .editing import put, starter
from .installation import SENSOR_LIMITS, Installation, Item, read, write
from .estimates import grid_of, grid_status, single

FLOWS = (CONF_POWER, CONF_CURRENT)
TIMING = {CONF_UPDATE_INTERVAL: DEFAULT_UPDATE_INTERVAL, CONF_MIN_STEP: DEFAULT_MIN_STEP}


def move_sensors(
    stored: dict[str, Any] | None, setup: dict[str, Any]
) -> tuple[dict[str, Any] | None, list[str]]:
    """The installation with the setup form's sensors, and what they replaced.

    The setup form's win, because the steps collected so far came from them.
    """
    replaced: list[str] = []
    if stored:
        stored = _within_limits(deepcopy(stored), replaced)
    if not setup.get(CONF_VOLTAGE):
        return stored, replaced
    home = read(stored) if stored else starter()
    if grid_of(home) is None:
        home = _with_grid(home, replaced)
    grid = grid_of(home)
    sensors = dict(grid.sensors)

    def differs(key: str, new: Any) -> None:
        if grid.sensors.get(key) and grid.sensors[key] != new:
            replaced.append(f"{grid.name}: {key} was {grid.sensors[key]}, now {new}")

    flow = CONF_POWER if setup.get(CONF_POWER) else CONF_CURRENT
    invert = bool(setup.get(CONF_INVERT))
    same = single(sensors.get(flow)) == setup[flow] and bool(sensors.get(CONF_INVERT)) == invert
    if not (same and (flow == CONF_POWER or not sensors.get(CONF_POWER))):
        for key in FLOWS:
            differs(key, setup.get(key))
            sensors.pop(key, None)
        if grid.sensors.keys() & set(FLOWS) and bool(grid.sensors.get(CONF_INVERT)) != invert:
            replaced.append(f"{grid.name}: {CONF_INVERT} was {not invert}, now {invert}")
        sensors.pop(CONF_INVERT, None)
        sensors[flow] = setup[flow]
        if invert:
            sensors[CONF_INVERT] = True
    for key, default in TIMING.items():
        value = _plain(setup.get(key, default))
        if sensors.get(key, default) != value:
            differs(key, value)
            sensors[key] = value
    status = setup.get(CONF_GRID_STATUS)
    if status and (before := grid_status(home)) != status:
        if before:
            replaced.append(f"{grid.name}: {CONF_GRID_STATUS} was {before}, now {status}")
        sensors[CONF_GRID_STATUS] = status

    voltage, root = setup[CONF_VOLTAGE], home.root
    if not root.sensors.get(CONF_VOLTAGE):
        root = replace(root, sensors={**root.sensors, CONF_VOLTAGE: voltage})
        home = put(home, root)
    own = sensors.get(CONF_VOLTAGE)
    if single(own or root.sensors[CONF_VOLTAGE]) != voltage:
        differs(CONF_VOLTAGE, voltage)
        sensors.pop("voltage_offset", None)  # They belong to the other sensor
        sensors.pop("voltage_trusted", None)
        sensors[CONF_VOLTAGE] = voltage
    home = put(home, replace(grid, sensors=sensors))
    return write(home, sensors=True), replaced


def _with_grid(home: Installation, replaced: list[str]) -> Installation:
    """Sensors were set for a grid, so there is one."""
    ids = {item.id for item in home.items}
    id = next(id for n in range(1, len(ids) + 2) if (id := "grid" if n == 1 else f"grid_{n}") not in ids)
    whole = Installation((*home.items, Item(id, "grid", "Grid", home.root.id)))
    side = {item.id for item in whole.without_grid()}
    items = []
    for item in home.items:
        if item.backup and item.id not in side:
            # Only possible without a grid, or behind an islanding switch
            replaced.append(f"{item.name}: backup was yes, but nothing separates it from the grid")
            item = replace(item, backup=None)
        items.append(item)
    return put(replace(home, items=tuple(items)), whole.items[-1])


def _within_limits(item: dict[str, Any], replaced: list[str]) -> dict[str, Any]:
    """These had no limits before, because nothing used them."""
    sensors = item.get("sensors") or {}
    for key, (low, high) in SENSOR_LIMITS.items():
        value = sensors.get(key)
        if value is not None and not low <= value <= high:
            sensors[key] = min(max(value, low), high)
            replaced.append(f"{item.get('id')}: {key} was {value}, now {sensors[key]}")
    for child in item.get("connected") or ():
        _within_limits(child, replaced)
    return item


def _plain(value: float) -> float:
    return int(value) if value == int(value) else value
