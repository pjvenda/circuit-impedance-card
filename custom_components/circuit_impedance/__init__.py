"""An empty placeholder. The code is on the dev branch, and in the pre-releases.

If it replaces a working version, everything that one stored is left as it is.
"""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    raise ConfigEntryError(
        "This version is an empty placeholder. Install a pre-release of Circuit Impedance "
        "instead. What you entered is kept"
    )
