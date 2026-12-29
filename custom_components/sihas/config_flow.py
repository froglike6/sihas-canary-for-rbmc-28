"""Set up and reconfigure a SiHAS BCM-300 by its permanent MAC address."""

from __future__ import annotations

import asyncio
import re
from ipaddress import IPv4Address
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry, ConfigFlowResult
from homeassistant.const import CONF_MAC, CONF_NAME, CONF_TYPE
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from . import protocol
from .const import CONF_CFG, CONF_IP, DEVICE_TYPE, DOMAIN, MAC_OUI, MODEL


class _DeviceError(Exception):
    """A connection or identity error with a translatable reason."""


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Keep version 1 entries and their original entity identifiers."""

    VERSION = 1
    _discovered: dict[str, Any]

    async def _async_identify(self, host: str, expected_mac: str | None = None) -> dict[str, Any]:
        """Verify a single endpoint before using its IP for boiler control."""
        try:
            ip = protocol.normalize_ip(host)
        except ValueError as err:
            raise _DeviceError("invalid_ip") from err
        try:
            model, mac, cfg = await self.hass.async_add_executor_job(protocol.identify, ip)
        except (OSError, ValueError) as err:
            raise _DeviceError("cannot_connect") from err
        if model != DEVICE_TYPE:
            raise _DeviceError("unsupported_device")
        if expected_mac is not None and mac != format_mac(expected_mac.strip()):
            raise _DeviceError("wrong_device")
        return {CONF_IP: ip, CONF_MAC: mac, CONF_TYPE: model, CONF_CFG: cfg}

    def _find_bcm(self, mac: str) -> ConfigEntry | None:
        """Manual entries from the original integration may have no unique ID."""
        for entry in self._async_current_entries(include_ignore=False):
            if (
                entry.data.get(CONF_TYPE) == DEVICE_TYPE
                and format_mac(entry.data[CONF_MAC].strip()) == mac
            ):
                return entry
        return None

    def _create_bcm(self, data: dict[str, Any], name: str) -> ConfigFlowResult:
        """Do not create a duplicate if another flow finished during setup."""
        self._abort_if_unique_id_configured()
        if self._find_bcm(data[CONF_MAC]):
            return self.async_abort(reason="already_configured")
        name = name.strip() or MODEL
        return self.async_create_entry(title=name, data={**data, CONF_NAME: name})

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Only the address and a friendly name are needed for manual setup."""
        errors = {}
        if user_input is not None:
            try:
                data = await self._async_identify(user_input[CONF_IP])
            except _DeviceError as err:
                errors[CONF_IP] = str(err)
            else:
                await self.async_set_unique_id(data[CONF_MAC])
                return self._create_bcm(data, user_input[CONF_NAME])

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_IP): str, vol.Required(CONF_NAME, default=MODEL): str}
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change only the connection address, even if the old address is offline."""
        entry = self._get_reconfigure_entry()
        if entry.data.get(CONF_TYPE) != DEVICE_TYPE:
            return self.async_abort(reason="unsupported_device")

        errors = {}
        if user_input is not None:
            try:
                data = await self._async_identify(user_input[CONF_IP], entry.data[CONF_MAC])
            except _DeviceError as err:
                errors[CONF_IP] = str(err)
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={CONF_IP: data[CONF_IP]},
                    reload_even_if_entry_is_unchanged=False,
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema({vol.Required(CONF_IP, default=entry.data[CONF_IP]): str}),
            description_placeholders={"name": entry.data[CONF_NAME], "mac": entry.data[CONF_MAC]},
            errors=errors,
        )

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """Handle address changes reported by Home Assistant's DHCP integration."""
        return await self._async_discover(discovery_info.ip, format_mac(discovery_info.macaddress))

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        """Match the sihas_bcm_XXXXXX.local. name advertised by a BCM-300."""
        hostname = discovery_info.hostname.split(".")[0].lower()
        match = re.fullmatch(r"sihas_bcm_([0-9a-f]{6})", hostname)
        if not match:
            return self.async_abort(reason="unsupported_device")
        ip = next((ip for ip in discovery_info.ip_addresses if isinstance(ip, IPv4Address)), None)
        if ip is None:
            return self.async_abort(reason="invalid_ip")
        return await self._async_discover(str(ip), format_mac(MAC_OUI + match[1]))

    async def _async_discover(self, ip: str, mac: str) -> ConfigFlowResult:
        """Update a verified existing controller or offer to add a new one."""
        entry = self._find_bcm(mac)
        if entry and entry.data[CONF_IP] == ip:
            return self.async_abort(reason="already_configured")

        # A DHCP event can precede the controller's UDP service at boot.
        for attempt in range(2):
            try:
                data = await self._async_identify(ip, mac)
                break
            except _DeviceError as err:
                if (
                    attempt
                    or self.source != config_entries.SOURCE_DHCP
                    or str(err) != "cannot_connect"
                ):
                    return self.async_abort(reason=str(err))
                await asyncio.sleep(5)

        await self.async_set_unique_id(mac)
        if entry := self._find_bcm(mac):
            return self.async_update_reload_and_abort(
                entry,
                data_updates={CONF_IP: data[CONF_IP]},
                reason="already_configured",
                reload_even_if_entry_is_unchanged=False,
            )

        self._abort_if_unique_id_configured()
        self._discovered = data
        self.context["title_placeholders"] = {"name": f"{MODEL} ({mac})"}
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a name before adding a newly discovered controller."""
        if user_input is not None:
            return self._create_bcm(self._discovered, user_input[CONF_NAME])
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({vol.Required(CONF_NAME, default=MODEL): str}),
            description_placeholders={
                "ip": self._discovered[CONF_IP],
                "mac": self._discovered[CONF_MAC],
            },
        )
