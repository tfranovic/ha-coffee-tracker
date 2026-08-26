"""Tests for the Coffee Tracker maintenance datetimes."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

ENTITIES = (
    "datetime.coffee_machine_last_filter_change",
    "datetime.coffee_machine_last_clean",
    "datetime.coffee_machine_last_descale",
)


async def test_all_datetimes_exist_and_start_unknown(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The three maintenance datetimes start empty."""
    for entity_id in ENTITIES:
        state = hass.states.get(entity_id)
        assert state is not None, entity_id
        assert state.state == "unknown", entity_id


async def test_set_value_round_trip(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Setting a value writes through and reads back as the same instant."""
    coordinator = init_integration.runtime_data
    target = (dt_util.now() - timedelta(days=2)).replace(microsecond=0)

    await hass.services.async_call(
        "datetime",
        "set_value",
        {
            "entity_id": "datetime.coffee_machine_last_filter_change",
            "datetime": target.isoformat(),
        },
        blocking=True,
    )

    stored = coordinator.data.maintenance["filter"].last
    assert stored is not None
    assert stored == target
    assert coordinator.data.maintenance["filter"].days_since == 2


async def test_set_value_keeps_the_cups_snapshot(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Correcting a date must not reset the cups-since counter."""
    coordinator = init_integration.runtime_data
    await coordinator.async_log_cup()
    await coordinator.async_log_maintenance("clean")
    await coordinator.async_log_cup()
    await hass.async_block_till_done()
    assert coordinator.data.maintenance["clean"].cups_since == 1

    await hass.services.async_call(
        "datetime",
        "set_value",
        {
            "entity_id": "datetime.coffee_machine_last_clean",
            "datetime": (dt_util.now() - timedelta(days=9)).isoformat(),
        },
        blocking=True,
    )

    stat = coordinator.data.maintenance["clean"]
    assert stat.cups_at_last == 1
    assert stat.cups_since == 1
    assert stat.days_since == 9


async def test_naive_datetime_is_localised(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A naive value is interpreted in the instance's local time zone."""
    coordinator = init_integration.runtime_data
    naive = (dt_util.now() - timedelta(hours=3)).replace(tzinfo=None, microsecond=0)

    await coordinator.async_set_maintenance_last("descale", naive)
    await hass.async_block_till_done()

    stored = coordinator.data.maintenance["descale"].last
    assert isinstance(stored, datetime)
    assert stored.tzinfo is not None
    assert stored == naive.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
