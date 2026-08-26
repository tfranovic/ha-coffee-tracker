"""The Coffee Tracker integration.

Scaffold only: the coordinator, services, platforms and frontend wiring land in
the following phases. ``config_flow: true`` in the manifest requires these two
entry points to exist, so they are stubbed here.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Coffee Tracker from a config entry."""
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Coffee Tracker config entry."""
    return True
