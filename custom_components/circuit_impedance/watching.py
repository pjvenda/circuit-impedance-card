"""Feeds live readings to the watch for lost power and unusual voltages.

watch.py decides what they mean. Nothing is stored: after a restart, the
states are unknown until the sensors show otherwise.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    EventStateReportedData,
    HomeAssistant,
    State as EntityState,
    callback,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .collector import CLOCK_SET_BACK, Input, reading
from .const import DOMAIN
from .watch import Signal, State, Watch, Watched

WATCHING: HassKey[dict[str, Watching]] = HassKey(f"{DOMAIN}_watching")
"""By config entry."""


class Watching:
    """Follows every sensor of an installation."""

    def __init__(self, hass: HomeAssistant, what: Watched) -> None:
        self._hass = hass
        self.what = what
        """Use `update` to change it."""
        self._uses: dict[str, list[Signal]] = {}
        for signal in what.signals:
            self._uses.setdefault(signal[1], []).append(signal)
        self._listeners: list[Callable[[], None]] = []
        self._shown: list[State] = []
        self._restart()

    @callback
    def update(self, what: Watched) -> None:
        """Takes over new names, corrections and limits, without starting again."""
        self.what = self.watch.what = what
        self._shown = []
        self._advance()

    def _restart(self) -> None:
        registry = er.async_get(self._hass)
        devices = {
            entity: found.device_id
            for entity in self._uses
            if (found := registry.async_get(entity)) and found.device_id
        }
        self.watch = Watch(self.what, devices)
        self._latest = 0.0

    @callback
    def async_listen(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Calls it after any state changes."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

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
        now = dt_util.utcnow().timestamp()
        for entity in self._uses:
            self._add(entity, self._hass.states.get(entity), now)
        self._advance()

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        time = state.last_updated_timestamp if state else event.time_fired_timestamp
        self._add(event.data["entity_id"], state, time)
        self._advance()

    @callback
    def _reported(self, event: Event[EventStateReportedData]) -> None:
        time = event.data["last_reported"].timestamp()
        self._add(event.data["entity_id"], event.data["new_state"], time)
        self._advance()

    def _add(self, entity: str, state: EntityState | None, time: float) -> None:
        self._latest = max(self._latest, time)
        for signal in self._uses[entity]:
            self.watch.add(signal, self._latest, reading(Input("", signal[0]), state))

    @callback
    def tick(self) -> None:
        now = dt_util.utcnow().timestamp()
        if now < self._latest - CLOCK_SET_BACK:
            self._restart()
            self._read_all()
            return
        self._latest = max(self._latest, now)
        self._advance()

    def _advance(self) -> None:
        self.watch.advance(self._latest)
        states = [*self.watch.no_power.values(), *self.watch.out_of_range.values()]
        if states != self._shown:
            self._shown = [replace(state) for state in states]
            for listener in self._listeners:
                listener()
