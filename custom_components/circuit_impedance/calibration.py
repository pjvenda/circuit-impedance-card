"""Suggests how far voltage sensors are off, from times with almost no current.

A cable without current has no voltage drop, so what two sensors at its ends
then differ by comes from the sensors. Only the user can say which one is right.
See docs/sensors.md, "Calibrating voltage sensors".

This is only for the voltages that are shown. Resistance estimates never use it:
they look at how much each sensor changes. No Home Assistant code belongs here.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from math import ceil
from statistics import median
from typing import Any

from .const import CONF_UPDATE_INTERVAL, CONF_VOLTAGE, DEFAULT_UPDATE_INTERVAL
from .estimates import Meter, _meter, grid_status, single
from .estimator import DEAD_VOLTS, NOMINAL_VOLTS
from .installation import KINDS, Installation, Item

OFFSET, TRUSTED = "voltage_offset", "voltage_trusted"

PERIOD = 300.0
"""Length of an idle period, s."""
EVERY = 3600.0
"""One is used per hour at most, s."""
PER_DAY = 8
"""The periods have to come from more days than this many a day would need."""
KEEP = 400

HERE, THERE, GRID_ON = "here", "there", "grid"


@dataclass(frozen=True)
class Limits:
    """Our own choices, which people can change. Not published figures."""

    idle_amps: float = 0.2
    """At most this much counts as no current, A."""
    idle_periods: int = 24
    correction_min: float = 0.3
    """Smaller differences are not worth correcting, V."""
    correction_max: float = 5.0
    """Anything larger is not an offset to be corrected, V."""

    @property
    def days(self) -> int:
        return ceil(self.idle_periods / PER_DAY)


# The lowest and highest of each
LIMITS = {
    "idle_amps": (0.05, 2),
    "idle_periods": (5, 100),
    "correction_min": (0.1, 2),
    "correction_max": (2, 20),
}


@dataclass(frozen=True)
class Pair:
    """A voltage sensor, and the next one on the way to a trusted one."""

    item: str
    other: str
    voltage: str
    other_voltage: str
    meters: tuple[Meter, ...]
    """They show all of the current in the cables between the two."""
    grid_status: str | None = None
    """Set if the two are only connected while the grid is."""
    guard: float = DEFAULT_UPDATE_INTERVAL
    """How long the slowest sensor takes to show a change, s."""

    @property
    def measured(self) -> dict[str, Any]:
        """What the stored periods describe. They are dropped if it changes."""
        return {
            "voltages": [self.voltage, self.other_voltage],
            "other": self.other,
            "meters": [meter.entity for meter in self.meters],
        }


def _path(home: Installation, item: Item) -> list[Item]:
    path = [item]
    while path[-1].parent is not None:
        path.append(home.item(path[-1].parent))
    return path


def _way(home: Installation, start: Item, end: Item) -> tuple[list[Item], Item, list[Item]]:
    """From one item up to where they meet, that item, and down to the other."""
    up, down = _path(home, start), _path(home, end)
    meet = next(item for item in up if item in down)
    return up[: up.index(meet)], meet, down[: down.index(meet)][::-1]


def _whole_current(home: Installation, item: Item) -> Meter | None:
    """A meter that reads almost nothing only if the item's cable carries almost nothing."""
    for each in _path(home, item):
        # Solar or a battery further on could cancel out a load there
        others = any(i.can_supply for i in home.below(each.id) if i is not each)
        on_it = each.kind in ("circuit", "spur") or each is not item
        if (meter := _meter(each)) and not (on_it and others):
            return meter
        if each.single_load:
            loads = [i for i in home.below(each.id) if i.kind in ("appliance", "plug")]
            if len(loads) == 1 and (meter := _meter(loads[0])):
                return meter
    return None


def probes(home: Installation | None) -> list[Item]:
    return [item for item in home.items if item.sensors.get(CONF_VOLTAGE)] if home else []


def trusted(home: Installation | None) -> list[Item]:
    return [item for item in probes(home) if item.sensors.get(TRUSTED)]


def pairs(home: Installation | None) -> dict[str, Pair | str]:
    """What each voltage sensor is compared with, or why it is not.

    Without a trusted sensor, they are compared on the way to the first one.
    """
    found: dict[str, Pair | str] = {}
    ends = trusted(home) or probes(home)[:1]
    for item in probes(home):
        if item in ends:
            # Trusted ones are compared only with each other, to notice when they disagree
            if item is not ends[0]:
                found[item.id] = _pair(home, item, ends[:1], ends)
        else:
            found[item.id] = _pair(home, item, ends, probes(home))
    return found


def _pair(home: Installation, item: Item, ends: list[Item], among: list[Item]) -> Pair | str:
    voltage = single(item.sensors[CONF_VOLTAGE])
    if voltage is None:
        return "it has several voltage sensors, and only one can be compared"

    def length(end: Item) -> int:
        up, _, down = _way(home, item, end)
        return len(up) + len(down)

    up, meet, down = _way(home, item, min(ends, key=length))
    way = [each for each in (*up, meet, *down) if each is not item and each in among]
    other = next((each for each in way if single(each.sensors.get(CONF_VOLTAGE))), None)
    if other is None:
        return "the trusted one has several voltage sensors, and only one can be compared"
    other_voltage = single(other.sensors[CONF_VOLTAGE])
    if other_voltage == voltage:
        return f"it is the same sensor as {other.name}"

    up, meet, down = _way(home, item, other)
    # Two places on one circuit have part of its own cable between them
    cables = [*up, *([meet] if meet.kind in ("circuit", "spur") else []), *down]
    cables = [each for each in cables if KINDS[each.kind].has_cable]
    meters = []
    for cable in cables:
        meter = _whole_current(home, cable)
        if meter is None:
            return (
                f"nothing shows all of the current in the cable to {cable.name}. "
                "It needs one power or current sensor of its own"
            )
        meters.append(meter)
    backed = home.without_grid()
    parted = any(each not in backed for each in (item, *up, meet, *down, other))
    slowest = (each.sensors.get(CONF_UPDATE_INTERVAL) for each in (item, other, *cables))
    return Pair(
        item=item.id,
        other=other.id,
        voltage=voltage,
        other_voltage=other_voltage,
        meters=tuple(dict.fromkeys(meters)),
        grid_status=grid_status(home) if parted else None,
        guard=max((each for each in slowest if each), default=DEFAULT_UPDATE_INTERVAL),
    )


class Idle:
    """Follows one pair, and keeps what they differ by in each idle period.

    Signals: HERE and THERE in volts, GRID_ON as 1 or 0, and the meters by their
    number, in amps or watts as they report.
    """

    def __init__(self, pair: Pair, idle_amps: float = Limits.idle_amps) -> None:
        self.pair = pair
        self.idle_amps = idle_amps
        self.periods: deque[list[float]] = deque(maxlen=KEEP)
        """Time, how much lower HERE reads than THERE, and the highest current."""
        self._volts: dict[str, deque[tuple[float, float | None]]] = {HERE: deque(), THERE: deque()}
        self._amps: dict[int, float | None] = dict.fromkeys(range(len(pair.meters)))
        self._grid_on = pair.grid_status is None
        self._since: float | None = None
        """When it became idle."""
        self._highest = 0.0

    def add(self, signal: str | int, time: float, value: float | None) -> None:
        if signal in self._volts:
            if value is not None and value < DEAD_VOLTS:
                value = None
            self._volts[signal].append((time, value))
        elif signal == GRID_ON:
            self._grid_on = value == 1
        else:
            if value is not None and self.pair.meters[signal].is_power:
                value /= NOMINAL_VOLTS
            self._amps[signal] = None if value is None else abs(value)
        amps = [*self._amps.values()]
        volts = [readings[-1][1] if readings else None for readings in self._volts.values()]
        if not self._grid_on or None in (*amps, *volts) or max(amps, default=0) > self.idle_amps:
            self._since = None
        elif self._since is None:
            self._since, self._highest = time, max(amps, default=0)
        else:
            self._highest = max(self._highest, *amps, 0)

    def advance(self, now: float) -> None:
        """Completes an idle period, if there has been one."""
        end = now - self.pair.guard  # A load may have switched without being reported yet
        for readings in self._volts.values():
            while len(readings) > 1 and readings[1][0] <= end - PERIOD:
                readings.popleft()
        if self._since is None or self._since + self.pair.guard > end - PERIOD:
            return
        if self.periods and now - self.periods[-1][0] < EVERY:
            return
        here, there = (_average(self._volts[name], end - PERIOD, end) for name in (HERE, THERE))
        if here is not None and there is not None:
            self.periods.append([now, there - here, self._highest])


def _average(readings: deque[tuple[float, float | None]], start: float, end: float) -> float | None:
    """Over time. None if the sensor did not report meanwhile, because it may be stuck."""
    if not any(start <= time <= end for time, _ in readings) or readings[0][0] > start:
        return None
    total = 0.0
    later = [time for time, _ in readings][1:] + [end]
    for (time, value), until in zip(readings, later):
        if (length := min(until, end) - max(time, start)) > 0:
            total += value * length
    return total / (end - start)


@dataclass(frozen=True)
class Result:
    item: str
    name: str
    text: str
    """What was found, in words."""
    correction: float | None = None
    """The whole voltage_offset to use. Only if it can be accepted."""


def volts(value: float) -> str:
    return f"{value:+.1f} V".replace("-", "−")


def _enough(periods: list[list[float]], limits: Limits) -> tuple[list[float], int]:
    """The latest differences that are needed, and the days they come from."""
    used, days = [], set()
    for time, difference, amps in reversed(periods):
        if amps > limits.idle_amps:
            continue  # Kept from when more current was allowed
        if len(used) >= limits.idle_periods and len(days) >= limits.days:
            break
        used.append(difference)
        days.add(time // 86400)
    return used[::-1], len(days)


def results(
    home: Installation | None, periods: dict[str, list[list[float]]], limits: Limits
) -> list[Result]:
    """What to say about each voltage sensor."""
    compared = pairs(home)
    sure = {item.id for item in trusted(home)}
    settled: dict[str, bool] = {}
    found: dict[str, Result] = {}
    disagree: list[str] = []

    def about(item: Item) -> Result:
        pair = compared.get(item.id)
        offset = item.sensors.get(OFFSET) or 0
        corrected = f", with its correction of {volts(offset)}" if offset else ""
        if pair is None or isinstance(pair, str):
            settled[item.id] = item.id in sure
            first = "Trusted" if item.id in sure else "The others are compared with it"
            if pair is None and len(compared) == 0:
                first += ". There is no other voltage sensor to compare"
            return Result(item.id, item.name, f"Not compared, because {pair}" if pair else first + corrected)
        other = home.item(pair.other)
        if other.id not in settled:
            found[other.id] = about(other)
        used, days = _enough(periods.get(item.id, []), limits)
        prefix = "Trusted. " if item.id in sure else ""
        settled[item.id] = item.id in sure
        if len(used) < limits.idle_periods or days < limits.days:
            text = (
                f"{prefix}Comparing with {other.name}: {len(used)} of {limits.idle_periods} idle "
                f"periods, on {days} of {limits.days} days"
            )
            if not used:
                text += (
                    f". Each needs about 6 minutes with at most {limits.idle_amps:g} A "
                    f"({limits.idle_amps * NOMINAL_VOLTS:.0f} W) in the cables between them"
                )
            return Result(item.id, item.name, text)
        half = len(used) // 2
        since = f", from {len(used)} idle periods on {days} days"
        if abs(median(used[:half]) - median(used[half:])) > limits.correction_min:
            return Result(
                item.id, item.name,
                f"{prefix}Not steady against {other.name}{since}. The earlier and later ones disagree",
            )
        needed = round(median(used) + (other.sensors.get(OFFSET) or 0), 1)
        # Rounded, so that a tenth of a volt is not lost in the arithmetic
        left = round(needed - offset, 1)
        if abs(left) < limits.correction_min:
            settled[item.id] = True
            return Result(item.id, item.name, f"{prefix}Agrees with {other.name}{corrected}{since}")
        text = (
            f"{prefix}Reads {abs(left):.1f} V {'low' if left > 0 else 'high'} against {other.name}"
            f"{corrected}{since}"
        )
        if item.id in sure:
            disagree.append(f"{item.name} and {other.name}")
        elif not sure:
            text += ". No sensor is marked as trusted, so it is not known which one is wrong"
        elif abs(needed) > limits.correction_max:
            text += ". Too far apart to correct. Check the sensors and where they are connected"
        elif not settled[other.id]:
            text += f". No correction yet, because {other.name} has to agree or be corrected first"
        else:
            return Result(item.id, item.name, text, needed)
        return Result(item.id, item.name, text)

    for item in probes(home):
        if item.id not in found:
            found[item.id] = about(item)
    if disagree:
        why = f". No correction while trusted sensors disagree: {', '.join(disagree)}"
        found = {
            id: Result(r.item, r.name, r.text + why) if r.correction is not None else r
            for id, r in found.items()
        }
    return [found[item.id] for item in probes(home)]
