"""What may be wrong: a resistance that stays higher, a circuit without power, an unusual voltage."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import CircuitImpedanceEntry
from .collector import Collector, device_id, is_at_least
from .const import DOMAIN
from .watch import State
from .watching import WATCHING, Watching


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CircuitImpedanceEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        ResistanceHigh(entry, item, collector)
        for item, collector in entry.runtime_data.items()
        if not is_at_least(collector.source)
    )
    if watching := hass.data.get(WATCHING, {}).get(entry.entry_id):
        async_add_entities(NoPower(entry, each.item, watching) for each in watching.what.circuits)
        async_add_entities(OutOfRange(entry, each.item, watching) for each in watching.what.voltages)


class ResistanceHigh(BinarySensorEntity):
    """Unknown without a baseline or recent load steps, so that off means it was checked."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "resistance_high"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(
        self, entry: CircuitImpedanceEntry, item: str | None, collector: Collector
    ) -> None:
        self._collector = collector
        self._attr_unique_id = f"{device_id(entry, item)}_resistance_high"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, device_id(entry, item))})

    @property
    def is_on(self) -> bool | None:
        return self._collector.is_high

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"since": self._collector.drift["high_since"]}

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._collector.async_listen(self.async_write_ha_state))


class _Watched(BinarySensorEntity):
    """Only states, without notifications. The card shows a notice for a circuit without power."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, entry: CircuitImpedanceEntry, item: str, watching: Watching) -> None:
        self._item = item
        self._watching = watching
        self._attr_unique_id = f"{device_id(entry, item)}_{self._attr_translation_key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, device_id(entry, item))})

    @property
    def _state(self) -> State:
        raise NotImplementedError

    @property
    def is_on(self) -> bool | None:
        return self._state.is_on

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        since = self._state.since
        return {"since": dt_util.utc_from_timestamp(since).isoformat() if since else None}

    async def async_added_to_hass(self) -> None:
        self._last = self._snapshot()
        self.async_on_remove(self._watching.async_listen(self._changed))

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.is_on, self.extra_state_attributes)

    @callback
    def _changed(self) -> None:
        # The listener is called for every item
        if (now := self._snapshot()) != self._last:
            self._last = now
            self.async_write_ha_state()


class NoPower(_Watched):
    """A breaker may have tripped, or somebody turned the circuit off."""

    _attr_translation_key = "no_power"

    @property
    def _state(self) -> State:
        return self._watching.watch.no_power[self._item]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {**super().extra_state_attributes, "reason": self._state.reason}


class OutOfRange(_Watched):
    """The voltage is too far from nominal, or the sensor is wrong."""

    _attr_translation_key = "voltage_out_of_range"

    @property
    def _state(self) -> State:
        return self._watching.watch.out_of_range[self._item]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        voltage = next(v for v in self._watching.what.voltages if v.item == self._item)
        return {
            **super().extra_state_attributes,
            "reading": self._state.reason,
            "lowest": round(voltage.lowest, 1),
            "highest": round(voltage.highest, 1),
        }
