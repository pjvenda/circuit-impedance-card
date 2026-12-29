"""The commands behind the diagram."""

from pathlib import Path

import pytest
import yaml
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.circuit_impedance.const import DOMAIN
from custom_components.circuit_impedance.forms import form_fields
from custom_components.circuit_impedance.installation import read
from custom_components.circuit_impedance.options_flow import InstallationFlow

EXAMPLES = sorted((Path(__file__).parents[1] / "installations").glob("*.yaml"))
HOME = {
    "board": "Main",
    "connected": [
        {"grid": "Grid"},
        {"circuit": "A", "connected": [{"spur": "S"}]},
        {"circuit": "B"},
    ],
}


class Editor:
    def __init__(self, client, entry):
        self.client, self.entry = client, entry

    async def load(self):
        await self.client.send_json_auto_id({"type": f"{DOMAIN}/edit"})
        assert (await self.client.receive_json())["success"]
        return await self.event()

    async def event(self):
        return (await self.client.receive_json())["event"]

    async def change(self, version, action, **fields):
        """The answer, whether or not the change is announced first."""
        await self.client.send_json_auto_id(
            {"type": f"{DOMAIN}/change", "version": version, "action": action, **fields}
        )
        self.announced = None
        while (message := await self.client.receive_json())["type"] == "event":
            self.announced = message["event"]
        return message["result"] if message["success"] else message["error"]

    @property
    def home(self):
        return read(self.entry.options["installation"])


@pytest.fixture
async def make(hass, hass_ws_client):
    async def made(installation=HOME):
        options = {"installation": installation} if installation else {}
        entry = MockConfigEntry(domain=DOMAIN, title="Home", version=2, options=options)
        entry.add_to_hass(hass)
        assert await async_setup_component(hass, DOMAIN, {})
        await hass.async_block_till_done()
        return Editor(await hass_ws_client(hass), entry)

    return made


async def test_start_add_change_move_and_remove(make):
    editor = await make(None)
    shown = await editor.load()
    assert shown["items"] == [] and shown["config"] is None
    assert "cable" in shown["kinds"]["circuit"]["fields"]

    async def change(action, **fields):
        nonlocal shown
        answer = await editor.change(shown["version"], action, **fields)
        assert answer.get("saved"), answer
        shown = editor.announced
        return answer["item"]

    assert await change("start") == "consumer_unit"
    form = {
        "kind": "circuit", "name": "Kitchen", "connected_to": "consumer_unit",
        "cable": {"shape": "radial", "live": "2.5", "length": 25},
        "breaker": {"type": "B", "rating": 20},
    }
    kitchen = await change("add", form=form)
    assert editor.home.item(kitchen).cable.length == 25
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
    assert (await editor.change(version, "remove", item="a"))["saved"]
    assert editor.home.item("s").parent == "main"
    version = editor.announced["version"]
    assert (await editor.change(version, "remove", item="main"))["problems"]
    assert (await editor.change(version, "remove", item="gone"))["problems"]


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
        ("start", {}),
    ):
        assert (await editor.change(version, action, **fields))["problems"], (action, fields)
    for form in ({}, {"name": "A", "cable": {"length": "long"}}, {"name": "A", "breaker": 3}):
        answer = await editor.change(version, "put", item="a", form=form)
        assert answer["code"] == "invalid_format"
    assert (await editor.change(version, "put", item="a"))["code"] == "invalid_format"
    assert editor.home == before


async def test_does_not_overwrite_a_change_made_elsewhere(hass, make):
    editor = await make()
    version = (await editor.load())["version"]
    hass.config_entries.async_update_entry(
        editor.entry, options={"installation": {**HOME, "voltage": 240}}
    )
    assert (await editor.change(version, "remove", item="b")) == {"stale": True}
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
    assert await editor.change(version, "remove", item="immersion") == {"clears": ["Immersion"]}
    assert "immersion" in [i.id for i in editor.home.items]
    turn_on = {"item": "kettle", "form": {"name": "Kettle", "estimate": True}}
    assert await editor.change(version, "put", **turn_on) == {"resumes": ["Kettle"]}
    assert (await editor.change(version, "put", **turn_on, steps="keep"))["saved"]
    version = editor.announced["version"]
    assert (await editor.change(version, "remove", item="immersion", clear=True))["saved"]


async def test_only_for_administrators(hass, make, hass_admin_user):
    editor = await make()
    hass_admin_user.groups = []
    await editor.client.send_json_auto_id({"type": f"{DOMAIN}/edit"})
    assert (await editor.client.receive_json())["error"]["code"] == "unauthorized"
    assert (await editor.change("", "start"))["code"] == "unauthorized"


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
async def test_the_diagram_has_the_fields_of_the_dialogs(path):
    home = read(yaml.safe_load(path.read_text()))
    for item in home.items:
        flow = InstallationFlow()
        flow._draft = home
        fields = {"": []}
        for key, field in flow._details_schema(home, item).items():
            if hasattr(field, "options") and hasattr(field, "schema"):
                fields[str(key)] = sorted(map(str, field.schema.schema))
            else:
                fields[""].append(str(key))
        fields[""].sort()
        assert fields == {k: sorted(v) for k, v in form_fields(item).items()}, item.id
