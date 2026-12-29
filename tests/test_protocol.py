"""BCM-300 framing and address validation with no network traffic."""

import struct
from itertools import count
from unittest.mock import patch

import pytest

from custom_components.sihas import protocol
from custom_components.sihas.const import Register

IP = "192.168.1.30"


def test_legacy_address_format():
    assert protocol.normalize_ip(" 192.168.001.030 ") == IP


@pytest.mark.parametrize("host", ["", "0.0.0.0", "255.255.255.255", "224.0.0.1", "bad-host"])
def test_reject_invalid_endpoints(host):
    with pytest.raises(ValueError):
        protocol.normalize_ip(host)


def test_identify_ignores_stale_embedded_ip():
    reply = bytearray(b" " * 64)
    reply[:9] = b"SiHAS_BCM"
    reply[21:38] = b"A8:2B:D6:AB:CD:EF"
    reply[42:57] = b"192.168.001.099"
    reply[62:64] = b"0A"
    with patch.object(protocol, "_exchange", return_value=bytes(reply)) as exchange:
        assert protocol.identify(IP) == ("BCM", "a8:2b:d6:ab:cd:ef", 10)
        assert exchange.call_args.args == (IP, b"SiHAS_XXX_???")


def test_modbus_frames():
    regs = tuple(range(64))
    reply = bytes.fromhex("0001 0000 0083 07 03 80") + struct.pack(">64H", *regs)
    read = bytes.fromhex("0001 0000 0006 07 03 0000 0040")
    write = bytes.fromhex("0002 0000 0006 08 06 0003 0002")
    with (
        patch.object(protocol, "_TRANSACTION_IDS", count(1)),
        patch.object(protocol, "_exchange", side_effect=[reply, write]) as exchange,
    ):
        assert protocol.read_registers(IP) == regs
        protocol.write_register(IP, Register.HOT_WATER, 2)
        assert [call.args for call in exchange.call_args_list] == [(IP, read), (IP, write)]


def test_malformed_reply():
    with patch.object(protocol, "_exchange", return_value=b"short"):
        with pytest.raises(ValueError):
            protocol.identify(IP)
        with pytest.raises(ValueError):
            protocol.read_registers(IP)


def test_udp_retries_and_ignores_an_unexpected_sender():
    with patch.object(protocol, "socket") as network:
        sock = network.socket.return_value.__enter__.return_value
        sock.recvfrom.side_effect = [
            TimeoutError(),
            (b"wrong", ("192.168.1.2", 502)),
            (b"ok", (IP, 502)),
        ]
        assert protocol._exchange(IP, b"request") == b"ok"
        assert sock.sendto.call_count == 3
        sock.sendto.assert_called_with(b"request", (IP, 502))
        sock.recvfrom.side_effect = TimeoutError()
        with pytest.raises(TimeoutError):
            protocol._exchange(IP, b"request")


def test_invalid_mac_and_incomplete_register_payload():
    with patch.object(protocol, "_exchange", return_value=b" " * 64), pytest.raises(ValueError):
        protocol.identify(IP)
    with (
        patch.object(protocol, "_exchange", return_value=bytes(7) + b"\x03"),
        pytest.raises(ValueError),
    ):
        protocol.read_registers(IP)
