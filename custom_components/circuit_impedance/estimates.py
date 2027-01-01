"""Works out which resistances can be estimated, and from which sensors.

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
    DEFAULT_ITEM_MIN_STEP,
    DEFAULT_MIN_STEP,
    DEFAULT_UPDATE_INTERVAL,
)
from .installation import KINDS, Installation, Item, a_kind

# The same words as in src/live.ts
GRID_OFF = ("off", "false", "disconnected", "off_grid", "off-grid", "island")
NO_READING = ("unavailable", "unknown", "")

TURNED_OFF = "it is turned off"


@dataclass(frozen=True)
class Meter:
    """One power or current sensor."""

    entity: str
    is_power: bool
    invert: bool = False
    """The sensor is negative while power flows towards the item."""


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


@dataclass(frozen=True)
class Wiring:
    """The sensors and settings of the estimate for the wiring to one item."""

    name: str
    upstream_name: str
    """What the item is compared with: the other end of the wiring."""
    upstream_id: str
    between: tuple[str, ...]
    """Ids of the items on the way, from the item towards the supply."""
    voltage: str
    upstream: str
    """The voltage sensor at the other end."""
    flow: str
    is_power: bool
    invert: bool = False
    check: Meter | None = None
    """A meter on the circuit. A step counts only if this shows it too."""
    update_interval: float = DEFAULT_UPDATE_INTERVAL
    min_step: float = DEFAULT_ITEM_MIN_STEP
    at_least: bool = False
    """The meter is that of a whole circuit, and loads can be anywhere on it.
    The result is then the least that the resistance can be."""

    @property
    def measured(self) -> dict[str, Any]:
        """What the stored steps describe, in the form it has once stored."""
        return {
            CONF_VOLTAGE: self.voltage,
            CONF_POWER: self.flow if self.is_power else None,
            CONF_CURRENT: None if self.is_power else self.flow,
            CONF_INVERT: self.invert,
            "upstream": self.upstream,
            "upstream_item": self.upstream_id,
            "between": list(self.between),
            # Left out otherwise, so that steps stored by earlier versions still fit
            **({"at_least": True} if self.at_least else {}),
        }


Source = Supply | Wiring
"""What one estimate is worked out from."""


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
    """The grid's own sensor, or else the islanding switch's."""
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
    if not _has_flow(grid):
        return "the grid has no power or current sensor"
    meter = _meter(grid)
    if meter is None:
        return "the grid has several power or current sensors, and only one can be used"
    volts = grid.sensors.get(CONF_VOLTAGE) or home.root.sensors.get(CONF_VOLTAGE)
    if not volts:
        return "neither the first item nor the grid has a voltage sensor"
    voltage = single(volts)
    if voltage is None:
        return "there are several voltage sensors, and only one can be used. Put that one on the grid"
    return Supply(
        voltage=voltage,
        flow=meter.entity,
        is_power=meter.is_power,
        invert=bool(grid.sensors.get(CONF_INVERT)),
        grid_status=grid_status(home),
        update_interval=grid.sensors.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL),
        min_step=grid.sensors.get(CONF_MIN_STEP, DEFAULT_MIN_STEP),
    )


def _has_flow(item: Item) -> bool:
    return any(item.sensors.get(key) for key in (CONF_POWER, CONF_CURRENT))


def _meter(item: Item) -> Meter | None:
    """The item's power sensor, or else its current sensor, if there is one alone."""
    for key in (CONF_POWER, CONF_CURRENT):
        if entity := single(item.sensors.get(key)):
            # For something that can supply, positive means supplying
            supplies = item.can_supply and not KINDS[item.kind].passes
            return Meter(entity, key == CONF_POWER, bool(item.sensors.get(CONF_INVERT)) != supplies)
    return None


def _towards_supply(home: Installation, item: Item) -> list[Item]:
    """What the item is connected to, then what that is connected to, and so on."""
    path = []
    while item.parent is not None:
        item = home.item(item.parent)
        path.append(item)
    return path


def wiring(home: Installation, item: Item) -> Wiring | str:
    """The sensors for the wiring to an item, or why it cannot be estimated."""
    if item.kind in ("circuit", "spur"):
        return (
            "a meter on it cannot tell where along it a load is. If the voltage is measured at an "
            "appliance or smart plug, add that as an item of its own"
        )
    if not item.can_estimate:
        return f"this is not possible for {a_kind(item.kind)} yet"
    if not item.wants_estimate:
        return TURNED_OFF
    volts = item.sensors.get(CONF_VOLTAGE)
    if not volts:
        return "it has no voltage sensor"
    voltage = single(volts)
    if voltage is None:
        return "it has several voltage sensors, and only one can be used"

    path = _towards_supply(home, item)
    end = next(
        (i for i in path if KINDS[i.kind].passes and single(i.sensors.get(CONF_VOLTAGE))), None
    )
    if end is None:
        nearest = next(i for i in path if KINDS[i.kind].passes)
        return f"nothing it is fed from has a voltage sensor of its own. Add one to {nearest.name}"
    upstream = single(end.sensors[CONF_VOLTAGE])
    if upstream == voltage:
        return f"it has the same voltage sensor as {end.name}, so there is nothing to compare"
    between = path[: path.index(end)]

    if between:
        # Another supply on the way can feed a load itself. Its current then
        # does not flow through all of the wiring. Solar does not follow loads.
        own = {i.id for i in home.below(item.id)}
        others = [
            i.name
            for i in home.below(between[-1].id)
            if i.id not in own and i.can_supply and i.kind not in ("grid", "solar")
        ]
        if others:
            return (
                f"{others[0]} is connected on the way to {end.name}, and could feed the load itself. "
                "Add a voltage sensor to the board it shares with this"
            )

    meter, at_least = _meter(item), False
    meters = [m for i in between if i.kind in ("circuit", "spur") and (m := _meter(i))]
    others = meters
    if meter is None:
        others = []  # Its circuit's meter cannot check itself
        if _has_flow(item):
            return "it has several power or current sensors, and only one can be used"
        if item.kind == "plug":
            if not meters:
                return "neither it nor its circuit has a single power or current sensor"
            meter, *others = meters
            at_least = True
        elif item.kind != "appliance":
            return "it has no power or current sensor"
        else:
            circuit = next((i for i in between if i.kind == "circuit"), None)
            if circuit is None or not circuit.single_load:
                return (
                    "it has no power or current sensor. The one on its circuit can be used if the "
                    "circuit feeds nothing else, and is marked so"
                )
            if sum(i.kind in ("appliance", "plug") for i in home.below(circuit.id)) > 1:
                return f"{circuit.name} is marked as feeding one appliance, but has more connected to it"
            meter = _meter(circuit)
            if meter is None:
                return f"neither it nor {circuit.name} has a single power or current sensor"
    check = next((m for m in others if m.entity != meter.entity), None)
    return Wiring(
        name=item.name,
        upstream_name=end.name,
        upstream_id=end.id,
        between=tuple(i.id for i in between),
        voltage=voltage,
        upstream=upstream,
        flow=meter.entity,
        is_power=meter.is_power,
        invert=meter.invert,
        check=check,
        update_interval=item.sensors.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL),
        min_step=item.sensors.get(CONF_MIN_STEP, DEFAULT_ITEM_MIN_STEP),
        at_least=at_least,
    )


def estimates(home: Installation | None) -> dict[str | None, Source | str]:
    """Every estimate by item id, with None for the supply, or why there is none.

    Leaves out items where nobody would expect one.
    """
    found: dict[str | None, Source | str] = {None: supply(home)}
    for item in home.items if home else ():
        measured = _has_flow(item) and item.sensors.get(CONF_VOLTAGE)
        if item.can_estimate or (item.kind in ("circuit", "spur") and measured):
            found[item.id] = wiring(home, item)
    return found


def running(home: Installation | None) -> dict[str | None, Source]:
    """Only the estimates that have what they need."""
    return {id: found for id, found in estimates(home).items() if not isinstance(found, str)}
