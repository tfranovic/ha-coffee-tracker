"""Tests for the Coffee Tracker sensors."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.components.sensor import SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.coffee_tracker.const import DOMAIN

CUPS_SENSORS = (
    "sensor.coffee_machine_cups_total",
    "sensor.coffee_machine_cups_today",
    "sensor.coffee_machine_cups_this_week",
    "sensor.coffee_machine_cups_this_month",
)

SINCE_SENSORS = (
    "sensor.coffee_machine_cups_since_filter_change",
    "sensor.coffee_machine_cups_since_clean",
    "sensor.coffee_machine_cups_since_descale",
    "sensor.coffee_machine_days_since_filter_change",
    "sensor.coffee_machine_days_since_clean",
    "sensor.coffee_machine_days_since_descale",
)


async def test_entity_inventory(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A fresh entry produces the documented entity inventory."""
    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, init_integration.entry_id)
    by_domain: dict[str, int] = {}
    for entry in entries:
        by_domain[entry.domain] = by_domain.get(entry.domain, 0) + 1

    assert by_domain == {
        "sensor": 10,
        "select": 1,
        "button": 5,
        "datetime": 3,
        "todo": 1,
    }
    assert len(entries) == 20

    # Every entity hangs off the single device for the entry.
    device_ids = {entry.device_id for entry in entries}
    assert len(device_ids) == 1
    assert None not in device_ids


async def test_cups_sensors_track_the_ledger(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The four cup sensors are total_increasing and read in cups."""
    coordinator = init_integration.runtime_data
    await coordinator.async_log_cup()
    await hass.async_block_till_done()

    for entity_id in CUPS_SENSORS:
        state = hass.states.get(entity_id)
        assert state is not None, entity_id
        assert state.state == "1", entity_id
        assert state.attributes["unit_of_measurement"] == "cups"
        assert state.attributes["state_class"] == SensorStateClass.TOTAL_INCREASING


async def test_since_sensors_have_no_state_class(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Since-sensors reset, so they must stay out of long-term statistics."""
    for entity_id in SINCE_SENSORS:
        state = hass.states.get(entity_id)
        assert state is not None, entity_id
        assert "state_class" not in state.attributes, entity_id


async def test_days_since_is_unknown_without_a_timestamp(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A maintenance type that was never logged reports unknown, not zero."""
    state = hass.states.get("sensor.coffee_machine_days_since_clean")
    assert state is not None
    assert state.state == "unknown"
    assert state.attributes["unit_of_measurement"] == "days"


async def test_since_sensors_expose_thresholds_and_warning(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Threshold and warning attributes follow the options."""
    coordinator = init_integration.runtime_data
    hass.config_entries.async_update_entry(
        init_integration, options={"filter_cups": 1, "filter_days": 30}
    )
    await hass.async_block_till_done()

    cups = hass.states.get("sensor.coffee_machine_cups_since_filter_change")
    days = hass.states.get("sensor.coffee_machine_days_since_filter_change")
    assert cups is not None and days is not None
    assert cups.attributes["threshold_cups"] == 1
    assert cups.attributes["warning"] is False
    assert days.attributes["threshold_days"] == 30

    await coordinator.async_log_cup()
    await hass.async_block_till_done()

    cups = hass.states.get("sensor.coffee_machine_cups_since_filter_change")
    assert cups is not None
    assert cups.state == "1"
    assert cups.attributes["warning"] is True


async def test_cups_total_mirrors_the_chart_tunables(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The bundled frontend reads its chart window off the total sensor."""
    state = hass.states.get("sensor.coffee_machine_cups_total")
    assert state is not None
    assert state.attributes["chart_start_hour"] == 0
    assert state.attributes["chart_end_hour"] == 23
    assert state.attributes["calendar_months"] == 12

    hass.config_entries.async_update_entry(
        init_integration,
        options={"start_hour": 8, "end_hour": 19, "calendar_months": 6},
    )
    await hass.async_block_till_done()

    state = hass.states.get("sensor.coffee_machine_cups_total")
    assert state is not None
    assert state.attributes["chart_start_hour"] == 8
    assert state.attributes["chart_end_hour"] == 19
    assert state.attributes["calendar_months"] == 6


async def test_display_precision_and_unique_ids(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Sensors round to whole cups and carry stable unique ids."""
    registry = er.async_get(hass)
    entry = registry.async_get("sensor.coffee_machine_cups_total")
    assert entry is not None
    assert entry.unique_id == f"{init_integration.entry_id}_cups_total"
    assert entry.options["sensor"]["suggested_display_precision"] == 0
    assert entry.platform == DOMAIN
    assert entry.translation_key == "cups_total"


async def test_days_since_counts_whole_days(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The days-since sensor exposes the coordinator's integer day count."""
    coordinator = init_integration.runtime_data
    await coordinator.async_set_maintenance_last(
        "descale", dt_util.now() - timedelta(days=5, hours=6)
    )
    await hass.async_block_till_done()

    state = hass.states.get("sensor.coffee_machine_days_since_descale")
    assert state is not None
    assert state.state == "5"
