"""Blocking SiHAS UDP requests. Call these functions from an executor."""

import re
import socket
import struct
from ipaddress import IPv4Address
from itertools import cycle

from .const import Register

_PORT = 502
_TRANSACTION_IDS = cycle(range(1, 256))
_REGISTERS = struct.Struct(">64H")


def normalize_ip(host: str) -> str:
    """Accept dotted IPv4, including zero-padded addresses from older entries."""
    host = host.strip()
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,3}){3}", host):
        raise ValueError("Expected an IPv4 address")
    address = IPv4Address(bytes(int(octet) for octet in host.split(".")))
    if address.is_unspecified or address.is_loopback or address.is_multicast or address.is_reserved:
        raise ValueError("Expected a unicast device address")
    return str(address)


def _exchange(ip: str, request: bytes, *, timeout: float = 0.5, attempts: int = 3) -> bytes:
    """Send a unicast request, accepting replies only from the requested address."""
    ip = normalize_ip(ip)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        for _ in range(attempts):
            sock.sendto(request, (ip, _PORT))
            try:
                response, peer = sock.recvfrom(1024)
            except TimeoutError:
                continue
            if peer[0] == ip:
                return response
    raise TimeoutError(f"No response from {ip}")


def identify(ip: str) -> tuple[str, str, int]:
    """Read the device type, MAC address and configuration at a single IPv4 address."""
    reply = _exchange(ip, b"SiHAS_XXX_???", timeout=2, attempts=2)
    # SiHAS uses fixed-width fields. The embedded IP can be stale after DHCP.
    if len(reply) < 64:
        raise ValueError("Incomplete SiHAS response")
    device_type = reply[6:9].decode("ascii").upper()
    mac = reply[21:38].decode("ascii").lower()
    if not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", mac):
        raise ValueError("Invalid SiHAS MAC address")
    return device_type, mac, int(reply[62:64], 16)


def _request(ip: str, function: int, address: int, value: int) -> bytes:
    """Send a Modbus request with the SiHAS header checksum."""
    header = struct.pack(">HHH", next(_TRANSACTION_IDS), 0, 6)
    packet = header + struct.pack(">BBHH", sum(header) & 0xFF, function, address, value)
    reply = _exchange(ip, packet)
    if len(reply) < 8 or reply[7] != function:
        raise ValueError("Unexpected SiHAS response. Check that Modbus is enabled.")
    return reply


def read_registers(ip: str) -> tuple[int, ...]:
    """Read all 64 registers in one request."""
    reply = _request(ip, 0x03, 0, 64)
    if len(reply) != 9 + _REGISTERS.size:
        raise ValueError("Invalid SiHAS register payload length")
    return _REGISTERS.unpack_from(reply, 9)


def write_register(ip: str, register: Register, value: int) -> None:
    """Write a single holding register."""
    _request(ip, 0x06, register, value)
