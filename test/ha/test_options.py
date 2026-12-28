"""Describes an installation through the forms."""

from pathlib import Path

import pytest
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.circuit_impedance.const import DOMAIN
from custom_components.circuit_impedance.installation import read

EXAMPLES = sorted((Path(__file__).parents[1] / "installations").glob("*.yaml"))


@pytest.fixture
async def entry(hass):
    entry = MockConfigEntry(domain=DOMAIN, title="Supply", data={
        "name": "Supply", "voltage": "sensor.volts", "power": "sensor.grid",
        "invert": False, "update_interval": 30, "min_step": 4,
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    return entry


class Dialog:
    def __init__(self, hass, entry):
        self.flows, self.entry, self.at = hass.config_entries.options, entry, None

    async def choose(self, step):
        self.at = await self.flows.async_init(self.entry.entry_id)
        assert self.at["type"] is FlowResultType.MENU
        return await self.send({"next_step_id": step})

    async def send(self, data):
        self.at = await self.flows.async_configure(self.at["flow_id"], data)
        return self.at

    def shown(self):
        """The form as Home Assistant fills it in."""
        def values(schema):
            found = {}
            for key, field in schema.schema.items():
                if hasattr(field, "schema") and hasattr(field, "options"):
                    found[str(key)] = values(field.schema)
                elif key.description and "suggested_value" in key.description:
                    found[str(key)] = key.description["suggested_value"]
                elif callable(getattr(key, "default", None)):
                    found[str(key)] = key.default()
            return found
        return values(self.at["data_schema"])

    @property
    def home(self):
        return read(self.entry.options["installation"])


@pytest.fixture
def dialog(hass, entry):
    return Dialog(hass, entry)


async def test_start_then_add_a_circuit(dialog):
    assert (await dialog.choose("start"))["type"] is FlowResultType.MENU
    assert [i.kind for i in dialog.home.items] == ["board", "grid"]
    await dialog.choose("add")
    form = await dialog.send({"kind": "circuit", "name": "Kitchen", "connected_to": "consumer_unit"})
    assert form["step_id"] == "details"
    values = dialog.shown()
    values["cable"] |= {"shape": "radial", "live": "2.5", "length": 25.0}
    values["test"] = {"date": "2026-05-01", "zs": 0.86}
    assert (await dialog.send(values))["type"] is FlowResultType.MENU
    kitchen = dialog.home.item("kitchen")
    assert (kitchen.cable.live, kitchen.cable.length, kitchen.cable.ring) == (2.5, 25, False)
    assert kitchen.latest_test.zs == 0.86
    await dialog.choose("edit")
    form = await dialog.send({"item": "kitchen"})
    assert "≈ 1.5 mm²" in form["description_placeholders"]["worked_out"]
    text = (await dialog.choose("overview"))["description_placeholders"]["overview"]
    assert "Kitchen" in text and "≈" in text


async def import_text(dialog, text, **target):
    await dialog.choose("import")
    return await dialog.send({"text": text, **target})


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
async def test_import_then_open_every_item_without_changing_it(dialog, path):
    review = await import_text(dialog, path.read_text())
    assert review["step_id"] == "review"
    assert "installation" not in dialog.entry.options  # Not saved yet
    await dialog.send({})
    before = dialog.home
    for item in before.items:
        await dialog.choose("edit")
        await dialog.send({"item": item.id})
        result = await dialog.send(dialog.shown())
        assert result["type"] is FlowResultType.MENU, result.get("description_placeholders")
    assert dialog.home == before


async def test_import_reports_what_it_put_right_and_what_it_cannot(dialog):
    review = await import_text(dialog, "- Lights\n- circuit: Oven\n  braeker: B32\n")
    text = review["description_placeholders"]["review"]
    assert "braeker as breaker" in text and "Lights" in text
    wrong = await import_text(dialog, "- circuit: Oven\n  cable: thick\n  colour: red\n")
    assert wrong["errors"] == {"base": "invalid"}
    assert wrong["description_placeholders"]["problems"].count("\n- ") == 2
    assert dialog.shown()["text"].startswith("- circuit")
    assert "installation" not in dialog.entry.options


async def test_import_part_and_export_it(dialog):
    await dialog.choose("start")
    await import_text(dialog, "board: Shed\nconnected: [Lights]", connected_to="consumer_unit")
    await dialog.send({})
    assert dialog.home.item("lights").parent == "shed"
    await dialog.choose("export")
    await dialog.send({"item": "shed", "sensors": False})
    assert dialog.shown()["text"].startswith("format: 1\nboard: Shed\n")
    assert (await dialog.send({}))["type"] is FlowResultType.MENU


async def test_mistake_in_a_form_is_explained_and_nothing_saved(dialog):
    await import_text(dialog, "board: A\nconnected: [{circuit: B}]")
    await dialog.send({})
    before = dialog.home
    await dialog.choose("edit")
    await dialog.send({"item": "b"})
    values = dialog.shown()
    values["supply"] |= {"ze": 1}
    result = await dialog.send(values)
    assert "ze only applies" in result["description_placeholders"]["problems"].replace("\\", "")
    assert dialog.home == before


async def test_moving_and_removing(dialog):
    await import_text(dialog, "board: A\nconnected: [{board: B, connected: [{circuit: C}]}, {circuit: D}]")
    await dialog.send({})
    await dialog.choose("edit")
    await dialog.send({"item": "d"})
    await dialog.send(dialog.shown() | {"connected_to": "b"})
    assert dialog.home.item("d").parent == "b"
    await dialog.choose("remove")
    form = await dialog.send({"item": "b"})
    assert "C, D" in form["description_placeholders"]["connected"]
    await dialog.send({"connected": "keep"})
    assert [(i.id, i.parent) for i in dialog.home.items] == [("a", None), ("c", "a"), ("d", "a")]


async def test_describing_does_not_restart_the_estimate(hass, dialog):
    collector = dialog.entry.runtime_data
    await dialog.choose("start")
    await hass.async_block_till_done()
    assert dialog.entry.runtime_data is collector
