"""SiHAS BCM-300 integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_TYPE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError

from .const import DEVICE_TYPE
from .coordinator import BcmCoordinator

PLATFORMS = (Platform.CLIMATE, Platform.SELECT)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Load one BCM-300 without sending boiler commands to other SiHAS models."""
    if entry.data.get(CONF_TYPE) != DEVICE_TYPE:
        raise ConfigEntryError("This integration only supports SiHAS BCM-300 devices")

    coordinator = BcmCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the two entities for this device."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
