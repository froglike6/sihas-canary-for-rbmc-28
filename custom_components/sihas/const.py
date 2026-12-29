"""Constants for the SiHAS BCM-300 integration."""

from enum import IntEnum

DOMAIN = "sihas"
MODEL = "BCM-300"
DEVICE_TYPE = "BCM"
CONF_IP = "ip"
CONF_CFG = "cfg"
MAC_OUI = "a82bd6"


class Register(IntEnum):
    """BCM-300 holding registers used by the two entities."""

    POWER = 0
    ROOM_SETPOINT = 1
    ONDOL_SETPOINT = 2
    HOT_WATER = 3
    OPERATING_MODE = 4
    AWAY = 5
    TIMER = 6
    ROOM_TEMPERATURE = 8  # tenths of a degree
    ONDOL_TEMPERATURE = 9
    BURNER = 11
