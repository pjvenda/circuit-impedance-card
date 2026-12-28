"""Runs the integration in a test Home Assistant, with a made-up supply."""

from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.circuit_impedance.const import DOMAIN
from custom_components.circuit_impedance.diagnostics import async_get_config_entry_diagnostics

VOLTS, GRID, STATUS = "sensor.volts", "sensor.grid", "binary_sensor.grid_status"
RESISTANCE = "sensor.supply_loop_resistance"
STATE = "sensor.supply_resistance_status"
STEPS = "sensor.supply_accepted_steps"
CONFIG = {
    "name": "Supply",
    "voltage": VOLTS,
    "power": GRID,
    "invert": False,
    "grid_status": STATUS,
    "update_interval": 5,
    "min_step": 4,
}


class Supply:
    """0.10 ohms, with a load that switches on and off."""

    def __init__(self, hass, freezer):
        self.hass, self.freezer = hass, freezer
        self.volts_unit, self.power_unit, self.scale = "V", "W", 1.0
        self.sign, self.ohms, self.on, self.frozen = 1, 0.10, False, False

    def send(self, amps):
        volts = 240 - self.ohms * amps
        if not self.frozen:
            self.hass.states.async_set(VOLTS, f"{volts:.1f}", {"unit_of_measurement": self.volts_unit})
        self.hass.states.async_set(
            GRID, str(round(self.sign * amps * volts * self.scale, 3)),
            {"unit_of_measurement": self.power_unit},
        )

    async def wait(self, seconds, amps=0.0):
        for _ in range(seconds // 5):
            self.freezer.tick(5)
            self.send(amps)
            async_fire_time_changed(self.hass, dt_util.utcnow())
            await self.hass.async_block_till_done()

    async def steps(self, count, size=20.0):
        for i in range(count):
            self.on = not self.on
            await self.wait(50, (size if not callable(size) else size(i)) if self.on else 0.0)


@pytest.fixture
def supply(hass, freezer):
    supply = Supply(hass, freezer)
    hass.states.async_set(STATUS, "on")
    supply.send(0)
    return supply


async def start(hass, **changes):
    data = {k: v for k, v in {**CONFIG, **changes}.items() if v is not None}
    entry = MockConfigEntry(domain=DOMAIN, title="Supply", data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def shown(hass, entity):
    return hass.states.get(entity).state


async def test_finds_the_resistance(hass, supply):
    await start(hass)
    assert (shown(hass, RESISTANCE), shown(hass, STATE)) == ("unknown", "collecting")
    await supply.wait(50)
    await supply.steps(21)
    assert float(shown(hass, RESISTANCE)) == pytest.approx(0.10, abs=0.005)
    assert shown(hass, STATE) == "ok"
    assert int(shown(hass, STEPS)) >= 20
    assert hass.states.get(RESISTANCE).attributes["unit_of_measurement"] == "Ω"
    assert "standard_error" in hass.states.get(STATE).attributes


async def test_units_and_current(hass, supply):
    supply.power_unit, supply.scale = "kW", -0.001
    await start(hass, invert=True)
    await supply.wait(50)
    await supply.steps(21)
    assert float(shown(hass, RESISTANCE)) == pytest.approx(0.10, abs=0.005)


async def test_wrong_direction(hass, supply):
    supply.sign = -1
    await start(hass)
    await supply.wait(50)
    await supply.steps(21)
    assert (shown(hass, RESISTANCE), shown(hass, STATE)) == ("unknown", "wrong_direction")


async def test_too_coarse(hass, supply):
    supply.ohms = 0.0
    await start(hass)
    await supply.wait(50)
    await supply.steps(21)
    assert (shown(hass, RESISTANCE), shown(hass, STATE)) == ("unknown", "too_coarse")


async def test_inconsistent(hass, supply):
    # Small steps come with an extra voltage change that current does not explain
    await start(hass)
    await supply.wait(50)
    for i in range(24):
        size = 30.0 if i % 4 < 2 else 5.0
        supply.ohms = 0.10 if size == 30.0 else 0.40
        await supply.steps(1, size)
    assert shown(hass, STATE) == "inconsistent"
    assert shown(hass, RESISTANCE) != "unknown"


async def test_grid_disconnected_keeps_the_result(hass, supply):
    await start(hass)
    await supply.wait(50)
    await supply.steps(22)
    before, count = shown(hass, RESISTANCE), shown(hass, STEPS)
    hass.states.async_set(STATUS, "off")
    await supply.steps(4)
    assert shown(hass, STATE) == "grid_disconnected"
    assert shown(hass, RESISTANCE) == before
    assert int(shown(hass, STEPS)) <= int(count) + 1


@pytest.mark.parametrize("state", ["unavailable", "unknown", "nonsense"])
async def test_unusable_voltage(hass, supply, state):
    await start(hass)
    hass.states.async_set(VOLTS, state, {"unit_of_measurement": "V"})
    supply.frozen = True
    await supply.wait(20)
    assert (shown(hass, RESISTANCE), shown(hass, STATE)) == ("unknown", "sensor_unavailable")


async def test_unexpected_unit_is_missing(hass, supply):
    supply.volts_unit = "°C"
    await start(hass)
    await supply.wait(20)
    assert shown(hass, STATE) == "sensor_unavailable"


async def test_silent_sensor_is_missing_but_repeats_are_not(hass, supply):
    await start(hass)
    await supply.wait(700)  # The same values, written again each time
    assert shown(hass, STATE) == "collecting"
    supply.frozen = True
    await supply.wait(620)
    assert shown(hass, STATE) == "sensor_unavailable"


async def test_steps_survive_a_reload(hass, supply):
    entry = await start(hass)
    await supply.wait(50)
    await supply.steps(22)
    before = shown(hass, RESISTANCE), shown(hass, STEPS)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert (shown(hass, RESISTANCE), shown(hass, STEPS)) == before


async def test_stored_after_a_step_and_at_shutdown(hass, supply, hass_storage):
    entry = await start(hass)
    key = f"{DOMAIN}.{entry.entry_id}"
    await supply.wait(50)
    await supply.steps(2)
    await supply.wait(60)
    assert len(hass_storage[key]["data"]["estimator"]["steps"]) == 2
    del hass_storage[key]
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    assert key in hass_storage


async def test_removing_the_entry_deletes_the_steps(hass, supply, hass_storage):
    entry = await start(hass)
    await hass.config_entries.async_reload(entry.entry_id)
    assert f"{DOMAIN}.{entry.entry_id}" in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert f"{DOMAIN}.{entry.entry_id}" not in hass_storage


async def test_clock_set_back_keeps_the_steps(hass, supply, freezer):
    entry = await start(hass)
    await supply.wait(50)
    await supply.steps(4)
    count = int(shown(hass, STEPS))
    freezer.move_to(dt_util.utcnow() - timedelta(hours=1))
    entry.runtime_data._tick(dt_util.utcnow())
    supply.on = False
    supply.send(0)
    entry.runtime_data._read_all()
    await supply.wait(50)
    supply.on = False
    for amps in (20.0, 0.0, 20.0):
        await supply.wait(50, amps)
    entry.runtime_data._tick(dt_util.utcnow())
    assert int(shown(hass, STEPS)) >= count + 2


async def configure(hass, flow, data):
    return await hass.config_entries.flow.async_configure(flow["flow_id"], data)


async def test_setup_form(hass, supply):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert flow["type"] is FlowResultType.FORM
    neither = {k: v for k, v in CONFIG.items() if k != "power"}
    for wrong in (neither, {**CONFIG, "current": "sensor.amps"}):
        flow = await configure(hass, flow, wrong)
        assert flow["errors"] == {"base": "power_or_current"}
    done = await configure(hass, flow, CONFIG)
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert done["data"] == CONFIG
    await hass.async_block_till_done()
    names = {e.entity_id for e in er.async_get(hass).entities.values() if e.platform == DOMAIN}
    assert names == {RESISTANCE, STATE, STEPS, "sensor.supply_last_accepted_step"}
    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert (await configure(hass, again, CONFIG))["reason"] == "already_configured"


async def test_changing_timing_keeps_steps_but_a_new_sensor_clears_them(hass, supply):
    entry = await start(hass)
    await supply.wait(50)
    await supply.steps(4)
    count = int(shown(hass, STEPS))
    assert count > 0

    flow = await entry.start_reconfigure_flow(hass)
    done = await configure(hass, flow, {**CONFIG, "update_interval": 10})
    assert done["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert int(shown(hass, STEPS)) == count

    flow = await entry.start_reconfigure_flow(hass)
    flow = await configure(hass, flow, {**CONFIG, "invert": True})
    assert flow["step_id"] == "confirm"
    assert int(shown(hass, STEPS)) == count  # Nothing is cleared before confirming
    done = await configure(hass, flow, {})
    assert done["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert int(shown(hass, STEPS)) == 0


async def test_diagnostics_leave_out_entity_names(hass, supply):
    entry = await start(hass)
    await supply.wait(50)
    await supply.steps(3)
    found = await async_get_config_entry_diagnostics(hass, entry)
    assert found["results"]["steps"]
    assert not any(name in str(found) for name in (VOLTS, GRID, STATUS))
