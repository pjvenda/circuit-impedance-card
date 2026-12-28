"""Estimates the line-neutral resistance of household wiring from load steps."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .collector import Collector, store
from .const import CONF_INSTALLATION, DOMAIN
from .installation import Installation, read
from .migration import move_sensors
from .supply import supply
from .websocket import async_register

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type CircuitImpedanceEntry = ConfigEntry[Collector | None]
"""Without a collector when the installation has no sensors to estimate from."""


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
    used = supply(installation_of(entry))

    async def changed(hass: HomeAssistant, entry: ConfigEntry) -> None:
        # A reload loses a step in progress, so only when the estimate changes
        new = supply(installation_of(entry))
        if new != used and not (isinstance(new, str) and isinstance(used, str)):
            await hass.config_entries.async_reload(entry.entry_id)

    entry.async_on_unload(entry.add_update_listener(changed))
    if isinstance(used, str):
        entry.runtime_data = None
        return True

    collector = Collector(hass, entry.entry_id, used)
    await collector.async_load()
    entry.runtime_data = collector

    async def save(event: Event) -> None:
        await collector.async_save()

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, save))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(collector.async_start())
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CircuitImpedanceEntry) -> bool:
    if entry.runtime_data is None:
        return True
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_save()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: CircuitImpedanceEntry) -> None:
    await store(hass, entry.entry_id).async_remove()
