"""Shared fixtures for the Coffee Tracker tests."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.coffee_tracker.const import (
    DOMAIN,
    MAINTENANCE_TYPES,
    STORAGE_KEY_FMT,
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(hass, enable_custom_integrations):
    """Enable loading of the custom integration in every test."""
    yield


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a Coffee Tracker config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Coffee Machine",
        unique_id="coffee_machine",
        data={CONF_NAME: "Coffee Machine"},
        options={},
    )


@pytest.fixture
def second_config_entry() -> MockConfigEntry:
    """Return a second Coffee Tracker config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Office Machine",
        unique_id="office_machine",
        data={CONF_NAME: "Office Machine"},
        options={},
    )


@pytest.fixture
def seeded_store(hass_storage: dict[str, Any]) -> Callable[..., dict[str, Any]]:
    """Return a helper that seeds a config entry's Store before setup."""

    def _seed(entry_id: str, **overrides: Any) -> dict[str, Any]:
        data: dict[str, Any] = {
            "shots": [],
            "beans_options": [],
            "maintenance": {
                maintenance_type: {"last": None, "cups_at_last": 0}
                for maintenance_type in MAINTENANCE_TYPES
            },
            "total_cups": 0,
            "current_beans": None,
        }
        data.update(overrides)
        key = STORAGE_KEY_FMT.format(entry_id=entry_id)
        hass_storage[key] = {
            "version": STORAGE_VERSION,
            "minor_version": STORAGE_MINOR_VERSION,
            "key": key,
            "data": data,
        }
        return data

    return _seed


@pytest.fixture
async def init_integration(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> MockConfigEntry:
    """Add and set up a Coffee Tracker config entry."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    return mock_config_entry
