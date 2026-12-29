"""IP changes and recovery for manual and discovered controllers."""

from ipaddress import IPv4Address
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sihas import protocol
from custom_components.sihas.const import DOMAIN

MAC = "a8:2b:d6:ab:cd:ef"
OLD_IP = "192.168.1.10"
NEW_IP = "192.168.1.80"
DATA = {"type": "BCM", "mac": MAC, "ip": OLD_IP, "name": "Boiler", "cfg": 2}


def add_entry(hass, manual=False):
    """A legacy manual entry may have raw uppercase MAC text and no unique ID."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Living room",
        data={**DATA, "mac": "A82BD6ABCDEF" if manual else MAC},
        unique_id=None if manual else MAC,
        options={"extra": True},
    )
    entry.add_to_hass(hass)
    return entry


def entity_ids(hass, entry):
    return {
        item.unique_id: item.entity_id
        for item in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }


@pytest.mark.parametrize("manual", [True, False])
async def test_reconfigure_keeps_entities(hass, registers, manual):
    """Changing the IP reloads only the selected entry, preserving existing IDs."""
    entry = add_entry(hass, manual)
    original = dict(entry.data)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    before = entity_ids(hass, entry)
    uid = f"BCM-{original['mac']}"
    assert set(before) == {uid, f"{uid}-onsu-select"}
    assert {entity.split(".")[0] for entity in before.values()} == {"climate", "select"}
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    assert result["data_schema"]({}) == {"ip": OLD_IP}
    with patch.object(protocol, "identify", return_value=("BCM", MAC, 0)) as identify:
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"ip": NEW_IP})
    await hass.async_block_till_done()
    identify.assert_called_once_with(NEW_IP)
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {**original, "ip": NEW_IP}
    assert entry.title == "Living room"
    assert entry.options == {"extra": True}
    assert entry.unique_id == (None if manual else MAC)
    assert hass.config_entries.async_entries(DOMAIN) == [entry]
    assert entity_ids(hass, entry) == before
    for entity_id in before.values():
        assert hass.states.get(entity_id).attributes["ip"] == NEW_IP
    assert [call.args[0] for call in registers[1].call_args_list] == [OLD_IP, NEW_IP]


@pytest.mark.parametrize(
    ("ip", "reply", "error"),
    [
        ("999.1.2.3", None, "invalid_ip"),
        ("::1", None, "invalid_ip"),
        (NEW_IP, TimeoutError(), "cannot_connect"),
        (NEW_IP, ValueError(), "cannot_connect"),
        (NEW_IP, ("BCM", "a8:2b:d6:00:00:00", 0), "wrong_device"),
        (NEW_IP, ("OTHER", MAC, 0), "unsupported_device"),
    ],
)
async def test_reconfigure_errors_allow_retry(hass, registers, ip, reply, error):
    entry = add_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    result = await entry.start_reconfigure_flow(hass)
    with patch.object(protocol, "identify", side_effect=[reply, ("BCM", MAC, 0)]) as identify:
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"ip": ip})
        assert result["type"] == FlowResultType.FORM
        assert result["errors"] == {"ip": error}
        assert entry.data == DATA
        if error == "invalid_ip":
            identify.assert_not_called()
            identify.side_effect = [("BCM", MAC, 0)]
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"ip": NEW_IP})
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["ip"] == NEW_IP


def discovery(source, ip=NEW_IP):
    if source == config_entries.SOURCE_DHCP:
        return DhcpServiceInfo(ip=ip, hostname="esp-1", macaddress=MAC.replace(":", ""))
    return ZeroconfServiceInfo(
        ip_address=IPv4Address(ip),
        ip_addresses=[IPv4Address(ip)],
        hostname="sihas_bcm_ABCDEF.local.",
        type="_sihas._tcp.local.",
        name="BCM",
        port=502,
        properties={"cfg": "0"},
    )


@pytest.mark.parametrize("source", [config_entries.SOURCE_DHCP, config_entries.SOURCE_ZEROCONF])
@pytest.mark.parametrize("manual", [True, False])
async def test_rediscovery_updates_only_ip(hass, registers, source, manual):
    """Automatic changes require a matching hardware address as well."""
    entry = add_entry(hass, manual)
    original = dict(entry.data)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    before = entity_ids(hass, entry)
    with patch.object(protocol, "identify", return_value=("BCM", MAC, 0)) as identify:
        for _ in range(2):
            result = await hass.config_entries.flow.async_init(
                DOMAIN, context={"source": source}, data=discovery(source)
            )
            assert result["reason"] == "already_configured"
            await hass.async_block_till_done()
    identify.assert_called_once_with(NEW_IP)
    assert entry.data == {**original, "ip": NEW_IP}
    assert entry.runtime_data.ip == NEW_IP
    assert entity_ids(hass, entry) == before
    assert hass.config_entries.async_entries(DOMAIN) == [entry]
    assert registers[1].call_count == 2


async def test_bad_discovery_keeps_old_address(hass, registers):
    entry = add_entry(hass, manual=True)
    source = config_entries.SOURCE_DHCP
    with patch.object(protocol, "identify", return_value=("BCM", "a8:2b:d6:11:22:33", 0)):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": source}, data=discovery(source)
        )
    assert result["reason"] == "wrong_device"
    assert entry.data["ip"] == OLD_IP
    registers[1].assert_not_called()


@pytest.mark.parametrize("source", [config_entries.SOURCE_USER, config_entries.SOURCE_DHCP])
async def test_new_entry_and_duplicates(hass, registers, source):
    """Adding a BCM-300 never asks the user to type a model, MAC address or CFG."""
    manual = source == config_entries.SOURCE_USER
    with patch.object(protocol, "identify", return_value=("BCM", MAC, 2)):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": source}, data=None if manual else discovery(source, OLD_IP)
        )
        fields = {"name": "Boiler"}
        if manual:
            fields["ip"] = OLD_IP
        assert set(result["data_schema"].schema) == set(fields)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], fields)
        await hass.async_block_till_done()
        assert result["type"] == FlowResultType.CREATE_ENTRY
        assert result["result"].unique_id == MAC
        assert result["data"] == DATA
        duplicate = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        result = await hass.config_entries.flow.async_configure(
            duplicate["flow_id"], {"ip": OLD_IP, "name": "Duplicate"}
        )
        assert result["reason"] == "already_configured"
        assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_recover_while_old_address_offline(hass, registers):
    """Reconfiguration is available while Home Assistant retries setup."""
    entry = add_entry(hass, manual=True)
    values, read = registers
    read.side_effect = [TimeoutError(), tuple(values)]
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state == config_entries.ConfigEntryState.SETUP_RETRY
    result = await entry.start_reconfigure_flow(hass)
    with patch.object(protocol, "identify", return_value=("BCM", MAC, 2)):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"ip": NEW_IP})
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.state == config_entries.ConfigEntryState.LOADED
    assert entry.runtime_data.ip == NEW_IP
    assert len(entity_ids(hass, entry)) == 2


async def test_dhcp_before_device_ready(hass, registers):
    """A second attempt can recover when DHCP arrives before the UDP service."""

    entry = add_entry(hass, manual=True)
    assert await hass.config_entries.async_setup(entry.entry_id)
    source = config_entries.SOURCE_DHCP
    with (
        patch.object(protocol, "identify", side_effect=[TimeoutError(), ("BCM", MAC, 2)]),
        patch("custom_components.sihas.config_flow.asyncio") as loop,
    ):
        loop.sleep = AsyncMock()
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": source}, data=discovery(source)
        )
    await hass.async_block_till_done()
    assert result["reason"] == "already_configured"
    assert entry.runtime_data.ip == NEW_IP


async def test_manual_setup_cannot_duplicate_old_manual_entry(hass, registers):
    entry = add_entry(hass, manual=True)
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(result["flow_id"], {"ip": "bad"})
    assert result["errors"] == {"ip": "invalid_ip"}
    with patch.object(protocol, "identify", return_value=("BCM", MAC, 2)):
        result = await flow.async_configure(result["flow_id"], {"ip": NEW_IP})
    assert result["reason"] == "already_configured"
    assert hass.config_entries.async_entries(DOMAIN) == [entry]
    assert entry.data["ip"] == OLD_IP


@pytest.mark.parametrize("bad_name", [True, False])
async def test_unusable_zeroconf_advertisement(hass, bad_name):
    source = config_entries.SOURCE_ZEROCONF
    info = discovery(source)
    if bad_name:
        info.hostname = "sihas_other_abcdef.local."
    else:
        info.ip_addresses = []
    with patch.object(protocol, "identify") as identify:
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": source}, data=info
        )
    assert result["reason"] == ("unsupported_device" if bad_name else "invalid_ip")
    identify.assert_not_called()
