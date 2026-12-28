"""Adding the integration. Everything else is part of the installation."""

from __future__ import annotations

from typing import Any

import probatio

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import DOMAIN
from .options_flow import InstallationFlow

SCHEMA = probatio.Schema({probatio.Required(CONF_NAME, default="Home"): selector.TextSelector()})


class CircuitImpedanceConfigFlow(ConfigFlow, domain=DOMAIN):
    """One entry per installation."""

    VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> InstallationFlow:
        return InstallationFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title=user_input[CONF_NAME], data={})
        return self.async_show_form(step_id="user", data_schema=SCHEMA)
