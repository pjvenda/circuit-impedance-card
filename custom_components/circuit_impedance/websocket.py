"""Sends the installation to the card, and again whenever it changes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .card import card_config
from .collector import device_id, live_resistances, resistance_signal
from .const import CONF_INSTALLATION, DOMAIN
from .estimates import TURNED_OFF, Wiring, estimates
from .installation import Installation, read


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, subscribe)


def card_message(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    stored = entry.options.get(CONF_INSTALLATION)
    if not stored:
        return {"entry": entry.entry_id, "config": None}
    home = read(stored)
    config, found = card_config(home, live_resistances(entry)), _resistances(hass, entry, home)
    if None in found and not config["supply"].get("off_grid"):
        config["supply"]["resistance"] = found[None]
    for each in config["nodes"]:
        if dead := _no_power(hass, entry, each["id"]):
            each["no_power"] = dead
    for each in (*config["nodes"], *config["sources"]):
        if each["id"] in found:
            each["resistance"] = found[each["id"]]
    return {"entry": entry.entry_id, "config": config}


def _no_power(hass: HomeAssistant, entry: ConfigEntry, item: str) -> str | None:
    """The entity that says so, unless there is none or somebody turned it off."""
    registry = er.async_get(hass)
    entity = registry.async_get_entity_id("binary_sensor", DOMAIN, f"{device_id(entry, item)}_no_power")
    return entity if entity and not registry.async_get(entity).disabled_by else None


def _resistances(
    hass: HomeAssistant, entry: ConfigEntry, home: Installation
) -> dict[str | None, dict[str, Any]]:
    """Where the card finds each estimate, or why there is none, by item id."""
    registry = er.async_get(hass)
    result: dict[str | None, dict[str, Any]] = {}
    for id, source in estimates(home).items():
        if isinstance(source, str):
            item = home.item(id) if id else None
            # Nobody expects one for a circuit, or a plug it was not turned on for
            if item is None or (
                item.can_estimate and not (item.kind == "plug" and source == TURNED_OFF)
            ):
                result[id] = {"reason": source}
            continue
        ids = {
            name: registry.async_get_entity_id("sensor", DOMAIN, f"{device_id(entry, id)}_{key}")
            for name, key in (("entity", "loop_resistance"), ("status", "resistance_status"))
        }
        if None in ids.values():
            continue  # Not created yet. The registry says when they are
        info: dict[str, Any] = dict(ids)
        # Somebody may have turned off only this one
        change = registry.async_get_entity_id("sensor", DOMAIN, f"{device_id(entry, id)}_resistance_change")
        at_least = isinstance(source, Wiring) and source.at_least
        if at_least:
            info["at_least"] = True
        elif change and not registry.async_get(change).disabled_by:
            info["change"] = change
        if any(registry.async_get(entity).disabled_by for entity in ids.values()):
            info["disabled"] = True
        if isinstance(source, Wiring):
            info |= {"from": source.upstream_name, "to": source.name}
        result[id] = info
    return result


@callback
def find_entry(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> ConfigEntry | None:
    """The installation asked for, or the only one. Reports an error if there is none."""
    entries = hass.config_entries.async_entries(DOMAIN)
    if wanted := msg.get("entry"):
        entries = [entry for entry in entries if entry.entry_id == wanted]
    if not entries:
        connection.send_error(msg["id"], "not_found", "This installation does not exist")
        return None
    if len(entries) > 1:
        choices = ", ".join(f"{entry.entry_id} ({entry.title})" for entry in entries)
        connection.send_error(msg["id"], "several", f"Set entry to one of: {choices}")
        return None
    return entries[0]


@callback
def follow(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    message: Callable[[HomeAssistant, ConfigEntry], dict[str, Any]],
) -> None:
    """Sends a message about an installation now, and again whenever it changes."""
    if (entry := find_entry(hass, connection, msg)) is None:
        return
    sent: dict[str, Any] = {}

    @callback
    def send(updated: ConfigEntry) -> None:
        nonlocal sent
        sent = message(hass, updated)
        connection.send_event(msg["id"], sent)

    @callback
    def changed(change: ConfigEntryChange, updated: ConfigEntry) -> None:
        if updated.entry_id != entry.entry_id:
            return
        if change is ConfigEntryChange.REMOVED:
            connection.send_event(msg["id"], {"entry": entry.entry_id, "removed": True})
        else:
            send(updated)

    @callback
    def renamed(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        """The card finds the resistances by entity id, which people can change."""
        if hass.config_entries.async_get_entry(entry.entry_id) and message(hass, entry) != sent:
            send(entry)

    @callback
    def measured() -> None:
        """A guess about a cable can rest on a live resistance."""
        if message(hass, entry) != sent:
            send(entry)

    @callback
    def ours(data: er.EventEntityRegistryUpdatedData) -> bool:
        found = er.async_get(hass).async_get(data["entity_id"])
        return found is not None and found.config_entry_id == entry.entry_id

    stops = [
        async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, changed),
        async_dispatcher_connect(hass, resistance_signal(entry.entry_id), measured),
        hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, renamed, event_filter=ours),
    ]

    @callback
    def stop() -> None:
        for each in stops:
            each()

    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])
    send(entry)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/subscribe",
        probatio.Optional("entry"): str,
    }
)
@callback
def subscribe(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Without an entry, uses the only one there is."""
    follow(hass, connection, msg, card_message)
