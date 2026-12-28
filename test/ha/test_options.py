"""Describes an installation through the forms."""

from pathlib import Path

import pytest
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.circuit_impedance.const import DOMAIN
from custom_components.circuit_impedance.installation import load_yaml, read

EXAMPLES = sorted((Path(__file__).parents[1] / "installations").glob("*.yaml"))


@pytest.fixture
async def entry(hass):
    entry = MockConfigEntry(domain=DOMAIN, title="Supply", version=2)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    return entry


class Dialog:
    def __init__(self, hass, entry):
        self.hass, self.flows, self.entry, self.at = hass, hass.config_entries.options, entry, None

    async def choose(self, step):
        self.at = await self.flows.async_init(self.entry.entry_id)
        assert self.at["type"] is FlowResultType.MENU
        return await self.send({"next_step_id": step})

    async def send(self, data):
        self.at = await self.flows.async_configure(self.at["flow_id"], data)
        await self.hass.async_block_till_done()  # Saving can reload the estimate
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


async def test_an_item_is_added_only_once_its_details_are_accepted(dialog):
    await dialog.choose("start")
    before = dialog.home
    await dialog.choose("add")
    form = await dialog.send({"kind": "battery", "name": "Battery", "connected_to": "consumer_unit"})
    assert form["step_id"] == "details"
    assert dialog.home == before
    # Not possible on a consumer unit, because nothing separates it from the grid
    values = dialog.shown()
    values["supply"] |= {"backup": "yes"}
    form = await dialog.send(values)
    assert "needs an islanding switch" in form["description_placeholders"]["problems"]
    assert dialog.home == before
    # Closed there, then added again: only one
    await dialog.choose("add")
    await dialog.send({"kind": "battery", "name": "Battery", "connected_to": "consumer_unit"})
    assert (await dialog.send(dialog.shown()))["type"] is FlowResultType.MENU
    assert [i.id for i in dialog.home.items] == ["consumer_unit", "grid", "battery"]


async def import_text(dialog, text, **target):
    await dialog.choose("import")
    return await dialog.send({"text": text, **target})


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
async def test_import_then_open_every_item_without_changing_it(hass, dialog, path):
    # Every sensor exists here, so confirming the matches is enough
    expected = read(load_yaml(path.read_text()))
    for item in expected.items:
        for value in item.sensors.values():
            for entity in value if isinstance(value, list) else [value]:
                if isinstance(entity, str):
                    hass.states.async_set(entity, "1")
    review = await import_text(dialog, path.read_text())
    if review["step_id"] == "match":
        review = await dialog.send(dialog.shown())
    assert review["step_id"] == "review"
    assert "installation" not in dialog.entry.options  # Not saved yet
    await dialog.send({})
    before = dialog.home
    assert [i.sensors for i in before.items] == [i.sensors for i in expected.items]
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


GRID = "- grid: Grid\n  sensors: {{ power: {power} }}\n"
HOME = "board: Main\nsensors: {{ voltage: {volts}, voltage_offset: 2 }}\nconnected:\n" + GRID


@pytest.fixture
async def estimating(hass, dialog):
    """An estimate that has collected a step."""
    for name in ("volts", "power", "other"):
        hass.states.async_set(f"sensor.{name}", "1")
    await import_text(dialog, HOME.format(volts="sensor.volts", power="sensor.power"))
    await dialog.send(dialog.shown())
    await dialog.send({})
    await hass.async_block_till_done()
    results = dialog.entry.runtime_data[None].estimator.dump()
    results |= {"steps": [[0, 0, 20, 2]], "accepted": 1}
    dialog.entry.runtime_data[None].estimator.restore(results)
    dialog.entry.runtime_data[None]._update()
    assert dialog.entry.runtime_data[None].estimate.steps == 1
    return dialog


async def edit_grid(dialog, **sensors):
    await dialog.choose("edit")
    await dialog.send({"item": "grid"})
    values = dialog.shown()
    values["sensors"] |= sensors
    return await dialog.send(values)


async def test_changing_a_supply_sensor_asks_before_clearing(hass, estimating):
    before = dict(estimating.entry.options)
    form = await edit_grid(estimating, power=["sensor.other"])
    assert form["step_id"] == "confirm"
    assert estimating.entry.options == before
    assert estimating.entry.runtime_data[None].estimate.steps == 1
    assert (await estimating.send({}))["type"] is FlowResultType.MENU
    await hass.async_block_till_done()
    assert estimating.home.item("grid").sensors["power"] == "sensor.other"
    assert estimating.entry.runtime_data[None].estimate.steps == 0


async def test_timing_and_removing_a_sensor_do_not_ask(hass, estimating):
    done = await edit_grid(estimating, update_interval=10.0, min_step=6.0)
    assert done["type"] is FlowResultType.MENU
    await hass.async_block_till_done()
    assert estimating.entry.runtime_data[None].source.update_interval == 10
    assert estimating.entry.runtime_data[None].estimate.steps == 1
    assert (await edit_grid(estimating, power=[]))["type"] is FlowResultType.MENU
    await hass.async_block_till_done()
    assert estimating.entry.runtime_data == {}
    # Another sensor would clear the steps that were kept
    assert (await edit_grid(estimating, power=["sensor.other"]))["step_id"] == "confirm"


async def test_import_warns_before_clearing(hass, estimating):
    await import_text(estimating, HOME.format(volts="sensor.volts", power="sensor.other"))
    review = await estimating.send(estimating.shown())
    assert "clears the load steps" in review["description_placeholders"]["review"]
    await import_text(estimating, "board: Main\nconnected: [{grid: Grid}, Lights]")
    assert estimating.at["step_id"] == "review"  # No sensors to match, and those here stay
    assert "clears the load steps" not in estimating.at["description_placeholders"]["review"]
    await estimating.send({})
    assert estimating.home.item("grid").sensors == {"power": "sensor.power"}


async def test_import_matches_sensors(hass, dialog):
    hass.states.async_set("sensor.here", "1")
    hass.states.async_set("sensor.volts", "1")
    text = HOME.format(volts="sensor.volts", power="sensor.there") + (
        "- circuit: Oven\n  sensors: { power: sensor.oven, invert: true }\n"
        "- circuit: Hob\n  sensors: { power: sensor.hob }\n"
    )
    form = await import_text(dialog, text)
    assert form["step_id"] == "match"
    labels = [str(key) for key in form["data_schema"].schema]
    assert labels == [
        "sensor.volts (voltage): Main", "sensor.there (power): Grid",
        "sensor.oven (power): Oven", "sensor.hob (power): Hob",
    ]
    assert dialog.shown() == {labels[0]: "sensor.volts"}
    assert "installation" not in dialog.entry.options
    review = await dialog.send({labels[0]: "sensor.volts", labels[1]: "sensor.here", labels[2]: "sensor.here"})
    text = review["description_placeholders"]["review"].replace("\\", "")
    assert "left out:** sensor.hob" in text
    assert "direction of:** Oven" in text
    await dialog.send({})
    assert dialog.home.root.sensors == {"voltage": "sensor.volts", "voltage_offset": 2}
    assert dialog.home.item("oven").sensors == {"power": "sensor.here", "invert": True}
    assert dialog.home.item("hob").sensors == {}


async def test_a_supply_voltage_is_used_once(hass, estimating):
    other = MockConfigEntry(domain=DOMAIN, title="Garage", version=2)
    other.add_to_hass(hass)
    assert await hass.config_entries.async_setup(other.entry_id)
    dialog = Dialog(hass, other)
    await import_text(dialog, HOME.format(volts="sensor.volts", power="sensor.other"))
    form = await dialog.send(dialog.shown())
    assert form["step_id"] == "match"
    assert "already the supply voltage of Supply" in form["description_placeholders"]["problems"]
    assert "installation" not in other.options


async def test_grid_status_can_be_a_text_sensor(hass, dialog):
    await dialog.choose("start")
    assert (await edit_grid(dialog, grid_status="sensor.gateway_state"))["type"] is FlowResultType.MENU
    assert dialog.home.item("grid").sensors["grid_status"] == "sensor.gateway_state"
