"""Compares the voltage sensors of an installation while little current flows.

calibration.py decides what the readings mean. This feeds it and keeps its results.
"""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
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
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .calibration import GRID_ON, HERE, THERE, Idle, Limits, Pair, Result, pairs, results
from .collector import CLOCK_SET_BACK, SAVE_DELAY, Input, reading
from .const import CONF_CURRENT, CONF_POWER, CONF_VOLTAGE, DOMAIN
from .estimator import GRID
from .installation import Installation

COMPARING: HassKey[dict[str, Comparing]] = HassKey(f"{DOMAIN}_comparing")
"""By config entry."""


def compared(home: Installation | None) -> dict[str, Pair]:
    """Only those that can be."""
    return {id: pair for id, pair in pairs(home).items() if isinstance(pair, Pair)}


def periods_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Apart from the load steps, so that neither depends on the other."""
    return Store(hass, 1, f"{DOMAIN}_voltages.{entry_id}")


class Comparing:
    """Follows every pair of voltage sensors."""

    def __init__(self, hass: HomeAssistant, entry_id: str, used: dict[str, Pair], limits: Limits) -> None:
        self._hass = hass
        self._limits = limits
        self._store = periods_store(hass, entry_id)
        self._pairs = used
        self._idle = self._start()
        self._latest = 0.0
        # Which pairs use an entity, and for what
        self._uses: dict[str, list[tuple[str, str | int, Input]]] = {}
        for id, pair in used.items():
            volts = Input("", CONF_VOLTAGE)
            uses: list[tuple[str, str | int, Input]] = [
                (pair.voltage, HERE, volts),
                (pair.other_voltage, THERE, volts),
                *(
                    (meter.entity, n, Input("", CONF_POWER if meter.is_power else CONF_CURRENT))
                    for n, meter in enumerate(pair.meters)
                ),
            ]
            if pair.grid_status:
                uses.append((pair.grid_status, GRID_ON, Input(GRID, GRID)))
            for entity, signal, used_for in uses:
                self._uses.setdefault(entity, []).append((id, signal, used_for))

    def _start(self) -> dict[str, Idle]:
        return {id: Idle(pair, self._limits.idle_amps) for id, pair in self._pairs.items()}

    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        for id, idle in self._idle.items():
            # Periods of other sensors or wiring no longer apply
            if (found := stored.get(id)) and found["measured"] == idle.pair.measured:
                idle.periods.extend(found["periods"])

    async def async_save(self) -> None:
        await self._store.async_save(self._to_store())

    def _to_store(self) -> dict[str, Any]:
        return {
            id: {"measured": idle.pair.measured, "periods": list(idle.periods)}
            for id, idle in self._idle.items()
        }

    def results(self, home: Installation | None) -> list[Result]:
        periods = {id: list(idle.periods) for id, idle in self._idle.items()}
        return results(home, periods, self._limits)

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        """Starts listening. Something else has to call `tick` regularly."""
        self._read_all()
        stops = [
            async_track_state_change_event(self._hass, list(self._uses), self._changed),
            async_track_state_report_event(self._hass, list(self._uses), self._reported),
        ]

        @callback
        def stop() -> None:
            for each in stops:
                each()

        return stop

    def _read_all(self) -> None:
        for entity in self._uses:
            self._add(entity, self._hass.states.get(entity), dt_util.utcnow().timestamp())

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        time = state.last_updated_timestamp if state else event.time_fired_timestamp
        self._add(event.data["entity_id"], state, time)

    @callback
    def _reported(self, event: Event[EventStateReportedData]) -> None:
        self._add(event.data["entity_id"], event.data["new_state"], event.data["last_reported"].timestamp())

    def _add(self, entity: str, state: State | None, time: float) -> None:
        time = self._latest = max(self._latest, time)
        for id, signal, used in self._uses[entity]:
            self._idle[id].add(signal, time, reading(used, state))

    @callback
    def tick(self) -> None:
        now = dt_util.utcnow().timestamp()
        if now < self._latest - CLOCK_SET_BACK:
            # The clock was set back, so start the readings again
            kept, self._idle, self._latest = self._idle, self._start(), now
            for id, idle in self._idle.items():
                idle.periods.extend(each for each in kept[id].periods if each[0] <= now)
            self._read_all()
        self._latest = max(self._latest, now)
        before = self._counts()
        for idle in self._idle.values():
            idle.advance(self._latest)
        if self._counts() != before:
            self._store.async_delay_save(self._to_store, SAVE_DELAY)

    def _counts(self) -> list[float]:
        """Changes with every new period, also when the oldest is dropped."""
        return [idle.periods[-1][0] if idle.periods else 0.0 for idle in self._idle.values()]


def comparison(hass: HomeAssistant, entry: ConfigEntry, home: Installation | None) -> list[Result]:
    """What to say about every voltage sensor, also if none can be compared."""
    if running := hass.data.get(COMPARING, {}).get(entry.entry_id):
        return running.results(home)
    return results(home, {}, Limits())
