"""Feeds live readings to the estimator, and stores its steps."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from homeassistant.config_entries import ConfigEntry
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
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import (
    ElectricCurrentConverter,
    ElectricPotentialConverter,
    PowerConverter,
)

from .const import (
    CONF_CURRENT,
    CONF_GRID_STATUS,
    CONF_INVERT,
    CONF_MIN_STEP,
    CONF_POWER,
    CONF_UPDATE_INTERVAL,
    CONF_VOLTAGE,
    DOMAIN,
    MEASURED,
)
from .estimator import CURRENT, GRID, VOLTAGE, Estimate, Estimator, Settings

TICK = timedelta(seconds=10)
SAVE_DELAY = 10
MAX_SILENCE = 600
# A clock set back by more than this starts the readings again. Smaller
# differences are readings that arrived out of order.
CLOCK_SET_BACK = 60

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
    OK = "ok"


def store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    return Store(hass, 1, f"{DOMAIN}.{entry_id}")


def settings_for(update_interval: float, min_step: float) -> Settings:
    """Timing from the time the slowest sensor takes to show a change."""
    return Settings(
        min_step=min_step,
        guard=update_interval,
        window=max(30.0, update_interval + 10),
        report_within=update_interval,
        max_silence=MAX_SILENCE,
    )


class Collector:
    """Follows the supply of one installation."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        config = entry.data
        self._store = store(hass, entry.entry_id)
        self._measured = {key: config.get(key) for key in MEASURED}
        self._power = CONF_POWER in config
        self._sign = -1 if config[CONF_INVERT] else 1
        self._grid = config.get(CONF_GRID_STATUS)
        self._settings = settings_for(config[CONF_UPDATE_INTERVAL], config[CONF_MIN_STEP])
        self._signals = {
            config[CONF_VOLTAGE]: VOLTAGE,
            config[CONF_POWER if self._power else CONF_CURRENT]: CURRENT,
        }
        if self._grid:
            self._signals[self._grid] = GRID
        self.estimator = self._new_estimator()
        self._latest = 0.0
        self._grid_on = True
        self._saved = 0
        self._listeners: list[CALLBACK_TYPE] = []
        self.estimate: Estimate = self.estimator.estimate()

    def _new_estimator(self) -> Estimator:
        return Estimator(
            self._settings, grid=bool(self._grid), watts=[CURRENT] if self._power else []
        )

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
        return Status.OK

    async def async_load(self) -> None:
        stored = await self._store.async_load()
        # Steps from other sensors, or with the other sign, no longer apply
        if stored and stored["measured"] == self._measured:
            self.estimator.restore(stored["estimator"])
        self._saved = self.estimator.estimate().steps

    async def async_save(self) -> None:
        await self._store.async_save(self._to_store())

    def _to_store(self) -> dict[str, Any]:
        return {"measured": self._measured, "estimator": self.estimator.dump()}

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        """Starts listening. Returns a function that stops it."""
        self._read_all()
        self._update()
        entities = list(self._signals)
        stops = [
            async_track_state_change_event(self._hass, entities, self._changed),
            async_track_state_report_event(self._hass, entities, self._reported),
            async_track_time_interval(self._hass, self._tick, TICK),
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
    def _tick(self, now: datetime) -> None:
        time = self._in_order(dt_util.utcnow().timestamp())
        self.estimator.advance(time)
        self._update()

    def _read_all(self) -> None:
        now = self._in_order(dt_util.utcnow().timestamp())
        for entity in self._signals:
            self._add(entity, self._hass.states.get(entity), now)

    def _add(self, entity: str, state: State | None, time: float) -> None:
        name = self._signals[entity]
        value = self._value(name, state)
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

    def _value(self, name: str, state: State | None) -> float | None:
        """A reading in volts, amps or watts. None when there is none."""
        if state is None:
            return None
        if name == GRID:
            return {"on": 1.0, "off": 0.0}.get(state.state)
        try:
            value = float(state.state)
        except ValueError:
            return None
        field = CONF_VOLTAGE if name == VOLTAGE else CONF_POWER if self._power else CONF_CURRENT
        converter, base = UNITS[field]
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if unit not in converter.VALID_UNITS:
            return None
        return converter.convert(value, unit, base) * (self._sign if name == CURRENT else 1)

    @callback
    def _update(self) -> None:
        self.estimate = self.estimator.estimate()
        if self.estimate.steps != self._saved:
            self._saved = self.estimate.steps
            self._store.async_delay_save(self._to_store, SAVE_DELAY)
        for listener in self._listeners:
            listener()
