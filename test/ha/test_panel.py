"""Giving browsers the card, and the page for editing circuits."""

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


async def menu(hass, entry):
    shown = await hass.config_entries.options.async_init(entry.entry_id)
    return shown["description_placeholders"]["diagram"]


async def test_loads_the_card_and_adds_the_page(hass, entry, hass_client_no_auth):
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert panel.URL in modules(hass)
    page = hass.data[frontend.DATA_PANELS][panel.PATH]
    assert page.require_admin
    # It would hide the forms, import and export
    assert page.config_panel_domain is None
    assert panel.PATH in await menu(hass, entry)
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
    assert await menu(hass, entry) == ""
    assert "editing circuits is not available" in caplog.text


async def test_works_without_the_built_card(hass, entry, caplog):
    panel.BUNDLE.unlink()
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert panel.URL not in modules(hass)
    assert await menu(hass, entry) == ""
    assert "card is missing" in caplog.text
