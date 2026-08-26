"""Sensor platform for the Coffee Tracker integration."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .const import (
    ATTR_CALENDAR_MONTHS,
    ATTR_CHART_END_HOUR,
    ATTR_CHART_START_HOUR,
    ATTR_THRESHOLD_CUPS,
    ATTR_THRESHOLD_DAYS,
    ATTR_WARNING,
    MAINTENANCE_SLUGS,
    MAINTENANCE_TYPES,
    UNIT_CUPS,
    UNIT_DAYS,
)
from .coordinator import (
    CoffeeStats,
    CoffeeTrackerConfigEntry,
    CoffeeTrackerCoordinator,
)
from .entity import CoffeeTrackerEntity


@dataclass(frozen=True, kw_only=True)
class CoffeeTrackerSensorEntityDescription(SensorEntityDescription):
    """Describes a Coffee Tracker sensor."""

    value_fn: Callable[[CoffeeStats], StateType]
    attrs_fn: Callable[[CoffeeStats], Mapping[str, Any]] | None = None


def _chart_attributes(stats: CoffeeStats) -> Mapping[str, Any]:
    """Mirror the chart tunables so the bundled frontend can read them."""
    return {
        ATTR_CHART_START_HOUR: stats.start_hour,
        ATTR_CHART_END_HOUR: stats.end_hour,
        ATTR_CALENDAR_MONTHS: stats.calendar_months,
    }


def _cups_since_attributes(maintenance_type: str) -> Callable[[CoffeeStats], Mapping]:
    """Build the attribute function for a cups-since sensor."""

    def _attrs(stats: CoffeeStats) -> Mapping[str, Any]:
        stat = stats.maintenance[maintenance_type]
        return {
            ATTR_THRESHOLD_CUPS: stat.threshold_cups,
            ATTR_WARNING: stat.warning,
        }

    return _attrs


def _days_since_attributes(maintenance_type: str) -> Callable[[CoffeeStats], Mapping]:
    """Build the attribute function for a days-since sensor."""

    def _attrs(stats: CoffeeStats) -> Mapping[str, Any]:
        stat = stats.maintenance[maintenance_type]
        return {
            ATTR_THRESHOLD_DAYS: stat.threshold_days,
            ATTR_WARNING: stat.warning,
        }

    return _attrs


_PERIOD_SENSORS: tuple[CoffeeTrackerSensorEntityDescription, ...] = (
    CoffeeTrackerSensorEntityDescription(
        key="cups_total",
        translation_key="cups_total",
        icon="mdi:coffee",
        native_unit_of_measurement=UNIT_CUPS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=0,
        value_fn=lambda stats: stats.total_cups,
        attrs_fn=_chart_attributes,
    ),
    CoffeeTrackerSensorEntityDescription(
        key="cups_today",
        translation_key="cups_today",
        icon="mdi:coffee",
        native_unit_of_measurement=UNIT_CUPS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=0,
        value_fn=lambda stats: stats.cups_today,
    ),
    CoffeeTrackerSensorEntityDescription(
        key="cups_this_week",
        translation_key="cups_this_week",
        icon="mdi:coffee",
        native_unit_of_measurement=UNIT_CUPS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=0,
        value_fn=lambda stats: stats.cups_this_week,
    ),
    CoffeeTrackerSensorEntityDescription(
        key="cups_this_month",
        translation_key="cups_this_month",
        icon="mdi:coffee",
        native_unit_of_measurement=UNIT_CUPS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=0,
        value_fn=lambda stats: stats.cups_this_month,
    ),
)


def _maintenance_sensors() -> tuple[CoffeeTrackerSensorEntityDescription, ...]:
    """Build the six maintenance since-sensors.

    They deliberately carry no ``state_class``: they reset whenever maintenance
    is logged and must never enter long-term statistics.
    """
    descriptions: list[CoffeeTrackerSensorEntityDescription] = []
    for maintenance_type in MAINTENANCE_TYPES:
        slug = MAINTENANCE_SLUGS[maintenance_type]
        descriptions.append(
            CoffeeTrackerSensorEntityDescription(
                key=f"cups_since_{slug}",
                translation_key=f"cups_since_{slug}",
                icon="mdi:coffee-outline",
                native_unit_of_measurement=UNIT_CUPS,
                suggested_display_precision=0,
                value_fn=(
                    lambda stats, t=maintenance_type: stats.maintenance[t].cups_since
                ),
                attrs_fn=_cups_since_attributes(maintenance_type),
            )
        )
        descriptions.append(
            CoffeeTrackerSensorEntityDescription(
                key=f"days_since_{slug}",
                translation_key=f"days_since_{slug}",
                icon="mdi:calendar-clock",
                native_unit_of_measurement=UNIT_DAYS,
                suggested_display_precision=0,
                value_fn=(
                    lambda stats, t=maintenance_type: stats.maintenance[t].days_since
                ),
                attrs_fn=_days_since_attributes(maintenance_type),
            )
        )
    return tuple(descriptions)


SENSORS: tuple[CoffeeTrackerSensorEntityDescription, ...] = (
    *_PERIOD_SENSORS,
    *_maintenance_sensors(),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoffeeTrackerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Coffee Tracker sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        CoffeeTrackerSensor(coordinator, description) for description in SENSORS
    )


class CoffeeTrackerSensor(CoffeeTrackerEntity, SensorEntity):
    """A sensor reading one value out of the computed statistics."""

    entity_description: CoffeeTrackerSensorEntityDescription

    def __init__(
        self,
        coordinator: CoffeeTrackerCoordinator,
        description: CoffeeTrackerSensorEntityDescription,
    ) -> None:
        """Initialise the sensor from its description."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        """Return the sensor value."""
        return self.entity_description.value_fn(self.stats)

    @property
    def extra_state_attributes(self) -> Mapping[str, Any] | None:
        """Return the sensor's extra attributes, if it has any."""
        if self.entity_description.attrs_fn is None:
            return None
        return dict(self.entity_description.attrs_fn(self.stats))
