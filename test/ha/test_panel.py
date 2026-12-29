"""Giving browsers the card, and the page for editing circuits."""

import json
from pathlib import Path

import pytest
from homeassistant.components import frontend
from homeassistant.config_entries import ConfigEntryState
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.circuit_impedance import panel
from custom_components.circuit_impedance.const import DOMAIN


@pytest.fixture
async def entry(hass, tmp_path, monkeypatch):
    """The real front end is not installed for tests, so only what it stores is there."""
    card = tmp_path / "circuit-impedance-card.js"
    card.write_text("built")
    monkeypatch.setattr(panel, "BUNDLE", card)
    assert await async_setup_component(hass, "http", {})
    hass.config.components.add("frontend")
    hass.data[frontend.DATA_EXTRA_MODULE_URL] = frontend.UrlManager(lambda *_: None, [])
    entry = MockConfigEntry(domain=DOMAIN, title="Home", version=2)
    entry.add_to_hass(hass)
    return entry


def modules(hass):
    return hass.data[frontend.DATA_EXTRA_MODULE_URL].urls


async def dialog(hass, entry):
    """What Home Assistant shows if it cannot open the page."""
    return await hass.config_entries.options.async_init(entry.entry_id)


async def test_loads_the_card_and_adds_the_page(hass, entry, hass_client_no_auth):
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert panel.URL in modules(hass)
    page = hass.data[frontend.DATA_PANELS][panel.PATH]
    assert page.require_admin
    # The Configure button opens it, with the entry in its address
    assert page.config_panel_domain == DOMAIN
    shown = await dialog(hass, entry)
    assert shown["reason"] == "open_page"
    assert shown["description_placeholders"]["page"] == f"/{panel.PATH}?config_entry={entry.entry_id}"
    response = await (await hass_client_no_auth()).get(panel.URL)
    assert (response.status, await response.text()) == (200, "built")
    assert response.headers["Cache-Control"] == "no-cache"
    assert "javascript" in response.headers["Content-Type"]


async def test_a_dashboard_with_the_same_address_changes_nothing_else(hass, entry, caplog):
    frontend.async_register_built_in_panel(hass, "lovelace", frontend_url_path=panel.PATH)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.data[frontend.DATA_PANELS][panel.PATH].component_name == "lovelace"
    assert panel.URL in modules(hass)
    assert (await dialog(hass, entry))["reason"] == "no_page"
    assert "editing circuits is not available" in caplog.text


async def test_works_without_the_built_card(hass, entry, caplog):
    panel.BUNDLE.unlink()
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert panel.URL not in modules(hass)
    assert (await dialog(hass, entry))["reason"] == "no_card"
    assert "card is missing" in caplog.text


async def test_the_dialog_has_a_text_for_each_reason():
    text = json.loads((Path(panel.__file__).parent / "translations/en.json").read_text())
    assert set(text["options"]["abort"]) == {"open_page", "no_page", "no_card"}
