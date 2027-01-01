"""Commands for the diagram on which administrators change an installation.

They check every change, and ask before load steps are lost. files.py has those
for import and export. The format is in docs/sensors.md.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, replace
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.loader import async_get_loaded_integration

from . import editing
from .calibration import LIMITS, OFFSET, Limits
from .collector import (
    Collector,
    async_clear,
    async_with_steps,
    async_would_clear,
    async_would_resume,
    is_at_least,
    live_resistances,
)
from .const import (
    CONF_LEARNING_DAYS,
    CONF_STEPS_NEEDED,
    DEFAULT_STEPS_NEEDED,
    DOMAIN,
    STEPS_NEEDED_LIMITS,
)
from .drift import DEFAULT_LEARNING_DAYS, LEARNING_DAYS_LIMITS
from .forms import changed, check_place, form_fields, other_kinds, shown_values
from .inference import infer
from .installation import KINDS, Installation, InvalidInstallation, Item
from .overview import calculated, explain, overview
from .saving import (
    calibration_limits,
    learning_days,
    refuse_shared_voltage,
    save,
    save_settings,
    steps_needed,
    stored,
    version_of,
    voltage_margins,
)
from .voltages import comparison
from .watch import MARGINS, Margins
from .websocket import card_message, find_entry, follow


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, edit)
    websocket_api.async_register_command(hass, change)
    websocket_api.async_register_command(hass, steps)
    websocket_api.async_register_command(hass, restart)
    websocket_api.async_register_command(hass, baseline)
    websocket_api.async_register_command(hass, settings)
    websocket_api.async_register_command(hass, voltages)
    websocket_api.async_register_command(hass, correct)


def _edit_message(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    home = stored(entry)
    live = live_resistances(entry)
    found = infer(home, live) if home else {}
    return {
        **card_message(hass, entry),
        "title": entry.title,
        # Of the running code, which an update changes only after a restart
        "integration": str(async_get_loaded_integration(hass, DOMAIN).version),
        "version": version_of(entry),
        "steps_needed": {
            "value": steps_needed(entry),
            "default": DEFAULT_STEPS_NEEDED,
            "limits": STEPS_NEEDED_LIMITS,
        },
        "learning_days": {
            "value": learning_days(entry),
            "default": DEFAULT_LEARNING_DAYS,
            "limits": LEARNING_DAYS_LIMITS,
        },
        "voltage_range": {
            key: {
                "value": getattr(voltage_margins(entry), key),
                "default": getattr(Margins, key),
                "limits": limits,
            }
            for key, limits in MARGINS.items()
        },
        "calibration": {
            key: {
                "value": getattr(calibration_limits(entry), key),
                "default": getattr(Limits, key),
                "limits": limits,
            }
            for key, limits in LIMITS.items()
        },
        # What the form of a new item has. Its place decides nothing but the root's.
        "kinds": {
            kind: {
                "connects": KINDS[kind].connects,
                "becomes": other_kinds(kind),
                "fields": form_fields(Item(id="new", kind=kind, name="", parent="any")),
            }
            for kind in KINDS
        },
        "overview": overview(home, live) if home else None,
        "items": [
            {
                "id": item.id,
                "kind": item.kind,
                "name": item.name,
                "parent": item.parent,
                "fields": form_fields(item),
                "values": shown_values(item),
                "calculated": calculated(item, found[item.id]),
                "notes": explain(found[item.id]),
                "discrepancies": found[item.id].discrepancies,
                "up": editing.can_move(home, item.id, -1),
                "down": editing.can_move(home, item.id, 1),
            }
            for item in (home.items if home else ())
        ],
    }


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/edit",
        probatio.Optional("entry"): str,
    }
)
@websocket_api.require_admin
@callback
def edit(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Sends every item with the values of its form, and again after each change."""
    follow(hass, connection, msg, _edit_message)


def _collectors(entry: ConfigEntry) -> dict[str | None, Collector]:
    """The estimates that are running."""
    return entry.runtime_data if entry.state is ConfigEntryState.LOADED else {}


def _find(home: Installation, id: str) -> Item:
    if not any(item.id == id for item in home.items):
        raise InvalidInstallation(["This item no longer exists"])
    return home.item(id)


def _start(home: Installation | None, msg: dict[str, Any]) -> tuple[Installation, str]:
    if home is not None:
        raise InvalidInstallation(["There is already an installation"])
    new = editing.starter()
    return new, new.root.id


def _add(home: Installation, msg: dict[str, Any]) -> tuple[Installation, str]:
    form = msg["form"]
    to = _find(home, form.get("connected_to", home.root.id))
    if form.get("kind") not in KINDS:
        raise InvalidInstallation(["Choose what to add"])
    before = {item.id for item in home.items}
    added = editing.insert(home, to.id, {form["kind"]: form.get("name")})
    item = next(item for item in added.items if item.id not in before)
    return editing.put(added, changed(item, form)), item.id


def _put(home: Installation, msg: dict[str, Any]) -> tuple[Installation, str]:
    item = _find(home, msg["item"])
    check_place(home, item, msg["form"])
    return editing.put(home, changed(item, msg["form"])), item.id


def _remove(home: Installation, msg: dict[str, Any]) -> tuple[Installation, str]:
    item = _find(home, msg["item"])
    return editing.remove(home, item.id, with_connected=msg["with_connected"]), item.parent or ""


def _move(home: Installation, msg: dict[str, Any]) -> tuple[Installation, str]:
    item = _find(home, msg["item"])
    return editing.move(home, item.id, msg["by"]), item.id


ACTIONS: dict[str, Callable[[Any, dict[str, Any]], tuple[Installation, str]]] = {
    "start": _start,
    "add": _add,
    "put": _put,
    "remove": _remove,
    "move": _move,
}
NEEDS = {"add": ("form",), "put": ("item", "form"), "remove": ("item",), "move": ("item", "by")}


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/change",
        probatio.Optional("entry"): str,
        probatio.Required("version"): str,
        probatio.Required("action"): probatio.In(list(ACTIONS)),
        probatio.Optional("item"): str,
        probatio.Optional("form"): dict,
        probatio.Optional("by"): probatio.In([-1, 1]),
        probatio.Optional("with_connected", default=False): bool,
        # Answers to the questions below
        probatio.Optional("clear", default=False): bool,
        probatio.Optional("steps"): probatio.In(["keep", "clear"]),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def change(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Makes one change. Nothing is saved while there is a problem or question left."""
    if (entry := find_entry(hass, connection, msg)) is None:
        return
    action = msg["action"]
    if missing := [key for key in NEEDS.get(action, ()) if key not in msg]:
        connection.send_error(msg["id"], "invalid_format", f"{action} needs {', '.join(missing)}")
        return

    def is_stale() -> bool:
        return version_of(entry) != msg["version"]

    def reply(**result: Any) -> None:
        connection.send_result(msg["id"], result)

    if is_stale():
        reply(stale=True)
        return
    home = stored(entry)
    if home is None and action != "start":
        reply(problems=["Nothing has been entered yet"])
        return
    try:
        new, item = ACTIONS[action](home, msg)
        refuse_shared_voltage(hass, entry, new)
    except InvalidInstallation as error:
        reply(problems=error.problems)
        return
    except (AttributeError, KeyError, TypeError, ValueError):
        connection.send_error(msg["id"], "invalid_format", "The form has a value of the wrong type")
        return

    if not msg["clear"] and (lost := await async_would_clear(hass, entry, home, new)):
        reply(clears=lost)
        return
    resumed = await async_would_resume(hass, entry, home, new)
    if resumed and "steps" not in msg:
        reply(resumes=list(resumed.values()))
        return
    # Reading the steps takes a moment, in which somebody else may have saved
    if is_stale():
        reply(stale=True)
        return
    if msg.get("steps") == "clear":
        for id in resumed:
            await async_clear(hass, entry, id)
        if is_stale():
            reply(stale=True)
            return
    save(hass, entry, new)
    reply(saved=True, item=item)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/steps",
        probatio.Optional("entry"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def steps(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Which estimates have load steps, and so can be started again, and their baselines.

    Null is the supply.
    """
    if (entry := find_entry(hass, connection, msg)) is None:
        return
    async with entry.setup_lock:  # A change of the settings may still be reloading it
        found = await async_with_steps(hass, entry, stored(entry))
        baselines = [
            {"item": id, "change": each.change_percent, **each.drift}
            for id, each in _collectors(entry).items()
            if not is_at_least(each.source)
        ]
        noise = [
            {"item": id, "text": text}
            for id, each in _collectors(entry).items()
            if (text := each.noise_text)
        ]
        connection.send_result(
            msg["id"], {"items": list(found), "baselines": baselines, "noise": noise}
        )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/restart",
        probatio.Optional("entry"): str,
        probatio.Required("version"): str,
        probatio.Required("item"): probatio.Any(str, None),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def restart(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Deletes the load steps of one estimate, such as after a plug was moved."""
    if (entry := find_entry(hass, connection, msg)) is None:
        return
    if version_of(entry) != msg["version"]:
        connection.send_result(msg["id"], {"stale": True})
        return
    if msg["item"] not in await async_with_steps(hass, entry, stored(entry)):
        connection.send_result(msg["id"], {"problems": ["It has no load steps"]})
        return
    await async_clear(hass, entry, msg["item"])
    connection.send_result(msg["id"], {"saved": True})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/baseline",
        probatio.Optional("entry"): str,
        probatio.Required("item"): probatio.Any(str, None),
        probatio.Required("action"): probatio.In(["confirm", "renew"]),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def baseline(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Sets the baseline of one estimate, or starts learning a new one."""
    if (entry := find_entry(hass, connection, msg)) is None:
        return
    collector = _collectors(entry).get(msg["item"])
    if collector is not None and is_at_least(collector.source):
        problem = "It has no baseline, because the result is only the least the resistance can be"
        connection.send_result(msg["id"], {"problems": [problem]})
    elif collector is None:
        connection.send_result(msg["id"], {"problems": ["It is not being estimated"]})
    elif msg["action"] == "renew":
        await collector.async_renew_baseline()
        connection.send_result(msg["id"], {"saved": True})
    elif await collector.async_confirm_baseline():
        connection.send_result(msg["id"], {"saved": True})
    else:
        connection.send_result(msg["id"], {"problems": ["It is no longer ready for a baseline"]})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/settings",
        probatio.Optional("entry"): str,
        probatio.Optional(CONF_STEPS_NEEDED): probatio.All(
            int, probatio.Range(*STEPS_NEEDED_LIMITS)
        ),
        probatio.Optional(CONF_LEARNING_DAYS): probatio.All(
            int, probatio.Range(*LEARNING_DAYS_LIMITS)
        ),
        **{
            probatio.Optional(key): probatio.All(probatio.Any(int, float), probatio.Range(*limits))
            for key, limits in MARGINS.items()
        },
        **{
            probatio.Optional(key): probatio.All(
                int if key == "idle_periods" else probatio.Any(int, float), probatio.Range(*limits)
            )
            for key, limits in LIMITS.items()
        },
    }
)
@websocket_api.require_admin
@callback
def settings(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """How the estimates work, apart from what describes the installation."""
    if (entry := find_entry(hass, connection, msg)) is not None:
        keys = (CONF_STEPS_NEEDED, CONF_LEARNING_DAYS, *MARGINS, *LIMITS)
        save_settings(hass, entry, {key: msg[key] for key in keys if key in msg})
        connection.send_result(msg["id"], {"saved": True})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/voltages",
        probatio.Optional("entry"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def voltages(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """How each voltage sensor compares with the next one, and what would correct it."""
    if (entry := find_entry(hass, connection, msg)) is None:
        return
    async with entry.setup_lock:  # A change of the settings may still be reloading it
        found = comparison(hass, entry, stored(entry))
        connection.send_result(msg["id"], {"items": [asdict(each) for each in found]})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/correct",
        probatio.Optional("entry"): str,
        probatio.Required("version"): str,
        probatio.Required("item"): str,
        # What was shown, so that nobody accepts something else
        probatio.Required("correction"): probatio.Any(int, float),
    }
)
@websocket_api.require_admin
@callback
def correct(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Accepts the correction suggested for one voltage sensor."""
    if (entry := find_entry(hass, connection, msg)) is None:
        return
    if version_of(entry) != msg["version"]:
        connection.send_result(msg["id"], {"stale": True})
        return
    home = stored(entry)
    found = next((r for r in comparison(hass, entry, home) if r.item == msg["item"]), None)
    if found is None or found.correction is None or found.correction != msg["correction"]:
        connection.send_result(msg["id"], {"problems": ["The suggestion has changed meanwhile"]})
        return
    item = home.item(found.item)
    sensors = {key: value for key, value in item.sensors.items() if key != OFFSET}
    if found.correction:
        sensors[OFFSET] = found.correction
    save(hass, entry, editing.put(home, replace(item, sensors=sensors)))
    connection.send_result(msg["id"], {"saved": True})
