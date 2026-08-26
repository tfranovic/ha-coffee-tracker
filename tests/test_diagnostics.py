"""Tests for the Coffee Tracker diagnostics."""

from __future__ import annotations

import json

from homeassistant.core import HomeAssistant
from homeassistant.helpers.json import JSONEncoder
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.coffee_tracker.diagnostics import (
    REDACTED,
    async_get_config_entry_diagnostics,
)


async def test_diagnostics_redact_identifying_data(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Bean names, shot uids and entry identity are redacted."""
    coordinator = init_integration.runtime_data
    await coordinator.async_add_bean_type("Redhawk City Drug")
    await coordinator.async_log_cup()
    await coordinator.async_log_maintenance("filter")
    await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, init_integration)

    assert diagnostics["entry"]["unique_id"] == REDACTED
    assert diagnostics["entry"]["entry_id"] == REDACTED
    assert diagnostics["entry"]["title"] == REDACTED

    shot = diagnostics["store"]["shots"][0]
    assert shot["uid"] == REDACTED
    assert shot["beans"] == REDACTED
    assert isinstance(shot["when"], str)
    assert diagnostics["store"]["beans_options"] == [REDACTED]
    assert diagnostics["store"]["current_beans"] == REDACTED
    assert diagnostics["store"]["total_cups"] == 1

    assert diagnostics["counts"] == {"shots": 1, "beans": 1}
    assert diagnostics["stats"]["shots"] == 1
    assert diagnostics["stats"]["total_cups"] == 1
    assert diagnostics["stats"]["current_beans"] == REDACTED
    assert diagnostics["stats"]["maintenance"]["filter"]["cups_at_last"] == 1

    serialised = json.dumps(diagnostics, cls=JSONEncoder)
    assert "Redhawk City Drug" not in serialised


async def test_diagnostics_on_a_fresh_entry(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A fresh entry produces empty, serialisable diagnostics."""
    diagnostics = await async_get_config_entry_diagnostics(hass, init_integration)

    assert diagnostics["counts"] == {"shots": 0, "beans": 0}
    assert diagnostics["store"]["current_beans"] is None
    assert diagnostics["options"] == {}
    json.dumps(diagnostics, cls=JSONEncoder)
