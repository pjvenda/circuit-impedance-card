"""The entities for a circuit without power, and a voltage out of range."""

import pytest
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from page import Page
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.circuit_impedance.const import DOMAIN
from custom_components.circuit_impedance.installation import load_yaml
from custom_components.circuit_impedance.watching import WATCHING

HOME = """
board: Main
id: main
sensors: { voltage: sensor.main_v }
connected:
  - grid: Grid
    id: grid
  - circuit: Kitchen
    id: kitchen
    connected:
      - plug: Kettle
        id: kettle
        sensors: { power: sensor.kettle_p, voltage: sensor.kettle_v }
      - plug: Fridge
        id: fridge
        sensors: { power: sensor.fridge_p }
  - circuit: Water
    id: water
    connected:
      - appliance: Heater
        id: heater
        sensors: { voltage: sensor.heater_v }
"""
NAMES = ("main_v", "kettle_v", "heater_v", "kettle_p", "fridge_p")


class House:
    def __init__(self, hass, freezer):
        self.hass, self.freezer = hass, freezer
        self.values = {name: 240 if name.endswith("v") else 0 for name in NAMES}
        self.send()

    def send(self):
        for name, value in self.values.items():
            unit = {"unit_of_measurement": "V" if name.endswith("v") else "W"}
            self.hass.states.async_set(f"sensor.{name}", str(value), unit)

    async def wait(self, seconds, **values):
        self.values.update(values)
        for _ in range(seconds // 10):
            self.freezer.tick(10)
            self.send()
            async_fire_time_changed(self.hass, dt_util.utcnow())
            await self.hass.async_block_till_done()

    def state(self, name):
        return self.hass.states.get(f"binary_sensor.home_{name}")


@pytest.fixture
def house(hass, freezer):
    return House(hass, freezer)


@pytest.fixture
async def entry(hass, house):
    entry = MockConfigEntry(domain=DOMAIN, title="Home", version=2, options={"installation": load_yaml(HOME)})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
async def page(hass, entry, hass_ws_client):
    return Page(hass, hass_ws_client, entry)


async def test_entities(hass, house, entry):
    found = {e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    assert found == {f"binary_sensor.home_{name}" for name in (
        "kitchen_no_power", "water_no_power",
        "main_voltage_out_of_range", "kettle_voltage_out_of_range", "heater_voltage_out_of_range",
    )}
    for entity in found:
        state = hass.states.get(entity)
        assert (state.state, state.attributes["device_class"]) == ("off", "problem")
    assert len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 6  # With the whole


async def test_a_circuit_loses_power(hass, house, entry):
    await house.wait(60)
    await house.wait(40, kettle_v="unavailable", kettle_p="unavailable", fridge_p="unavailable")
    assert house.state("kitchen_no_power").state == "off"
    await house.wait(40)
    state = house.state("kitchen_no_power")
    assert (state.state, state.attributes["reason"]) == ("on", "2 devices became unavailable at the same time")
    assert dt_util.parse_datetime(state.attributes["since"]) < dt_util.utcnow()
    assert house.state("water_no_power").state == "off"
    assert house.state("kettle_voltage_out_of_range").state == "unknown"
    # No notification: only the states changed
    assert not hass.states.async_all("persistent_notification")
    await house.wait(10, kettle_v=239, kettle_p=0, fridge_p=0)
    assert house.state("kitchen_no_power").state == "off"


async def test_sensors_of_one_device_count_once(hass, house, entry):
    registry = er.async_get(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", "meter")})
    for name in ("kettle_v", "kettle_p", "fridge_p"):
        hass.states.async_remove(f"sensor.{name}")  # Otherwise the name is taken
        registry.async_get_or_create("sensor", "test", name, suggested_object_id=name, device_id=device.id)
    await house.wait(10)
    await hass.config_entries.async_reload(entry.entry_id)
    await house.wait(60)
    assert house.state("kitchen_no_power").state == "off"
    await house.wait(120, kettle_v="unavailable", kettle_p="unavailable", fridge_p="unavailable")
    assert house.state("kitchen_no_power").state == "unknown"


async def test_an_unusual_voltage(hass, house, entry, page):
    await house.wait(20, main_v=180)
    await house.wait(20)
    state = house.state("main_voltage_out_of_range")
    assert state.state == "on"
    assert (state.attributes["reading"], state.attributes["lowest"], state.attributes["highest"]) == ("180.0 V", 184, 276)
    assert house.state("heater_voltage_out_of_range").state == "off"


async def test_the_margin_changes_without_starting_again(hass, house, entry, page):
    assert (await page.load())["voltage_margin"] == {"value": 20, "default": 20, "limits": [5, 30]}
    watching = hass.data[WATCHING][entry.entry_id]
    for wrong in (4, 31, "20"):
        assert (await page.call("settings", voltage_margin=wrong))["code"] == "invalid_format"
    await page.call("settings", voltage_margin=10)
    assert house.state("main_voltage_out_of_range").attributes["lowest"] == 207
    assert hass.data[WATCHING][entry.entry_id] is watching
    await page.call("settings", voltage_margin=20)
    assert "voltage_margin" not in entry.options


async def test_unloading_and_removing(hass, house, entry):
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.entry_id not in hass.data[WATCHING]
    assert house.state("kitchen_no_power").state == "unavailable"
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert house.state("kitchen_no_power").state == "off"
