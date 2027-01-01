"""Estimates for the wiring to appliances, plugs and boards, in a made-up house."""

import pytest
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from page import Page
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.circuit_impedance.const import DOMAIN
from custom_components.circuit_impedance.diagnostics import async_get_config_entry_diagnostics
from custom_components.circuit_impedance.installation import load_yaml, read
from custom_components.circuit_impedance.saving import version_of

HOME = """
board: Main
sensors: { voltage: sensor.main_volts }
connected:
  - grid: Grid
  - circuit: Water
    single_load: yes
    sensors: { power: sensor.water_power, update_interval: 5 }
    connected:
      - appliance: Heater
        sensors: { voltage: sensor.heater_volts, update_interval: 5 }
  - circuit: Kitchen
    sensors: { power: sensor.kitchen_power }
    connected:
      - plug: Kettle
        estimate: yes
        sensors: { power: sensor.kettle_power, voltage: sensor.kettle_volts, update_interval: 5 }
  - board: Garage
    sensors: { power: sensor.garage_power, voltage: sensor.garage_volts, update_interval: 5 }
"""
OHMS = {"heater": 0.27, "kettle": 0.30, "garage": 0.33}


class House:
    """Loads that switch, with meters that say nothing while their value stays the same."""

    def __init__(self, hass, freezer):
        self.hass, self.freezer = hass, freezer
        self.sent = 0
        self.off = {}  # How far each voltage sensor is off
        self.amps = {"heater": 0.0, "kettle": 0.0, "garage": 0.0, "oven": 0.0}
        self.send()

    def send(self):
        amps = self.amps
        # The supply always moves a little, which also shows the meters' resolution
        self.sent += 1
        main = 240 + 0.1 * (self.sent % 3) - 0.10 * sum(amps.values())
        volts = {name: main - ohms * amps[name] for name, ohms in OHMS.items()}
        volts["kettle"] -= OHMS["kettle"] / 2 * amps["oven"]  # Half way along
        for name, value in {"main": main, **volts}.items():
            value += self.off.get(name, 0)
            self.hass.states.async_set(f"sensor.{name}_volts", f"{value:.1f}", {"unit_of_measurement": "V"})
        for name, value in {
            "water": volts["heater"] * amps["heater"],
            "kettle": volts["kettle"] * amps["kettle"],
            "kitchen": main * (amps["kettle"] + amps["oven"]),
            "garage": volts["garage"] * amps["garage"],
        }.items():
            entity = f"sensor.{name}_power"
            text = str(round(value))
            before = self.hass.states.get(entity)
            if before is None or before.state != text:
                self.hass.states.async_set(entity, text, {"unit_of_measurement": "W"})

    async def wait(self, seconds):
        for _ in range(seconds // 5):
            self.freezer.tick(5)
            self.send()
            async_fire_time_changed(self.hass, dt_util.utcnow())
            await self.hass.async_block_till_done()

    async def switch(self, count, *names, amps=12.0):
        for _ in range(count):
            for name in names:
                self.amps[name] = 0.0 if self.amps[name] else amps
            await self.wait(50)


@pytest.fixture
def house(hass, freezer):
    return House(hass, freezer)


@pytest.fixture
async def entry(hass, house):
    entry = MockConfigEntry(
        domain=DOMAIN, title="Home", version=2, options={"installation": load_yaml(with_ids(HOME))}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def with_ids(text):
    lines = []
    for line in text.splitlines():
        lines.append(line)
        start, _, name = line.partition(": ")
        kind = start.strip(" -")
        if kind in ("board", "grid", "circuit", "appliance", "plug"):
            lines.append(" " * (len(start) - len(kind)) + f"id: {name.lower()}")
    return "\n".join(lines)


@pytest.fixture
async def page(hass, entry, hass_ws_client):
    return Page(hass, hass_ws_client, entry)


def steps(entry):
    return {id: collector.estimate.steps for id, collector in entry.runtime_data.items()}


async def test_finds_each_resistance(hass, house, entry):
    await house.wait(7200)  # Idle and silent for two hours
    await house.switch(21, "heater", "kettle", "garage")
    for name, ohms in OHMS.items():
        state = hass.states.get(f"sensor.home_{name}_line_neutral_resistance")
        assert float(state.state) == pytest.approx(ohms, rel=0.1)
        assert (state.attributes["from"], state.attributes["to"]) == ("Main", name.capitalize())
        assert hass.states.get(f"sensor.home_{name}_resistance_status").state == "ok"
    # All of them, so the first after the silence too
    assert set(steps(entry).values()) == {21}


async def test_another_load_on_the_circuit_does_not_change_the_result(hass, house, entry):
    await house.wait(50)
    for _ in range(12):
        await house.switch(2, "kettle")
        await house.switch(1, "oven", amps=9.0)
    await house.switch(4, "kettle", "oven")  # Together, so the circuit's meter disagrees
    found = entry.runtime_data["kettle"].estimate
    assert found.resistance == pytest.approx(OHMS["kettle"], rel=0.1)
    assert found.rejected["breaker_mismatch"] >= 3


async def test_status_of_the_check_meter(hass, house, entry):
    await house.wait(1200)
    status = "sensor.home_kettle_resistance_status"
    assert hass.states.get(status).state == "collecting"  # Quiet is not a fault
    hass.states.async_set("sensor.kitchen_power", "unavailable")
    entry.runtime_data["kettle"].tick(dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass.states.get(status).state == "sensor_unavailable"
    assert hass.states.get("sensor.home_heater_resistance_status").state == "collecting"


async def test_entities_and_devices(hass, entry):
    found = {e.unique_id.removeprefix(entry.entry_id + "_"): e for e in er.async_get(hass).entities.values()
             if e.platform == DOMAIN}
    # None for the supply, which has no sensors. 3 for circuits, 4 for voltages
    assert len(found) == 18 + 3 + 4
    assert found["kettle_accepted_steps"].disabled_by and found["kettle_last_accepted_step"].disabled_by
    assert not found["kettle_loop_resistance"].disabled_by
    devices = dr.async_get(hass)
    kettle = devices.async_get(found["kettle_loop_resistance"].device_id)
    assert kettle.name == "Home Kettle"
    assert devices.async_get(kettle.via_device_id).identifiers == {(DOMAIN, entry.entry_id)}
    options = hass.states.get("sensor.home_kettle_resistance_status").attributes["options"]
    assert "grid_disconnected" not in options


async def test_steps_survive_a_reload_and_names_can_change(hass, house, entry, page):
    await house.wait(50)
    await house.switch(3, "heater", "kettle", "garage")
    before = steps(entry)
    assert min(before.values()) >= 2
    assert (await page.edit("kettle", name="Tea"))["saved"]
    assert steps(entry) == before
    state = hass.states.get("sensor.home_kettle_line_neutral_resistance")
    assert state.attributes["to"] == "Tea"
    names = {d.name for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    assert "Home Tea" in names and "Home Kettle" not in names


@pytest.fixture
async def collected(house, entry, page):
    await house.wait(50)
    await house.switch(3, "heater", "kettle", "garage")
    return page


async def test_changes_that_keep_the_steps(hass, entry, collected):
    before = steps(entry)
    for item, sensors, changes in (
        ("kettle", {"min_step": 3.0, "update_interval": 6.0}, {}),
        ("kitchen", {"power": []}, {"breaker": {"type": "B", "rating": 20}}),
        ("water", {}, {"cable": {"shape": "radial", "live": "2.5", "length": 15}}),
    ):
        assert (await collected.edit(item, sensors, **changes))["saved"], item
        assert steps(entry) == before
    assert entry.runtime_data["kettle"].source.check is None


@pytest.mark.parametrize(("item", "sensors", "changes", "lost"), [
    ("kettle", {"power": ["sensor.other"]}, {}, "Kettle"),
    ("kettle", {"invert": True}, {}, "Kettle"),
    ("kettle", {}, {"connected_to": "water"}, "Kettle"),
    ("water", {"power": ["sensor.other"]}, {}, "Heater"),
    ("main", {"voltage": ["sensor.other"]}, {}, "Heater, Kettle, Garage"),
])
async def test_changes_that_clear_the_steps_ask_first(
    hass, entry, collected, item, sensors, changes, lost
):
    before, options = steps(entry), dict(entry.options)
    if "connected_to" in changes:
        assert (await collected.edit("water", single_load=False))["saved"]
        options = dict(entry.options)
        before = steps(entry)
    assert await collected.edit(item, sensors, **changes) == {"clears": lost.split(", ")}
    assert (steps(entry), entry.options) == (before, options)
    assert (await collected.edit(item, sensors, {"clear": True}, **changes))["saved"]
    after = steps(entry)
    for name in after:
        assert after[name] == (0 if name.capitalize() in lost else before[name])


async def test_turning_off_and_on_again(hass, entry, collected, hass_storage):
    count = steps(entry)["kettle"]
    for answer, expected in (("keep", count), ("clear", 0)):
        assert (await collected.edit("kettle", estimate=False))["saved"]
        assert "kettle" not in entry.runtime_data
        assert hass.states.get("sensor.home_kettle_line_neutral_resistance").state == "unavailable"
        assert await collected.edit("kettle", estimate=True) == {"resumes": ["Kettle"]}
        assert (await collected.edit("kettle", answers={"steps": answer}, estimate=True))["saved"]
        assert steps(entry)["kettle"] == expected


async def test_start_an_estimate_again(hass, entry, collected):
    before = steps(entry)
    assert (await collected.call("steps"))["items"] == list(before)
    version = version_of(entry)
    assert await collected.call("restart", version="old", item="garage") == {"stale": True}
    assert (await collected.call("restart", version=version, item="kitchen"))["problems"]
    assert steps(entry) == before
    assert await collected.call("restart", version=version, item="garage") == {"saved": True}
    assert steps(entry) == before | {"garage": 0}
    assert (await collected.call("steps"))["items"] == [id for id in before if id != "garage"]
    # And it carries on collecting
    assert entry.runtime_data["garage"].status == "collecting"


async def test_fewer_steps_for_a_trial(hass, house, entry, page):
    await house.wait(50)
    await house.switch(8, "heater", "kettle", "garage")

    def shown():
        state = hass.states.get("sensor.home_kettle_resistance_status")
        return state.state, state.attributes["steps_needed"]

    before, options = steps(entry), dict(entry.options)
    assert 5 <= before["kettle"] < 20 and shown() == ("collecting", 20)
    for wrong in (4, 51, 7.5, "7"):
        assert (await page.call("settings", steps_needed=wrong))["code"] == "invalid_format"
    assert await page.call("settings", steps_needed=5) == {"saved": True}
    assert (await page.load())["steps_needed"] == {"value": 5, "default": 20, "limits": [5, 50]}
    # The steps so far count, and changing the installation keeps the setting
    assert steps(entry) == before
    assert shown() == ("ok", 5)
    assert (await page.edit("kettle", name="Kettle plug"))["saved"]
    assert entry.options["steps_needed"] == 5
    assert "steps_needed" not in (await page.call("export", item=page.home.root.id, sensors=True))["text"]
    # The usual number is not stored, so that it follows the default
    assert await page.call("settings", steps_needed=20) == {"saved": True}
    assert entry.options.keys() == options.keys()
    assert steps(entry) == before and shown() == ("collecting", 20)


async def test_removing_an_item_deletes_its_steps_and_entities(hass, entry, collected, hass_storage):
    key = f"{DOMAIN}.{entry.entry_id}"
    await hass.config_entries.async_reload(entry.entry_id)
    assert f"{key}.kettle" in hass_storage
    assert await collected.change("remove", item="kettle") == {"clears": ["Kettle"]}
    assert (await collected.change("remove", item="kettle", clear=True))["saved"]
    assert f"{key}.kettle" not in hass_storage and f"{key}.heater" in hass_storage
    assert not [e for e in er.async_get(hass).entities if "kettle" in e and "sensor.home_" in e]
    # Without steps there is no question. Removing the entry deletes the rest
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not [name for name in hass_storage if name.startswith(key)]


async def test_removing_something_on_the_way_asks_too(hass, entry, collected):
    assert await collected.change("remove", item="kitchen") == {"clears": ["Kettle"]}


async def test_import_names_what_it_clears(hass, entry, collected):
    text = with_ids(HOME).replace("sensor.garage_volts", "sensor.kettle_volts").replace("estimate: yes", "estimate: no")
    review = await collected.import_text(text)
    assert (review["clears"], review["resumes"]) == (["Garage"], [])
    assert (await collected.import_text(with_ids(HOME)))["resumes"] == ["Kettle"]


async def test_a_plug_that_is_really_an_appliance(hass, entry, page):
    await page.edit("kettle", estimate=False)
    await page.edit("kettle", kind="appliance")
    kettle = read(entry.options["installation"]).item("kettle")
    assert (kettle.kind, kettle.estimate) == ("appliance", False)  # As the form showed it


async def test_diagnostics_leave_out_names(hass, entry, collected):
    found = await async_get_config_entry_diagnostics(hass, entry)
    assert [each["of"] for each in found["estimates"]] == ["appliance", "plug", "board"]
    assert found["estimates"][0]["results"]["steps"]
    assert not any(name in str(found) for name in ("sensor.", "ettle", "Garage", "Main"))


async def test_the_card_is_told_where_to_find_each_estimate(hass, entry, hass_ws_client):
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
    assert (await client.receive_json())["success"]

    async def nodes():
        config = (await client.receive_json())["event"]["config"]
        return {node["id"]: node.get("resistance") for node in config["nodes"]}, config

    found, config = await nodes()
    assert found["kettle"] == {
        "entity": "sensor.home_kettle_line_neutral_resistance",
        "status": "sensor.home_kettle_resistance_status",
        "change": "sensor.home_kettle_resistance_change",
        "from": "Main",
        "to": "Kettle",
    }
    assert found["main"] is None and found["kitchen"] is None
    assert "no power or current sensor" in config["supply"]["resistance"]["reason"]
    attributes = hass.states.get(found["kettle"]["status"]).attributes
    assert (attributes["collected_steps"], attributes["steps_needed"], attributes["last_step"]) == (0, 20, None)

    registry = er.async_get(hass)
    registry.async_update_entity("sensor.home_kettle_line_neutral_resistance", new_entity_id="sensor.tea")
    assert (await nodes())[0]["kettle"]["entity"] == "sensor.tea"
    registry.async_update_entity("sensor.tea", disabled_by=er.RegistryEntryDisabler.USER)
    assert (await nodes())[0]["kettle"]["disabled"] is True


async def test_the_card_hears_of_an_estimate_that_is_turned_on(hass, entry, page, hass_ws_client):
    await page.edit("kettle", estimate=False)
    await page.edit("garage", estimate=False)
    er.async_get(hass).async_remove("sensor.home_kettle_line_neutral_resistance")  # As if it had never been on
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
    await client.receive_json()
    first = (await client.receive_json())["event"]["config"]["nodes"]
    assert "resistance" not in next(n for n in first if n["id"] == "kettle")
    assert next(n for n in first if n["id"] == "garage")["resistance"] == {"reason": "it is turned off"}
    assert (await page.edit("kettle", estimate=True))["saved"]
    for _ in range(6):
        nodes = (await client.receive_json())["event"]["config"]["nodes"]
        if "resistance" in (kettle := next(n for n in nodes if n["id"] == "kettle")):
            break
    assert kettle["resistance"]["entity"] == "sensor.home_kettle_line_neutral_resistance"


async def test_a_plug_with_only_voltage(hass, house, entry, page):
    """The circuit's meter is used. The oven is half way, and does not pull the result down."""
    await page.edit("kettle", sensors={"power": None}, answers={"clear": True})
    await page.call("settings", steps_needed=5)
    collector = entry.runtime_data["kettle"]
    assert collector.source.at_least and collector.source.flow == "sensor.kitchen_power"
    await house.wait(60)  # Saving started it again
    for _ in range(12):
        await house.switch(1, "kettle")
        await house.switch(1, "oven")
    entity = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_kettle_loop_resistance")
    state = hass.states.get(entity)
    assert float(state.state) == pytest.approx(0.30, rel=0.1)
    assert state.attributes["at_least"] is True
    assert collector.estimate.steps == 24
    assert collector.estimate.agreeing == 12

    # It has no baseline and no warning, and gives no length
    page._client = None  # The clock has moved, which ended the connection
    assert collector.learning is None and collector.settled is None
    assert "kettle" not in [b["item"] for b in (await page.call("steps"))["baselines"]]
    for action in ("confirm", "renew"):
        assert "no baseline" in (await page.call("baseline", item="kettle", action=action))["problems"][0]
    client = await page.client()
    await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
    assert (await client.receive_json())["success"]
    nodes = (await client.receive_json())["event"]["config"]["nodes"]
    info = next(n for n in nodes if n["id"] == "kettle")["resistance"]
    assert info["at_least"] is True and "change" not in info
