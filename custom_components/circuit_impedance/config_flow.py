"""Says that there is nothing to set up yet."""

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult


class CircuitImpedanceConfigFlow(ConfigFlow, domain="circuit_impedance"):
    # The same as in the pre-releases, so that their entries are not refused
    VERSION = 2

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_abort(reason="placeholder")
