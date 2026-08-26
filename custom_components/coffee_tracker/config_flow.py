"""Config and options flows for the Coffee Tracker integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
from homeassistant.util import slugify

from .const import (
    CONF_BEANS,
    CONF_CALENDAR_MONTHS,
    CONF_END_HOUR,
    CONF_IMPORT_LEGACY,
    CONF_START_HOUR,
    DEFAULT_CALENDAR_MONTHS,
    DEFAULT_END_HOUR,
    DEFAULT_NAME,
    DEFAULT_START_HOUR,
    DOMAIN,
    LEGACY_PROBE_ENTITIES,
    MAX_CALENDAR_MONTHS,
    MAX_HOUR,
    MAX_THRESHOLD,
    MIN_CALENDAR_MONTHS,
    MIN_HOUR,
    MIN_THRESHOLD,
    THRESHOLD_OPTION_KEYS,
)


@callback
def _bespoke_present(hass: HomeAssistant) -> bool:
    """Return True when the bespoke helper setup still exists in this instance."""
    return any(hass.states.get(entity_id) for entity_id in LEGACY_PROBE_ENTITIES)


def _hour_selector() -> NumberSelector:
    """Return the selector used for the hour-window options."""
    return NumberSelector(
        NumberSelectorConfig(
            min=MIN_HOUR, max=MAX_HOUR, step=1, mode=NumberSelectorMode.BOX
        )
    )


def _threshold_selector() -> NumberSelector:
    """Return the selector used for the optional maintenance thresholds."""
    return NumberSelector(
        NumberSelectorConfig(
            min=MIN_THRESHOLD,
            max=MAX_THRESHOLD,
            step=1,
            mode=NumberSelectorMode.BOX,
        )
    )


class CoffeeTrackerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the Coffee Tracker config flow."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise the flow."""
        self._name: str = DEFAULT_NAME

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the machine name and create the entry."""
        if user_input is not None:
            name = str(user_input[CONF_NAME]).strip() or DEFAULT_NAME
            await self.async_set_unique_id(slugify(name))
            self._abort_if_unique_id_configured()
            self._name = name
            if _bespoke_present(self.hass):
                return await self.async_step_import_existing()
            return self.async_create_entry(title=name, data={CONF_NAME: name})

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_NAME, default=DEFAULT_NAME): TextSelector()}
            ),
        )

    async def async_step_import_existing(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer a one-shot import of the bespoke helper setup."""
        if user_input is not None:
            return self.async_create_entry(
                title=self._name,
                data={
                    CONF_NAME: self._name,
                    CONF_IMPORT_LEGACY: bool(user_input[CONF_IMPORT_LEGACY]),
                },
            )

        return self.async_show_form(
            step_id="import_existing",
            data_schema=vol.Schema(
                {vol.Required(CONF_IMPORT_LEGACY, default=True): BooleanSelector()}
            ),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return CoffeeTrackerOptionsFlow()


class CoffeeTrackerOptionsFlow(OptionsFlow):
    """Handle the Coffee Tracker options flow.

    Note the deliberate absence of a constructor argument and of any
    ``self.config_entry`` assignment: that API was removed, and the inherited
    property is the only supported access path.
    """

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options menu."""
        return self.async_show_menu(step_id="init", menu_options=["settings", "beans"])

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the chart window, calendar span and maintenance thresholds."""
        options = self.config_entry.options
        errors: dict[str, str] = {}

        if user_input is not None:
            start_hour = int(user_input[CONF_START_HOUR])
            end_hour = int(user_input[CONF_END_HOUR])
            if start_hour > end_hour:
                errors["base"] = "invalid_hour_range"
            else:
                data: dict[str, Any] = dict(options)
                data[CONF_START_HOUR] = start_hour
                data[CONF_END_HOUR] = end_hour
                data[CONF_CALENDAR_MONTHS] = int(user_input[CONF_CALENDAR_MONTHS])
                for key in THRESHOLD_OPTION_KEYS:
                    value = user_input.get(key)
                    if value in (None, ""):
                        data.pop(key, None)
                    else:
                        data[key] = int(value)
                return self.async_create_entry(data=data)

        schema: dict[Any, Any] = {
            vol.Required(
                CONF_START_HOUR,
                default=options.get(CONF_START_HOUR, DEFAULT_START_HOUR),
            ): _hour_selector(),
            vol.Required(
                CONF_END_HOUR, default=options.get(CONF_END_HOUR, DEFAULT_END_HOUR)
            ): _hour_selector(),
            vol.Required(
                CONF_CALENDAR_MONTHS,
                default=options.get(CONF_CALENDAR_MONTHS, DEFAULT_CALENDAR_MONTHS),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_CALENDAR_MONTHS,
                    max=MAX_CALENDAR_MONTHS,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                )
            ),
        }
        for key in THRESHOLD_OPTION_KEYS:
            # An absent threshold means "disabled" — no default is offered.
            if key in options:
                schema[vol.Optional(key, default=options[key])] = _threshold_selector()
            else:
                schema[vol.Optional(key)] = _threshold_selector()

        data_schema = vol.Schema(schema)
        if user_input is not None:
            data_schema = self.add_suggested_values_to_schema(data_schema, user_input)

        return self.async_show_form(
            step_id="settings", data_schema=data_schema, errors=errors
        )

    async def async_step_beans(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Bulk-edit the list of bean types."""
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")

        coordinator = self.config_entry.runtime_data
        current = list(coordinator.data.beans_options)

        if user_input is not None:
            await coordinator.async_set_bean_options(user_input.get(CONF_BEANS) or [])
            return self.async_create_entry(data=dict(self.config_entry.options))

        return self.async_show_form(
            step_id="beans",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_BEANS, default=current): SelectSelector(
                        SelectSelectorConfig(
                            options=current,
                            multiple=True,
                            custom_value=True,
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
        )
