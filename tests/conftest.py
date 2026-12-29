"""Run Home Assistant with simulated BCM-300 communication."""

from unittest.mock import patch

import pytest

from custom_components.sihas import protocol


@pytest.fixture(autouse=True)
def enable_sihas(enable_custom_integrations):
    """Load the repository's custom_components directory."""


@pytest.fixture
def registers():
    """A boiler in room mode with medium hot water."""
    values = [0] * 64
    values[:12] = [1, 23, 50, 1, 0, 0, 0, 0, 218, 48, 0, 1]
    with patch.object(protocol, "read_registers", side_effect=lambda ip: tuple(values)) as read:
        yield values, read
