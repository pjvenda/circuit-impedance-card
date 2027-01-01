"""Warns when a resistance has risen above its baseline and stays there."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CircuitImpedanceEntry
from .collector import Collector, device_id, is_at_least
from .const import DOMAIN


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
