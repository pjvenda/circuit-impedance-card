"""Reads and saves the installation of a config entry."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .const import CONF_INSTALLATION, DOMAIN
from .estimates import supply
from .installation import Installation, InvalidInstallation, read, write


def stored(entry: ConfigEntry) -> Installation | None:
    found = entry.options.get(CONF_INSTALLATION)
    return read(found) if found else None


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
