"""Three hot-water levels for the SiHAS BCM-300."""

from typing import ClassVar

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import Register
from .coordinator import BcmEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Keep the existing hot-water entity ID and automation option values."""
    async_add_entities([BcmOnsuSelect(entry, id_suffix="-onsu-select", name_suffix=" 온수")])


class BcmOnsuSelect(BcmEntity, SelectEntity):
    """BCM-300 hot-water level."""

    _attr_icon = "mdi:radiobox-marked"
    _attr_options: ClassVar = ["저온", "중온", "고온"]

    @property
    def current_option(self) -> str | None:
        level = self.coordinator.data[Register.HOT_WATER]
        return self.options[level] if 0 <= level < len(self.options) else None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_write((Register.HOT_WATER, self.options.index(option)))
