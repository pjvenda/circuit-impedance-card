"""Shows the estimate and how far to trust it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import CircuitImpedanceEntry
from .collector import Collector, Status
from .const import DOMAIN


@dataclass(frozen=True, kw_only=True)
class Description(SensorEntityDescription):
    value: Callable[[Collector], str | float | datetime | None]


SENSORS = (
    Description(
        key="loop_resistance",
        translation_key="loop_resistance",
        icon="mdi:omega",
        native_unit_of_measurement="Ω",
        suggested_display_precision=3,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda c: None if (r := c.estimate.resistance) is None else round(r, 4),
    ),
    Description(
        key="resistance_status",
        translation_key="resistance_status",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.ENUM,
        options=[str(status) for status in Status],
        value=lambda c: str(c.status),
    ),
    Description(
        key="accepted_steps",
        translation_key="accepted_steps",
        icon="mdi:counter",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value=lambda c: c.estimate.steps,
    ),
    Description(
        key="last_accepted_step",
        translation_key="last_accepted_step",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda c: None if (t := c.estimate.last_step) is None else dt_util.utc_from_timestamp(t),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CircuitImpedanceEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(EstimateSensor(entry, description) for description in SENSORS)


class EstimateSensor(SensorEntity):
    """One value from the collector."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({"rejected_steps", "standard_error"})
    entity_description: Description

    def __init__(self, entry: CircuitImpedanceEntry, description: Description) -> None:
        self.entity_description = description
        self._collector = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            model="Line-neutral resistance estimate",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> str | float | datetime | None:
        return self.entity_description.value(self._collector)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.key != "resistance_status":
            return None
        estimate = self._collector.estimate
        return {
            "rejected_steps": {str(reason): n for reason, n in estimate.rejected.items()},
            "standard_error": None if estimate.error is None else round(estimate.error, 4),
        }

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._collector.async_listen(self.async_write_ha_state))
