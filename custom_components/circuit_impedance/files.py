"""Commands to import and export an installation, or part of it, as text.

An import is worked out again from its text each time, so nothing is kept
between the steps: match the sensors, look at what changes, then save. The
format is in docs/sensors.md.
"""

from __future__ import annotations

from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from . import editing, matching
from .collector import async_would_clear, async_would_resume
from .const import CONF_GRID_STATUS, DOMAIN
from .installation import KINDS, Installation, InvalidInstallation, load_yaml, read, to_yaml
from .overview import overview
from .saving import refuse_shared_voltage, save, stored, version_of
from .websocket import find_entry

MAX_TEXT = 200_000
# Some systems say whether the grid is connected in words, or with a switch
STATUS_DOMAINS = ("binary_sensor", "sensor", "input_boolean", "switch")


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, import_text)
    websocket_api.async_register_command(hass, export_text)


def _combine(
    home: Installation | None, text: str, target: str | None, fixes: list[str]
) -> tuple[Installation, set[str]]:
    """The installation after an import, and the ids whose sensors came from the text."""
    if len(text) > MAX_TEXT:
        raise InvalidInstallation(["The text is too long"])
    data = load_yaml(text)
    if target is None:
        new = read(data, fixes)
        whole = editing.merge(home, new) if home else new
        return whole, editing.with_own_sensors(whole, new)
    if not home or not any(i.id == target and KINDS[i.kind].connects for i in home.items):
        raise InvalidInstallation(["Nothing can be connected to the chosen item"])
    whole = editing.insert(home, target, data, fixes)
    here = {item.id for item in home.items}
    return whole, {i.id for i in whole.items if i.sensors} - here


def _exists(hass: HomeAssistant, ref: matching.Reference) -> bool:
    domains = STATUS_DOMAINS if ref.field == CONF_GRID_STATUS else ("sensor",)
    return ref.entity.partition(".")[0] in domains and bool(
        hass.states.get(ref.entity) or er.async_get(hass).async_get(ref.entity)
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/import",
        probatio.Optional("entry"): str,
        probatio.Required("version"): str,
        probatio.Required("text"): str,
        # Without it, the text replaces the whole installation
        probatio.Optional("connected_to"): str,
        # The sensor to use here for each one in the text. Left out if it has no "use"
        probatio.Optional("sensors"): [
            {
                probatio.Required("field"): probatio.In(matching.ENTITIES),
                probatio.Required("entity"): str,
                probatio.Optional("use"): str,
            }
        ],
        # Names of the estimates that were shown to lose their load steps.
        # Saves if that is still right, and only sent after the review
        probatio.Optional("save"): [str],
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def import_text(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Answers with what is needed next. Nothing is saved before the review."""
    if (entry := find_entry(hass, connection, msg)) is None:
        return

    def reply(**result: Any) -> None:
        connection.send_result(msg["id"], result)

    if version_of(entry) != msg["version"]:
        reply(stale=True)
        return
    home, fixes, check_sign = stored(entry), [], []
    chosen = {(s["field"], s["entity"]): s["use"] for s in msg.get("sensors", ()) if s.get("use")}
    try:
        new, from_text = _combine(home, msg["text"], msg.get("connected_to"), fixes)
        found = matching.references(new, from_text)
        if found and "sensors" not in msg:
            reply(
                sensors=[
                    {
                        "field": ref.field,
                        "entity": ref.entity,
                        "items": ref.items,
                        "exists": _exists(hass, ref),
                    }
                    for ref in found
                ]
            )
            return
        if found:
            new, check_sign = matching.match(new, from_text, chosen)
        refuse_shared_voltage(hass, entry, new)
    except InvalidInstallation as error:
        reply(problems=error.problems)
        return

    lost = await async_would_clear(hass, entry, home, new)
    resumed = await async_would_resume(hass, entry, home, new)
    # Reading the steps takes a moment, in which somebody else may have saved
    if version_of(entry) != msg["version"]:
        reply(stale=True)
        return
    if msg.get("save") == lost:
        save(hass, entry, new)
        reply(saved=True)
        return
    changes = editing.changes(home, new)
    left_out = [ref.entity for ref in found if (ref.field, ref.entity) not in chosen]
    reply(
        review={
            "added": changes.added,
            "changed": changes.changed,
            "removed": changes.removed,
            "clears": lost,
            "resumes": list(resumed.values()),
            "left_out": list(dict.fromkeys(left_out)),
            "check_sign": check_sign,
            "fixes": fixes,
            "overview": overview(new),
        }
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/export",
        probatio.Optional("entry"): str,
        probatio.Required("item"): str,
        probatio.Optional("sensors", default=False): bool,
    }
)
@websocket_api.require_admin
@callback
def export_text(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """An item and everything connected through it."""
    if (entry := find_entry(hass, connection, msg)) is None:
        return
    home = stored(entry)
    if not home or not any(item.id == msg["item"] for item in home.items):
        connection.send_result(msg["id"], {"problems": ["This item no longer exists"]})
        return
    data = editing.extract(home, msg["item"], sensors=msg["sensors"])
    connection.send_result(msg["id"], {"text": to_yaml(data)})
