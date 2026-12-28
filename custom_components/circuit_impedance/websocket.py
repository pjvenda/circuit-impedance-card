"""Sends the installation to the card, and again whenever it changes."""

from __future__ import annotations

from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .card import card_config
from .const import CONF_INSTALLATION, DOMAIN
from .installation import read


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, subscribe)


def _message(entry: ConfigEntry) -> dict[str, Any]:
    stored = entry.options.get(CONF_INSTALLATION)
    config = card_config(read(stored), dict(entry.data)) if stored else None
    return {"entry": entry.entry_id, "config": config}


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
    entries = hass.config_entries.async_entries(DOMAIN)
    if wanted := msg.get("entry"):
        entries = [entry for entry in entries if entry.entry_id == wanted]
    if not entries:
        connection.send_error(msg["id"], "not_found", "This installation does not exist")
        return
    if len(entries) > 1:
        choices = ", ".join(f"{entry.entry_id} ({entry.title})" for entry in entries)
        connection.send_error(msg["id"], "several", f"Set entry to one of: {choices}")
        return
    entry = entries[0]

    @callback
    def changed(change: ConfigEntryChange, updated: ConfigEntry) -> None:
        if updated.entry_id != entry.entry_id:
            return
        if change is ConfigEntryChange.REMOVED:
            connection.send_event(msg["id"], {"entry": entry.entry_id, "removed": True})
        else:
            connection.send_event(msg["id"], _message(updated))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_CONFIG_ENTRY_CHANGED, changed
    )
    connection.send_result(msg["id"])
    connection.send_event(msg["id"], _message(entry))
