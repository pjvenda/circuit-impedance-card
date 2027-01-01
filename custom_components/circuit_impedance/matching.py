"""Matches the sensors named in an import to the ones that exist here.

A file may come from another Home Assistant, where the names differ. No Home
Assistant code belongs here.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, replace
from typing import Any

from .installation import Installation, check

ENTITIES = ("power", "current", "voltage", "grid_status")


@dataclass(frozen=True)
class Reference:
    """A sensor in a file, and the items that use it."""

    field: str
    entity: str
    items: tuple[str, ...]
    """Names, in the order of the installation."""


def _entities(value: Any) -> list[str]:
    return value if isinstance(value, list) else [] if value is None else [value]


def references(home: Installation, ids: Collection[str]) -> list[Reference]:
    """Every sensor used by these items, each listed once for its type."""
    found: dict[tuple[str, str], list[str]] = {}
    for item in home.items:
        if item.id in ids:
            for field in ENTITIES:
                for entity in dict.fromkeys(_entities(item.sensors.get(field))):
                    found.setdefault((field, entity), []).append(item.name)
    return [Reference(field, entity, tuple(names)) for (field, entity), names in found.items()]


def match(
    home: Installation, ids: Collection[str], chosen: dict[tuple[str, str], str]
) -> tuple[Installation, list[str]]:
    """The installation with the chosen sensors, leaving out the others.

    Also gives the names of items with a reversed sign and another meter,
    because that one may have the opposite sign.
    """
    items, check_sign = [], []
    for item in home.items:
        if item.id in ids:
            sensors = dict(item.sensors)
            for field in ENTITIES:
                if field not in sensors:
                    continue
                here = [chosen.get((field, entity)) for entity in _entities(sensors[field])]
                here = list(dict.fromkeys(entity for entity in here if entity))
                if not here:
                    del sensors[field]
                elif len(here) == 1:
                    sensors[field] = here[0]
                else:
                    sensors[field] = here
            if _entities(sensors.get("voltage")) != _entities(item.sensors.get("voltage")):
                # They belong to one particular sensor
                sensors.pop("voltage_offset", None)
                sensors.pop("voltage_trusted", None)
            flows = [_entities(sensors.get(field)) for field in ("power", "current")]
            if not any(flows):
                sensors.pop("invert", None)
            elif sensors.get("invert") and any(
                set(now) - set(_entities(item.sensors.get(field)))
                for field, now in zip(("power", "current"), flows, strict=True)
            ):
                check_sign.append(item.name)
            item = replace(item, sensors=sensors)
        items.append(item)
    return check(replace(home, items=tuple(items))), check_sign
