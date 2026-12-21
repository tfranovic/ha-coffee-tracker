"""Frontend serving for the Coffee Tracker integration.

Registers the bundled JS module once per Home Assistant instance: a static path
for the file itself, then a Lovelace resource row (storage mode) or, failing
that, ``frontend.add_extra_js_url``. When both paths fail the dashboard would
silently render "Custom element doesn't exist", so a repairs issue is raised.
"""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components import frontend as frontend_component
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import (
    DATA_FRONTEND_REGISTERED,
    DOMAIN,
    FRONTEND_DIR,
    FRONTEND_URL,
    FRONTEND_URL_BASE,
    ISSUE_FRONTEND_REGISTRATION_FAILED,
)

_LOGGER = logging.getLogger(__name__)

PATH_LOVELACE_RESOURCE = "lovelace_resource"
PATH_EXTRA_JS_URL = "extra_js_url"

_STORAGE_MODE = "storage"
_RESOURCE_TYPE = "module"


async def async_register_frontend(hass: HomeAssistant, version: str) -> None:
    """Serve and register the bundled frontend module, once per instance."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if domain_data.get(DATA_FRONTEND_REGISTERED):
        return

    versioned_url = f"{FRONTEND_URL}?v={version}"
    await _async_register_static_path(hass)

    taken = await _async_register_lovelace_resource(hass, versioned_url)
    if taken is None:
        taken = _register_extra_js_url(hass, versioned_url)

    if taken is None:
        _LOGGER.error(
            "Could not register the Coffee Tracker frontend module (%s): "
            "neither a Lovelace resource nor an extra JS URL could be added. "
            "Cards will render as 'Custom element doesn't exist'",
            versioned_url,
        )
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE_FRONTEND_REGISTRATION_FAILED,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_FRONTEND_REGISTRATION_FAILED,
            translation_placeholders={"url": versioned_url},
        )
        return

    domain_data[DATA_FRONTEND_REGISTERED] = True
    _LOGGER.info(
        "Coffee Tracker frontend registered as %s via %s", versioned_url, taken
    )
    ir.async_delete_issue(hass, DOMAIN, ISSUE_FRONTEND_REGISTRATION_FAILED)


async def _async_register_static_path(hass: HomeAssistant) -> None:
    """Expose the bundled module directory under FRONTEND_URL_BASE."""
    directory = Path(__file__).parent / FRONTEND_DIR
    try:
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    FRONTEND_URL_BASE,
                    str(directory),
                    # The ?v= query string is the cache key, not the headers.
                    cache_headers=False,
                )
            ]
        )
    except RuntimeError:
        # Already registered (for instance after a config-entry reload); a
        # re-registration must never fail setup.
        _LOGGER.debug("Static path %s was already registered", FRONTEND_URL_BASE)


async def _async_register_lovelace_resource(
    hass: HomeAssistant, versioned_url: str
) -> str | None:
    """Create or update the Lovelace resource row. Returns the path taken."""
    try:
        from homeassistant.components.lovelace.const import LOVELACE_DATA
    except ImportError:
        _LOGGER.debug("Lovelace is unavailable; falling back to add_extra_js_url")
        return None

    lovelace_data = hass.data.get(LOVELACE_DATA)
    resources = getattr(lovelace_data, "resources", None)
    # Home Assistant names the field ``resource_mode``; ``mode`` is the
    # pre-2025 spelling, kept as a fallback.
    resource_mode = getattr(
        lovelace_data, "resource_mode", getattr(lovelace_data, "mode", None)
    )
    if lovelace_data is None or resource_mode != _STORAGE_MODE or resources is None:
        _LOGGER.debug(
            "Lovelace is not in storage mode; falling back to add_extra_js_url"
        )
        return None

    try:
        await resources.async_get_info()
        # Match on the path *before* the query string: matching the full
        # versioned URL would leak a new resource row on every version bump.
        existing = next(
            (
                item
                for item in resources.async_items()
                if str(item.get("url", "")).split("?")[0] == FRONTEND_URL
            ),
            None,
        )
        if existing is None:
            await resources.async_create_item(
                {"res_type": _RESOURCE_TYPE, "url": versioned_url}
            )
        elif existing.get("url") != versioned_url:
            await resources.async_update_item(existing["id"], {"url": versioned_url})
    except Exception:
        _LOGGER.warning(
            "Could not manage the Coffee Tracker Lovelace resource; "
            "falling back to add_extra_js_url",
            exc_info=True,
        )
        return None

    return PATH_LOVELACE_RESOURCE


def _register_extra_js_url(hass: HomeAssistant, versioned_url: str) -> str | None:
    """Fall back to an extra JS URL. Returns the path taken, or None."""
    try:
        frontend_component.add_extra_js_url(hass, versioned_url)
    except Exception:
        _LOGGER.warning(
            "Could not add %s as an extra JS URL", versioned_url, exc_info=True
        )
        return None
    return PATH_EXTRA_JS_URL
