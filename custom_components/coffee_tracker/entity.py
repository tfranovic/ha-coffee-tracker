"""Base entity for the Coffee Tracker integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import CoffeeStats, CoffeeTrackerCoordinator


class CoffeeTrackerEntity(CoordinatorEntity[CoffeeTrackerCoordinator]):
    """Common base for every Coffee Tracker entity.

    Every entity belongs to the single device that represents the machine and
    reads its state from ``coordinator.data``. Write paths delegate to the
    coordinator; no subclass touches the Store.
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator: CoffeeTrackerCoordinator, key: str) -> None:
        """Initialise the entity for a coordinator and an entity key."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._key = key
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
            sw_version=coordinator.sw_version,
        )

    @property
    def stats(self) -> CoffeeStats:
        """Return the currently published statistics."""
        return self.coordinator.data
