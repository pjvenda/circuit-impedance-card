"""Gives browsers the card, and the page for editing circuits on a diagram.

The card is loaded on every dashboard, so nobody has to add it as a resource.
The page is not in the sidebar: the Configure button of the integration opens
it (`config_panel_domain`), with the config entry in its address.
"""

from __future__ import annotations

import logging
from pathlib import Path

from aiohttp import web

from homeassistant.core import HomeAssistant
from homeassistant.helpers.http import HomeAssistantView
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

BUNDLE = Path(__file__).parent / "frontend" / "circuit-impedance-card.js"
URL = f"/{DOMAIN}/{BUNDLE.name}"
PATH = "circuit-impedance-editor"
HAS_PAGE: HassKey[bool] = HassKey(f"{DOMAIN}_has_page")


class CardView(HomeAssistantView):
    """The built card. Loaded before anybody signs in, and has nothing private."""

    url = URL
    name = f"{DOMAIN}:card"
    requires_auth = False

    async def get(self, request: web.Request) -> web.FileResponse:
        # Browsers ask each time whether it changed, so that after an update
        # the card always matches the integration
        return web.FileResponse(BUNDLE, headers={"Cache-Control": "no-cache"})


async def async_register(hass: HomeAssistant) -> None:
    """Releases contain the built card, but the repo does not."""
    if "frontend" not in hass.config.components:
        return
    if not await hass.async_add_executor_job(BUNDLE.is_file):
        _LOGGER.warning(
            "The card is missing from this copy of the integration, so dashboards cannot show it. "
            "Install a release, or build the card and copy it to %s",
            BUNDLE,
        )
        return
    from homeassistant.components import frontend, panel_custom

    hass.http.register_view(CardView)
    frontend.add_extra_js_url(hass, URL)
    try:
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PATH,
            webcomponent_name="circuit-impedance-panel",
            module_url=URL,
            require_admin=True,
            config_panel_domain=DOMAIN,
        )
    except ValueError as error:
        # Such as a dashboard with the same address. Everything else still works
        _LOGGER.warning("The page for editing circuits is not available: %s", error)
    else:
        hass.data[HAS_PAGE] = True


def link(hass: HomeAssistant, entry_id: str) -> str | None:
    """Address of the page, if it is there."""
    return f"/{PATH}?config_entry={entry_id}" if hass.data.get(HAS_PAGE) else None
