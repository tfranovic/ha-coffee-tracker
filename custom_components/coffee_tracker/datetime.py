"""Datetime platform for the Coffee Tracker integration."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MAINTENANCE_SLUGS, MAINTENANCE_TYPES
from .coordinator import CoffeeTrackerConfigEntry, CoffeeTrackerCoordinator
from .entity import CoffeeTrackerEntity

_ICONS = {
    "filter": "mdi:air-filter",
    "clean": "mdi:spray-bottle",
    "descale": "mdi:water-remove",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoffeeTrackerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Coffee Tracker maintenance datetimes."""
    coordinator = entry.runtime_data
    async_add_entities(
        CoffeeTrackerMaintenanceDateTime(coordinator, maintenance_type)
        for maintenance_type in MAINTENANCE_TYPES
    )


class CoffeeTrackerMaintenanceDateTime(CoffeeTrackerEntity, DateTimeEntity):
    """The settable timestamp of the last maintenance job of one type."""

    def __init__(
        self, coordinator: CoffeeTrackerCoordinator, maintenance_type: str
    ) -> None:
        """Initialise the entity for one maintenance type."""
        super().__init__(coordinator, f"last_{MAINTENANCE_SLUGS[maintenance_type]}")
        self._maintenance_type = maintenance_type
        self._attr_icon = _ICONS[maintenance_type]

    @property
    def native_value(self) -> datetime | None:
        """Return when this maintenance job was last done."""
        return self.stats.maintenance[self._maintenance_type].last

    async def async_set_value(self, value: datetime) -> None:
        """Correct the timestamp. The cups snapshot is deliberately kept."""
        await self.coordinator.async_set_maintenance_last(self._maintenance_type, value)
