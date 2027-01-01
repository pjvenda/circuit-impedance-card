"""Baselines of the estimates, from load steps that 0.0.1 stored."""

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from test_wiring import HOME, House, with_ids

from custom_components.circuit_impedance.const import DOMAIN
from custom_components.circuit_impedance.estimates import running
from custom_components.circuit_impedance.estimator import Step
from custom_components.circuit_impedance.installation import load_yaml, read
from custom_components.circuit_impedance.saving import version_of

from page import Page

CHANGE = "sensor.home_kettle_resistance_change"


@pytest.fixture
async def entry(hass, freezer, hass_storage):
    """60 steps of the kettle over 3 days, as 0.0.1 wrote them, without a baseline."""
    House(hass, freezer)
    installation = load_yaml(with_ids(HOME))
    entry = MockConfigEntry(
        domain=DOMAIN, title="Home", version=2, options={"installation": installation, "learning_days": 2}
    )
    now = dt_util.utcnow().timestamp()
    steps = [
        [now - (60 - n) * 4320, 0.0, 10.0 + n % 3, (10.0 + n % 3) * (0.30 + 0.002 * (n % 5 - 2))]
        for n in range(60)
    ]
    hass_storage[f"{DOMAIN}.{entry.entry_id}.kettle"] = {
        "version": 1, "minor_version": 1, "key": f"{DOMAIN}.{entry.entry_id}.kettle",
        "data": {
            "measured": running(read(installation))["kettle"].measured,
            "estimator": {"steps": steps, "accepted": 60, "rejected": {}, "resolution": {}},
        },
    }
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
def page(hass, hass_ws_client, entry):
    return Page(hass, hass_ws_client, entry)


async def kettle(page):
    return next(b for b in (await page.call("steps"))["baselines"] if b["item"] == "kettle")


async def test_set_and_compare(hass, entry, page):
    found = await kettle(page)
    assert (found["baseline"], found["change"]) == (None, None)
    assert found["learning"]["state"] == "ready"
    assert found["learning"]["resistance"] == pytest.approx(0.30, abs=0.002)
    assert hass.states.get(CHANGE).state == "unknown"  # Never 0% without a baseline
    assert await page.call("baseline", item="kettle", action="confirm") == {"saved": True}
    state = hass.states.get(CHANGE)
    assert float(state.state) == pytest.approx(0, abs=1)
    assert state.attributes["baseline"] == found["learning"]["resistance"]
    assert (state.attributes["baseline_days"], state.attributes["learning"]) == (2, None)
    # Not twice, and not before there is enough
    for item in ("kettle", "garage"):
        assert (await page.call("baseline", item=item, action="confirm"))["problems"]
    assert (await page.call("baseline", item="kitchen", action="confirm"))["problems"]


async def test_survives_a_reload_and_other_settings(hass, entry, page):
    await page.call("baseline", item="kettle", action="confirm")
    before = entry.runtime_data["kettle"].baseline
    assert await page.call("settings", learning_days=5) == {"saved": True}
    assert entry.runtime_data["kettle"].baseline == before
    assert (await page.load())["learning_days"] == {"value": 5, "default": 28, "limits": [1, 90]}
    assert (await page.edit("kettle", {"min_step": 3.0}))["saved"]
    assert entry.runtime_data["kettle"].baseline == before
    assert (await kettle(page))["baseline_other_settings"] is True
    for wrong in (0, 91, 2.5):
        assert (await page.call("settings", learning_days=wrong))["code"] == "invalid_format"
    # The usual period is not stored, and the other setting is left alone
    assert await page.call("settings", learning_days=28) == {"saved": True}
    assert not {"learning_days", "steps_needed"} & entry.options.keys()


async def test_a_new_one_replaces_it_only_when_set(hass, entry, page):
    await page.call("baseline", item="kettle", action="confirm")
    before = entry.runtime_data["kettle"].baseline
    assert await page.call("baseline", item="kettle", action="renew") == {"saved": True}
    await hass.config_entries.async_reload(entry.entry_id)
    found = await kettle(page)
    assert entry.runtime_data["kettle"].baseline == before and found["change"] is not None
    assert (found["learning"]["state"], found["learning"]["day"], found["learning"]["steps"]) == ("learning", 1, 0)


async def test_is_cleared_with_the_steps(hass, entry, page):
    await page.call("baseline", item="kettle", action="confirm")
    assert await page.call("restart", version=version_of(entry), item="kettle") == {"saved": True}
    assert entry.runtime_data["kettle"].baseline is None
    await hass.config_entries.async_reload(entry.entry_id)
    assert entry.runtime_data["kettle"].baseline is None
    assert hass.states.get(CHANGE).state == "unknown"


HIGH = "binary_sensor.home_kettle_resistance_high"


async def later(house, collector, hours, ohms):
    """More load steps, as if they had just been measured."""
    for _ in range(hours * 6):
        house.freezer.tick(600)
        now = dt_util.utcnow().timestamp()
        collector.estimator._keep(Step(now, 0.0, 10.0, 10.0 * ohms))
        collector.estimator._accepted += 1
        house.send()
        collector._read_all()
        collector._update()
    await house.hass.async_block_till_done()


async def test_warns_of_a_lasting_rise(hass, freezer, entry, page):
    house = House(hass, freezer)
    assert hass.states.get(HIGH).state == "unknown"  # Not off, which would mean that it was checked
    await page.call("baseline", item="kettle", action="confirm")
    assert hass.states.get(HIGH).state == "off"
    # A tenth of 2 days is 4.8 hours, after the median has moved
    await later(house, entry.runtime_data["kettle"], 6, 0.40)
    assert hass.states.get(HIGH).state == "off"
    assert entry.runtime_data["kettle"].watch.above is not None
    await hass.config_entries.async_reload(entry.entry_id)  # Goes on counting
    await later(house, entry.runtime_data["kettle"], 5, 0.40)
    state = hass.states.get(HIGH)
    assert state.state == "on" and state.attributes["device_class"] == "problem"
    found = hass.states.get(CHANGE).attributes
    assert found["high"] is True and found["high_since"] == state.attributes["since"]
    await hass.config_entries.async_reload(entry.entry_id)
    await later(house, entry.runtime_data["kettle"], 1, 0.40)
    assert hass.states.get(HIGH).state == "on"

    await later(house, entry.runtime_data["kettle"], 12, 0.30)
    assert hass.states.get(HIGH).state == "off"


async def test_warning_is_unknown_without_a_result(hass, entry, page):
    await page.call("baseline", item="kettle", action="confirm")
    hass.states.async_set("sensor.kettle_volts", "unavailable")
    await hass.async_block_till_done()
    entry.runtime_data["kettle"].tick(dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass.states.get(HIGH).state == "unknown"


async def test_guesses_a_length_from_the_resistance(hass, freezer, entry, page):
    """The kettle is a plug, so it only says how far the cable goes at least."""
    assert (await page.edit("kitchen", cable={"shape": "radial", "live": "2.5"}))["saved"]

    async def notes():
        return " ".join(next(i for i in (await page.load())["items"] if i["id"] == "kitchen")["notes"])

    assert "about 20 m long up to Kettle" in await notes()  # 0.30 Ω at 14.82 mΩ/m
    await page.call("baseline", item="kettle", action="confirm")
    # After a rise it still uses the baseline, so that the rise does not look like more cable
    await later(House(hass, freezer), entry.runtime_data["kettle"], 11, 0.40)
    assert "about 20 m long up to Kettle" in await notes()
    await page.call("restart", version=version_of(entry), item="kettle")
    assert "long up to" not in await notes()


async def test_the_card_hears_of_a_new_guess(hass, freezer, entry, page, hass_ws_client):
    await page.edit("kitchen", cable={"shape": "radial", "live": "2.5"})
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
    assert (await client.receive_json())["success"]

    def found(message):
        node = next(n for n in message["event"]["config"]["nodes"] if n["id"] == "kitchen")
        return " ".join(node["notes"])

    assert "about 20 m" in found(await client.receive_json())
    await later(House(hass, freezer), entry.runtime_data["kettle"], 9, 0.45)
    assert "about 30 m" in found(await client.receive_json()) or "about 30 m" in found(await client.receive_json())
