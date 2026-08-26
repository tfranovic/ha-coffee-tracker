"""The Coffee Tracker integration.

Wires the per-entry coordinator, the one-shot import of the bespoke helper
setup, the device registry entry and the instance-wide service registration.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_BEANS,
    ATTR_WHEN,
    CONF_IMPORT_LEGACY,
    DEFAULT_NAME,
    DOMAIN,
    LEGACY_BEANS_SELECT,
    LEGACY_COUNTER,
    LEGACY_CUPS_AT_LAST_ENTITIES,
    LEGACY_LAST_ENTITIES,
    LEGACY_TODO,
    PLATFORMS,
)
from .coordinator import CoffeeTrackerConfigEntry, CoffeeTrackerCoordinator
from .frontend import async_register_frontend
from .services import async_setup_services

_LOGGER = logging.getLogger(__name__)

_UNUSABLE_STATES = {"unknown", "unavailable", ""}


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Coffee Tracker services (once per instance)."""
    async_setup_services(hass)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: CoffeeTrackerConfigEntry
) -> bool:
    """Set up Coffee Tracker from a config entry."""
    integration = await async_get_integration(hass, DOMAIN)
    version = str(integration.version) if integration.version else "0.0.0"

    # Serving the bundled card/strategy is instance-wide, not per entry.
    await async_register_frontend(hass, version)

    coordinator = CoffeeTrackerCoordinator(hass, entry)
    coordinator.sw_version = version
    await coordinator.async_load()
    entry.runtime_data = coordinator

    if entry.data.get(CONF_IMPORT_LEGACY):
        await _async_import_legacy(hass, coordinator)
        # Clear the flag so a restart can never re-import.
        hass.config_entries.async_update_entry(
            entry, data={CONF_NAME: entry.data.get(CONF_NAME, DEFAULT_NAME)}
        )

    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="Coffee Tracker",
        model="Coffee Machine",
        sw_version=version,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: CoffeeTrackerConfigEntry
) -> bool:
    """Unload a Coffee Tracker config entry.

    The pending debounced Store write is flushed *first*: Home Assistant only
    flushes delayed saves on stop/final write, so anything logged inside the
    ``SAVE_DELAY`` window would otherwise be lost when this entry is unloaded
    or reloaded.
    """
    await entry.runtime_data.async_flush_pending_save()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_migrate_entry(
    hass: HomeAssistant, entry: CoffeeTrackerConfigEntry
) -> bool:
    """Migrate a config entry. Version 1 is the only shape that has shipped."""
    return entry.version == 1


async def _async_options_updated(
    hass: HomeAssistant, entry: CoffeeTrackerConfigEntry
) -> None:
    """Push new options into the coordinator without reloading the entry."""
    entry.runtime_data.async_options_updated()


def _usable_state(hass: HomeAssistant, entity_id: str) -> Any:
    """Return a usable state object for ``entity_id`` or ``None`` (with a warning)."""
    state = hass.states.get(entity_id)
    if state is None or state.state in _UNUSABLE_STATES:
        _LOGGER.warning("Legacy entity %s missing or unavailable; skipping", entity_id)
        return None
    return state


async def _async_import_legacy(
    hass: HomeAssistant, coordinator: CoffeeTrackerCoordinator
) -> None:
    """Seed the Store from the bespoke helper setup, once.

    Every source is optional: a missing or unavailable entity is logged at
    WARNING and skipped so a partial legacy state still yields a usable entry.
    All shots are funnelled through ``async_import_shots`` — there is no second
    write path into the ledger.
    """
    _LOGGER.info("Importing the existing bespoke coffee tracker setup")

    set_total: int | None = None
    if (state := _usable_state(hass, LEGACY_COUNTER)) is not None:
        try:
            set_total = max(0, int(float(state.state)))
        except (TypeError, ValueError):
            _LOGGER.warning(
                "Legacy entity %s has a non-numeric state %r; skipping",
                LEGACY_COUNTER,
                state.state,
            )

    if (state := _usable_state(hass, LEGACY_BEANS_SELECT)) is not None:
        options = [str(option) for option in state.attributes.get("options") or []]
        if options:
            await coordinator.async_set_bean_options(options)
            if state.state in options:
                await coordinator.async_select_beans(state.state)

    for maintenance_type, entity_id in LEGACY_LAST_ENTITIES.items():
        last = None
        if (state := _usable_state(hass, entity_id)) is not None:
            last = dt_util.parse_datetime(state.state)
            if last is None:
                _LOGGER.warning(
                    "Legacy entity %s has an unparsable timestamp %r; skipping",
                    entity_id,
                    state.state,
                )
        cups_at_last = None
        snapshot_entity = LEGACY_CUPS_AT_LAST_ENTITIES[maintenance_type]
        if (state := _usable_state(hass, snapshot_entity)) is not None:
            try:
                cups_at_last = max(0, int(float(state.state)))
            except (TypeError, ValueError):
                _LOGGER.warning(
                    "Legacy entity %s has a non-numeric state %r; skipping",
                    snapshot_entity,
                    state.state,
                )
        if last is not None or cups_at_last is not None:
            await coordinator.async_import_maintenance(
                maintenance_type, last=last, cups_at_last=cups_at_last
            )

    shots = await _async_legacy_shots(hass)
    await coordinator.async_import_shots(shots, set_total)


async def _async_legacy_shots(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Read the bespoke ledger through ``todo.get_items``."""
    if _usable_state(hass, LEGACY_TODO) is None:
        return []
    try:
        response = await hass.services.async_call(
            "todo",
            "get_items",
            {"entity_id": LEGACY_TODO},
            blocking=True,
            return_response=True,
        )
    except Exception:
        # A broken or missing legacy list must never abort setup.
        _LOGGER.warning(
            "Could not read %s via todo.get_items; skipping the shot ledger",
            LEGACY_TODO,
            exc_info=True,
        )
        return []

    items = ((response or {}).get(LEGACY_TODO) or {}).get("items") or []
    shots: list[dict[str, Any]] = []
    for item in items:
        due = item.get("due")
        if not due:
            _LOGGER.warning("Legacy shot %r has no due timestamp; skipping", item)
            continue
        shots.append({ATTR_WHEN: due, ATTR_BEANS: item.get("summary") or ""})
    return shots
