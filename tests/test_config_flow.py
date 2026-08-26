"""Tests for the Coffee Tracker config and options flows."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.coffee_tracker.const import DOMAIN


async def test_user_step_creates_entry(hass: HomeAssistant) -> None:
    """The user step creates an entry keyed on the slugified name."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "  Kitchen Espresso  "}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Kitchen Espresso"
    assert result["data"] == {CONF_NAME: "Kitchen Espresso"}
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.unique_id == "kitchen_espresso"


async def test_duplicate_name_aborts(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """A second machine with the same slug is rejected."""
    mock_config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "Coffee Machine"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_import_step_is_skipped_without_legacy_entities(
    hass: HomeAssistant,
) -> None:
    """Without the bespoke helpers the flow never offers the import step."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "Coffee Machine"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "import_legacy" not in result["data"]


async def test_import_step_offered_when_legacy_entities_exist(
    hass: HomeAssistant,
) -> None:
    """The import step appears when a bespoke helper is present."""
    hass.states.async_set("counter.coffee_log_cup", "13")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "Coffee Machine"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "import_existing"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"import_legacy": True}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    # The flag is cleared again by async_setup_entry after the one-shot import.
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.data == {CONF_NAME: "Coffee Machine"}


async def test_options_settings_persists_integers(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The settings step stores integers, not the selector's floats."""
    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    assert result["type"] is FlowResultType.MENU

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "settings"}
    )
    assert result["step_id"] == "settings"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "start_hour": 8,
            "end_hour": 19,
            "calendar_months": 6,
            "filter_cups": 60,
        },
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert init_integration.options["start_hour"] == 8
    assert init_integration.options["end_hour"] == 19
    assert init_integration.options["calendar_months"] == 6
    assert init_integration.options["filter_cups"] == 60
    assert "clean_cups" not in init_integration.options
    for key in ("start_hour", "end_hour", "calendar_months", "filter_cups"):
        assert isinstance(init_integration.options[key], int)


async def test_options_settings_rejects_inverted_hour_range(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """start_hour after end_hour is refused with a translated error."""
    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "settings"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"start_hour": 19, "end_hour": 8, "calendar_months": 12},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_hour_range"}


async def test_options_beans_edits_the_list(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The beans step replaces the option list and re-points the selection."""
    coordinator = init_integration.runtime_data
    await coordinator.async_add_bean_type("House")
    await coordinator.async_add_bean_type("Guest")
    assert coordinator.data.current_beans == "Guest"

    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "beans"}
    )
    assert result["step_id"] == "beans"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"beans": ["House", "Third"]}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert coordinator.data.beans_options == ("House", "Third")
    assert coordinator.data.current_beans == "House"


async def test_options_beans_aborts_when_not_loaded(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The beans step needs a loaded entry to reach the coordinator."""
    assert await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "beans"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_loaded"
