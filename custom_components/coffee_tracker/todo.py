"""Todo platform for the Coffee Tracker integration.

The shot ledger is exposed as a to-do list so the native to-do UI can retag and
clean up shots. ``CREATE_TODO_ITEM`` is deliberately **not** supported: adding a
ledger row without incrementing the total would desync the two, and
``log_cup`` / ``import_shots`` are the supported ways in.
"""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import CoffeeTrackerConfigEntry, CoffeeTrackerCoordinator
from .entity import CoffeeTrackerEntity

TODO_KEY = "shot_log"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoffeeTrackerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Coffee Tracker shot log."""
    async_add_entities([CoffeeTrackerShotLog(entry.runtime_data)])


class CoffeeTrackerShotLog(CoffeeTrackerEntity, TodoListEntity):
    """The shot ledger as a to-do list."""

    _attr_icon = "mdi:format-list-bulleted"
    _attr_supported_features = (
        TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
        | TodoListEntityFeature.SET_DUE_DATETIME_ON_ITEM
    )

    def __init__(self, coordinator: CoffeeTrackerCoordinator) -> None:
        """Initialise the shot log."""
        super().__init__(coordinator, TODO_KEY)

    @property
    def todo_items(self) -> list[TodoItem]:
        """Return the ledger newest first."""
        return [
            TodoItem(
                uid=shot.uid,
                summary=shot.beans,
                due=shot.when,
                status=TodoItemStatus.NEEDS_ACTION,
            )
            for shot in reversed(self.stats.shots)
        ]

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Retag and/or re-time a shot."""
        due = item.due
        if due is not None and not isinstance(due, datetime):
            # A bare date would silently move the shot to midnight.
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="due_must_be_datetime"
            )
        await self.coordinator.async_update_shot(
            str(item.uid), summary=item.summary, when=due
        )

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        """Delete shots. ``total_cups`` is deliberately left unchanged."""
        await self.coordinator.async_delete_shots(uids)
