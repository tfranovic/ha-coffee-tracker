"""Diagnostics support for the Coffee Tracker integration."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import CoffeeTrackerConfigEntry

REDACTED = "**REDACTED**"

#: Entry-level fields that identify the installation rather than the behaviour.
TO_REDACT = {"unique_id", "entry_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CoffeeTrackerConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry.

    Bean names identify a person's purchases and shot uids are stable handles,
    so both are redacted; the counts and the timestamps are what support
    questions actually need.
    """
    coordinator = entry.runtime_data
    store = coordinator.store_data

    redacted_store: dict[str, Any] = {
        "shots": [
            {"uid": REDACTED, "when": shot["when"], "beans": REDACTED}
            for shot in store["shots"]
        ],
        "beans_options": [REDACTED for _ in store["beans_options"]],
        "maintenance": store["maintenance"],
        "total_cups": store["total_cups"],
        "current_beans": REDACTED if store["current_beans"] else None,
    }

    stats: dict[str, Any] = asdict(coordinator.data)
    stats["shots"] = len(stats["shots"])
    stats["beans_options"] = [REDACTED for _ in stats["beans_options"]]
    stats["current_beans"] = REDACTED if stats["current_beans"] else None

    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "options": dict(entry.options),
        "store": redacted_store,
        "stats": stats,
        "counts": {
            "shots": len(store["shots"]),
            "beans": len(store["beans_options"]),
        },
    }
