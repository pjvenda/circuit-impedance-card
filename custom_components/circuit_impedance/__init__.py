"""Estimates the line-neutral resistance of household wiring from load steps."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .collector import Collector, store
from .const import DOMAIN
from .websocket import async_register

PLATFORMS = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type CircuitImpedanceEntry = ConfigEntry[Collector]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_register(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CircuitImpedanceEntry) -> bool:
    collector = Collector(hass, entry)
    await collector.async_load()
    entry.runtime_data = collector

    async def save(event: Event) -> None:
        await collector.async_save()

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, save))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(collector.async_start())
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CircuitImpedanceEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_save()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: CircuitImpedanceEntry) -> None:
    await store(hass, entry.entry_id).async_remove()
