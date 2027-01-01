"""Importing and exporting, and saving through the forms."""

from pathlib import Path

import pytest
from page import Page, matched
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.circuit_impedance.const import DOMAIN
from custom_components.circuit_impedance.files import MAX_TEXT
from custom_components.circuit_impedance.installation import load_yaml, read

EXAMPLES = sorted((Path(__file__).parents[1] / "installations").glob("*.yaml"))


@pytest.fixture
async def page(hass, hass_ws_client):
    entry = MockConfigEntry(domain=DOMAIN, title="Supply", version=2)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    return Page(hass, hass_ws_client, entry)


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
async def test_import_then_save_every_form_without_changing_it(hass, page, path):
    # Every sensor exists here, so confirming the matches is enough
    expected = read(load_yaml(path.read_text()))
    for item in expected.items:
        for value in item.sensors.values():
            for entity in value if isinstance(value, list) else [value]:
                if isinstance(entity, str):
                    hass.states.async_set(entity, "1")
    first = await page.read_text(path.read_text())
    assert set(first) <= {"sensors", "review"}
    assert "installation" not in page.entry.options  # Not saved yet
    review = await page.import_text(path.read_text())
    assert [i["name"] for i in review["overview"]["items"]] == [i.name for i in expected.items]
    assert review["left_out"] == []
    before = page.home
    assert [i.sensors for i in before.items] == [i.sensors for i in expected.items]
    for item in before.items:
        assert (await page.edit(item.id)).get("saved"), item.id
    assert page.home == before


async def test_says_what_it_put_right_and_what_it_cannot(page):
    text = "- Lights\n- circuit: Oven\n  braeker: B32\n"
    review = (await page.read_text(text))["review"]
    assert "braeker as breaker" in " ".join(review["fixes"]) and "Lights" in review["added"]
    wrong = await page.read_text("- circuit: Oven\n  cable: thick\n  colour: red\n")
    assert len(wrong["problems"]) == 2
    for text in ("a: [", "x" * (MAX_TEXT + 1), "", "3"):
        assert (await page.read_text(text))["problems"], text[:9]
    # Saving straight away gives the same problems
    assert (await page.read_text("a: [", save=[]))["problems"]
    assert "installation" not in page.entry.options


async def test_import_part_and_export_it(hass, page):
    assert (await page.change("start"))["saved"]
    await page.import_text("board: Shed\nconnected: [Lights]", connected_to="consumer_unit")
    assert page.home.item("lights").parent == "shed"
    for place in ("grid", "gone"):
        assert (await page.read_text("- X", connected_to=place))["problems"]
    text = (await page.call("export", item="shed"))["text"]
    assert text.startswith("format: 2\nboard: Shed\n")
    assert (await page.call("export", item="gone"))["problems"]
    await page.edit("lights", {"power": ["sensor.lights"]})
    assert "sensor.lights" not in (await page.call("export", item="consumer_unit"))["text"]
    whole = (await page.call("export", item="consumer_unit", sensors=True))["text"]
    assert "sensor.lights" in whole
    # Importing one's own export changes nothing
    hass.states.async_set("sensor.lights", "1")
    review = await page.import_text(whole)
    assert (review["added"], review["changed"], review["removed"]) == ([], [], [])


async def test_does_not_overwrite_a_change_made_elsewhere(page):
    await page.change("start")
    old = (await page.load())["version"]
    await page.change("add", form={"kind": "circuit", "name": "Oven"})
    before = page.home
    assert await page.read_text("- X", version=old) == {"stale": True}
    assert await page.read_text("- X", version=old, save=[]) == {"stale": True}
    assert page.home == before


async def test_only_for_administrators(page, hass_admin_user):
    await page.change("start")
    hass_admin_user.groups = []
    assert (await page.read_text("- X"))["code"] == "unauthorized"
    for command, fields in (
        ("export", {"item": "consumer_unit"}), ("steps", {}), ("restart", {"version": "", "item": None})
    ):
        assert (await page.call(command, **fields))["code"] == "unauthorized", command


GRID = "- grid: Grid\n  sensors: {{ power: {power} }}\n"
HOME = "board: Main\nsensors: {{ voltage: {volts}, voltage_offset: 2 }}\nconnected:\n" + GRID


@pytest.fixture
async def estimating(hass, page):
    """An estimate that has collected a step."""
    for name in ("volts", "power", "other"):
        hass.states.async_set(f"sensor.{name}", "1")
    await page.import_text(HOME.format(volts="sensor.volts", power="sensor.power"))
    collector = page.entry.runtime_data[None]
    collector.estimator.restore(collector.estimator.dump() | {"steps": [[0, 0, 20, 2]], "accepted": 1})
    collector._update()
    assert collector.estimate.steps == 1
    return page


async def test_changing_a_supply_sensor_asks_before_clearing(estimating):
    before = dict(estimating.entry.options)
    assert await estimating.edit("grid", {"power": ["sensor.other"]}) == {"clears": ["Supply"]}
    assert estimating.entry.options == before
    assert estimating.entry.runtime_data[None].estimate.steps == 1
    changed = await estimating.edit("grid", {"power": ["sensor.other"]}, {"clear": True})
    assert changed["saved"]
    assert estimating.home.item("grid").sensors["power"] == "sensor.other"
    assert estimating.entry.runtime_data[None].estimate.steps == 0


async def test_timing_and_removing_a_sensor_do_not_ask(estimating):
    assert (await estimating.edit("grid", {"update_interval": 10.0, "min_step": 6.0}))["saved"]
    assert estimating.entry.runtime_data[None].source.update_interval == 10
    assert estimating.entry.runtime_data[None].estimate.steps == 1
    assert (await estimating.edit("grid", {"power": []}))["saved"]
    assert estimating.entry.runtime_data == {}
    # Another sensor would clear the steps that were kept
    assert "clears" in await estimating.edit("grid", {"power": ["sensor.other"]})


async def test_import_warns_before_clearing(estimating):
    text = HOME.format(volts="sensor.volts", power="sensor.other")
    sensors = matched((await estimating.read_text(text))["sensors"])
    before = dict(estimating.entry.options)
    assert (await estimating.read_text(text, sensors=sensors))["review"]["clears"] == ["Supply"]
    # Not saved unless exactly that was shown
    assert "review" in await estimating.read_text(text, sensors=sensors, save=[])
    assert estimating.entry.options == before
    # No sensors to match here, and those that are there stay
    review = await estimating.import_text("board: Main\nconnected: [{grid: Grid}, Lights]")
    assert review["clears"] == []
    assert estimating.home.item("grid").sensors == {"power": "sensor.power"}


async def test_import_matches_sensors(hass, page):
    hass.states.async_set("sensor.here", "1")
    hass.states.async_set("sensor.volts", "1")
    text = HOME.format(volts="sensor.volts", power="sensor.there") + (
        "- circuit: Oven\n  sensors: { power: sensor.oven, invert: true }\n"
        "- circuit: Hob\n  sensors: { power: sensor.hob }\n"
    )
    found = (await page.read_text(text))["sensors"]
    assert [(s["entity"], s["field"], s["items"], s["exists"]) for s in found] == [
        ("sensor.volts", "voltage", ["Main"], True), ("sensor.there", "power", ["Grid"], False),
        ("sensor.oven", "power", ["Oven"], False), ("sensor.hob", "power", ["Hob"], False),
    ]
    chosen = matched(found, there="sensor.here", oven="sensor.here")
    review = (await page.read_text(text, sensors=chosen))["review"]
    assert (review["left_out"], review["check_sign"]) == (["sensor.hob"], ["Oven"])
    assert "installation" not in page.entry.options
    wrong = matched(found, there="not an entity")
    assert (await page.read_text(text, sensors=wrong))["problems"]
    assert await page.read_text(text, sensors=chosen, save=[]) == {"saved": True}
    assert page.home.root.sensors == {"voltage": "sensor.volts", "voltage_offset": 2}
    assert page.home.item("oven").sensors == {"power": "sensor.here", "invert": True}
    assert page.home.item("hob").sensors == {}


async def test_a_supply_voltage_is_used_once(hass, estimating, hass_ws_client):
    other = MockConfigEntry(domain=DOMAIN, title="Garage", version=2)
    other.add_to_hass(hass)
    assert await hass.config_entries.async_setup(other.entry_id)
    page = Page(hass, hass_ws_client, other)
    text = HOME.format(volts="sensor.volts", power="sensor.other")
    sensors = matched((await page.read_text(text))["sensors"])
    (problem,) = (await page.read_text(text, sensors=sensors))["problems"]
    assert "already the supply voltage of Supply" in problem
    assert "installation" not in other.options


async def test_grid_status_can_be_a_text_sensor(page):
    await page.change("start")
    assert (await page.edit("grid", {"grid_status": "sensor.gateway_state"}))["saved"]
    assert page.home.item("grid").sensors["grid_status"] == "sensor.gateway_state"
