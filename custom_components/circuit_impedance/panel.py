"""Shows the diagram for changing an installation on a page of its own.

The page is not in the sidebar. The settings dialog links to it. It does not
replace that dialog (`config_panel_domain`), which still has import and export.
"""

from __future__ import annotations

from pathlib import Path

from homeassistant.core import HomeAssistant

from .const import DOMAIN

BUNDLE = Path(__file__).parent / "frontend" / "circuit-impedance-card.js"
URL = f"/{DOMAIN}/{BUNDLE.name}"
PATH = "circuit-impedance"


async def async_register(hass: HomeAssistant) -> None:
    """Needs the built card, which is not in the repo. Without it, the forms remain."""
    if "frontend" not in hass.config.components:
        return
    if not (built := await hass.async_add_executor_job(_built)):
        return
    from homeassistant.components import panel_custom
    from homeassistant.components.http import StaticPathConfig

    await hass.http.async_register_static_paths([StaticPathConfig(URL, str(BUNDLE), False)])
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PATH,
        webcomponent_name="circuit-impedance-panel",
        module_url=f"{URL}?v={built}",
        require_admin=True,
    )


def _built() -> int | None:
    """When the card was built, so that browsers fetch a new one."""
    return int(BUNDLE.stat().st_mtime) if BUNDLE.is_file() else None


def link(hass: HomeAssistant, entry_id: str) -> str | None:
    """Address of the diagram, if it is there."""
    if "frontend" not in hass.config.components:
        return None
    from homeassistant.components import frontend

    if not frontend.async_panel_exists(hass, PATH):
        return None
    return f"/{PATH}?entry={entry_id}"
