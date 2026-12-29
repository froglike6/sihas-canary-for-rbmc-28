"""Test the BCM-300 entities with a shared register image."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sihas import protocol
from custom_components.sihas.const import DOMAIN, Register


@pytest.fixture
async def boiler(hass, registers):
    """Load both platforms and simulate the controller accepting commands."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "type": "BCM",
            "mac": "a8:2b:d6:aa:bb:cc",
            "ip": "192.168.1.2",
            "name": "Home",
            "cfg": 0,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entities = {
        e.domain: e.entity_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }

    def write(ip, register, value):
        assert ip == entry.data["ip"]
        registers[0][register] = value

    with patch.object(protocol, "write_register", side_effect=write) as send:
        yield entry, entities, send


async def test_heating_and_hot_water(hass, boiler, registers):
    entry, entities, send = boiler
    regs, read = registers
    climate = entities["climate"]
    hot_water = entities["select"]
    assert read.call_count == 1
    assert hass.states.get(climate).state == "auto"
    assert hass.states.get(climate).attributes["current_temperature"] == 21
    assert hass.states.get(climate).attributes["temperature"] == 23
    assert hass.states.get(hot_water).state == "중온"
    assert hass.states.get(hot_water).attributes["options"] == ["저온", "중온", "고온"]

    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": climate, "temperature": 24}, blocking=True
    )
    assert regs[Register.ROOM_SETPOINT] == 24
    regs[Register.OPERATING_MODE] = 4
    await entry.runtime_data.async_refresh()
    assert hass.states.get(climate).attributes["current_temperature"] == 48
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": climate, "temperature": 51}, blocking=True
    )
    assert regs[Register.ONDOL_SETPOINT] == 51
    await hass.services.async_call(
        "select", "select_option", {"entity_id": hot_water, "option": "고온"}, blocking=True
    )
    assert regs[Register.HOT_WATER] == 2
    assert hass.states.get(hot_water).state == "고온"
    send.side_effect = TimeoutError()
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "select", "select_option", {"entity_id": hot_water, "option": "저온"}, blocking=True
        )
    assert hass.states.get(hot_water).state == "고온"


@pytest.mark.parametrize(
    ("mode", "register", "value"), [("heat", 6, 1), ("fan_only", 5, 1), ("off", 0, 0)]
)
async def test_existing_mode_mapping(hass, boiler, mode, register, value):
    entry, entities, send = boiler
    await hass.services.async_call(
        "climate",
        "set_hvac_mode",
        {"entity_id": entities["climate"], "hvac_mode": mode},
        blocking=True,
    )
    send.assert_called_once_with(entry.data["ip"], register, value)
    assert hass.states.get(entities["climate"]).state == mode


async def test_other_model_never_polls_as_boiler(hass, registers):
    entry = MockConfigEntry(domain=DOMAIN, data={"type": "OTHER"})
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    registers[1].assert_not_called()
    result = await entry.start_reconfigure_flow(hass)
    assert result["reason"] == "unsupported_device"


async def test_return_to_normal_heating(hass, boiler, registers):

    entry, entities, send = boiler
    regs, _ = registers
    regs[Register.POWER] = 0
    regs[Register.AWAY] = regs[Register.TIMER] = 1
    await entry.runtime_data.async_refresh()
    with patch("custom_components.sihas.coordinator.asyncio") as loop:
        loop.sleep = AsyncMock()
        await hass.services.async_call(
            "climate",
            "set_hvac_mode",
            {"entity_id": entities["climate"], "hvac_mode": "auto"},
            blocking=True,
        )
        assert loop.sleep.await_count == 2
    assert [call.args[1:] for call in send.call_args_list] == [(0, 1), (5, 0), (6, 0)]
    assert hass.states.get(entities["climate"]).state == "auto"
