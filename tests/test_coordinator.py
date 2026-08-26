"""Tests for the Coffee Tracker coordinator."""

from __future__ import annotations

import logging
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.coffee_tracker.const import (
    DEFAULT_BEANS,
    EVENT_CUP_LOGGED,
    EVENT_CUP_UNDONE,
    EVENT_MAINTENANCE_LOGGED,
    EVENT_SHOTS_IMPORTED,
    STORAGE_KEY_FMT,
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
)


async def _setup(hass: HomeAssistant, entry: MockConfigEntry):
    """Add and set up an entry, returning its coordinator."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


async def test_log_cup_uses_current_selection(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """A logged cup takes the currently selected bean type."""
    coordinator = await _setup(hass, mock_config_entry)
    await coordinator.async_add_bean_type("Redhawk City Drug")

    events = async_capture_events(hass, EVENT_CUP_LOGGED)
    shot = await coordinator.async_log_cup()

    assert shot.beans == "Redhawk City Drug"
    assert coordinator.data.total_cups == 1
    assert coordinator.data.cups_today == 1
    assert len(events) == 1
    assert events[0].data["beans"] == "Redhawk City Drug"
    assert events[0].data["total_cups"] == 1
    assert events[0].data["entry_id"] == mock_config_entry.entry_id


async def test_log_cup_falls_back_to_default_beans(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """With nothing selected the shot is tagged with the default bean name."""
    coordinator = await _setup(hass, mock_config_entry)

    shot = await coordinator.async_log_cup()

    assert shot.beans == DEFAULT_BEANS
    # The fallback name is not added to the option list.
    assert coordinator.data.beans_options == ()


async def test_log_cup_override_adds_option_without_selecting(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """An explicit bean override widens the options but not the selection."""
    coordinator = await _setup(hass, mock_config_entry)
    await coordinator.async_add_bean_type("House Blend")

    await coordinator.async_log_cup("  Guest Roast  ")

    assert coordinator.data.beans_options == ("House Blend", "Guest Roast")
    assert coordinator.data.current_beans == "House Blend"
    assert coordinator.data.shots[-1].beans == "Guest Roast"


async def test_undo_removes_newest_across_bean_types(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Undo removes the newest shot by timestamp, whatever its bean type."""
    coordinator = await _setup(hass, mock_config_entry)
    now = dt_util.now()
    await coordinator.async_import_shots(
        [
            {"when": now - timedelta(hours=2), "beans": "Old"},
            {"when": now - timedelta(minutes=5), "beans": "Newest"},
            {"when": now - timedelta(hours=1), "beans": "Middle"},
        ],
        3,
    )

    events = async_capture_events(hass, EVENT_CUP_UNDONE)
    removed = await coordinator.async_undo_cup()

    assert removed is not None
    assert removed.beans == "Newest"
    assert coordinator.data.total_cups == 2
    assert [shot.beans for shot in coordinator.data.shots] == ["Old", "Middle"]
    assert len(events) == 1


async def test_undo_on_empty_ledger_is_a_noop(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Undo with nothing logged does nothing and fires no event."""
    coordinator = await _setup(hass, mock_config_entry)
    events = async_capture_events(hass, EVENT_CUP_UNDONE)

    assert await coordinator.async_undo_cup() is None
    assert coordinator.data.total_cups == 0
    assert events == []


async def test_undo_floors_total_at_zero(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Undo never drives the total below zero."""
    coordinator = await _setup(hass, mock_config_entry)
    await coordinator.async_log_cup()

    await coordinator.async_undo_cup()
    await coordinator.async_undo_cup()

    assert coordinator.data.total_cups == 0


async def test_undo_with_migrated_total_and_empty_ledger(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, seeded_store
) -> None:
    """A post-migration total still decrements when the ledger is empty."""
    seeded_store(mock_config_entry.entry_id, total_cups=13)
    coordinator = await _setup(hass, mock_config_entry)

    assert await coordinator.async_undo_cup() is None
    assert coordinator.data.total_cups == 12


async def test_log_maintenance_stamps_now_and_snapshot(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Logging maintenance stores the timestamp and the current total."""
    coordinator = await _setup(hass, mock_config_entry)
    for _ in range(3):
        await coordinator.async_log_cup()

    events = async_capture_events(hass, EVENT_MAINTENANCE_LOGGED)
    await coordinator.async_log_maintenance("filter")

    stat = coordinator.data.maintenance["filter"]
    assert stat.cups_at_last == 3
    assert stat.cups_since == 0
    assert stat.days_since == 0
    assert stat.last is not None
    assert len(events) == 1
    assert events[0].data["maintenance_type"] == "filter"


async def test_log_maintenance_rejects_unknown_type(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """An unknown maintenance type raises a translated validation error."""
    coordinator = await _setup(hass, mock_config_entry)

    with pytest.raises(ServiceValidationError):
        await coordinator.async_log_maintenance("polish")


async def test_set_maintenance_last_keeps_snapshot(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Correcting a maintenance date must not reset the cups counter."""
    coordinator = await _setup(hass, mock_config_entry)
    await coordinator.async_log_cup()
    await coordinator.async_log_maintenance("clean")
    await coordinator.async_log_cup()
    assert coordinator.data.maintenance["clean"].cups_since == 1

    corrected = dt_util.now() - timedelta(days=3)
    await coordinator.async_set_maintenance_last("clean", corrected)

    stat = coordinator.data.maintenance["clean"]
    assert stat.cups_at_last == 1
    assert stat.cups_since == 1
    assert stat.days_since == 3


async def test_set_maintenance_last_localises_naive_datetimes(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """A naive datetime is interpreted in the instance's local time zone."""
    coordinator = await _setup(hass, mock_config_entry)
    naive = dt_util.now().replace(tzinfo=None) - timedelta(days=1)

    await coordinator.async_set_maintenance_last("descale", naive)

    last = coordinator.data.maintenance["descale"].last
    assert last is not None
    assert last.tzinfo is not None
    assert last.replace(tzinfo=None) == naive


async def test_cups_since_and_days_since_clamp_at_zero(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, seeded_store
) -> None:
    """Both since-values clamp at zero even with an inconsistent snapshot."""
    seeded_store(
        mock_config_entry.entry_id,
        total_cups=2,
        maintenance={
            "filter": {
                "last": (dt_util.now() + timedelta(days=1)).isoformat(),
                "cups_at_last": 40,
            }
        },
    )
    coordinator = await _setup(hass, mock_config_entry)

    stat = coordinator.data.maintenance["filter"]
    assert stat.cups_since == 0
    assert stat.days_since == 0


async def test_days_since_uses_integer_day_division(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, seeded_store
) -> None:
    """Days since is a whole number of elapsed days, not a rounded one."""
    seeded_store(
        mock_config_entry.entry_id,
        maintenance={
            "descale": {
                "last": (dt_util.now() - timedelta(days=2, hours=23)).isoformat(),
                "cups_at_last": 0,
            }
        },
    )
    coordinator = await _setup(hass, mock_config_entry)

    assert coordinator.data.maintenance["descale"].days_since == 2


async def test_days_since_is_none_without_a_timestamp(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """A maintenance type that has never been logged reports no day count."""
    coordinator = await _setup(hass, mock_config_entry)

    assert coordinator.data.maintenance["filter"].days_since is None
    assert coordinator.data.maintenance["filter"].warning is False


async def test_threshold_warning_flips_on_cups(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """The cups threshold flips the warning attribute."""
    coordinator = await _setup(hass, mock_config_entry)
    hass.config_entries.async_update_entry(
        mock_config_entry, options={"filter_cups": 2}
    )
    await hass.async_block_till_done()

    await coordinator.async_log_cup()
    assert coordinator.data.maintenance["filter"].warning is False
    await coordinator.async_log_cup()
    assert coordinator.data.maintenance["filter"].warning is True
    assert coordinator.data.maintenance["filter"].threshold_cups == 2


async def test_threshold_warning_flips_on_days(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, seeded_store
) -> None:
    """The days threshold flips the warning attribute."""
    seeded_store(
        mock_config_entry.entry_id,
        maintenance={
            "clean": {
                "last": (dt_util.now() - timedelta(days=8)).isoformat(),
                "cups_at_last": 0,
            }
        },
    )
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(mock_config_entry, options={"clean_days": 7})
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    stat = mock_config_entry.runtime_data.data.maintenance["clean"]
    assert stat.threshold_days == 7
    assert stat.warning is True


async def test_options_update_mirrors_chart_tunables(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Chart tunables follow the options without reloading the entry."""
    coordinator = await _setup(hass, mock_config_entry)
    assert (coordinator.data.start_hour, coordinator.data.end_hour) == (0, 23)
    assert coordinator.data.calendar_months == 12

    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={"start_hour": 8, "end_hour": 19, "calendar_months": 6},
    )
    await hass.async_block_till_done()

    assert (coordinator.data.start_hour, coordinator.data.end_hour) == (8, 19)
    assert coordinator.data.calendar_months == 6
    assert mock_config_entry.runtime_data is coordinator


async def test_midnight_rollover(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, freezer
) -> None:
    """Today resets at local midnight; the week and month carry the shot."""
    freezer.move_to("2026-06-15T20:00:00+00:00")
    coordinator = await _setup(hass, mock_config_entry)
    await coordinator.async_log_cup()
    assert coordinator.data.cups_today == 1

    next_day = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1))
    freezer.move_to(next_day + timedelta(seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert coordinator.data.cups_today == 0
    assert coordinator.data.cups_this_week == 1
    assert coordinator.data.cups_this_month == 1


async def test_sunday_to_monday_rollover(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, freezer
) -> None:
    """The week starts on Monday, so a Sunday shot drops out overnight."""
    # 2026-06-14 is a Sunday; 13:00 local in the test time zone.
    freezer.move_to("2026-06-14T20:00:00+00:00")
    coordinator = await _setup(hass, mock_config_entry)
    assert dt_util.now().weekday() == 6
    await coordinator.async_log_cup()
    assert coordinator.data.cups_this_week == 1

    monday = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1))
    freezer.move_to(monday + timedelta(seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert dt_util.now().weekday() == 0
    assert coordinator.data.cups_this_week == 0
    assert coordinator.data.cups_this_month == 1


async def test_month_end_rollover(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, freezer
) -> None:
    """The month total resets on the first of the month."""
    # 2026-06-30 is the last day of June.
    freezer.move_to("2026-06-30T20:00:00+00:00")
    coordinator = await _setup(hass, mock_config_entry)
    await coordinator.async_log_cup()
    assert coordinator.data.cups_this_month == 1

    first = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1))
    freezer.move_to(first + timedelta(seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert dt_util.now().day == 1
    assert coordinator.data.cups_this_month == 0
    assert coordinator.data.total_cups == 1


async def test_days_since_flip_timer(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    seeded_store,
    freezer,
) -> None:
    """The days-since value flips at the anniversary time of day."""
    freezer.move_to("2026-06-15T20:00:00+00:00")
    last = dt_util.now() - timedelta(days=2, hours=1)
    seeded_store(
        mock_config_entry.entry_id,
        maintenance={"filter": {"last": last.isoformat(), "cups_at_last": 0}},
    )
    coordinator = await _setup(hass, mock_config_entry)
    assert coordinator.data.maintenance["filter"].days_since == 2

    freezer.move_to(last + timedelta(days=3, seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert coordinator.data.maintenance["filter"].days_since == 3


async def test_recompute_after_restart_from_store(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, seeded_store, freezer
) -> None:
    """Period sensors are recomputed from the ledger on load, never persisted."""
    freezer.move_to("2026-06-17T20:00:00+00:00")
    now = dt_util.now()
    seeded_store(
        mock_config_entry.entry_id,
        shots=[
            {
                "uid": "a" * 32,
                "when": (now - timedelta(hours=1)).isoformat(),
                "beans": "House",
            },
            {
                "uid": "b" * 32,
                "when": (now - timedelta(days=1)).isoformat(),
                "beans": "House",
            },
            {
                "uid": "c" * 32,
                "when": (now - timedelta(days=40)).isoformat(),
                "beans": "House",
            },
        ],
        beans_options=["House"],
        current_beans="House",
        total_cups=13,
    )
    coordinator = await _setup(hass, mock_config_entry)

    assert coordinator.data.total_cups == 13
    assert coordinator.data.cups_today == 1
    assert coordinator.data.cups_this_week == 2
    assert coordinator.data.cups_this_month == 2
    # Normalisation sorts the ledger ascending by timestamp.
    assert [shot.uid[0] for shot in coordinator.data.shots] == ["c", "b", "a"]


async def test_import_shots_is_idempotent(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Re-importing the same payload changes nothing and skips every row."""
    coordinator = await _setup(hass, mock_config_entry)
    payload = [
        {"when": "2026-08-19T15:17:54-04:00", "beans": "Redhawk City Drug"},
        {"when": "2026-08-20T09:02:00-04:00", "beans": " Redhawk City Drug "},
    ]

    first = await coordinator.async_import_shots(payload, None)
    assert (first.imported, first.skipped) == (2, 0)

    second = await coordinator.async_import_shots(payload, None)
    assert (second.imported, second.skipped) == (0, 2)
    assert len(coordinator.data.shots) == 2
    assert coordinator.data.total_cups == 2


async def test_import_shots_matches_on_the_utc_instant(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """The same instant written in another offset is still a duplicate."""
    coordinator = await _setup(hass, mock_config_entry)
    await coordinator.async_import_shots(
        [{"when": "2026-08-19T15:17:54-04:00", "beans": "House"}], None
    )

    result = await coordinator.async_import_shots(
        [{"when": "2026-08-19T19:17:54+00:00", "beans": "House"}], None
    )

    assert (result.imported, result.skipped) == (0, 1)


async def test_import_shots_sets_total_and_merges_beans(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """set_total wins over the ledger length and new beans are merged."""
    coordinator = await _setup(hass, mock_config_entry)
    await coordinator.async_add_bean_type("House")

    result = await coordinator.async_import_shots(
        [
            {"when": "2026-08-19T15:17:54-04:00", "beans": "House"},
            {"when": "2026-08-19T16:17:54-04:00", "beans": "Guest"},
        ],
        13,
    )

    assert result.total_cups == 13
    assert coordinator.data.total_cups == 13
    assert coordinator.data.beans_options == ("House", "Guest")
    # Merging options never re-points the selection.
    assert coordinator.data.current_beans == "House"


async def test_import_shots_fires_one_summary_event_only(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """An import fires exactly one summary event and no per-shot events."""
    coordinator = await _setup(hass, mock_config_entry)
    logged = async_capture_events(hass, EVENT_CUP_LOGGED)
    imported = async_capture_events(hass, EVENT_SHOTS_IMPORTED)

    await coordinator.async_import_shots(
        [
            {"when": "2026-08-19T15:17:54-04:00", "beans": "House"},
            {"when": "2026-08-19T16:17:54-04:00", "beans": "House"},
        ],
        None,
    )
    await hass.async_block_till_done()

    assert logged == []
    assert len(imported) == 1
    assert imported[0].data["imported"] == 2
    assert imported[0].data["skipped"] == 0
    assert imported[0].data["total_cups"] == 2


async def test_import_shots_keeps_the_larger_total(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, seeded_store
) -> None:
    """Without set_total the total never shrinks below the stored value."""
    seeded_store(mock_config_entry.entry_id, total_cups=13)
    coordinator = await _setup(hass, mock_config_entry)

    result = await coordinator.async_import_shots(
        [{"when": "2026-08-19T15:17:54-04:00", "beans": "House"}], None
    )

    assert result.total_cups == 13


async def test_add_bean_type_trims_dedupes_and_selects(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Bean names are trimmed, deduped on exact match and always selected."""
    coordinator = await _setup(hass, mock_config_entry)

    assert await coordinator.async_add_bean_type("  House Blend  ") is True
    assert await coordinator.async_add_bean_type("House Blend") is False
    assert await coordinator.async_add_bean_type("Guest Roast") is True

    assert coordinator.data.beans_options == ("House Blend", "Guest Roast")
    assert coordinator.data.current_beans == "Guest Roast"

    with pytest.raises(ServiceValidationError):
        await coordinator.async_add_bean_type("   ")


async def test_set_bean_options_repoints_the_selection(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Removing the selected bean type moves the selection to the first left."""
    coordinator = await _setup(hass, mock_config_entry)
    await coordinator.async_add_bean_type("House")
    await coordinator.async_add_bean_type("Guest")
    assert coordinator.data.current_beans == "Guest"

    await coordinator.async_set_bean_options([" House ", "House", "", "Third"])

    assert coordinator.data.beans_options == ("House", "Third")
    assert coordinator.data.current_beans == "House"

    await coordinator.async_set_bean_options([])
    assert coordinator.data.beans_options == ()
    assert coordinator.data.current_beans is None


async def test_select_beans_rejects_unknown_option(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Selecting a bean type that is not in the option list is rejected."""
    coordinator = await _setup(hass, mock_config_entry)
    await coordinator.async_add_bean_type("House")

    with pytest.raises(ServiceValidationError):
        await coordinator.async_select_beans("Nope")

    assert coordinator.data.current_beans == "House"


async def test_update_shot_retags_and_retimes(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Updating a shot retags or re-times it without touching the total."""
    coordinator = await _setup(hass, mock_config_entry)
    now = dt_util.now()
    await coordinator.async_import_shots(
        [
            {"when": now - timedelta(hours=2), "beans": "Old"},
            {"when": now - timedelta(hours=1), "beans": "New"},
        ],
        None,
    )
    oldest = coordinator.data.shots[0]

    await coordinator.async_update_shot(oldest.uid, summary="  Retagged  ")
    assert coordinator.data.shots[0].beans == "Retagged"
    # A retag is per shot: it does not widen the option list.
    assert "Retagged" not in coordinator.data.beans_options

    await coordinator.async_update_shot(oldest.uid, when=now)
    assert coordinator.data.shots[-1].uid == oldest.uid
    assert coordinator.data.total_cups == 2


async def test_update_shot_rejects_an_empty_summary(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """An empty retag is rejected rather than blanking the bean name."""
    coordinator = await _setup(hass, mock_config_entry)
    shot = await coordinator.async_log_cup("House")

    with pytest.raises(ServiceValidationError):
        await coordinator.async_update_shot(shot.uid, summary="   ")


async def test_update_shot_rejects_an_unknown_uid(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Updating a shot that does not exist raises rather than silently passing."""
    coordinator = await _setup(hass, mock_config_entry)

    with pytest.raises(ServiceValidationError):
        await coordinator.async_update_shot("nope", summary="House")


async def test_delete_shots_leaves_the_total_alone(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Deleting ledger rows is a documented divergence: the total is kept."""
    coordinator = await _setup(hass, mock_config_entry)
    await coordinator.async_log_cup("House")
    await coordinator.async_log_cup("House")
    uids = [shot.uid for shot in coordinator.data.shots]

    await coordinator.async_delete_shots(uids[:1])

    assert len(coordinator.data.shots) == 1
    assert coordinator.data.total_cups == 2


async def test_store_normalisation_of_hostile_contents(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, seeded_store
) -> None:
    """A hand-edited store is normalised on load rather than trusted."""
    seeded_store(
        mock_config_entry.entry_id,
        shots=[
            {"uid": "", "when": "not-a-date", "beans": "Broken"},
            {"uid": "keep", "when": "2026-08-19T15:17:54-04:00", "beans": "  "},
        ],
        beans_options=["  House  ", "House", ""],
        total_cups=-5,
        maintenance={"filter": {"last": "nope", "cups_at_last": "4"}},
        current_beans="   ",
    )
    coordinator = await _setup(hass, mock_config_entry)

    assert len(coordinator.data.shots) == 1
    assert coordinator.data.shots[0].beans == DEFAULT_BEANS
    assert coordinator.data.beans_options == ("House",)
    assert coordinator.data.total_cups == 0
    assert coordinator.data.current_beans is None
    assert coordinator.data.maintenance["filter"].last is None
    assert coordinator.data.maintenance["filter"].cups_at_last == 4


async def test_store_payload_is_json_serialisable(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """The persisted payload keeps timestamps as ISO strings."""
    coordinator = await _setup(hass, mock_config_entry)
    await coordinator.async_log_cup("House")
    await coordinator.async_log_maintenance("filter")

    payload = coordinator.store_data

    assert isinstance(payload["shots"][0]["when"], str)
    assert isinstance(payload["maintenance"]["filter"]["last"], str)
    assert payload["maintenance"]["clean"]["last"] is None
    assert payload["total_cups"] == 1


async def test_newer_storage_version_fails_loudly(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    hass_storage: dict,
    caplog,
) -> None:
    """A store written by a newer release must not be silently truncated."""
    caplog.set_level(logging.ERROR)
    key = STORAGE_KEY_FMT.format(entry_id=mock_config_entry.entry_id)
    hass_storage[key] = {
        "version": STORAGE_VERSION + 1,
        "minor_version": 1,
        "key": key,
        "data": {"shots": [], "total_cups": 41},
    }
    mock_config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    assert "newer version of Coffee Tracker" in caplog.text


async def test_newer_storage_minor_version_fails_loudly(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    hass_storage: dict,
    caplog,
) -> None:
    """A too-new *minor* version is refused by the migration hook itself.

    Home Assistant only pre-empts a too-new **major** version; a newer minor
    version reaches ``_async_migrate_func``, which must refuse it just as
    loudly rather than migrating (and truncating) the ledger.
    """
    caplog.set_level(logging.ERROR)
    key = STORAGE_KEY_FMT.format(entry_id=mock_config_entry.entry_id)
    hass_storage[key] = {
        "version": STORAGE_VERSION,
        "minor_version": STORAGE_MINOR_VERSION + 1,
        "key": key,
        "data": {"shots": [], "total_cups": 41},
    }
    mock_config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    assert "newer version of Coffee Tracker" in caplog.text
    # The too-new payload must still be on disk, untouched.
    assert hass_storage[key]["data"]["total_cups"] == 41
