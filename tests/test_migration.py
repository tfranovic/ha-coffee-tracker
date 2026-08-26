"""Tests for the one-shot import of the bespoke coffee tracker setup."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.coffee_tracker.const import (
    CONF_IMPORT_LEGACY,
    DOMAIN,
    LEGACY_TODO,
)

LEGACY_ITEMS = [
    {
        "uid": "1",
        "summary": "Redhawk City Drug",
        "due": "2026-08-19T15:17:54-04:00",
        "status": "needs_action",
    },
    {
        "uid": "2",
        "summary": "Redhawk City Drug",
        "due": "2026-08-20T09:02:00-04:00",
        "status": "needs_action",
    },
    {
        "uid": "3",
        "summary": "Old Roast",
        "due": "2026-08-20T17:41:00-04:00",
        "status": "needs_action",
    },
]


def _register_fake_todo(hass: HomeAssistant, items: list[dict[str, Any]]) -> None:
    """Stand in for the Local To-do integration's get_items service."""

    async def _get_items(call: ServiceCall) -> dict[str, Any]:
        return {LEGACY_TODO: {"items": items}}

    hass.services.async_register(
        "todo",
        "get_items",
        _get_items,
        supports_response=SupportsResponse.ONLY,
    )


def _seed_legacy_states(hass: HomeAssistant, *, full: bool = True) -> None:
    """Publish the bespoke helper states the import reads."""
    hass.states.async_set("counter.coffee_log_cup", "13")
    hass.states.async_set(LEGACY_TODO, "3")
    hass.states.async_set(
        "input_select.coffee_current_beans",
        "Redhawk City Drug",
        {"options": ["Redhawk City Drug", "Old Roast"]},
    )
    if not full:
        return
    hass.states.async_set(
        "input_datetime.coffee_last_filter_change", "2026-08-20 12:00:00"
    )
    hass.states.async_set("input_datetime.coffee_last_clean", "2026-08-18 08:30:00")
    hass.states.async_set("input_datetime.coffee_last_descale", "2026-07-01 19:00:00")
    hass.states.async_set("input_number.coffee_cups_at_last_filter_change", "6.0")
    hass.states.async_set("input_number.coffee_cups_at_last_clean", "6.0")
    hass.states.async_set("input_number.coffee_cups_at_last_descale", "0.0")


def _legacy_entry() -> MockConfigEntry:
    """Return a config entry that asks for the one-shot import."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Coffee Machine",
        unique_id="coffee_machine",
        data={CONF_NAME: "Coffee Machine", CONF_IMPORT_LEGACY: True},
    )


async def _setup(hass: HomeAssistant, entry: MockConfigEntry):
    """Add and set up an entry, returning its coordinator."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


async def test_full_legacy_import(hass: HomeAssistant) -> None:
    """A complete bespoke setup lands in the Store as documented."""
    _seed_legacy_states(hass)
    _register_fake_todo(hass, LEGACY_ITEMS)
    entry = _legacy_entry()

    coordinator = await _setup(hass, entry)
    stats = coordinator.data

    # The counter is authoritative for the total, not the ledger length.
    assert stats.total_cups == 13
    assert len(stats.shots) == 3
    assert [shot.beans for shot in stats.shots] == [
        "Redhawk City Drug",
        "Redhawk City Drug",
        "Old Roast",
    ]
    assert stats.shots[0].when == dt_util.parse_datetime("2026-08-19T15:17:54-04:00")

    assert stats.beans_options == ("Redhawk City Drug", "Old Roast")
    assert stats.current_beans == "Redhawk City Drug"

    assert stats.maintenance["filter"].cups_at_last == 6
    assert stats.maintenance["filter"].last == dt_util.parse_datetime(
        "2026-08-20 12:00:00"
    ).replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    assert stats.maintenance["clean"].cups_at_last == 6
    assert stats.maintenance["descale"].cups_at_last == 0
    assert stats.maintenance["descale"].last is not None

    # cups_since is derived from the imported total and snapshot.
    assert stats.maintenance["filter"].cups_since == 7


async def test_import_flag_is_cleared_and_never_repeats(
    hass: HomeAssistant,
) -> None:
    """The import runs once; a reload with fresh legacy state changes nothing."""
    _seed_legacy_states(hass)
    _register_fake_todo(hass, LEGACY_ITEMS)
    entry = _legacy_entry()

    coordinator = await _setup(hass, entry)
    assert entry.data == {CONF_NAME: "Coffee Machine"}
    assert CONF_IMPORT_LEGACY not in entry.data
    assert coordinator.data.total_cups == 13

    hass.states.async_set("counter.coffee_log_cup", "99")
    _register_fake_todo(
        hass,
        [
            *LEGACY_ITEMS,
            {
                "uid": "4",
                "summary": "Newer",
                "due": "2026-08-21T08:00:00-04:00",
                "status": "needs_action",
            },
        ],
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    stats = entry.runtime_data.data
    assert stats.total_cups == 13
    assert len(stats.shots) == 3


async def test_partial_legacy_state_still_succeeds(hass: HomeAssistant, caplog) -> None:
    """Missing sources are logged and skipped; setup never aborts."""
    caplog.set_level(logging.WARNING)
    _seed_legacy_states(hass, full=False)
    _register_fake_todo(hass, LEGACY_ITEMS)
    entry = _legacy_entry()

    coordinator = await _setup(hass, entry)
    stats = coordinator.data

    assert stats.total_cups == 13
    assert len(stats.shots) == 3
    assert stats.maintenance["filter"].last is None
    assert stats.maintenance["filter"].cups_at_last == 0
    assert "missing or unavailable" in caplog.text
    assert "input_number.coffee_cups_at_last_filter_change" in caplog.text


async def test_missing_legacy_todo_list_is_skipped(hass: HomeAssistant, caplog) -> None:
    """A missing shot ledger still imports the counter and the bean list."""
    caplog.set_level(logging.WARNING)
    hass.states.async_set("counter.coffee_log_cup", "13")
    hass.states.async_set(
        "input_select.coffee_current_beans",
        "Redhawk City Drug",
        {"options": ["Redhawk City Drug"]},
    )
    entry = _legacy_entry()

    coordinator = await _setup(hass, entry)

    assert coordinator.data.total_cups == 13
    assert coordinator.data.shots == ()
    assert LEGACY_TODO in caplog.text


async def test_unavailable_legacy_entity_is_skipped(
    hass: HomeAssistant, caplog
) -> None:
    """An unavailable source is treated exactly like a missing one."""
    caplog.set_level(logging.WARNING)
    _seed_legacy_states(hass)
    hass.states.async_set("counter.coffee_log_cup", "unavailable")
    _register_fake_todo(hass, LEGACY_ITEMS)
    entry = _legacy_entry()

    coordinator = await _setup(hass, entry)

    # Without the counter the ledger length becomes the total.
    assert coordinator.data.total_cups == 3
    assert "counter.coffee_log_cup" in caplog.text


async def test_double_import_is_a_noop(hass: HomeAssistant) -> None:
    """Re-importing the same payload skips every row and changes nothing."""
    _seed_legacy_states(hass)
    _register_fake_todo(hass, LEGACY_ITEMS)
    entry = _legacy_entry()
    coordinator = await _setup(hass, entry)

    before = coordinator.store_data
    payload = [{"when": item["due"], "beans": item["summary"]} for item in LEGACY_ITEMS]

    result = await coordinator.async_import_shots(payload, 13)

    assert result.imported == 0
    assert result.skipped == len(payload)
    assert result.total_cups == 13
    assert coordinator.store_data == before
