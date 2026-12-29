"""Heating controls for the SiHAS BCM-300."""

import math
from typing import Any, ClassVar

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import Register
from .coordinator import BcmEntity

PARALLEL_UPDATES = 1
_ONDOL_MODE = 1 << 2


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the heating control."""
    async_add_entities([Bcm300(entry)])


class Bcm300(BcmEntity, ClimateEntity):
    """Retain the original AUTO (normal), HEAT (timer) and FAN_ONLY (away) mapping."""

    _attr_icon = "mdi:thermostat"
    _attr_hvac_modes: ClassVar = [HVACMode.OFF, HVACMode.HEAT, HVACMode.FAN_ONLY, HVACMode.AUTO]
    _attr_max_temp = 80
    _attr_min_temp = 0
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_target_temperature_step = 1
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS

    @property
    def hvac_mode(self) -> HVACMode:
        regs = self.coordinator.data
        if not regs[Register.POWER]:
            return HVACMode.OFF
        if regs[Register.TIMER]:
            return HVACMode.HEAT
        if regs[Register.AWAY]:
            return HVACMode.FAN_ONLY
        return HVACMode.AUTO

    @property
    def hvac_action(self) -> HVACAction:
        regs = self.coordinator.data
        if not regs[Register.POWER]:
            return HVACAction.OFF
        return HVACAction.HEATING if regs[Register.BURNER] else HVACAction.IDLE

    @property
    def _is_ondol(self) -> bool:
        return bool(self.coordinator.data[Register.OPERATING_MODE] & _ONDOL_MODE)

    @property
    def native_current_temperature(self) -> int:
        regs = self.coordinator.data
        if self._is_ondol:
            return regs[Register.ONDOL_TEMPERATURE]
        return regs[Register.ROOM_TEMPERATURE] // 10

    @property
    def _setpoint(self) -> Register:
        return Register.ONDOL_SETPOINT if self._is_ondol else Register.ROOM_SETPOINT

    @property
    def native_target_temperature(self) -> int:
        return self.coordinator.data[self._setpoint]

    # Older Home Assistant releases used temperature properties without "native_".
    if not hasattr(ClimateEntity, "native_temperature_unit"):
        _attr_temperature_unit = _attr_native_temperature_unit
        current_temperature = native_current_temperature
        target_temperature = native_target_temperature

    async def async_set_temperature(self, **kwargs: Any) -> None:
        await self.coordinator.async_write((self._setpoint, math.floor(kwargs[ATTR_TEMPERATURE])))

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        regs = self.coordinator.data
        if hvac_mode == HVACMode.OFF:
            if regs[Register.POWER]:
                await self.coordinator.async_write((Register.POWER, 0))
            return

        commands = []
        if not regs[Register.POWER]:
            commands.append((Register.POWER, 1))
        if hvac_mode == HVACMode.FAN_ONLY:
            commands.append((Register.AWAY, 1))
        else:
            if regs[Register.AWAY]:
                commands.append((Register.AWAY, 0))
            if hvac_mode == HVACMode.HEAT:
                commands.append((Register.TIMER, 1))
            elif regs[Register.TIMER]:
                commands.append((Register.TIMER, 0))
        if commands:
            await self.coordinator.async_write(*commands)
