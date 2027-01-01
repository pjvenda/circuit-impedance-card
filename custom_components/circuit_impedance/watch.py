"""Notices a circuit without power, and a voltage far from nominal.

Only the states are worked out here. The card shows a notice for the first. See docs/sensors.md,
"Loss of power and unusual voltage". No Home Assistant code belongs here.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from .const import CONF_CURRENT, CONF_POWER, CONF_UPDATE_INTERVAL, CONF_VOLTAGE, DEFAULT_UPDATE_INTERVAL
from .estimates import grid_of
from .estimator import DEAD_VOLTS
from .installation import Installation, Item
from .reference import values

# Our own choices, which the owner accepted
NO_POWER_AFTER = 60.0
TOGETHER = 120.0
"""Devices that go within this time of each other went together, s."""
OUT_AFTER = 10.0
SOME_POWER = {CONF_POWER: 10.0, CONF_CURRENT: 0.05}
"""More than a meter shows by itself while nothing flows, W and A."""



@dataclass(frozen=True)
class Margins:
    """How far from nominal a voltage may be, %. By default what the law allows at the supply terminals."""

    voltage_above: float = values("supply_voltage")["above"]
    voltage_below: float = values("supply_voltage")["below"]


# The lowest and highest of each
MARGINS = {"voltage_above": (1, 30), "voltage_below": (1, 30)}

type Signal = tuple[str, str]
"""What is measured (voltage, power or current), and the entity."""


@dataclass(frozen=True)
class Circuit:
    """What shows whether there is power beyond a breaker."""

    item: str
    name: str
    board: tuple[Signal, ...]
    """Voltage before the breaker."""
    volts: tuple[tuple[Signal, str], ...]
    """Voltage beyond the breaker, each with the name of its item."""
    plugs: tuple[tuple[Signal, ...], ...]
    """Everything that each smart plug reports. It does so only with power."""
    witnesses: tuple[tuple[str, tuple[Signal, ...]], ...]
    """Items whose sensors go when the power does. Each counts as one device at most."""
    flows: tuple[Signal, ...]
    """Power and current, which cannot be there without voltage."""
    inside: frozenset[Signal]
    """Every sensor of the circuit, including its own meter."""


@dataclass(frozen=True)
class Voltage:
    """The voltage sensors of one item, and what they should read."""

    item: str
    signals: tuple[Signal, ...]
    offset: float
    lowest: float
    highest: float
    slow: float
    """A sensor that says nothing new for this long means what it said, s."""


@dataclass(frozen=True)
class Watched:
    """Everything to watch."""

    circuits: tuple[Circuit, ...] = ()
    voltages: tuple[Voltage, ...] = ()
    signals: frozenset[Signal] = frozenset()

    @property
    def items(self) -> set[str]:
        return {each.item for each in (*self.circuits, *self.voltages)}

    @property
    def measured(self) -> tuple[Any, ...]:
        """A change of this needs a new start. Names, corrections and limits do not."""
        circuits = [
            (c.item, c.board, tuple(signal for signal, _ in c.volts), c.plugs, c.flows) for c in self.circuits
        ]
        return circuits, [(v.item, v.signals) for v in self.voltages], self.signals


def signals_of(item: Item, *fields: str) -> tuple[Signal, ...]:
    found = []
    for field in fields or (CONF_VOLTAGE, CONF_POWER, CONF_CURRENT):
        value = item.sensors.get(field) or []
        found += [(field, entity) for entity in ([value] if isinstance(value, str) else value)]
    return tuple(found)


def watched(home: Installation | None, margins: Margins = Margins()) -> Watched:
    if home is None:
        return Watched()
    return Watched(
        circuits=tuple(c for item in home.items if (c := _circuit(home, item))),
        voltages=tuple(
            Voltage(
                item.id,
                signals,
                item.sensors.get("voltage_offset") or 0,
                home.voltage * (1 - margins.voltage_below / 100),
                home.voltage * (1 + margins.voltage_above / 100),
                2 * (item.sensors.get(CONF_UPDATE_INTERVAL) or DEFAULT_UPDATE_INTERVAL),
            )
            for item in home.items
            if (signals := signals_of(item, CONF_VOLTAGE))
        ),
        signals=frozenset(signal for item in home.items for signal in signals_of(item)),
    )


def _circuit(home: Installation, item: Item) -> Circuit | None:
    """None if nothing beyond its breaker, or nothing before it, could show a difference."""
    if item.parent is None or item.kind not in ("circuit", "board"):
        return None
    inside = home.below(item.id)
    # A meter on a circuit is at the breaker. The voltage of a board is beyond its breaker
    beyond = [each for each in inside if each is not item or item.kind == "board"]
    volts = tuple((s, each.name) for each in beyond for s in signals_of(each, CONF_VOLTAGE))
    plugs = tuple(s for each in beyond if each.kind == "plug" and (s := signals_of(each)))
    board = _board_voltage(home, item)
    if not board or not (volts or plugs):
        return None
    return Circuit(
        item=item.id,
        name=item.name,
        board=board,
        volts=volts,
        plugs=plugs,
        witnesses=tuple(
            (each.id, signals)
            for each in beyond
            if (signals := signals_of(each) if each.kind == "plug" else signals_of(each, CONF_VOLTAGE))
        ),
        flows=tuple(s for each in inside for s in signals_of(each, CONF_POWER, CONF_CURRENT)),
        inside=frozenset(s for each in inside for s in signals_of(each)),
    )


def _board_voltage(home: Installation, item: Item) -> tuple[Signal, ...]:
    """The nearest voltage before the breaker."""
    places = []
    parent = item.parent
    while parent is not None:
        places.append(home.item(parent))
        parent = places[-1].parent
    if grid := grid_of(home):
        places.append(grid)
    if item.kind == "circuit":
        places.append(item)  # Normally the board's too, but it may be after the breaker
    return next((found for each in places if (found := signals_of(each, CONF_VOLTAGE))), ())


@dataclass
class State:
    """Whether there is something wrong. None if that is not known."""

    is_on: bool | None = None
    reason: str | None = None
    since: float | None = None


class Watch:
    """Follows the readings. `add` every one, and call `advance` regularly."""

    def __init__(self, what: Watched, devices: dict[str, str] | None = None) -> None:
        """`devices` gives the device of each entity, if it has one."""
        self.what = what
        self._devices = devices or {}
        self._values: dict[Signal, float] = {}
        self._lost: dict[Signal, float] = {}
        """When each one stopped reporting, if it did before."""
        self.no_power = {each.item: State() for each in what.circuits}
        self.out_of_range = {each.item: State() for each in what.voltages}
        self._seen: set[str] = set()
        """Circuits that have had power since the start."""
        self._dead_since: dict[str, float] = {}
        self._changing: dict[str, tuple[float, int]] = {}
        """Since when a voltage disagrees with its state, and the readings since."""

    def add(self, signal: Signal, time: float, value: float | None) -> None:
        if value is not None:
            self._values[signal] = value
            self._lost.pop(signal, None)
        elif self._values.pop(signal, None) is not None:
            self._lost[signal] = time
        for each in self.what.voltages:
            if signal in each.signals:
                self._check_voltage(each, time, is_new=True)

    def advance(self, time: float) -> None:
        for circuit in self.what.circuits:
            self._check_circuit(circuit, time)
        for voltage in self.what.voltages:
            self._check_voltage(voltage, time, is_new=False)

    # A circuit without power

    def _check_circuit(self, circuit: Circuit, time: float) -> None:
        state = self.no_power[circuit.item]
        found, reason = self._has_no_power(circuit)
        if found:
            since = self._dead_since.setdefault(circuit.item, time)
            if not state.is_on and time - since < NO_POWER_AFTER:
                return
            if not state.is_on:
                state.since = since
        else:
            self._dead_since.pop(circuit.item, None)
            state.since = None
        state.is_on, state.reason = found, reason

    def _has_no_power(self, circuit: Circuit) -> tuple[bool | None, str | None]:
        if self._has_power(circuit):
            self._seen.add(circuit.item)
            return False, None
        if circuit.item not in self._seen:
            return None, "It has not been seen with power since the start"
        if not any(self._values.get(signal, 0) >= DEAD_VOLTS for signal in circuit.board):
            return None, "There is no voltage before the breaker, or no reading of it"
        # Not one that reads normally, or there would be power
        if dead := [name for signal, name in circuit.volts if signal in self._values]:
            return True, f"No voltage at {', '.join(dict.fromkeys(dead))}"
        return self._went_together(circuit)

    def _has_power(self, circuit: Circuit) -> bool:
        if any(self._values.get(signal, 0) >= DEAD_VOLTS for signal, _ in circuit.volts):
            return True
        if any(abs(self._values.get(signal, 0)) > SOME_POWER[signal[0]] for signal in circuit.flows):
            return True
        # A plug that reports at all has power, unless it says that it has no voltage
        return any(
            any(s in self._values for s in plug)
            and not any(s[0] == CONF_VOLTAGE and s in self._values for s in plug)
            for plug in circuit.plugs
        )

    def _went_together(self, circuit: Circuit) -> tuple[bool | None, str | None]:
        """A device without power becomes unavailable, but so does one without a network."""
        gone: dict[str, float] = {}
        for item, signals in circuit.witnesses:
            if times := [self._lost[signal] for signal in signals if signal in self._lost]:
                device = next((d for _, entity in signals if (d := self._devices.get(entity))), item)
                gone[device] = max(gone.get(device, 0), *times)
        if len(gone) < 2:
            return None, "Only one device is there to tell, and it may be unplugged or offline"
        first, last = min(gone.values()), max(gone.values())
        if last - first > TOGETHER:
            return None, "Its devices became unavailable at different times"
        if any(
            first - TOGETHER <= time <= last + TOGETHER
            for signal, time in self._lost.items()
            if signal not in circuit.inside
        ):
            return None, "Devices elsewhere became unavailable at the same time"
        return True, f"{len(gone)} devices became unavailable at the same time"

    # A voltage far from nominal

    def _check_voltage(self, voltage: Voltage, time: float, is_new: bool) -> None:
        state = self.out_of_range[voltage.item]
        read = [self._corrected(voltage, s) for s in voltage.signals if s in self._values]
        if not read:
            self._changing.pop(voltage.item, None)
            state.is_on = state.reason = state.since = None
            return
        wrong = [v for v in read if not voltage.lowest <= v <= voltage.highest]
        if state.is_on is None and not wrong:
            state.is_on = False
        if bool(wrong) == bool(state.is_on):
            self._changing.pop(voltage.item, None)
            return
        since, readings = self._changing.get(voltage.item, (time, 0))
        readings += is_new
        self._changing[voltage.item] = since, readings
        # One reading is not enough, unless the sensor stands by it
        lasted = time - since
        if lasted >= OUT_AFTER and (readings >= 2 or lasted >= voltage.slow):
            del self._changing[voltage.item]
            state.is_on = bool(wrong)
            state.since = since if wrong else None
            state.reason = f"{_furthest(wrong, voltage):.1f} V" if wrong else None

    def _corrected(self, voltage: Voltage, signal: Signal) -> float:
        """As the card shows it: a dead circuit is not corrected."""
        value = self._values[signal]
        return value + voltage.offset if value >= DEAD_VOLTS else value


def _furthest(values: Iterable[float], voltage: Voltage) -> float:
    middle = (voltage.lowest + voltage.highest) / 2
    return max(values, key=lambda value: abs(value - middle))
