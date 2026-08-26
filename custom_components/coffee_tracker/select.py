"""Select platform for the Coffee Tracker integration."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import CoffeeTrackerConfigEntry, CoffeeTrackerCoordinator
from .entity import CoffeeTrackerEntity

SELECT_KEY = "beans"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoffeeTrackerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Coffee Tracker beans selector."""
    async_add_entities([CoffeeTrackerBeansSelect(entry.runtime_data)])


class CoffeeTrackerBeansSelect(CoffeeTrackerEntity, SelectEntity):
    """The currently selected bean type."""

    _attr_icon = "mdi:seed"

    def __init__(self, coordinator: CoffeeTrackerCoordinator) -> None:
        """Initialise the beans selector."""
        super().__init__(coordinator, SELECT_KEY)

    @property
    def options(self) -> list[str]:
        """Return the known bean types. An empty list is legal."""
        return list(self.stats.beans_options)

    @property
    def current_option(self) -> str | None:
        """Return the selected bean type, or None until one is added."""
        return self.stats.current_beans

    async def async_select_option(self, option: str) -> None:
        """Select a bean type."""
        await self.coordinator.async_select_beans(option)
