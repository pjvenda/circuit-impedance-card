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
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import CircuitImpedanceEntry
from .collector import Collector, Status, device_id, is_at_least
from .const import DOMAIN
from .estimates import Wiring


@dataclass(frozen=True, kw_only=True)
class Description(SensorEntityDescription):
    value: Callable[[Collector], str | float | datetime | None]
    for_items: bool = True
    """Shown for items without having to turn it on. The supply shows all."""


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
        key="resistance_change",
        translation_key="resistance_change",
        icon="mdi:delta",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda c: c.change_percent,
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
        for_items=False,
    ),
    Description(
        key="last_accepted_step",
        translation_key="last_accepted_step",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda c: None if (t := c.estimate.last_step) is None else dt_util.utc_from_timestamp(t),
        for_items=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CircuitImpedanceEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        EstimateSensor(entry, item, collector, description)
        for item, collector in entry.runtime_data.items()
        for description in SENSORS
        if description.key != "resistance_change" or not is_at_least(collector.source)
    )


class EstimateSensor(SensorEntity):
    """One value from the collector."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({
        "rejected_steps", "standard_error", "collected_steps", "used_steps", "steps_needed", "last_step",
        "margin", "learning", "high", "high_since", "baseline_error", "baseline_set", "baseline_steps", "baseline_days",
        "baseline_other_settings",
    })
    entity_description: Description

    def __init__(
        self,
        entry: CircuitImpedanceEntry,
        item: str | None,
        collector: Collector,
        description: Description,
    ) -> None:
        self.entity_description = description
        self._collector = collector
        self._attr_unique_id = f"{device_id(entry, item)}_{description.key}"
        # Setting up the entry has created the device
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, device_id(entry, item))})
        if isinstance(collector.source, Wiring):
            self._attr_entity_registry_enabled_default = description.for_items
            if description.key == "resistance_status":
                self._attr_options = [s for s in Status if s is not Status.GRID_DISCONNECTED]
            if description.key == "loop_resistance" and collector.source.at_least:
                self._attr_translation_key = "loop_resistance_at_least"

    @property
    def native_value(self) -> str | float | datetime | None:
        return self.entity_description.value(self._collector)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        source = self._collector.source
        if self.entity_description.key == "loop_resistance" and isinstance(source, Wiring):
            return {
                "from": source.upstream_name,
                "to": source.name,
                **({"at_least": True} if source.at_least else {}),
            }
        if self.entity_description.key == "resistance_change":
            return self._collector.drift
        if self.entity_description.key != "resistance_status":
            return None
        estimate = self._collector.estimate
        return {
            "rejected_steps": {str(reason): n for reason, n in estimate.rejected.items()},
            "standard_error": None if estimate.error is None else round(estimate.error, 4),
            **self._collector.progress,
        }

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._collector.async_listen(self.async_write_ha_state))
