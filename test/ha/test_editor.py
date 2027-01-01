"""The commands behind the diagram."""

import json
from pathlib import Path

import pytest
from homeassistant.setup import async_setup_component
from page import Page
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.circuit_impedance.const import DOMAIN

HOME = {
    "board": "Main",
    "connected": [
        {"grid": "Grid"},
        {"circuit": "A", "connected": [{"spur": "S"}]},
        {"circuit": "B"},
    ],
}


@pytest.fixture
async def make(hass, hass_ws_client):
    async def made(installation=HOME):
        options = {"installation": installation} if installation else {}
        entry = MockConfigEntry(domain=DOMAIN, title="Home", version=2, options=options)
        entry.add_to_hass(hass)
        assert await async_setup_component(hass, DOMAIN, {})
        await hass.async_block_till_done()
        return Page(hass, hass_ws_client, entry)

    return made


async def test_start_add_change_move_and_remove(make):
    editor = await make(None)
    shown = await editor.load()
    assert shown["items"] == [] and shown["config"] is None and shown["overview"] is None
    assert "cable" in shown["kinds"]["circuit"]["fields"]

    async def change(action, **fields):
        nonlocal shown
        answer = await editor.change(action, shown["version"], **fields)
        assert answer.get("saved"), answer
        shown = editor.announced
        return answer["item"]

    assert await change("start") == "consumer_unit"
    form = {
        "kind": "circuit", "name": "Kitchen", "connected_to": "consumer_unit",
        "cable": {"shape": "radial", "live": "2.5", "length": 25},
        "breaker": {"type": "B", "rating": 20, "device": "AFDD"},
    }
    kitchen = await change("add", form=form)
    assert editor.home.item(kitchen).cable.length == 25
    assert editor.home.item(kitchen).breaker.device == "AFDD"  # Not one of the usual ones
    # What is worked out from it, with each guess marked
    said = next(i for i in shown["items"] if i["id"] == kitchen)
    assert "≈" in said["calculated"][0] and "1.5 mm²" in said["notes"][0]
    assert shown["overview"]["items"][-1]["name"] == "Kitchen"
    lights = await change("add", form={"kind": "circuit", "name": "Lights"})
    assert editor.home.item(lights).parent == "consumer_unit"
    values = next(i["values"] for i in shown["items"] if i["id"] == kitchen)
    await change("put", item=kitchen, form=values | {"name": "Cooker"})
    assert editor.home.item(kitchen).name == "Cooker"
    await change("move", item=kitchen, by=1)
    assert [i.id for i in editor.home.items][-2:] == [lights, kitchen]
    assert await change("remove", item=lights) == "consumer_unit"
    assert lights not in [i.id for i in editor.home.items]


async def test_removing_keeps_or_takes_what_is_connected(make):
    editor = await make()
    version = (await editor.load())["version"]
    assert (await editor.change("remove", version, item="a"))["saved"]
    assert editor.home.item("s").parent == "main"
    version = editor.announced["version"]
    assert (await editor.change("remove", version, item="main"))["problems"]
    assert (await editor.change("remove", version, item="gone"))["problems"]


async def test_problems_and_wrong_values_save_nothing(make):
    editor = await make()
    version = (await editor.load())["version"]
    before = editor.home
    for action, fields in (
        ("add", {"form": {"kind": "circuit", "name": " "}}),
        ("add", {"form": {"kind": "toaster", "name": "X"}}),
        ("add", {"form": {"kind": "circuit", "name": "X", "connected_to": "grid"}}),
        ("add", {"form": {"kind": "grid", "name": "Second"}}),
        ("put", {"item": "a", "form": {"name": "A", "connected_to": "s"}}),
        ("put", {"item": "a", "form": {"name": "A", "cable": {"length": -1}}}),
        ("put", {"item": "b", "form": {"name": "B", "supply": {"ze": 1}}}),
        # Not possible here, because nothing separates it from the grid
        ("add", {"form": {"kind": "battery", "name": "X", "supply": {"backup": "yes"}}}),
        ("start", {}),
    ):
        assert (await editor.change(action, version, **fields))["problems"], (action, fields)
    for form in ({}, {"name": "A", "cable": {"length": "long"}}, {"name": "A", "breaker": 3}):
        answer = await editor.change("put", version, item="a", form=form)
        assert answer["code"] == "invalid_format"
    assert (await editor.change("put", version, item="a"))["code"] == "invalid_format"
    assert editor.home == before


async def test_does_not_overwrite_a_change_made_elsewhere(hass, make):
    editor = await make()
    version = (await editor.load())["version"]
    hass.config_entries.async_update_entry(
        editor.entry, options={"installation": {**HOME, "voltage": 240}}
    )
    assert (await editor.change("remove", version, item="b")) == {"stale": True}
    assert "b" in [i.id for i in editor.home.items]


async def test_asks_before_steps_are_lost(hass, make, monkeypatch):
    sensors = {"power": "sensor.p", "voltage": "sensor.v"}
    editor = await make({
        "board": "Main", "sensors": {"voltage": "sensor.main"},
        "connected": [
            {"grid": "Grid"},
            {"circuit": "A", "connected": [{"plug": "Kettle", "sensors": sensors, "estimate": False}]},
            {"circuit": "Heater", "connected": [{"appliance": "Immersion", "sensors": sensors}]},
        ],
    })
    from custom_components.circuit_impedance import collector, estimates

    on = editor.home
    on = on.__class__(tuple(
        i if i.id != "kettle" else i.__class__(**{**i.__dict__, "estimate": True}) for i in on.items
    ))
    measured = {id: found.measured for id, found in estimates.estimates(on).items() if id}

    async def collected(hass, entry, item):
        return measured.get(item)

    monkeypatch.setattr(collector, "_collected", collected)
    version = (await editor.load())["version"]
    assert await editor.change("remove", version, item="immersion") == {"clears": ["Immersion"]}
    assert "immersion" in [i.id for i in editor.home.items]
    turn_on = {"item": "kettle", "form": {"name": "Kettle", "estimate": True}}
    assert await editor.change("put", version, **turn_on) == {"resumes": ["Kettle"]}
    assert (await editor.change("put", version, **turn_on, steps="keep"))["saved"]
    version = editor.announced["version"]
    assert (await editor.change("remove", version, item="immersion", clear=True))["saved"]


async def test_only_for_administrators(hass, make, hass_admin_user):
    editor = await make()
    hass_admin_user.groups = []
    assert (await editor.call("edit"))["code"] == "unauthorized"
    assert (await editor.change("start", "old"))["code"] == "unauthorized"


async def test_says_which_version_runs(make):
    manifest = Path(__file__).parents[2] / "custom_components" / DOMAIN / "manifest.json"
    assert (await (await make()).load())["integration"] == json.loads(manifest.read_text())["version"]
