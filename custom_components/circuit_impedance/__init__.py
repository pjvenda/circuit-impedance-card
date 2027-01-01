"""Estimates the line-neutral resistance of household wiring from load steps."""

from __future__ import annotations

from datetime import datetime
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType

from . import editor, files, panel, websocket
from .calibration import Limits, Pair
from .collector import TICK, Collector, device_id, store
from .const import CONF_INSTALLATION, DOMAIN
from .estimates import Wiring, running
from .migration import move_sensors
from .saving import calibration_limits, learning_days, steps_needed, stored, voltage_margins
from .voltages import COMPARING, Comparing, compared, periods_store
from .watch import Watched, watched
from .watching import WATCHING, Watching

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type CircuitImpedanceEntry = ConfigEntry[dict[str | None, Collector]]
"""A collector for each estimate, by item id. The supply's is None."""


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    websocket.async_register(hass)
    editor.async_register(hass)
    files.async_register(hass)
    await panel.async_register(hass)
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
    def settings() -> tuple[Any, ...]:
        home = stored(entry)
        return (
            running(home), steps_needed(entry), learning_days(entry),
            compared(home), calibration_limits(entry), watched(home).measured,
        )

    started = used, needed, days, pairs, limits, _ = settings()
    what = watched(stored(entry), voltage_margins(entry))

    async def changed(hass: HomeAssistant, entry: ConfigEntry) -> None:
        # A reload loses a step in progress, so only when something that is followed changes
        if settings() != started:
            await hass.config_entries.async_reload(entry.entry_id)
        else:
            if watching := hass.data.get(WATCHING, {}).get(entry.entry_id):
                watching.update(watched(stored(entry), voltage_margins(entry)))
            await _forget_removed(hass, entry)

    entry.async_on_unload(entry.add_update_listener(changed))
    await _forget_removed(hass, entry)
    collectors = {
        id: Collector(hass, entry.entry_id, id, source, needed, days)
        for id, source in used.items()
    }
    entry.runtime_data = collectors
    if pairs:
        await _compare_voltages(hass, entry, pairs, limits)
    watching = Watching(hass, what) if what.items else None
    if watching:
        hass.data.setdefault(WATCHING, {})[entry.entry_id] = watching
        entry.async_on_unload(lambda: hass.data[WATCHING].pop(entry.entry_id, None) and None)
    if not collectors and not watching:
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
        if watching:
            watching.tick()

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, save))
    _create_devices(hass, entry, what)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    for collector in collectors.values():
        entry.async_on_unload(collector.async_start())
    if watching:
        entry.async_on_unload(watching.async_start())
    entry.async_on_unload(async_track_time_interval(hass, tick, TICK))
    return True


async def _compare_voltages(
    hass: HomeAssistant, entry: ConfigEntry, pairs: dict[str, Pair], limits: Limits
) -> None:
    """Apart from the estimates, because either can be there without the other."""
    comparing = Comparing(hass, entry.entry_id, pairs, limits)
    await comparing.async_load()
    hass.data.setdefault(COMPARING, {})[entry.entry_id] = comparing

    async def save(event: Event) -> None:
        await comparing.async_save()

    @callback
    def tick(now: datetime) -> None:
        comparing.tick()

    entry.async_on_unload(lambda: hass.data[COMPARING].pop(entry.entry_id, None) and None)
    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, save))
    entry.async_on_unload(comparing.async_start())
    entry.async_on_unload(async_track_time_interval(hass, tick, TICK))


def _create_devices(hass: HomeAssistant, entry: CircuitImpedanceEntry, what: Watched) -> None:
    """One for the installation, and one linked to it for each item with entities."""
    registry = dr.async_get(hass)
    estimate = "Line-neutral resistance estimate"
    common = {
        "config_entry_id": entry.entry_id,
        "entry_type": dr.DeviceEntryType.SERVICE,
    }
    # Also when the supply has no estimate
    whole = registry.async_get_or_create(
        **common, identifiers={(DOMAIN, device_id(entry))}, name=entry.title, model=estimate
    )
    estimated = {id for id, each in entry.runtime_data.items() if isinstance(each.source, Wiring)}
    home = stored(entry)
    for item in home.items if home else ():
        if item.id in estimated or item.id in what.items:
            registry.async_get_or_create(
                **common,
                identifiers={(DOMAIN, device_id(entry, item.id))},
                name=f"{entry.title} {item.name}",
                model=estimate if item.id in estimated else "Power and voltage",
                via_device_id=whole.id,
            )


async def _forget_removed(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Deletes the entities and steps of items that are no longer there.

    An item that only lost its sensors keeps both.
    """
    home = stored(entry)
    left = {device_id(entry, item.id) for item in home.items} if home else set()
    left.add(device_id(entry))
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        for domain, id in device.identifiers:
            if domain == DOMAIN and id not in left:
                registry.async_remove_device(device.id)
                await store(hass, entry.entry_id, id.removeprefix(f"{entry.entry_id}_")).async_remove()


async def async_unload_entry(hass: HomeAssistant, entry: CircuitImpedanceEntry) -> bool:
    if comparing := hass.data.get(COMPARING, {}).get(entry.entry_id):
        await comparing.async_save()
    if not entry.runtime_data and entry.entry_id not in hass.data.get(WATCHING, {}):
        return True
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        for collector in entry.runtime_data.values():
            await collector.async_save()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: CircuitImpedanceEntry) -> None:
    await store(hass, entry.entry_id).async_remove()
    await periods_store(hass, entry.entry_id).async_remove()
    home = stored(entry)
    for item in home.items if home else ():
        await store(hass, entry.entry_id, item.id).async_remove()
