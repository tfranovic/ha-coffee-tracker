"""Tests for the Coffee Tracker buttons."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

BUTTONS = (
    "button.coffee_machine_log_cup",
    "button.coffee_machine_undo_cup",
    "button.coffee_machine_log_filter_change",
    "button.coffee_machine_log_clean",
    "button.coffee_machine_log_descale",
)


async def _press(hass: HomeAssistant, entity_id: str) -> None:
    """Press a button entity."""
    await hass.services.async_call(
        "button", "press", {"entity_id": entity_id}, blocking=True
    )


async def test_all_buttons_exist(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """All five buttons are created."""
    for entity_id in BUTTONS:
        assert hass.states.get(entity_id) is not None, entity_id


async def test_log_and_undo_buttons(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The log and undo buttons drive the ledger through the coordinator."""
    coordinator = init_integration.runtime_data

    await _press(hass, "button.coffee_machine_log_cup")
    assert coordinator.data.total_cups == 1
    assert len(coordinator.data.shots) == 1

    await _press(hass, "button.coffee_machine_undo_cup")
    assert coordinator.data.total_cups == 0
    assert coordinator.data.shots == ()

    # Undo on an empty ledger stays a no-op rather than going negative.
    await _press(hass, "button.coffee_machine_undo_cup")
    assert coordinator.data.total_cups == 0


@pytest.mark.parametrize(
    ("entity_id", "maintenance_type"),
    [
        ("button.coffee_machine_log_filter_change", "filter"),
        ("button.coffee_machine_log_clean", "clean"),
        ("button.coffee_machine_log_descale", "descale"),
    ],
)
async def test_maintenance_buttons(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_id: str,
    maintenance_type: str,
) -> None:
    """Each maintenance button stamps its own maintenance type."""
    coordinator = init_integration.runtime_data
    await _press(hass, "button.coffee_machine_log_cup")

    await _press(hass, entity_id)

    stat = coordinator.data.maintenance[maintenance_type]
    assert stat.last is not None
    assert stat.cups_at_last == 1
    assert stat.cups_since == 0
