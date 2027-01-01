"""Comparing voltage sensors, and correcting one."""

import asyncio

import pytest
from homeassistant.util import dt as dt_util
from page import Page
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from test_wiring import HOME, House, with_ids

from custom_components.circuit_impedance.const import DOMAIN
from custom_components.circuit_impedance.installation import load_yaml
from custom_components.circuit_impedance.saving import version_of
from custom_components.circuit_impedance.voltages import COMPARING, periods_store


TRUSTED = HOME.replace("{ voltage: sensor.main_volts }", "{ voltage: sensor.main_volts, voltage_trusted: yes }")


@pytest.fixture
def house(hass, freezer):
    return House(hass, freezer)


@pytest.fixture
async def page(hass, house, hass_ws_client, hass_access_token, hass_admin_user):
    entry = MockConfigEntry(
        domain=DOMAIN, title="Home", version=2,
        options={"installation": load_yaml(with_ids(TRUSTED)), "idle_periods": 5},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    async def connect(hass):
        # A new token, because the clock moves by hours
        [token] = hass_admin_user.refresh_tokens.values()
        return await hass_ws_client(hass, hass.auth.async_create_access_token(token))

    return Page(hass, connect, entry)


async def hours(house, count):
    for _ in range(count * 120):
        house.freezer.tick(30)
        house.send()
        async_fire_time_changed(house.hass, dt_util.utcnow())
        await house.hass.async_block_till_done()


async def found(page):
    return {each["item"]: each for each in (await page.call("voltages"))["items"]}


async def test_suggests_and_corrects(hass, house, page):
    house.off = {"kettle": -1.8}
    house.amps["garage"] = 5.0  # Never idle
    await hours(house, 6)

    shown = await found(page)
    assert shown["main"]["text"] == "Trusted"
    assert shown["kettle"]["correction"] == pytest.approx(1.8, abs=0.1)
    assert "Agrees with Main" in shown["heater"]["text"] and shown["heater"]["correction"] is None
    assert "0 of 5 idle periods" in shown["garage"]["text"]

    async def accept(item, correction, version=None):
        return await page.call("correct", version=version or version_of(page.entry), item=item, correction=correction)

    right = shown["kettle"]["correction"]
    assert (await accept("kettle", right, version="old")) == {"stale": True}
    for item, wrong in (("kettle", right + 1), ("heater", 0.5), ("garage", 1.8)):
        assert "changed meanwhile" in (await accept(item, wrong))["problems"][0]
    collector, comparing = page.entry.runtime_data["kettle"], hass.data[COMPARING][page.entry.entry_id]
    assert await accept("kettle", right) == {"saved": True}
    assert page.home.item("kettle").sensors["voltage_offset"] == right
    # Nothing started again, because neither uses the correction
    assert page.entry.runtime_data["kettle"] is collector
    assert hass.data[COMPARING][page.entry.entry_id] is comparing
    assert "Agrees with Main, with its correction of" in (await found(page))["kettle"]["text"]
    # The noise was measured meanwhile
    noise = {each["item"]: each["text"] for each in (await page.call("steps"))["noise"]}
    assert "of 50 measurements" in noise["kettle"] and None not in noise


async def test_periods_are_kept_until_the_wiring_changes(hass, house, page):
    await hours(house, 2)
    assert "2 of 5" in (await found(page))["kettle"]["text"]
    await hass.config_entries.async_reload(page.entry.entry_id)
    assert "2 of 5" in (await found(page))["kettle"]["text"]
    await page.edit("kettle", answers={"clear": True}, sensors={"voltage": ["sensor.heater_volts"]})
    assert "0 of 5" in (await found(page))["kettle"]["text"]
    assert "2 of 5" in (await found(page))["heater"]["text"]

    entry_id = page.entry.entry_id
    await hass.config_entries.async_remove(entry_id)
    assert entry_id not in hass.data[COMPARING]
    assert await periods_store(hass, entry_id).async_load() is None


async def test_limits_can_be_changed(page):
    shown = (await page.load())["calibration"]
    assert shown["idle_periods"] == {"value": 5, "default": 24, "limits": [5, 100]}
    assert {name: each["value"] for name, each in shown.items()} == {
        "idle_amps": 0.2, "idle_periods": 5, "correction_min": 0.3, "correction_max": 5,
    }
    for wrong in ({"idle_amps": 3}, {"idle_periods": 4}, {"idle_periods": 9.5}, {"correction_min": 0}, {"correction_max": 1}):
        assert (await page.call("settings", **wrong))["code"] == "invalid_format"
    await page.call("settings", idle_amps=0.5, correction_min=0.5, correction_max=8, idle_periods=24)
    shown = (await page.load())["calibration"]
    assert [each["value"] for each in shown.values()] == [0.5, 24, 0.5, 8]
    assert "idle_periods" not in page.entry.options  # Follows the default
    assert "idle_amps" not in (await page.call("export", item=page.home.root.id, sensors=True))["text"]


@pytest.mark.parametrize("command", ["voltages", "steps"])
async def test_waits_for_a_reload(page, command):
    """A change of the limits reloads, and meanwhile nothing is known."""
    await page.load()
    async with page.entry.setup_lock:
        answer = asyncio.create_task(page.call(command))
        for _ in range(500):  # The clock stands still, so a timeout would never end
            await asyncio.sleep(0)
        assert not answer.done()
    assert await answer


async def test_nothing_to_compare(hass, hass_ws_client):
    entry = MockConfigEntry(domain=DOMAIN, title="Home", version=2)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert (await Page(hass, hass_ws_client, entry).call("voltages")) == {"items": []}
    assert await hass.config_entries.async_unload(entry.entry_id)
