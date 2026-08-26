"""Tests for the Coffee Tracker beans selector."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

ENTITY_ID = "select.coffee_machine_beans"


async def test_empty_option_list_is_unknown(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Before any bean type is added the selector has no value."""
    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "unknown"
    assert state.attributes["options"] == []


async def test_options_and_selection_follow_the_coordinator(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Adding bean types populates the selector and selects the newest."""
    coordinator = init_integration.runtime_data
    await coordinator.async_add_bean_type("House")
    await coordinator.async_add_bean_type("Guest")
    await hass.async_block_till_done()

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.attributes["options"] == ["House", "Guest"]
    assert state.state == "Guest"


async def test_select_option_service(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Selecting an option writes through to the coordinator."""
    coordinator = init_integration.runtime_data
    await coordinator.async_add_bean_type("House")
    await coordinator.async_add_bean_type("Guest")
    await hass.async_block_till_done()

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": ENTITY_ID, "option": "House"},
        blocking=True,
    )

    assert coordinator.data.current_beans == "House"
    assert hass.states.get(ENTITY_ID).state == "House"


async def test_invalid_option_is_rejected(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """An option outside the list never reaches the coordinator."""
    coordinator = init_integration.runtime_data
    await coordinator.async_add_bean_type("House")
    await hass.async_block_till_done()

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": ENTITY_ID, "option": "Nope"},
            blocking=True,
        )

    assert coordinator.data.current_beans == "House"
