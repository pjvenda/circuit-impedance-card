"""The command that sends an installation to the card."""

from pathlib import Path

import pytest
import yaml
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.circuit_impedance.const import DOMAIN

EXAMPLES = Path(__file__).parents[1] / "installations"
HOME = yaml.safe_load((EXAMPLES / "gateway.yaml").read_text())


def add_entry(hass, title="Home", **options):
    entry = MockConfigEntry(domain=DOMAIN, title=title, options=options)
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def client(hass, hass_ws_client):
    assert await async_setup_component(hass, DOMAIN, {})
    return await hass_ws_client(hass)


async def subscribe(client, **fields):
    await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe", **fields})
    return await client.receive_json()


async def event(client):
    return (await client.receive_json())["event"]


async def test_sends_the_installation_and_its_changes(hass, client):
    entry = add_entry(hass)
    assert (await subscribe(client))["success"]
    assert await event(client) == {"entry": entry.entry_id, "config": None}

    hass.config_entries.async_update_entry(entry, options={"installation": HOME})
    config = (await event(client))["config"]
    assert config["supply"]["ze"] == 0.35
    assert "consumer_unit" in [node["id"] for node in config["nodes"]]

    await hass.config_entries.async_remove(entry.entry_id)
    while "removed" not in (message := await event(client)):
        pass
    assert message == {"entry": entry.entry_id, "removed": True}


async def test_asks_which_installation(hass, client):
    first, second = add_entry(hass, "Home"), add_entry(hass, "Garage")
    error = (await subscribe(client))["error"]
    assert error["code"] == "several"
    assert first.entry_id in error["message"] and "Garage" in error["message"]
    assert (await subscribe(client, entry=second.entry_id))["success"]
    assert (await event(client))["entry"] == second.entry_id


async def test_unknown_installation(client):
    assert (await subscribe(client))["error"]["code"] == "not_found"
    assert (await subscribe(client, entry="gone"))["error"]["code"] == "not_found"
