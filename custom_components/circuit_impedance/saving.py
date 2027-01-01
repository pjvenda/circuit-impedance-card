"""Reads and saves the installation of a config entry."""

from __future__ import annotations

from hashlib import sha256
import json

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .const import (
    CONF_INSTALLATION,
    CONF_LEARNING_DAYS,
    CONF_STEPS_NEEDED,
    DEFAULT_STEPS_NEEDED,
    DOMAIN,
)
from .drift import DEFAULT_LEARNING_DAYS
from .estimates import supply
from .installation import Installation, InvalidInstallation, read, write


def stored(entry: ConfigEntry) -> Installation | None:
    found = entry.options.get(CONF_INSTALLATION)
    return read(found) if found else None


def steps_needed(entry: ConfigEntry) -> int:
    """Load steps before a resistance is shown."""
    return entry.options.get(CONF_STEPS_NEEDED, DEFAULT_STEPS_NEEDED)


def learning_days(entry: ConfigEntry) -> int:
    """Days before a baseline can be set."""
    return entry.options.get(CONF_LEARNING_DAYS, DEFAULT_LEARNING_DAYS)


@callback
def save_settings(hass: HomeAssistant, entry: ConfigEntry, changes: dict[str, int]) -> None:
    """Stores only what is not the default, so that the rest follows it."""
    usual = {CONF_STEPS_NEEDED: DEFAULT_STEPS_NEEDED, CONF_LEARNING_DAYS: DEFAULT_LEARNING_DAYS}
    options = {
        key: value
        for key, value in {**entry.options, **changes}.items()
        if key not in usual or value != usual[key]
    }
    hass.config_entries.async_update_entry(entry, options=options)


def version_of(entry: ConfigEntry) -> str:
    """Changes with the installation, so that nobody overwrites what they have not seen."""
    text = json.dumps(entry.options.get(CONF_INSTALLATION), sort_keys=True, default=str)
    return sha256(text.encode()).hexdigest()[:16]


@callback
def save(hass: HomeAssistant, entry: ConfigEntry, installation: Installation) -> None:
    hass.config_entries.async_update_entry(
        entry,
        options={**entry.options, CONF_INSTALLATION: write(installation, sensors=True)},
    )


def refuse_shared_voltage(hass: HomeAssistant, entry: ConfigEntry, new: Installation) -> None:
    """Two estimates from one voltage sensor would describe the same supply."""
    found, now = supply(new), supply(stored(entry))
    if isinstance(found, str) or (not isinstance(now, str) and now.voltage == found.voltage):
        return
    for each in hass.config_entries.async_entries(DOMAIN):
        if each.entry_id == entry.entry_id or (home := stored(each)) is None:
            continue
        other = supply(home)
        if not isinstance(other, str) and other.voltage == found.voltage:
            raise InvalidInstallation(
                [f"{found.voltage} is already the supply voltage of {each.title}"]
            )
