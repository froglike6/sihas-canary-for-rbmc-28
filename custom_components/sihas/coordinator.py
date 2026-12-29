"""Share BCM-300 register reads between heating and hot water."""

import asyncio
import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_MAC, CONF_NAME, CONF_TYPE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from . import protocol
from .const import CONF_IP, DEVICE_TYPE, DOMAIN, MODEL, Register

_LOGGER = logging.getLogger(__name__)


class BcmCoordinator(DataUpdateCoordinator[tuple[int, ...]]):
    """Serialize access to a controller, including multi-step mode changes."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=timedelta(seconds=5),
            always_update=False,
        )
        self.ip = entry.data[CONF_IP]
        self._lock = asyncio.Lock()

    async def _async_update_data(self) -> tuple[int, ...]:
        async with self._lock:
            try:
                return await self.hass.async_add_executor_job(protocol.read_registers, self.ip)
            except (OSError, ValueError) as err:
                raise UpdateFailed(f"Could not read {MODEL} at {self.ip}: {err}") from err

    async def async_write(self, *commands: tuple[Register, int]) -> None:
        """Preserve the one-second gap between mode changes without blocking HA."""
        async with self._lock:
            for index, (register, value) in enumerate(commands):
                if index:
                    await asyncio.sleep(1)
                try:
                    await self.hass.async_add_executor_job(
                        protocol.write_register, self.ip, register, value
                    )
                except (OSError, ValueError) as err:
                    raise HomeAssistantError(f"Could not update {MODEL}: {err}") from err
        await self.async_refresh()


class BcmEntity(CoordinatorEntity[BcmCoordinator]):
    """Keep the original MAC spelling in entity IDs, including manual entries."""

    _attr_attribution = "SiHAS IoT Device"

    def __init__(self, entry: ConfigEntry, *, id_suffix: str = "", name_suffix: str = "") -> None:
        super().__init__(entry.runtime_data)
        mac = entry.data[CONF_MAC]
        normalized_mac = dr.format_mac(mac.strip())
        name = entry.data[CONF_NAME]
        self._attr_unique_id = f"{DEVICE_TYPE}-{mac}{id_suffix}"
        self._attr_name = f"{name}{name_suffix}" if name else self._attr_unique_id
        self._attr_device_info = dr.DeviceInfo(
            identifiers={(DOMAIN, normalized_mac)},
            connections={(dr.CONNECTION_NETWORK_MAC, normalized_mac)},
            manufacturer="SiHAS",
            model=MODEL,
            name=name or MODEL,
        )
        self._attr_extra_state_attributes = {
            CONF_IP: self.coordinator.ip,
            CONF_MAC: mac,
            CONF_TYPE: DEVICE_TYPE,
        }
