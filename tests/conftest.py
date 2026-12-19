"""Gemeinsame Test-Fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest_plugins = "pytest_homeassistant_custom_component"

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
async def german(hass):
    """Entity-IDs wie in einer deutschen HA-Installation."""
    hass.config.language = "de"
    await hass.config.async_set_time_zone("Europe/Berlin")
    yield
