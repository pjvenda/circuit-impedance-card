"""Estimates line-neutral resistance from load steps.

When a load switches, the change in voltage divided by the change in current
is the resistance of the wiring that carries it. See docs/sensors.md.

The result is line plus neutral resistance. It is not Zs or Ze, says nothing
about the earth path, and does not replace inspection and testing.

No Home Assistant code belongs here. Readings are fed in time order, live or
from exported history, and times are in seconds.
"""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import pairwise
from math import exp, isfinite, sqrt
from statistics import median
from typing import Any

NOMINAL_VOLTS = 230.0
# Below this a voltage reading means "no supply". Same limit as src/live.ts.
DEAD_VOLTS = 50.0

# For `at_least`. Our own choices, from the trial on made-up data in
# docs/sensors.md.
NOISE_VOLTS = 0.15
"""Taken as the error of one voltage reading, besides its resolution."""
MAX_STEP_ERROR = 0.09
"""Steps with a larger error are not compared, ohms."""
GROUP_STEPS = 10
"""This many have to agree."""
LOWEST_PEAK = 0.15
"""A lower peak than this share of the highest is noise."""

# For measuring the noise
NOISE_EVERY = 3600.0
"""At most once in this time, s."""
NOISE_NEEDED = 50
NOISE_KEPT = 200
QUIET_AMPS = 0.1
"""The current may change by this much meanwhile, A."""

CURRENT = "current"
VOLTAGE = "voltage"
UPSTREAM = "upstream"
BREAKER = "breaker"
GRID = "grid"


class Reject(StrEnum):
    """Why a step was not used. Each reason needs a different fix."""

    TOO_SMALL = "too_small"
    NOT_SETTLED = "not_settled"
    NOT_ALIGNED = "not_aligned"
    MISSING = "missing"
    VOLTAGE_UNSTEADY = "voltage_unsteady"
    BREAKER_MISMATCH = "breaker_mismatch"
    SOURCE_CHANGED = "source_changed"
    GRID_OFF = "grid_off"
    IMPLAUSIBLE = "implausible"


@dataclass(frozen=True)
class Settings:
    """Starting values, to be refined from the trial on real meters."""

    min_step: float = 2.0
    """Smallest usable change in current, A."""
    steady_amps: float = 0.5
    """Current within this of the last reading counts as steady, A."""
    steady_share: float = 0.02
    """The same as a share of the current, for large loads."""
    guard: float = 5.0
    """Seconds ignored on each side of a step, for late readings."""
    window: float = 30.0
    """Seconds of readings used before and after a step."""
    max_transition: float = 10.0
    """A change that takes longer than this is a ramp, not a step."""
    max_voltage_spread: float = 2.5
    """Largest movement within a window, V. Allows for 1 V resolution."""
    max_resistance: float = 5.0
    """Larger results, positive or negative, are discarded, ohms."""
    min_steps: int = 20
    """Accepted steps needed before a resistance is reported."""
    use_steps: int = 50
    """The estimate uses this many of the latest accepted steps."""
    keep_steps: int = 1000
    """This many are kept, to show how the resistance spreads over time."""
    report_within: float | None = None
    """For voltage sensors that report only on change: the longest they take to
    report one, in seconds. A silent sensor is then taken as unchanged."""
    max_silence: float | None = None
    """A voltage or current sensor silent for longer than this is taken as
    missing, in seconds. Otherwise a frozen voltage sensor looks like steps
    without a voltage change. Not for exported history, which leaves out
    repeated values."""
    quiet_when_idle: bool = False
    """The current sensor may say nothing for hours while its load is off. It
    is then taken as unchanged. The voltage sensors still have to report."""
    at_least: bool = False
    """The current is that of a whole circuit, and a load can be anywhere on it.
    Loads before the voltage sensor give too little, so the result comes from
    the highest group of steps that agree, and is the least it can be."""

    def __post_init__(self) -> None:
        if self.report_within is not None and self.report_within > self.window:
            raise ValueError("report_within cannot be longer than window")
        if self.max_silence is not None and self.max_silence <= self.guard + self.window:
            raise ValueError("max_silence must be longer than guard and window together")
        if not 1 <= self.min_steps <= self.use_steps <= self.keep_steps:
            raise ValueError("steps must follow 1 <= min_steps <= use_steps <= keep_steps")


@dataclass(frozen=True)
class Step:
    """One accepted load step."""

    time: float
    before: float
    """Current before the step, A."""
    after: float
    """Current after the step, A."""
    drop: float
    """How much the voltage across the segment fell, V."""

    @property
    def resistance(self) -> float:
        return self.drop / (self.after - self.before)


@dataclass(frozen=True)
class Estimate:
    resistance: float | None
    """Line-neutral resistance, ohms. None when it is not known."""
    error: float | None
    """Approximate standard error, ohms. Covers scatter only, not meter scale
    error or temperature."""
    proportional: bool | None
    """False when small and large steps disagree, which means that something
    besides resistance is involved. None when there is too little to tell."""
    too_coarse: bool
    """True when the typical voltage change is smaller than the meter can show,
    or is lost in noise, so the resistance is not reported. Larger steps are
    needed."""
    reversed: bool
    """True when voltage clearly rises with current. The sign of the current is
    probably reversed, and the resistance is not reported."""
    missing: bool
    """True when the latest voltage, current, breaker or grid reading is missing."""
    steps: int
    """All accepted steps, including those no longer kept."""
    last_step: float | None
    rejected: dict[Reject, int]
    compared: int = 0
    """Steps the result was looked for in."""
    agreeing: int | None = None
    """Only for `at_least`: how many of those gave the result."""


@dataclass
class _Signal:
    watts: bool = False
    readings: deque[tuple[float, float | None]] = field(default_factory=deque)
    resolution: float | None = None
    """Smallest change seen between two readings."""

    def add(self, time: float, value: float | None) -> None:
        last = self.readings[-1][1] if self.readings else None
        if value is not None and last is not None:
            change = abs(value - last)
            if change > 1e-6 and (self.resolution is None or change < self.resolution):
                self.resolution = change
        self.readings.append((time, value))

    def prune(self, before: float) -> None:
        # Keep one older reading: it still holds at the start of the window
        while len(self.readings) > 1 and self.readings[1][0] <= before:
            self.readings.popleft()

    def held(self, at: float) -> tuple[float, float | None] | None:
        """The reading in force at a time."""
        found = None
        for reading in self.readings:
            if reading[0] > at:
                break
            found = reading
        return found

    def between(self, start: float, end: float) -> list[tuple[float, float | None]]:
        return [r for r in self.readings if start <= r[0] <= end]

    def covering(self, start: float, end: float) -> list[float | None]:
        """Every value in force during a period."""
        held = self.held(start)
        return ([held[1]] if held else []) + [r[1] for r in self.between(start, end)]


@dataclass
class _Change:
    """A change in current that is being followed until it settles."""

    first: float
    last: float


class _Rejected(Exception):
    def __init__(self, reason: Reject) -> None:
        self.reason = reason


class Estimator:
    """Follows one segment of wiring.

    Signals:

    - ``current``: through the whole segment. A plug's own current for a
      circuit, or signed grid current for the incomer (import positive).
    - ``voltage``: at the downstream end, or at the incomer.
    - ``upstream``: at the other end of the segment. Not used for the incomer.
    - ``breaker``: optional check that nothing else on the circuit switched.
    - ``grid``: optional, 1 when connected and 0 when not. For the incomer.
    - any name in ``sources``: current of each battery or inverter, positive
      into the house. For the incomer.

    Names in ``watts`` report active power instead of current.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        upstream: bool = False,
        breaker: bool = False,
        grid: bool = False,
        sources: Iterable[str] = (),
        watts: Iterable[str] = (),
    ) -> None:
        self.settings = settings or Settings()
        self._sources = tuple(sources)
        names = [CURRENT, VOLTAGE, *self._sources]
        names += [n for n, used in ((UPSTREAM, upstream), (BREAKER, breaker), (GRID, grid)) if used]
        if len(set(names)) != len(names):
            raise ValueError("source names must be unique and not a built-in signal name")
        self._signals = {name: _Signal() for name in names}
        self._voltages = [n for n in (VOLTAGE, UPSTREAM) if n in self._signals]
        for name in watts:
            if name not in self._signals or name in (*self._voltages, GRID):
                raise ValueError(f"{name} cannot be in watts")
            self._signals[name].watts = True
        self._now: float | None = None
        self._level: float | None = None
        self._change: _Change | None = None
        self._steps: deque[Step] = deque(maxlen=self.settings.keep_steps)
        self.keep_days_since: float | None = None
        """Set while a baseline is learned. When there are too many steps, those
        since this time are then thinned out, instead of losing the first days."""
        self._accepted = 0
        self._rejected: Counter[Reject] = Counter()
        self._noise: deque[tuple[float, float]] = deque(maxlen=NOISE_KEPT)
        """Times without a load change, and the voltage change found then."""
        self._moved: float | None = None
        """When the current last changed, or was first known."""
        self._found: tuple[tuple[Any, ...], Group | None] | None = None
        """The last group that was found, and what it was found from."""

    @property
    def steps(self) -> tuple[Step, ...]:
        return tuple(self._steps)

    def dump(self) -> dict[str, Any]:
        """Results so far, as plain values that can be stored as JSON."""
        return {
            "steps": [[s.time, s.before, s.after, s.drop] for s in self._steps],
            "accepted": self._accepted,
            "rejected": {str(reason): count for reason, count in self._rejected.items()},
            "resolution": {n: self._signals[n].resolution for n in self._voltages},
            # Versions before 0.0.5 ignore this
            "noise": [list(each) for each in self._noise],
        }

    def restore(self, data: dict[str, Any]) -> None:
        """Continues from an earlier dump. Readings are not part of it."""
        self._steps.clear()
        self._steps.extend(Step(*values) for values in data["steps"])
        self._accepted = data["accepted"]
        self._rejected = Counter({Reject(r): count for r, count in data["rejected"].items()})
        self._noise.clear()
        self._noise.extend((time, drop) for time, drop in data.get("noise", ()))
        for name, resolution in data["resolution"].items():
            if name in self._voltages:
                self._signals[name].resolution = resolution

    def add(self, name: str, time: float, value: float | None) -> None:
        """Adds a reading. None means the sensor is unavailable."""
        if name not in self._signals:
            raise ValueError(f"unknown signal: {name}")
        self.advance(time)
        if value is not None and not isfinite(value):
            value = None
        if value is not None and name in self._voltages and value < DEAD_VOLTS:
            value = None
        self._signals[name].add(time, value)
        if name == CURRENT:
            self._follow(time, value)

    def advance(self, time: float) -> None:
        """Moves the clock on, so that a step completes without a new reading."""
        if self._now is not None and time < self._now:
            raise ValueError("readings must be in time order")
        self._now = time
        s = self.settings
        silent = self._mark_silent(time)
        if self._change and time > self._change.last + s.guard + s.window:
            change, self._change = self._change, None
            try:
                self._keep(self._measure(change))
                self._accepted += 1
            except _Rejected as rejected:
                self._rejected[rejected.reason] += 1
        if CURRENT in silent:
            self._follow(time, None)
        self._measure_noise(time)
        # Measuring the noise looks back as far as a step that has just settled
        oldest = min(self._change.first if self._change else time, time - s.guard - s.window)
        for signal in self._signals.values():
            signal.prune(oldest - s.guard - s.window)

    def estimate(self) -> Estimate:
        steps = self.latest
        result = error = None
        too_coarse = backwards = False
        if len(steps) >= self.settings.min_steps and self._present(self._voltages):
            middle, spread = summary(steps)
            if self.settings.at_least and middle >= -3 * spread:
                return self._at_least(steps)
            typical = abs(middle) * median(abs(s.after - s.before) for s in steps)
            too_coarse = typical < self._resolution()
            backwards = not too_coarse and middle < -3 * spread
            if middle <= 0 and not backwards:
                # Noise, not a resistance
                too_coarse = True
            if not too_coarse and not backwards:
                result, error = middle, spread
        return Estimate(
            resistance=result,
            error=error,
            proportional=_proportional(steps) if result is not None else None,
            too_coarse=too_coarse,
            reversed=backwards,
            missing=not self._present([n for n in self._signals if n not in self._sources]),
            steps=self._accepted,
            last_step=steps[-1].time if steps else None,
            rejected=dict(self._rejected),
            compared=len(steps),
        )

    def _at_least(self, steps: list[Step]) -> Estimate:
        errors = self._drop_error()
        usable = [s for s in self._steps if errors <= MAX_STEP_ERROR * abs(s.after - s.before)]
        usable = usable[-self.settings.use_steps :]
        # Looked for again only when something changed, because it takes a while
        key = (self._accepted, errors, len(usable))
        if self._found is None or self._found[0] != key:
            self._found = key, highest_group(usable, errors)
        group = self._found[1]
        too_coarse = group is not None and group.drop < self._resolution()
        known = group if not too_coarse else None
        return Estimate(
            resistance=known.resistance if known else None,
            error=known.error if known else None,
            proportional=None,  # Small and large loads can be in different places
            too_coarse=too_coarse,
            reversed=False,
            missing=not self._present([n for n in self._signals if n not in self._sources]),
            steps=self._accepted,
            last_step=steps[-1].time,
            rejected=dict(self._rejected),
            compared=len(usable),
            agreeing=group.steps if group else 0,
        )

    @property
    def noise(self) -> tuple[float | None, int]:
        """Standard error of the voltage change across the segment, V, and how
        often it was measured. None until that is often enough."""
        found = [drop for _, drop in self._noise]
        error = sqrt(sum(drop**2 for drop in found) / len(found)) if found else None
        return (error if len(found) >= NOISE_NEEDED else None), len(found)

    def _drop_error(self) -> float:
        """The same as far as it is known. Never less than is assumed, because
        steps that seem too exact make the result too high."""
        rounding = sum((self._signals[n].resolution or 0.0) ** 2 / 6 for n in self._voltages)
        assumed = sqrt(rounding + len(self._voltages) * NOISE_VOLTS**2)
        return max(assumed, self.noise[0] or 0.0)

    def _measure_noise(self, time: float) -> None:
        """Measures as if a load had switched, at a time when none did."""
        s = self.settings
        if UPSTREAM not in self._voltages or self._change or self._moved is None:
            return  # The supply always moves, so one sensor does not show its noise
        if self._noise and 0 <= time - self._noise[-1][0] < NOISE_EVERY:
            return
        middle = time - s.guard - s.window
        before = (middle - s.guard - s.window, middle - s.guard)
        after = (middle + s.guard, time)
        if self._moved >= before[0]:
            return
        try:
            amps = [self._steady(CURRENT, each, Reject.NOT_SETTLED) for each in (before, after)]
            if abs(amps[1] - amps[0]) <= QUIET_AMPS:
                self._noise.append((time, self._drop(before, after, middle)[0]))
        except _Rejected:
            return

    @property
    def latest(self) -> list[Step]:
        """The steps behind the estimate."""
        return list(self._steps)[-self.settings.use_steps :]

    def _keep(self, step: Step) -> None:
        since = self.keep_days_since
        if len(self._steps) == self._steps.maxlen and since is not None and self._steps[0].time >= since:
            # Drops the step closest after another one, from the day with the most
            older = list(self._steps)[: -self.settings.use_steps]
            days = Counter(each.time // 86400 for each in older)
            fullest = max(days, key=days.__getitem__, default=None)
            gaps = [
                (each.time - previous.time, index)
                for index, (previous, each) in enumerate(pairwise(older), 1)
                if each.time // 86400 == fullest
            ]
            if gaps:
                del self._steps[min(gaps)[1]]
        self._steps.append(step)

    def _mark_silent(self, time: float) -> list[str]:
        """Ends the last reading of each sensor that has stopped reporting."""
        limit = self.settings.max_silence
        silent = []
        names = self._voltages if self.settings.quiet_when_idle else (CURRENT, *self._voltages)
        for name in names if limit is not None else ():
            readings = self._signals[name].readings
            if readings and readings[-1][1] is not None and time - readings[-1][0] > limit:
                self._signals[name].add(readings[-1][0] + limit, None)
                silent.append(name)
        return silent

    def _present(self, names: Iterable[str]) -> bool:
        latest = [self._signals[name].readings for name in names]
        return all(readings and readings[-1][1] is not None for readings in latest)

    def _resolution(self) -> float:
        return max(self._signals[name].resolution or 0.0 for name in self._voltages)

    def _amps(self, name: str, value: float) -> float:
        return value / NOMINAL_VOLTS if self._signals[name].watts else value

    def _band(self, amps: float) -> float:
        return max(self.settings.steady_amps, self.settings.steady_share * abs(amps))

    def _follow(self, time: float, value: float | None) -> None:
        if value is None:
            self._moved = None
            if self._change:
                self._rejected[Reject.MISSING] += 1
            self._level = self._change = None
            return
        amps = self._amps(CURRENT, value)
        level, self._level = self._level, amps
        if level is None:
            self._moved = time
        if level is None or abs(amps - level) <= self._band(level):
            return
        self._moved = time
        if self._change is None:
            self._change = _Change(time, time)
        elif time <= self._change.last + self.settings.guard:
            self._change.last = time
        else:
            # Moved again before enough readings were taken after the first change
            self._rejected[Reject.NOT_SETTLED] += 1
            self._change = _Change(time, time)

    def _measure(self, change: _Change) -> Step:
        s = self.settings
        if change.last - change.first > s.max_transition:
            raise _Rejected(Reject.NOT_SETTLED)
        before = (change.first - s.guard - s.window, change.first - s.guard)
        after = (change.last + s.guard, change.last + s.guard + s.window)

        amps_before = self._steady(CURRENT, before, Reject.NOT_SETTLED)
        amps_after = self._steady(CURRENT, after, Reject.NOT_SETTLED)
        if abs(amps_after - amps_before) < s.min_step:
            raise _Rejected(Reject.TOO_SMALL)
        if GRID in self._signals:
            states = self._signals[GRID].covering(before[0], after[1])
            if not states or any(state != 1 for state in states):
                raise _Rejected(Reject.GRID_OFF)
        delta = amps_after - amps_before
        self._check_breaker(before, after, delta)
        self._check_sources(before, after, delta)

        drop, volts_before, volts_after = self._drop(before, after, change.last)
        if self._signals[CURRENT].watts:
            # Active power over the voltage at the same meter
            amps_before *= NOMINAL_VOLTS / volts_before[VOLTAGE]
            amps_after *= NOMINAL_VOLTS / volts_after[VOLTAGE]

        step = Step(change.first, amps_before, amps_after, drop)
        # The limit is the same both ways. Noise makes some small steps come out
        # negative, and dropping only those would push the median up.
        if abs(step.resistance) > s.max_resistance:
            raise _Rejected(Reject.IMPLAUSIBLE)
        return step

    def _drop(
        self, before: tuple[float, float], after: tuple[float, float], since: float
    ) -> tuple[float, dict[str, float], dict[str, float]]:
        """How much the voltage across the segment fell, and the voltages."""
        first = {n: self._volts(n, before, before[0]) for n in self._voltages}
        then = {n: self._volts(n, after, since) for n in self._voltages}
        drop = first[VOLTAGE] - then[VOLTAGE]
        if UPSTREAM in self._voltages:
            drop -= first[UPSTREAM] - then[UPSTREAM]
        return drop, first, then

    def _steady(self, name: str, window: tuple[float, float], reason: Reject) -> float:
        """The current in a window, in amps, if it did not move."""
        values = self._signals[name].covering(*window)
        if not values or self._signals[name].held(window[0]) is None:
            raise _Rejected(Reject.NOT_ALIGNED)
        if any(value is None for value in values):
            raise _Rejected(Reject.MISSING)
        amps = [self._amps(name, value) for value in values]
        middle = median(amps)
        if max(amps) - min(amps) > 2 * self._band(middle):
            raise _Rejected(reason)
        return middle

    def _check_breaker(self, before, after, delta: float) -> None:
        if BREAKER not in self._signals:
            return
        start = self._steady(BREAKER, before, Reject.BREAKER_MISMATCH)
        end = self._steady(BREAKER, after, Reject.BREAKER_MISMATCH)
        if abs((end - start) - delta) > max(self.settings.steady_amps, 0.1 * abs(delta)):
            raise _Rejected(Reject.BREAKER_MISMATCH)

    def _check_sources(self, before, after, delta: float) -> None:
        """A source may be the step itself, but must not answer another one."""
        change = 0.0
        moved = False
        for name in self._sources:
            start = self._steady(name, before, Reject.SOURCE_CHANGED)
            end = self._steady(name, after, Reject.SOURCE_CHANGED)
            change += end - start
            moved = moved or abs(end - start) > self._band(start)
        if moved and abs(change + delta) > max(self.settings.steady_amps, 0.1 * abs(delta)):
            raise _Rejected(Reject.SOURCE_CHANGED)

    def _volts(self, name: str, window: tuple[float, float], since: float) -> float:
        signal = self._signals[name]
        if any(value is None for value in signal.covering(*window)):
            raise _Rejected(Reject.MISSING)
        values = [value for _, value in signal.between(*window)]
        if not values:
            # Nothing sent during the window. The last reading still holds if it
            # came after the change, or if silence means unchanged.
            held = signal.held(window[1])
            if held is None or (held[0] < since and self.settings.report_within is None):
                raise _Rejected(Reject.NOT_ALIGNED)
            values = [held[1]]
        if max(values) - min(values) > self.settings.max_voltage_spread:
            raise _Rejected(Reject.VOLTAGE_UNSTEADY)
        return median(values)


def summary(steps: list[Step]) -> tuple[float, float]:
    """Median resistance and its approximate standard error."""
    values = [step.resistance for step in steps]
    middle = median(values)
    scatter = 1.4826 * median(abs(value - middle) for value in values)
    return middle, 1.253 * scatter / sqrt(len(values))


@dataclass(frozen=True)
class Group:
    """Steps that agree with each other."""

    resistance: float
    error: float
    steps: int
    drop: float
    """Their typical voltage change, V."""


def highest_group(steps: list[Step], drop_error: float) -> Group | None:
    """The highest resistance that enough steps agree on.

    Each step is spread over a range as wide as its own error, and these are
    added up. Every place where a load is often used then gives a peak. Taking
    the highest steps instead would pick out their noise.
    """
    points = sorted(
        (s.resistance, drop_error / abs(s.after - s.before), abs(s.drop)) for s in steps
    )
    if len(points) < GROUP_STEPS:
        return None
    width = min(error for _, error, _ in points) / 4
    places = [width * n for n in range(int(points[-1][0] / width) + 3)]
    widest = 4 * max(error for _, error, _ in points)
    density, first = [], 0
    for place in places:
        while first < len(points) and points[first][0] < place - widest:
            first += 1
        total = 0.0
        for ohms, error, _ in points[first:]:
            if ohms > place + widest:
                break
            total += exp(-0.5 * ((place - ohms) / error) ** 2) / error
        density.append(total)
    lowest = LOWEST_PEAK * max(density, default=0.0)
    for n in range(len(places) - 2, 0, -1):
        if density[n] < lowest or not density[n - 1] < density[n] >= density[n + 1]:
            continue
        near = [p for p in points if abs(p[0] - places[n]) <= 1.5 * p[1]]
        if len(near) < GROUP_STEPS:
            continue
        weights = [1 / error**2 for _, error, _ in near]
        middle = sum(w * p[0] for w, p in zip(weights, near)) / sum(weights)
        return Group(middle, 1 / sqrt(sum(weights)), len(near), median(p[2] for p in near))
    return None


def _proportional(steps: list[Step]) -> bool | None:
    """Whether small and large steps give the same resistance."""
    ordered = sorted(steps, key=lambda step: abs(step.after - step.before))
    third = len(ordered) // 3
    if third < 5:
        return None
    small, large = ordered[:third], ordered[-third:]
    size = [median(abs(s.after - s.before) for s in group) for group in (small, large)]
    if size[1] < 1.5 * size[0]:
        return None
    (low, low_error), (high, high_error) = summary(small), summary(large)
    allowed = max(0.2 * abs(high), 3 * sqrt(low_error**2 + high_error**2))
    return abs(low - high) <= allowed
