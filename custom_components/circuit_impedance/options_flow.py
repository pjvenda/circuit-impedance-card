"""What the Configure button shows when the page cannot open.

The button normally opens the page (see panel.py). Home Assistant opens this
instead if the page is not there, or if the installation failed to load.
"""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlowResult, OptionsFlow

from . import panel


class InstallationFlow(OptionsFlow):
    """Says where the page is, or why there is none."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if address := panel.link(self.hass, self.config_entry.entry_id):
            return self.async_abort(
                reason="open_page", description_placeholders={"page": address}
            )
        if not await self.hass.async_add_executor_job(panel.BUNDLE.is_file):
            return self.async_abort(reason="no_card")
        return self.async_abort(
            reason="no_page", description_placeholders={"path": f"/{panel.PATH}"}
        )
