"""Estimates the line-neutral resistance of household wiring from load steps."""

from __future__ import annotations

from datetime import datetime
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType

from .collector import TICK, Collector, store
from .const import CONF_INSTALLATION, DOMAIN
from .estimates import Wiring, running
from .installation import Installation, read
from .migration import move_sensors
from .websocket import async_register

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type CircuitImpedanceEntry = ConfigEntry[dict[str | None, Collector]]
"""A collector for each estimate, by item id. The supply's is None."""


def device_id(entry: ConfigEntry, item: str | None = None) -> str:
    """Identifies the installation's device, or that of one item."""
    return f"{entry.entry_id}_{item}" if item else entry.entry_id


def installation_of(entry: ConfigEntry) -> Installation | None:
    stored = entry.options.get(CONF_INSTALLATION)
    return read(stored) if stored else None


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_register(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if entry.version > 2:
        return False  # From a newer version of the integration
    if entry.version == 1:
        moved, replaced = move_sensors(entry.options.get(CONF_INSTALLATION), dict(entry.data))
        options = {**entry.options, CONF_INSTALLATION: moved} if moved else entry.options
        hass.config_entries.async_update_entry(entry, data={}, options=options, version=2)
        if replaced:
            _LOGGER.warning(
                "The sensors chosen when %s was added are now part of its installation. "
                "These values there were replaced: %s",
                entry.title,
                "; ".join(replaced),
            )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CircuitImpedanceEntry) -> bool:
    used = running(installation_of(entry))

    async def changed(hass: HomeAssistant, entry: ConfigEntry) -> None:
        # A reload loses a step in progress, so only when an estimate changes
        if running(installation_of(entry)) != used:
            await hass.config_entries.async_reload(entry.entry_id)
        else:
            await _forget_removed(hass, entry)

    entry.async_on_unload(entry.add_update_listener(changed))
    await _forget_removed(hass, entry)
    collectors = {id: Collector(hass, entry.entry_id, id, source) for id, source in used.items()}
    entry.runtime_data = collectors
    if not collectors:
        return True

    for collector in collectors.values():
        await collector.async_load()

    async def save(event: Event) -> None:
        for collector in collectors.values():
            await collector.async_save()

    @callback
    def tick(now: datetime) -> None:
        for collector in collectors.values():
            collector.tick(now)

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, save))
    _create_devices(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    for collector in collectors.values():
        entry.async_on_unload(collector.async_start())
    entry.async_on_unload(async_track_time_interval(hass, tick, TICK))
    return True


def _create_devices(hass: HomeAssistant, entry: CircuitImpedanceEntry) -> None:
    """One for the installation, and one linked to it for each item with an estimate."""
    registry = dr.async_get(hass)
    common = {
        "config_entry_id": entry.entry_id,
        "model": "Line-neutral resistance estimate",
        "entry_type": dr.DeviceEntryType.SERVICE,
    }
    # Also when the supply has no estimate
    whole = registry.async_get_or_create(
        **common, identifiers={(DOMAIN, device_id(entry))}, name=entry.title
    )
    for item, collector in entry.runtime_data.items():
        if isinstance(collector.source, Wiring):
            registry.async_get_or_create(
                **common,
                identifiers={(DOMAIN, device_id(entry, item))},
                name=f"{entry.title} {collector.source.name}",
                via_device_id=whole.id,
            )


async def _forget_removed(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Deletes the entities and steps of items that are no longer there.

    An item that only lost its sensors keeps both.
    """
    home = installation_of(entry)
    left = {device_id(entry, item.id) for item in home.items} if home else set()
    left.add(device_id(entry))
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        for domain, id in device.identifiers:
            if domain == DOMAIN and id not in left:
                registry.async_remove_device(device.id)
                await store(hass, entry.entry_id, id.removeprefix(f"{entry.entry_id}_")).async_remove()


async def async_unload_entry(hass: HomeAssistant, entry: CircuitImpedanceEntry) -> bool:
    if not entry.runtime_data:
        return True
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        for collector in entry.runtime_data.values():
            await collector.async_save()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: CircuitImpedanceEntry) -> None:
    await store(hass, entry.entry_id).async_remove()
    home = installation_of(entry)
    for item in home.items if home else ():
        await store(hass, entry.entry_id, item.id).async_remove()
