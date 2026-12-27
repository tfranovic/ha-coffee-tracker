"""Tests for the Coffee Tracker services."""

from __future__ import annotations

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
)

from custom_components.coffee_tracker.const import (
    DOMAIN,
    EVENT_CUP_LOGGED,
    SERVICE_ADD_BEAN_TYPE,
    SERVICE_IMPORT_SHOTS,
    SERVICE_LOG_CUP,
    SERVICE_LOG_MAINTENANCE,
    SERVICE_UNDO_CUP,
    SERVICES,
)


async def test_all_services_are_registered(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """All five services exist once the integration is set up."""
    for service in SERVICES:
        assert hass.services.has_service(DOMAIN, service)


async def test_log_cup_resolves_by_config_entry_id(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A call targeting a config entry id reaches that coordinator."""
    await hass.services.async_call(
        DOMAIN,
        SERVICE_LOG_CUP,
        {"config_entry_id": init_integration.entry_id, "beans": "House"},
        blocking=True,
    )

    coordinator = init_integration.runtime_data
    assert coordinator.data.total_cups == 1
    assert coordinator.data.shots[-1].beans == "House"


async def test_services_resolve_by_device_id(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A call targeting the machine's device reaches its coordinator."""
    device = dr.async_get(hass).async_get_device(
        identifiers={(DOMAIN, init_integration.entry_id)}
    )
    assert device is not None

    await hass.services.async_call(
        DOMAIN, SERVICE_LOG_CUP, {"device_id": device.id}, blocking=True
    )

    assert init_integration.runtime_data.data.total_cups == 1


async def test_services_fall_back_to_the_single_entry(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """With one machine configured no target is required."""
    await hass.services.async_call(DOMAIN, SERVICE_LOG_CUP, {}, blocking=True)
    await hass.services.async_call(DOMAIN, SERVICE_UNDO_CUP, {}, blocking=True)

    assert init_integration.runtime_data.data.total_cups == 0


async def test_multiple_entries_require_a_target(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    second_config_entry: MockConfigEntry,
) -> None:
    """With two machines an untargeted call is a validation error."""
    second_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(second_config_entry.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, SERVICE_LOG_CUP, {}, blocking=True)

    await hass.services.async_call(
        DOMAIN,
        SERVICE_LOG_CUP,
        {"config_entry_id": second_config_entry.entry_id},
        blocking=True,
    )
    assert second_config_entry.runtime_data.data.total_cups == 1
    assert init_integration.runtime_data.data.total_cups == 0


async def test_unknown_entry_is_rejected(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """An unknown config entry id raises rather than falling back."""
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_LOG_CUP,
            {"config_entry_id": "does-not-exist"},
            blocking=True,
        )


async def test_unknown_device_is_rejected(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """An unknown device id raises rather than falling back."""
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_LOG_CUP,
            {"device_id": "does-not-exist"},
            blocking=True,
        )


async def test_no_loaded_entries_is_rejected(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """With every entry unloaded an untargeted call is a validation error."""
    assert await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, SERVICE_LOG_CUP, {}, blocking=True)


async def test_log_maintenance_service(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """log_maintenance stamps the chosen maintenance type."""
    await hass.services.async_call(
        DOMAIN,
        SERVICE_LOG_MAINTENANCE,
        {"maintenance_type": "descale"},
        blocking=True,
    )

    stat = init_integration.runtime_data.data.maintenance["descale"]
    assert stat.last is not None
    assert stat.days_since == 0


async def test_log_maintenance_rejects_unknown_type_in_schema(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The service schema itself refuses an unknown maintenance type."""
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_LOG_MAINTENANCE,
            {"maintenance_type": "polish"},
            blocking=True,
        )


async def test_add_bean_type_service_trims_dedupes_and_selects(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """add_bean_type trims, dedupes and selects the new bean type."""
    coordinator = init_integration.runtime_data

    await hass.services.async_call(
        DOMAIN, SERVICE_ADD_BEAN_TYPE, {"name": "  House Blend  "}, blocking=True
    )
    await hass.services.async_call(
        DOMAIN, SERVICE_ADD_BEAN_TYPE, {"name": "House Blend"}, blocking=True
    )

    assert coordinator.data.beans_options == ("House Blend",)
    assert coordinator.data.current_beans == "House Blend"


async def test_import_shots_service_returns_a_summary(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """import_shots returns the imported/skipped/total summary."""
    payload = {
        "shots": [
            {"when": "2026-08-19T15:17:54-04:00", "beans": "House"},
            {"when": "2026-08-20T09:02:00-04:00", "beans": "House"},
        ],
        "set_total": 13,
    }

    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_IMPORT_SHOTS,
        payload,
        blocking=True,
        return_response=True,
    )

    assert response == {"imported": 2, "skipped": 0, "total_cups": 13}

    again = await hass.services.async_call(
        DOMAIN,
        SERVICE_IMPORT_SHOTS,
        payload,
        blocking=True,
        return_response=True,
    )
    assert again == {"imported": 0, "skipped": 2, "total_cups": 13}


async def test_import_shots_service_without_response(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """import_shots is callable without asking for a response."""
    await hass.services.async_call(
        DOMAIN,
        SERVICE_IMPORT_SHOTS,
        {"shots": [{"when": "2026-08-19T15:17:54-04:00", "beans": "House"}]},
        blocking=True,
    )

    assert init_integration.runtime_data.data.total_cups == 1


async def test_log_cup_keeps_the_local_time_of_the_given_zone(
    hass: HomeAssistant, init_integration: MockConfigEntry, freezer
) -> None:
    """A cup pulled at 11:00 in Zagreb is stored and reloaded as 11:00+01:00."""
    await hass.config.async_set_time_zone("America/New_York")
    freezer.move_to("2026-12-26T10:00:00+00:00")
    events = async_capture_events(hass, EVENT_CUP_LOGGED)

    await hass.services.async_call(
        DOMAIN, SERVICE_LOG_CUP, {"time_zone": "Europe/Zagreb"}, blocking=True
    )
    await hass.services.async_call(DOMAIN, SERVICE_LOG_CUP, {}, blocking=True)
    await hass.async_block_till_done()

    expected = {"2026-12-26T11:00:00+01:00", "2026-12-26T05:00:00-05:00"}
    assert {event.data["when"] for event in events} == expected

    assert await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done()
    shots = init_integration.runtime_data.data.shots
    assert {shot.when.isoformat() for shot in shots} == expected


async def test_log_cup_rejects_an_unknown_time_zone(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A misspelt zone is an error rather than a silently misplaced cup."""
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, SERVICE_LOG_CUP, {"time_zone": "Europe/Nowhere"}, blocking=True
        )
    assert init_integration.runtime_data.data.total_cups == 0
