"""Tests for the Coffee Tracker shot-log to-do entity."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from homeassistant.components.todo import TodoItem
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.coffee_tracker.todo import CoffeeTrackerShotLog

ENTITY_ID = "todo.coffee_machine_shot_log"


async def _get_items(hass: HomeAssistant) -> list[dict]:
    """Return the ledger rows through the public todo.get_items service."""
    response = await hass.services.async_call(
        "todo",
        "get_items",
        {},
        target={"entity_id": ENTITY_ID},
        blocking=True,
        return_response=True,
    )
    return response[ENTITY_ID]["items"]


async def _seed(hass: HomeAssistant, entry: MockConfigEntry) -> list[str]:
    """Import three shots and return their uids, oldest first."""
    coordinator = entry.runtime_data
    now = dt_util.now().replace(microsecond=0)
    await coordinator.async_import_shots(
        [
            {"when": now - timedelta(hours=3), "beans": "Old"},
            {"when": now - timedelta(hours=2), "beans": "Middle"},
            {"when": now - timedelta(hours=1), "beans": "Newest"},
        ],
        None,
    )
    await hass.async_block_till_done()
    return [shot.uid for shot in coordinator.data.shots]


async def test_items_are_newest_first(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """todo.get_items returns the ledger newest first with needs_action rows."""
    uids = await _seed(hass, init_integration)

    items = await _get_items(hass)

    assert [item["summary"] for item in items] == ["Newest", "Middle", "Old"]
    assert [item["uid"] for item in items] == list(reversed(uids))
    assert {item["status"] for item in items} == {"needs_action"}
    assert all(item.get("due") for item in items)


async def test_state_is_the_item_count(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The entity state counts the outstanding ledger rows."""
    await _seed(hass, init_integration)

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "3"


async def test_update_item_retags_a_shot(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Renaming an item retags the shot without widening the bean list."""
    uids = await _seed(hass, init_integration)
    coordinator = init_integration.runtime_data

    await hass.services.async_call(
        "todo",
        "update_item",
        {"entity_id": ENTITY_ID, "item": uids[0], "rename": "Retagged"},
        blocking=True,
    )

    assert coordinator.data.shots[0].beans == "Retagged"
    assert "Retagged" not in coordinator.data.beans_options
    assert coordinator.data.total_cups == 3


async def test_update_due_resorts_and_moves_what_undo_targets(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Re-timing a shot re-sorts the ledger, so undo follows the new order."""
    uids = await _seed(hass, init_integration)
    coordinator = init_integration.runtime_data
    future = dt_util.now().replace(microsecond=0) + timedelta(hours=1)

    await hass.services.async_call(
        "todo",
        "update_item",
        {
            "entity_id": ENTITY_ID,
            "item": uids[0],
            "due_datetime": future.isoformat(),
        },
        blocking=True,
    )

    assert coordinator.data.shots[-1].uid == uids[0]
    removed = await coordinator.async_undo_cup()
    assert removed is not None
    assert removed.uid == uids[0]


async def test_delete_item_keeps_the_total(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Deleting a ledger row is a retag/cleanup, not a correction of the total."""
    uids = await _seed(hass, init_integration)
    coordinator = init_integration.runtime_data
    before = hass.states.get("sensor.coffee_machine_cups_total")
    assert before is not None and before.state == "3"

    await hass.services.async_call(
        "todo",
        "remove_item",
        {"entity_id": ENTITY_ID, "item": [uids[0], uids[1]]},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert len(coordinator.data.shots) == 1
    assert coordinator.data.total_cups == 3
    after = hass.states.get("sensor.coffee_machine_cups_total")
    assert after is not None and after.state == "3"


async def test_add_item_is_not_supported(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Creating a ledger row would desync the total, so it is gated off."""
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "todo",
            "add_item",
            {"entity_id": ENTITY_ID, "item": "Sneaky shot"},
            blocking=True,
        )

    assert init_integration.runtime_data.data.total_cups == 0


async def test_date_only_due_is_rejected_by_the_service(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A bare date is refused: the entity only supports due datetimes."""
    uids = await _seed(hass, init_integration)

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "todo",
            "update_item",
            {"entity_id": ENTITY_ID, "item": uids[0], "due_date": "2026-08-01"},
            blocking=True,
        )


async def test_date_only_due_is_rejected_by_the_entity(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The entity guards the same class of input directly, not just via core."""
    uids = await _seed(hass, init_integration)
    entity = CoffeeTrackerShotLog(init_integration.runtime_data)

    with pytest.raises(ServiceValidationError):
        await entity.async_update_todo_item(
            TodoItem(uid=uids[0], summary="Old", due=date(2026, 8, 1))
        )


async def test_update_unknown_uid_is_rejected_by_the_entity(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A stale uid raises a translated error instead of silently passing."""
    await _seed(hass, init_integration)
    entity = CoffeeTrackerShotLog(init_integration.runtime_data)

    with pytest.raises(ServiceValidationError):
        await entity.async_update_todo_item(
            TodoItem(uid="stale", summary="Old", due=dt_util.now())
        )


@pytest.mark.parametrize(
    ("logged", "edited", "expected"),
    [
        # Logged abroad: the edit keeps the place, whatever zone it arrives in.
        (
            "2026-12-26T11:00:00+01:00",
            "2026-12-26T06:30:00-05:00",
            "2026-12-26T12:30:00+01:00",
        ),
        # Logged at home: a correction across a DST change follows the zone.
        (
            "2026-11-02T08:00:00-05:00",
            "2026-10-30T12:00:00+00:00",
            "2026-10-30T08:00:00-04:00",
        ),
    ],
)
async def test_edits_keep_the_place_a_shot_was_logged(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    logged: str,
    edited: str,
    expected: str,
) -> None:
    """Home Assistant hands edits over in its own zone; the shot keeps its own."""
    await hass.config.async_set_time_zone("America/New_York")
    coordinator = init_integration.runtime_data
    await coordinator.async_import_shots([{"when": logged, "beans": "House"}])
    await hass.async_block_till_done()
    uid = coordinator.data.shots[0].uid

    # The to-do dialog always sends the due time back, even for a plain rename.
    for due, stored in ((logged, logged), (edited, expected)):
        await hass.services.async_call(
            "todo",
            "update_item",
            {
                "entity_id": ENTITY_ID,
                "item": uid,
                "rename": "Retagged",
                "due_datetime": due,
            },
            blocking=True,
        )
        assert (await _get_items(hass))[0]["due"] == stored
