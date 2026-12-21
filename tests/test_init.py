"""Tests for setup, unload, the frontend registration and the legacy import."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.coffee_tracker.const import (
    DATA_FRONTEND_REGISTERED,
    DOMAIN,
    FRONTEND_URL,
    ISSUE_FRONTEND_REGISTRATION_FAILED,
    STORAGE_KEY_FMT,
)
from custom_components.coffee_tracker.frontend import (
    PATH_EXTRA_JS_URL,
    PATH_LOVELACE_RESOURCE,
    async_register_frontend,
)


class FakeResources:
    """A minimal stand-in for the Lovelace resource storage collection."""

    def __init__(self) -> None:
        """Start with no resource rows."""
        self.items: list[dict[str, Any]] = []
        self.created = 0
        self.updated = 0

    async def async_get_info(self) -> dict[str, Any]:
        """Force-load the collection."""
        return {"resource_count": len(self.items)}

    def async_items(self) -> list[dict[str, Any]]:
        """Return the current rows."""
        return list(self.items)

    async def async_create_item(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create a row."""
        self.created += 1
        item = {"id": f"resource-{len(self.items)}", **data}
        self.items.append(item)
        return item

    async def async_update_item(
        self, item_id: str, updates: dict[str, Any]
    ) -> dict[str, Any]:
        """Update a row in place."""
        self.updated += 1
        for item in self.items:
            if item["id"] == item_id:
                item.update(updates)
                return item
        raise KeyError(item_id)


class FakeLovelaceData:
    """A minimal stand-in for LovelaceData, with Home Assistant's field names."""

    def __init__(self, mode: str = "storage") -> None:
        """Create fake Lovelace data in the given mode."""
        self.resource_mode = mode
        self.resources = FakeResources()


class LegacyFakeLovelaceData:
    """LovelaceData as older Home Assistant releases spelled it (``mode``)."""

    def __init__(self, mode: str = "storage") -> None:
        """Create legacy fake Lovelace data in the given mode."""
        self.mode = mode
        self.resources = FakeResources()


def test_fake_matches_the_real_lovelace_data_fields() -> None:
    """Guard the fake against drifting from Home Assistant's dataclass again."""
    import dataclasses

    from homeassistant.components.lovelace import LovelaceData

    fields = {field.name for field in dataclasses.fields(LovelaceData)}
    assert "resource_mode" in fields
    assert "resources" in fields


async def test_lovelace_resource_registered_with_legacy_mode_field(
    hass: HomeAssistant,
) -> None:
    """The pre-``resource_mode`` spelling still takes the Lovelace-resource path."""
    from homeassistant.components.lovelace.const import LOVELACE_DATA

    fake = LegacyFakeLovelaceData()
    hass.data[LOVELACE_DATA] = fake
    _reset_guard(hass)

    with patch(
        "custom_components.coffee_tracker.frontend._async_register_static_path",
        new_callable=AsyncMock,
    ):
        await async_register_frontend(hass, "0.1.0")

    assert [item["url"] for item in fake.resources.items] == [f"{FRONTEND_URL}?v=0.1.0"]


def _install_fake_lovelace(hass: HomeAssistant, mode: str = "storage") -> FakeResources:
    """Point hass.data at fake Lovelace data and return its resources."""
    from homeassistant.components.lovelace.const import LOVELACE_DATA

    fake = FakeLovelaceData(mode)
    hass.data[LOVELACE_DATA] = fake
    return fake.resources


def _reset_guard(hass: HomeAssistant) -> None:
    """Clear the once-per-instance frontend registration guard."""
    hass.data.setdefault(DOMAIN, {}).pop(DATA_FRONTEND_REGISTERED, None)


async def test_setup_and_unload(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """An entry sets up, exposes its coordinator and unloads cleanly."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_config_entry.runtime_data is not None

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED


async def test_reload(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """An entry survives a reload with its stored data intact."""
    await init_integration.runtime_data.async_log_cup()

    assert await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done()

    assert init_integration.state is ConfigEntryState.LOADED
    assert init_integration.runtime_data.data.total_cups == 1


async def test_unload_flushes_a_pending_debounced_save(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    """A mutation inside the SAVE_DELAY window is persisted by the unload.

    ``Store.async_delay_save`` only flushes on HA stop/final write, so without
    an explicit flush in ``async_unload_entry`` the cup logged here would be
    lost — this is the reload data-loss bug in its narrowest form.
    """
    key = STORAGE_KEY_FMT.format(entry_id=init_integration.entry_id)
    await init_integration.runtime_data.async_log_cup("Regression")

    # No time has passed, so the debounced write has not fired yet.
    assert key not in hass_storage

    assert await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()

    stored = hass_storage[key]["data"]
    assert stored["total_cups"] == 1
    assert [shot["beans"] for shot in stored["shots"]] == ["Regression"]


async def test_device_registry_entry(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """One device per entry, carrying the manifest version."""
    device = dr.async_get(hass).async_get_device(
        identifiers={(DOMAIN, init_integration.entry_id)}
    )
    assert device is not None
    assert device.name == "Coffee Machine"
    assert device.manufacturer == "Coffee Tracker"
    assert device.model == "Coffee Machine"
    manifest = json.loads(
        (
            Path(__file__).parents[1] / "custom_components/coffee_tracker/manifest.json"
        ).read_text()
    )
    assert device.sw_version == manifest["version"]


async def test_static_path_registered_once_across_entries(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    second_config_entry: MockConfigEntry,
) -> None:
    """A second config entry must not re-register the static path."""
    with patch(
        "custom_components.coffee_tracker.frontend._async_register_static_path",
        new_callable=AsyncMock,
    ) as register:
        for entry in (mock_config_entry, second_config_entry):
            entry.add_to_hass(hass)
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()

    assert register.await_count == 1


async def test_lovelace_resource_created_once(hass: HomeAssistant) -> None:
    """The resource row is created once and never duplicated."""
    resources = _install_fake_lovelace(hass)
    _reset_guard(hass)

    with patch(
        "custom_components.coffee_tracker.frontend._async_register_static_path",
        new_callable=AsyncMock,
    ):
        await async_register_frontend(hass, "0.1.0")
        # A second config entry setting up is a no-op.
        await async_register_frontend(hass, "0.1.0")

    assert len(resources.items) == 1
    assert resources.created == 1
    assert resources.updated == 0
    assert resources.items[0]["url"] == f"{FRONTEND_URL}?v=0.1.0"
    assert resources.items[0]["res_type"] == "module"
    assert hass.data[DOMAIN][DATA_FRONTEND_REGISTERED] is True


async def test_lovelace_resource_updated_not_duplicated_on_version_bump(
    hass: HomeAssistant,
) -> None:
    """A version bump updates the existing row instead of adding one."""
    resources = _install_fake_lovelace(hass)
    _reset_guard(hass)

    with patch(
        "custom_components.coffee_tracker.frontend._async_register_static_path",
        new_callable=AsyncMock,
    ):
        await async_register_frontend(hass, "0.1.0")
        row_id = resources.items[0]["id"]

        _reset_guard(hass)
        await async_register_frontend(hass, "0.2.0")

    assert len(resources.items) == 1
    assert resources.created == 1
    assert resources.updated == 1
    assert resources.items[0]["id"] == row_id
    assert resources.items[0]["url"] == f"{FRONTEND_URL}?v=0.2.0"


async def test_lovelace_resource_identical_url_is_a_noop(
    hass: HomeAssistant,
) -> None:
    """Re-registering the same version touches nothing."""
    resources = _install_fake_lovelace(hass)
    _reset_guard(hass)

    with patch(
        "custom_components.coffee_tracker.frontend._async_register_static_path",
        new_callable=AsyncMock,
    ):
        await async_register_frontend(hass, "0.1.0")
        _reset_guard(hass)
        await async_register_frontend(hass, "0.1.0")

    assert resources.created == 1
    assert resources.updated == 0


async def test_extra_js_url_fallback_when_storage_mode_is_unavailable(
    hass: HomeAssistant, caplog
) -> None:
    """Without a storage-mode Lovelace the module is added as an extra JS URL."""
    caplog.set_level(logging.INFO)
    _install_fake_lovelace(hass, mode="yaml")
    _reset_guard(hass)

    with (
        patch(
            "custom_components.coffee_tracker.frontend._async_register_static_path",
            new_callable=AsyncMock,
        ),
        patch(
            "custom_components.coffee_tracker.frontend."
            "frontend_component.add_extra_js_url"
        ) as add_js,
    ):
        await async_register_frontend(hass, "0.1.0")

    add_js.assert_called_once()
    assert add_js.call_args[0][1] == f"{FRONTEND_URL}?v=0.1.0"
    assert PATH_EXTRA_JS_URL in caplog.text


async def test_repairs_issue_when_both_paths_fail(hass: HomeAssistant) -> None:
    """A silently broken dashboard must surface as a repairs issue."""
    _install_fake_lovelace(hass, mode="yaml")
    _reset_guard(hass)

    with (
        patch(
            "custom_components.coffee_tracker.frontend._async_register_static_path",
            new_callable=AsyncMock,
        ),
        patch(
            "custom_components.coffee_tracker.frontend."
            "frontend_component.add_extra_js_url",
            side_effect=RuntimeError("boom"),
        ),
    ):
        await async_register_frontend(hass, "0.1.0")

    registry = ir.async_get(hass)
    issue = registry.async_get_issue(DOMAIN, ISSUE_FRONTEND_REGISTRATION_FAILED)
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.is_fixable is False
    # The guard is not set, so a later entry setup can still succeed.
    assert not hass.data[DOMAIN].get(DATA_FRONTEND_REGISTERED)


async def test_repairs_issue_removed_on_a_later_success(
    hass: HomeAssistant, caplog
) -> None:
    """A successful registration clears a previously raised issue."""
    caplog.set_level(logging.INFO)
    _install_fake_lovelace(hass, mode="yaml")
    _reset_guard(hass)

    with (
        patch(
            "custom_components.coffee_tracker.frontend._async_register_static_path",
            new_callable=AsyncMock,
        ),
        patch(
            "custom_components.coffee_tracker.frontend."
            "frontend_component.add_extra_js_url",
            side_effect=RuntimeError("boom"),
        ),
    ):
        await async_register_frontend(hass, "0.1.0")

    registry = ir.async_get(hass)
    assert (
        registry.async_get_issue(DOMAIN, ISSUE_FRONTEND_REGISTRATION_FAILED) is not None
    )

    _install_fake_lovelace(hass)
    with patch(
        "custom_components.coffee_tracker.frontend._async_register_static_path",
        new_callable=AsyncMock,
    ):
        await async_register_frontend(hass, "0.1.0")

    assert registry.async_get_issue(DOMAIN, ISSUE_FRONTEND_REGISTRATION_FAILED) is None
    assert PATH_LOVELACE_RESOURCE in caplog.text


async def test_import_legacy_runs_once_then_clears_the_flag(
    hass: HomeAssistant,
) -> None:
    """The one-shot import never runs twice, even across a reload."""
    hass.states.async_set("counter.coffee_log_cup", "13")
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Coffee Machine",
        unique_id="coffee_machine",
        data={CONF_NAME: "Coffee Machine", "import_legacy": True},
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.data == {CONF_NAME: "Coffee Machine"}
    assert entry.runtime_data.data.total_cups == 13

    # Bump the counter; a reload must not re-read it.
    hass.states.async_set("counter.coffee_log_cup", "99")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.runtime_data.data.total_cups == 13
