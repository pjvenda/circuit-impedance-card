"""Feeds live readings to the estimators, and stores their steps."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPower,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    EventStateReportedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import (
    ElectricCurrentConverter,
    ElectricPotentialConverter,
    PowerConverter,
)

from .const import CONF_CURRENT, CONF_POWER, CONF_VOLTAGE, DEFAULT_STEPS_NEEDED, DOMAIN
from .drift import (
    BASELINE_STEPS,
    DEFAULT_LEARNING_DAYS,
    Baseline,
    Change,
    Learning,
    LearningState,
    Watch,
    change,
    learn,
    watch,
)
from .estimates import TURNED_OFF, Source, Wiring, estimates, grid_connected
from .estimator import (
    BREAKER,
    CURRENT,
    GRID,
    NOISE_NEEDED,
    UPSTREAM,
    VOLTAGE,
    Estimate,
    Estimator,
    Settings,
)
from .installation import Installation

TICK = timedelta(seconds=10)
SAVE_DELAY = 10
MAX_SILENCE = 600
# A clock set back by more than this starts the readings again. Smaller
# differences are readings that arrived out of order.
CLOCK_SET_BACK = 60

# A guess from the resistance changes only when that moved by more than this
# share, so that it does not change with every load step
KEEP_WITHIN = 0.05

# For a plug measured with its circuit's meter, where only some of the steps
# give the resistance: this many times the usual number of steps (so normally
# 50), and how many of the latest are compared
MORE_STEPS = 2.5
COMPARED_STEPS = 200

# Our own choice: above this the result for such a plug says little, V
HIGH_NOISE = 0.6

UNITS = {
    CONF_VOLTAGE: (ElectricPotentialConverter, UnitOfElectricPotential.VOLT),
    CONF_CURRENT: (ElectricCurrentConverter, UnitOfElectricCurrent.AMPERE),
    CONF_POWER: (PowerConverter, UnitOfPower.WATT),
}


class Status(StrEnum):
    """Whether the resistance can be trusted. The first that applies is shown."""

    SENSOR_UNAVAILABLE = "sensor_unavailable"
    GRID_DISCONNECTED = "grid_disconnected"
    COLLECTING = "collecting"
    WRONG_DIRECTION = "wrong_direction"
    TOO_COARSE = "too_coarse"
    INCONSISTENT = "inconsistent"
    SCATTERED = "scattered"
    OK = "ok"


def device_id(entry: ConfigEntry, item: str | None = None) -> str:
    """Identifies the installation's device, or that of one item."""
    return f"{entry.entry_id}_{item}" if item else entry.entry_id


def store(hass: HomeAssistant, entry_id: str, item: str | None = None) -> Store[dict[str, Any]]:
    """The steps of one estimate. Without an item, those of the supply."""
    return Store(hass, 1, f"{DOMAIN}.{entry_id}" + (f".{item}" if item else ""))


def resistance_signal(entry_id: str) -> str:
    """Sent when the resistances behind guesses about cables have changed."""
    return f"{DOMAIN}_{entry_id}_resistance"


def live_resistances(entry: ConfigEntry) -> dict[str, tuple[float, float]]:
    """Resistances to guess cables from, by item id, with their standard errors."""
    running = entry.runtime_data if entry.state is ConfigEntryState.LOADED else {}
    return {id: each.settled for id, each in running.items() if id and each.settled}


async def _collected(
    hass: HomeAssistant, entry: ConfigEntry, item: str | None
) -> dict[str, Any] | None:
    """What the steps collected so far describe. None if there are none."""
    if entry.state is ConfigEntryState.LOADED and item in entry.runtime_data:
        collector: Collector = entry.runtime_data[item]
        return collector.source.measured if collector.estimate.steps else None
    stored = await store(hass, entry.entry_id, item).async_load()
    return stored["measured"] if stored and stored["estimator"]["steps"] else None


def _names(home: Installation | None) -> dict[str | None, str]:
    """Everything that may have collected steps, now or before."""
    items = home.items if home else ()
    return {None: "Supply", **{item.id: item.name for item in items if item.can_estimate}}


async def async_with_steps(
    hass: HomeAssistant, entry: ConfigEntry, home: Installation | None
) -> dict[str | None, str]:
    """Names of the estimates that have collected steps."""
    return {
        id: name for id, name in _names(home).items() if await _collected(hass, entry, id) is not None
    }


async def async_would_clear(
    hass: HomeAssistant, entry: ConfigEntry, home: Installation | None, new: Installation
) -> list[str]:
    """Names of the estimates whose steps would not describe the new installation.

    Without sensors there is no estimate, but the steps are kept.
    """
    after, left = estimates(new), {item.id for item in new.items}
    lost = []
    for id, name in _names(home).items():
        if (measured := await _collected(hass, entry, id)) is None:
            continue
        found = after.get(id)
        gone = id is not None and id not in left
        if gone or (found is not None and not isinstance(found, str) and found.measured != measured):
            lost.append(name)
    return lost


async def async_would_resume(
    hass: HomeAssistant, entry: ConfigEntry, home: Installation | None, new: Installation
) -> dict[str, str]:
    """Names of the estimates that are being turned on and have earlier steps."""
    before = estimates(home)
    return {
        id: found.name
        for id, found in estimates(new).items()
        if isinstance(found, Wiring)
        and before.get(id) == TURNED_OFF
        and await _collected(hass, entry, id) == found.measured
    }


async def async_clear(hass: HomeAssistant, entry: ConfigEntry, item: str | None) -> None:
    """Deletes the steps of one estimate, which starts again if it is running."""
    if entry.state is ConfigEntryState.LOADED and item in entry.runtime_data:
        await entry.runtime_data[item].async_clear()
    else:
        await store(hass, entry.entry_id, item).async_remove()


def is_at_least(source: Source) -> bool:
    """Whether the result is the least it can be. It then has no baseline."""
    return isinstance(source, Wiring) and source.at_least


def settings_for(source: Source, steps_needed: int = DEFAULT_STEPS_NEEDED) -> Settings:
    """Timing from the time the slowest sensor takes to show a change."""
    more = (
        {"at_least": True, "min_steps": round(steps_needed * MORE_STEPS), "use_steps": COMPARED_STEPS}
        if is_at_least(source)
        else {"min_steps": steps_needed}
    )
    return Settings(
        **more,
        min_step=source.min_step,
        guard=source.update_interval,
        window=max(30.0, source.update_interval + 10),
        report_within=source.update_interval,
        max_silence=MAX_SILENCE,
        quiet_when_idle=isinstance(source, Wiring),
    )


@dataclass(frozen=True)
class Input:
    """What one sensor is used for."""

    signal: str
    field: str
    sign: int = 1


def _inputs(source: Source) -> dict[str, Input]:
    def flow(signal: str, is_power: bool, invert: bool) -> Input:
        return Input(signal, CONF_POWER if is_power else CONF_CURRENT, -1 if invert else 1)

    inputs = {
        source.voltage: Input(VOLTAGE, CONF_VOLTAGE),
        source.flow: flow(CURRENT, source.is_power, source.invert),
    }
    if isinstance(source, Wiring):
        inputs[source.upstream] = Input(UPSTREAM, CONF_VOLTAGE)
        if check := source.check:
            inputs[check.entity] = flow(BREAKER, check.is_power, check.invert)
    elif source.grid_status:
        inputs[source.grid_status] = Input(GRID, GRID)
    return inputs


class Collector:
    """Follows one estimate: the supply, or the wiring to an item."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        item: str | None,
        source: Source,
        steps_needed: int = DEFAULT_STEPS_NEEDED,
        learning_days: int = DEFAULT_LEARNING_DAYS,
    ) -> None:
        self._hass = hass
        self._signal = resistance_signal(entry_id)
        self.settled: tuple[float, float] | None = None
        self.source = source
        self._store = store(hass, entry_id, item)
        self._settings = settings_for(source, steps_needed)
        self._inputs = _inputs(source)
        self._learning_days = learning_days
        self.baseline: Baseline | None = None
        self.watch = Watch()
        # When learning started again. Otherwise it starts at the first step
        self._learning_since: float | None = None
        self.estimator = self._new_estimator()
        self._latest = 0.0
        self._grid_on = True
        self._saved = 0
        self._listeners: list[CALLBACK_TYPE] = []
        self.estimate: Estimate = self.estimator.estimate()
        self.learning: Learning | None = None
        self.change: Change | None = None

    def _new_estimator(self) -> Estimator:
        used = {each.signal: each.field for each in self._inputs.values()}
        estimator = Estimator(
            self._settings,
            upstream=UPSTREAM in used,
            breaker=BREAKER in used,
            grid=GRID in used,
            watts=[signal for signal, field in used.items() if field == CONF_POWER],
        )
        if self._is_learning:
            estimator.keep_days_since = self._learning_since or 0.0
        return estimator

    @property
    def _is_learning(self) -> bool:
        if is_at_least(self.source):
            return False  # Using a load in another place looks like a change
        return self.baseline is None or self._learning_since is not None

    @property
    def status(self) -> Status:
        estimate = self.estimate
        if estimate.missing:
            return Status.SENSOR_UNAVAILABLE
        if not self._grid_on:
            return Status.GRID_DISCONNECTED
        if estimate.steps < self._settings.min_steps:
            return Status.COLLECTING
        if estimate.reversed:
            return Status.WRONG_DIRECTION
        if estimate.too_coarse:
            return Status.TOO_COARSE
        if estimate.proportional is False:
            return Status.INCONSISTENT
        if estimate.resistance is None:
            return Status.SCATTERED
        return Status.OK

    @property
    def progress(self) -> dict[str, Any]:
        """How many steps there are, for the card."""
        steps, last = self.estimate.steps, self.estimate.last_step
        agreeing = self.estimate.agreeing
        return {
            "collected_steps": steps,
            "used_steps": self.estimate.compared,
            **({} if agreeing is None else {"agreeing_steps": agreeing}),
            "steps_needed": self._settings.min_steps,
            "last_step": last and dt_util.utc_from_timestamp(last).isoformat(),
        }

    @property
    def drift(self) -> dict[str, Any]:
        """The baseline and what is being learned, for the card and the page."""
        found: dict[str, Any] = {
            "baseline": None,
            "margin": None,
            "high": self.is_high,
            "high_since": _iso(self.watch.above) if self.is_high else None,
            "learning": None,
        }
        if (base := self.baseline) is not None:
            found |= {
                "baseline": round(base.resistance, 4),
                "baseline_error": round(base.error, 4),
                "baseline_set": _iso(base.time),
                "baseline_steps": base.steps,
                "baseline_days": base.days,
                "baseline_other_settings": (base.update_interval, base.min_step)
                != (self.source.update_interval, self.source.min_step),
            }
        if self.change:
            found["margin"] = round(100 * self.change.margin, 1)
        if (now := self.learning) is not None:
            found["learning"] = {
                "state": str(now.state),
                "day": now.day,
                "days": now.days,
                "steps": now.steps,
                "steps_needed": BASELINE_STEPS,
            }
            if now.state is LearningState.READY:
                found["learning"] |= {
                    "resistance": round(now.resistance, 4),
                    "error": round(now.error, 4),
                    "first": _iso(now.first),
                    "last": _iso(now.last),
                }
        return found

    @property
    def noise_text(self) -> str | None:
        """How noisy the voltage sensors are, in words. None if it is not measured."""
        error, count = self.estimator.noise
        if not isinstance(self.source, Wiring) or not count:
            return None
        if error is None:
            return f"Voltage noise: {count} of {NOISE_NEEDED} measurements"
        text = f"Voltage noise: {error:.2f} V, from {count} measurements"
        if is_at_least(self.source) and error > HIGH_NOISE:
            text += (
                ". That is a lot for this estimate, so it can be too high or need many more load steps. "
                "A sensor that reports more often, or in finer steps, would help"
            )
        return text

    @property
    def change_percent(self) -> float | None:
        return round(100 * self.change.share, 1) if self.change else None

    @property
    def is_high(self) -> bool | None:
        """Whether the resistance stays higher than the baseline. None if that is not known."""
        return self.watch.is_high if self.change else None

    async def async_confirm_baseline(self) -> bool:
        """Sets what was learned as the baseline. False if it is not ready."""
        self._update()
        if (found := self.learning) is None or found.state is not LearningState.READY:
            return False
        self.baseline = Baseline(
            resistance=found.resistance,
            error=found.error,
            steps=found.steps,
            first=found.first,
            last=found.last,
            days=found.days,
            time=dt_util.utcnow().timestamp(),
            update_interval=self.source.update_interval,
            min_step=self.source.min_step,
        )
        self.watch = Watch()
        await self._async_learn(None)
        return True

    async def async_renew_baseline(self) -> None:
        """Learns again from now. An earlier baseline stays until the next is set."""
        if is_at_least(self.source):
            return
        await self._async_learn(dt_util.utcnow().timestamp())

    async def _async_learn(self, since: float | None) -> None:
        self._learning_since = since
        self.estimator.keep_days_since = (since or 0.0) if self._is_learning else None
        self._update()
        await self.async_save()

    async def async_load(self) -> None:
        stored = await self._store.async_load()
        # Steps from other sensors, or with the other sign, no longer apply
        if stored and stored["measured"] == self.source.measured:
            # Files from 0.0.1 have no baseline
            if baseline := stored.get("baseline"):
                self.baseline = Baseline(**baseline)
            if watched := stored.get("watch"):
                self.watch = Watch(**watched)
            self._learning_since = stored.get("learning_since")
            self.estimator = self._new_estimator()
            self.estimator.restore(stored["estimator"])
        self._saved = self.estimator.estimate().steps

    async def async_save(self) -> None:
        await self._store.async_save(self._to_store())

    async def async_clear(self) -> None:
        """Forgets the steps and baseline, and starts again."""
        self.baseline = self._learning_since = None
        self.watch = Watch()
        self.estimator = self._new_estimator()
        self._read_all()
        self._update()
        await self.async_save()

    def _to_store(self) -> dict[str, Any]:
        return {
            "measured": self.source.measured,
            "estimator": self.estimator.dump(),
            "baseline": asdict(self.baseline) if self.baseline else None,
            "learning_since": self._learning_since,
            "watch": asdict(self.watch),
        }

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        """Starts listening. Returns a function that stops it.

        Something else has to call `tick` regularly.
        """
        self._read_all()
        self._update()
        entities = list(self._inputs)
        stops = [
            async_track_state_change_event(self._hass, entities, self._changed),
            async_track_state_report_event(self._hass, entities, self._reported),
        ]

        @callback
        def stop() -> None:
            for each in stops:
                each()

        return stop

    @callback
    def async_listen(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        time = state.last_updated_timestamp if state else event.time_fired_timestamp
        self._add(event.data["entity_id"], state, time)

    @callback
    def _reported(self, event: Event[EventStateReportedData]) -> None:
        state = event.data["new_state"]
        self._add(event.data["entity_id"], state, event.data["last_reported"].timestamp())

    @callback
    def tick(self, now: datetime) -> None:
        """Moves the clock on, so that a step completes without a new reading."""
        time = self._in_order(dt_util.utcnow().timestamp())
        self.estimator.advance(time)
        self._update()

    def _read_all(self) -> None:
        now = self._in_order(dt_util.utcnow().timestamp())
        for entity in self._inputs:
            self._add(entity, self._hass.states.get(entity), now)

    def _add(self, entity: str, state: State | None, time: float) -> None:
        used = self._inputs[entity]
        name, value = used.signal, reading(used, state)
        time = self._in_order(time)  # May replace the estimator
        self.estimator.add(name, time, value)
        if name == GRID:
            self._grid_on = value != 0

    def _in_order(self, time: float) -> float:
        """Time that never runs backwards."""
        if time < self._latest - CLOCK_SET_BACK:
            results = self.estimator.dump()
            self.estimator = self._new_estimator()
            self.estimator.restore(results)
            self._latest = time
            self._read_all()
        self._latest = max(self._latest, time)
        return self._latest

    @callback
    def _update(self) -> None:
        self.estimate = self.estimator.estimate()
        now = dt_util.utcnow().timestamp()
        self.change = change(self.baseline, self.estimate, self.estimator.latest, now)
        watched = self.watch
        if self.baseline:
            self.watch = watch(
                watched, self.change, self.estimator.latest, now, self.baseline.days
            )
        self.learning = (
            learn(
                self.estimator.steps,
                self._learning_since,
                now,
                self._learning_days,
                self.status is Status.OK,
            )
            if self._is_learning
            else None
        )
        if (settled := self._settle()) != self.settled:
            self.settled = settled
            async_dispatcher_send(self._hass, self._signal)
        if self.estimate.steps != self._saved or self.watch != watched:
            self._saved = self.estimate.steps
            self._store.async_delay_save(self._to_store, SAVE_DELAY)
        for listener in self._listeners:
            listener()


    def _settle(self) -> tuple[float, float] | None:
        """The resistance to guess a cable from.

        The baseline if there is one, so that a rise does not look like a
        longer cable. None for the least it can be, which can be far too low.
        """
        if is_at_least(self.source):
            return None
        if self.baseline:
            return self.baseline.resistance, self.baseline.error
        if self.status is Status.SENSOR_UNAVAILABLE:
            return self.settled
        if self.status is not Status.OK:
            return None
        now = self.estimate.resistance, self.estimate.error
        if self.settled and abs(now[0] - self.settled[0]) <= KEEP_WITHIN * self.settled[0]:
            return self.settled
        return now


def _iso(time: float) -> str:
    return dt_util.utc_from_timestamp(time).isoformat()


def reading(used: Input, state: State | None) -> float | None:
    """A reading in volts, amps or watts. None when there is none."""
    if state is None:
        return None
    if used.signal == GRID:
        connected = grid_connected(state.state)
        return None if connected is None else float(connected)
    try:
        value = float(state.state)
    except ValueError:
        return None
    converter, base = UNITS[used.field]
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if unit not in converter.VALID_UNITS:
        return None
    return converter.convert(value, unit, base) * used.sign
