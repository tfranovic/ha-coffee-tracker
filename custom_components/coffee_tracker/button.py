"""Button platform for the Coffee Tracker integration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MAINTENANCE_SLUGS, MAINTENANCE_TYPES
from .coordinator import CoffeeTrackerConfigEntry, CoffeeTrackerCoordinator
from .entity import CoffeeTrackerEntity

_MAINTENANCE_ICONS = {
    "filter": "mdi:air-filter",
    "clean": "mdi:spray-bottle",
    "descale": "mdi:water-remove",
}


@dataclass(frozen=True, kw_only=True)
class CoffeeTrackerButtonEntityDescription(ButtonEntityDescription):
    """Describes a Coffee Tracker button."""

    press_fn: Callable[[CoffeeTrackerCoordinator], Awaitable[object]]


def _maintenance_buttons() -> tuple[CoffeeTrackerButtonEntityDescription, ...]:
    """Build one log button per maintenance type."""
    return tuple(
        CoffeeTrackerButtonEntityDescription(
            key=f"log_{MAINTENANCE_SLUGS[maintenance_type]}",
            translation_key=f"log_{MAINTENANCE_SLUGS[maintenance_type]}",
            icon=_MAINTENANCE_ICONS[maintenance_type],
            press_fn=(
                lambda coordinator, t=maintenance_type: (
                    coordinator.async_log_maintenance(t)
                )
            ),
        )
        for maintenance_type in MAINTENANCE_TYPES
    )


BUTTONS: tuple[CoffeeTrackerButtonEntityDescription, ...] = (
    CoffeeTrackerButtonEntityDescription(
        key="log_cup",
        translation_key="log_cup",
        icon="mdi:coffee-to-go",
        press_fn=lambda coordinator: coordinator.async_log_cup(),
    ),
    CoffeeTrackerButtonEntityDescription(
        key="undo_cup",
        translation_key="undo_cup",
        icon="mdi:undo-variant",
        press_fn=lambda coordinator: coordinator.async_undo_cup(),
    ),
    *_maintenance_buttons(),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoffeeTrackerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Coffee Tracker buttons."""
    coordinator = entry.runtime_data
    async_add_entities(
        CoffeeTrackerButton(coordinator, description) for description in BUTTONS
    )


class CoffeeTrackerButton(CoffeeTrackerEntity, ButtonEntity):
    """A button delegating one coordinator mutation."""

    entity_description: CoffeeTrackerButtonEntityDescription

    def __init__(
        self,
        coordinator: CoffeeTrackerCoordinator,
        description: CoffeeTrackerButtonEntityDescription,
    ) -> None:
        """Initialise the button from its description."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        """Run the button's coordinator mutation."""
        await self.entity_description.press_fn(self.coordinator)
