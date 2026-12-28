"""Setup and changes in Home Assistant's own dialogs."""

from __future__ import annotations

from typing import Any

import probatio

from homeassistant.components.binary_sensor import DOMAIN as BINARY_SENSOR
from homeassistant.components.sensor import DOMAIN as SENSOR, SensorDeviceClass
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_CURRENT,
    CONF_GRID_STATUS,
    CONF_INVERT,
    CONF_MIN_STEP,
    CONF_POWER,
    CONF_UPDATE_INTERVAL,
    CONF_VOLTAGE,
    DEFAULT_MIN_STEP,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    MEASURED,
)
from .options_flow import InstallationFlow


def _sensor(device_class: SensorDeviceClass) -> selector.EntitySelector:
    return selector.EntitySelector(
        selector.EntitySelectorConfig(domain=SENSOR, device_class=device_class)
    )


def _number(low: float, high: float, step: float, unit: str) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=low,
            max=high,
            step=step,
            unit_of_measurement=unit,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_NAME, default="Supply"): selector.TextSelector(),
        probatio.Required(CONF_VOLTAGE): _sensor(SensorDeviceClass.VOLTAGE),
        probatio.Optional(CONF_POWER): _sensor(SensorDeviceClass.POWER),
        probatio.Optional(CONF_CURRENT): _sensor(SensorDeviceClass.CURRENT),
        probatio.Required(CONF_INVERT, default=False): selector.BooleanSelector(),
        probatio.Optional(CONF_GRID_STATUS): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=BINARY_SENSOR)
        ),
        probatio.Required(
            CONF_UPDATE_INTERVAL, default=DEFAULT_UPDATE_INTERVAL
        ): _number(5, 60, 1, "s"),
        probatio.Required(CONF_MIN_STEP, default=DEFAULT_MIN_STEP): _number(2, 20, 0.5, "A"),
    }
)


class CircuitImpedanceConfigFlow(ConfigFlow, domain=DOMAIN):
    """One entry per installation."""

    VERSION = 1

    _data: dict[str, Any]

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> InstallationFlow:
        return InstallationFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors = _check(user_input)
        if user_input is not None and not errors:
            self._async_abort_entries_match({CONF_VOLTAGE: user_input[CONF_VOLTAGE]})
            return self.async_create_entry(title=user_input[CONF_NAME], data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors = _check(user_input)
        if user_input is not None and not errors:
            self._data = user_input
            if any(user_input.get(key) != entry.data.get(key) for key in MEASURED):
                return await self.async_step_confirm()
            return self._finish()
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, user_input or entry.data),
            errors=errors,
        )

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Warns that the steps collected so far will be cleared."""
        if user_input is None:
            return self.async_show_form(step_id="confirm")
        return self._finish()

    def _finish(self) -> ConfigFlowResult:
        assert self.source == SOURCE_RECONFIGURE
        # The collector ignores stored steps that came from other sensors
        return self.async_update_reload_and_abort(
            self._get_reconfigure_entry(), title=self._data[CONF_NAME], data=self._data
        )


def _check(user_input: dict[str, Any] | None) -> dict[str, str]:
    if user_input is not None and (CONF_POWER in user_input) == (CONF_CURRENT in user_input):
        return {"base": "power_or_current"}
    return {}
