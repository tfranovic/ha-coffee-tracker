"""Service registration for the Coffee Tracker integration.

The five services are the public API of this integration and are registered
once per Home Assistant instance from ``async_setup`` — never per config entry.
Every handler resolves a coordinator through :func:`_async_resolve` and then
delegates; no service handler mutates state directly.
"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr

from .const import (
    ATTR_BEANS,
    ATTR_CONFIG_ENTRY_ID,
    ATTR_DEVICE_ID,
    ATTR_IMPORTED,
    ATTR_MAINTENANCE_TYPE,
    ATTR_NAME,
    ATTR_SET_TOTAL,
    ATTR_SHOTS,
    ATTR_SKIPPED,
    ATTR_TIME_ZONE,
    ATTR_TOTAL_CUPS,
    ATTR_WHEN,
    DOMAIN,
    MAINTENANCE_TYPES,
    SERVICE_ADD_BEAN_TYPE,
    SERVICE_IMPORT_SHOTS,
    SERVICE_LOG_CUP,
    SERVICE_LOG_MAINTENANCE,
    SERVICE_UNDO_CUP,
)
from .coordinator import CoffeeTrackerCoordinator

_LOGGER = logging.getLogger(__name__)

BASE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_DEVICE_ID): cv.string,
    }
)

SHOTS_SCHEMA = vol.All(
    cv.ensure_list,
    [
        vol.Schema(
            {
                vol.Required(ATTR_WHEN): cv.datetime,
                vol.Required(ATTR_BEANS): cv.string,
            }
        )
    ],
)

LOG_CUP_SCHEMA = BASE_SCHEMA.extend(
    {
        vol.Optional(ATTR_BEANS): cv.string,
        vol.Optional(ATTR_TIME_ZONE): cv.time_zone,
    }
)
UNDO_CUP_SCHEMA = BASE_SCHEMA.extend({})
LOG_MAINTENANCE_SCHEMA = BASE_SCHEMA.extend(
    {vol.Required(ATTR_MAINTENANCE_TYPE): vol.In(list(MAINTENANCE_TYPES))}
)
ADD_BEAN_TYPE_SCHEMA = BASE_SCHEMA.extend({vol.Required(ATTR_NAME): cv.string})
IMPORT_SHOTS_SCHEMA = BASE_SCHEMA.extend(
    {
        vol.Required(ATTR_SHOTS): SHOTS_SCHEMA,
        vol.Optional(ATTR_SET_TOTAL): vol.All(vol.Coerce(int), vol.Range(min=0)),
    }
)


async def _async_resolve(
    hass: HomeAssistant, call: ServiceCall
) -> CoffeeTrackerCoordinator:
    """Resolve the coordinator a service call targets."""
    entry_id: str | None = call.data.get(ATTR_CONFIG_ENTRY_ID)
    if entry_id:
        entry = hass.config_entries.async_get_entry(entry_id)
        if (
            entry is None
            or entry.domain != DOMAIN
            or entry.state is not ConfigEntryState.LOADED
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_entry",
                translation_placeholders={ATTR_CONFIG_ENTRY_ID: entry_id},
            )
        return entry.runtime_data

    device_id: str | None = call.data.get(ATTR_DEVICE_ID)
    if device_id:
        device = dr.async_get(hass).async_get(device_id)
        if device is not None:
            for candidate_id in device.config_entries:
                entry = hass.config_entries.async_get_entry(candidate_id)
                if (
                    entry is not None
                    and entry.domain == DOMAIN
                    and entry.state is ConfigEntryState.LOADED
                ):
                    return entry.runtime_data
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_device",
            translation_placeholders={ATTR_DEVICE_ID: device_id},
        )

    entries = [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="no_entries"
        )
    if len(entries) > 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="multiple_entries",
            translation_placeholders={"count": str(len(entries))},
        )
    return entries[0].runtime_data


async def _async_log_cup(call: ServiceCall) -> ServiceResponse:
    """Handle ``coffee_tracker.log_cup``."""
    coordinator = await _async_resolve(call.hass, call)
    await coordinator.async_log_cup(
        call.data.get(ATTR_BEANS), time_zone=call.data.get(ATTR_TIME_ZONE)
    )
    return None


async def _async_undo_cup(call: ServiceCall) -> ServiceResponse:
    """Handle ``coffee_tracker.undo_cup``."""
    coordinator = await _async_resolve(call.hass, call)
    await coordinator.async_undo_cup()
    return None


async def _async_log_maintenance(call: ServiceCall) -> ServiceResponse:
    """Handle ``coffee_tracker.log_maintenance``."""
    coordinator = await _async_resolve(call.hass, call)
    await coordinator.async_log_maintenance(call.data[ATTR_MAINTENANCE_TYPE])
    return None


async def _async_add_bean_type(call: ServiceCall) -> ServiceResponse:
    """Handle ``coffee_tracker.add_bean_type``."""
    coordinator = await _async_resolve(call.hass, call)
    await coordinator.async_add_bean_type(call.data[ATTR_NAME])
    return None


async def _async_import_shots(call: ServiceCall) -> ServiceResponse:
    """Handle ``coffee_tracker.import_shots``."""
    coordinator = await _async_resolve(call.hass, call)
    result = await coordinator.async_import_shots(
        call.data[ATTR_SHOTS], call.data.get(ATTR_SET_TOTAL)
    )
    _LOGGER.debug(
        "import_shots: imported=%s skipped=%s total_cups=%s",
        result.imported,
        result.skipped,
        result.total_cups,
    )
    return {
        ATTR_IMPORTED: result.imported,
        ATTR_SKIPPED: result.skipped,
        ATTR_TOTAL_CUPS: result.total_cups,
    }


_SERVICES: tuple[tuple[str, Any, Any, SupportsResponse], ...] = (
    (SERVICE_LOG_CUP, LOG_CUP_SCHEMA, _async_log_cup, SupportsResponse.NONE),
    (SERVICE_UNDO_CUP, UNDO_CUP_SCHEMA, _async_undo_cup, SupportsResponse.NONE),
    (
        SERVICE_LOG_MAINTENANCE,
        LOG_MAINTENANCE_SCHEMA,
        _async_log_maintenance,
        SupportsResponse.NONE,
    ),
    (
        SERVICE_ADD_BEAN_TYPE,
        ADD_BEAN_TYPE_SCHEMA,
        _async_add_bean_type,
        SupportsResponse.NONE,
    ),
    (
        SERVICE_IMPORT_SHOTS,
        IMPORT_SHOTS_SCHEMA,
        _async_import_shots,
        SupportsResponse.OPTIONAL,
    ),
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the Coffee Tracker services once per instance."""
    for name, schema, handler, supports_response in _SERVICES:
        if hass.services.has_service(DOMAIN, name):
            continue
        hass.services.async_register(
            DOMAIN,
            name,
            handler,
            schema=schema,
            supports_response=supports_response,
        )
