"""Regenerating binary sensor + regeneration time remaining."""
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.myiqua_softener.const import DOMAIN

DATA = {"email": "a@b.c", "password": "pw", "device_id": "dev1"}
API = "custom_components.myiqua_softener.api.IquaApiAsync"


def _enriched(**water_treatment):
    return {"water_treatment": water_treatment}


def _device(**water_treatment):
    return {"id": "dev1", "properties": {}, "enriched_data": _enriched(**water_treatment)}


@pytest.fixture
def entry(hass):
    e = MockConfigEntry(domain=DOMAIN, unique_id="dev1", data=DATA, title="Zmiekczacz")
    e.add_to_hass(hass)
    return e


def _states(hass):
    reg = er.async_get(hass)
    running = reg.async_get_entity_id("binary_sensor", DOMAIN, "dev1_is_regenerating")
    remaining = reg.async_get_entity_id(
        "sensor", DOMAIN, "dev1_regeneration_minutes_remaining"
    )
    return hass.states.get(running), hass.states.get(remaining)


@pytest.mark.parametrize(
    ("device", "running", "status", "remaining"),
    [
        (_device(recharge={"state": "ready"}), "off", "ready", "0"),
        (_device(recharge={"state": "scheduled"}), "off", "scheduled", "0"),
        (
            _device(recharge={"state": "regenerating", "timing": {"remaining_seconds": 3601}}),
            "on", "regenerating", "61",
        ),
        (
            _device(recharge={"state": "regenerating", "time_remaining_seconds": 600}),
            "on", "regenerating", "10",
        ),
        (
            _device(recharge={"state": "regenerating", "time_remaining": {"seconds": 60}}),
            "on", "regenerating", "1",
        ),
        # Running, but the device does not report the time left.
        (_device(recharge={"state": "regenerating"}), "on", "regenerating", "unknown"),
        (_device(recharge={"state": "offline"}), "unknown", "offline", "unknown"),
        # Fallback to the simpler `regeneration` object.
        (_device(regeneration={"regeneration_status": "none"}), "off", "none", "0"),
    ],
)
async def test_states(hass, entry, device, running, status, remaining):
    enriched = AsyncMock()
    with patch(f"{API}.async_get_device", AsyncMock(return_value=device)), patch(
        f"{API}.async_get_enriched_data", enriched
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    is_regenerating, minutes = _states(hass)
    assert is_regenerating.state == running
    assert is_regenerating.attributes["status"] == status
    assert minutes.state == remaining
    # The status was in the normal poll, so no extra request.
    enriched.assert_not_awaited()


async def test_turns_on_and_off_with_polling(hass, entry, freezer):
    get = AsyncMock(return_value=_device(recharge={"state": "ready"}))
    with patch(f"{API}.async_get_device", get):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        for state, expected in (("regenerating", "on"), ("ready", "off")):
            get.return_value = _device(recharge={"state": state})
            freezer.tick(timedelta(minutes=5, seconds=1))
            async_fire_time_changed(hass)
            await hass.async_block_till_done(wait_background_tasks=True)
            assert _states(hass)[0].state == expected


async def test_separate_request_when_missing_from_poll(hass, entry):
    device = {"id": "dev1", "properties": {}}
    enriched = AsyncMock(return_value=_enriched(recharge={"state": "regenerating"}))
    with patch(f"{API}.async_get_device", AsyncMock(return_value=device)), patch(
        f"{API}.async_get_enriched_data", enriched
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    enriched.assert_awaited_once()
    assert _states(hass)[0].state == "on"


async def test_failed_extra_request_keeps_the_update(hass, entry):
    device = {"id": "dev1", "properties": {}}
    with patch(f"{API}.async_get_device", AsyncMock(return_value=device)), patch(
        f"{API}.async_get_enriched_data", AsyncMock(side_effect=RuntimeError("boom"))
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert hass.data[DOMAIN][entry.entry_id].last_update_success
    assert [s.state for s in _states(hass)] == ["unknown", "unknown"]
