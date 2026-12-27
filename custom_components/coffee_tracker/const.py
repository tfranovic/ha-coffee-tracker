"""Constants for the Coffee Tracker integration.

This module holds every literal used by the integration. It contains no logic so
that it can be imported from anywhere (including tests) without side effects.
"""

from __future__ import annotations

from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "coffee_tracker"

PLATFORMS: Final[list[Platform]] = [
    Platform.BUTTON,
    Platform.DATETIME,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.TODO,
]

# --- Persistence -----------------------------------------------------------

STORAGE_VERSION: Final = 1
STORAGE_MINOR_VERSION: Final = 1
STORAGE_KEY_FMT: Final = "coffee_tracker.{entry_id}"
SAVE_DELAY: Final = 1

KEY_SHOTS: Final = "shots"
KEY_BEANS_OPTIONS: Final = "beans_options"
KEY_MAINTENANCE: Final = "maintenance"
KEY_TOTAL_CUPS: Final = "total_cups"
KEY_CURRENT_BEANS: Final = "current_beans"
KEY_LAST: Final = "last"
KEY_CUPS_AT_LAST: Final = "cups_at_last"
KEY_UID: Final = "uid"
KEY_WHEN: Final = "when"
KEY_BEANS: Final = "beans"

# --- Domain vocabulary -----------------------------------------------------

MAINTENANCE_FILTER: Final = "filter"
MAINTENANCE_CLEAN: Final = "clean"
MAINTENANCE_DESCALE: Final = "descale"
MAINTENANCE_TYPES: Final[tuple[str, ...]] = (
    MAINTENANCE_FILTER,
    MAINTENANCE_CLEAN,
    MAINTENANCE_DESCALE,
)

#: Entity-key suffix per maintenance type. The bespoke build named the filter
#: helpers ``*_filter_change`` while clean/descale use the bare type, and the
#: entity keys must keep matching so the documented rename trick still works.
MAINTENANCE_SLUGS: Final[dict[str, str]] = {
    MAINTENANCE_FILTER: "filter_change",
    MAINTENANCE_CLEAN: "clean",
    MAINTENANCE_DESCALE: "descale",
}

DEFAULT_BEANS: Final = "Unknown"

UNIT_CUPS: Final = "cups"
UNIT_DAYS: Final = "days"

MANUFACTURER: Final = "Coffee Tracker"
MODEL: Final = "Coffee Machine"

# --- Config entry / options ------------------------------------------------

DEFAULT_NAME: Final = "Coffee Machine"

CONF_IMPORT_LEGACY: Final = "import_legacy"

CONF_START_HOUR: Final = "start_hour"
CONF_END_HOUR: Final = "end_hour"
CONF_CALENDAR_MONTHS: Final = "calendar_months"
CONF_BEANS: Final = "beans"

DEFAULT_START_HOUR: Final = 0
DEFAULT_END_HOUR: Final = 23
DEFAULT_CALENDAR_MONTHS: Final = 12

MIN_HOUR: Final = 0
MAX_HOUR: Final = 23
MIN_CALENDAR_MONTHS: Final = 1
MAX_CALENDAR_MONTHS: Final = 60
MIN_THRESHOLD: Final = 1
MAX_THRESHOLD: Final = 9999


def threshold_cups_key(maintenance_type: str) -> str:
    """Return the option key holding the cups threshold for a maintenance type."""
    return f"{maintenance_type}_cups"


def threshold_days_key(maintenance_type: str) -> str:
    """Return the option key holding the days threshold for a maintenance type."""
    return f"{maintenance_type}_days"


THRESHOLD_OPTION_KEYS: Final[tuple[str, ...]] = tuple(
    key
    for maintenance_type in MAINTENANCE_TYPES
    for key in (
        threshold_cups_key(maintenance_type),
        threshold_days_key(maintenance_type),
    )
)

# --- Services --------------------------------------------------------------

SERVICE_LOG_CUP: Final = "log_cup"
SERVICE_UNDO_CUP: Final = "undo_cup"
SERVICE_LOG_MAINTENANCE: Final = "log_maintenance"
SERVICE_ADD_BEAN_TYPE: Final = "add_bean_type"
SERVICE_IMPORT_SHOTS: Final = "import_shots"

SERVICES: Final[tuple[str, ...]] = (
    SERVICE_LOG_CUP,
    SERVICE_UNDO_CUP,
    SERVICE_LOG_MAINTENANCE,
    SERVICE_ADD_BEAN_TYPE,
    SERVICE_IMPORT_SHOTS,
)

ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
ATTR_DEVICE_ID: Final = "device_id"
ATTR_BEANS: Final = "beans"
ATTR_NAME: Final = "name"
ATTR_MAINTENANCE_TYPE: Final = "maintenance_type"
ATTR_SHOTS: Final = "shots"
ATTR_SET_TOTAL: Final = "set_total"
ATTR_WHEN: Final = "when"
ATTR_TIME_ZONE: Final = "time_zone"
ATTR_IMPORTED: Final = "imported"
ATTR_SKIPPED: Final = "skipped"
ATTR_TOTAL_CUPS: Final = "total_cups"

# --- Events ----------------------------------------------------------------

EVENT_CUP_LOGGED: Final = "coffee_tracker_cup_logged"
EVENT_CUP_UNDONE: Final = "coffee_tracker_cup_undone"
EVENT_MAINTENANCE_LOGGED: Final = "coffee_tracker_maintenance_logged"
EVENT_SHOTS_IMPORTED: Final = "coffee_tracker_shots_imported"

# --- Entity attributes -----------------------------------------------------

ATTR_CHART_START_HOUR: Final = "chart_start_hour"
ATTR_CHART_END_HOUR: Final = "chart_end_hour"
ATTR_CALENDAR_MONTHS: Final = "calendar_months"
ATTR_THRESHOLD_CUPS: Final = "threshold_cups"
ATTR_THRESHOLD_DAYS: Final = "threshold_days"
ATTR_WARNING: Final = "warning"

# --- Frontend --------------------------------------------------------------

FRONTEND_URL_BASE: Final = "/coffee_tracker"
FRONTEND_SCRIPT: Final = "coffee-tracker-frontend.js"
FRONTEND_URL: Final = f"{FRONTEND_URL_BASE}/{FRONTEND_SCRIPT}"
FRONTEND_DIR: Final = "frontend"

DATA_FRONTEND_REGISTERED: Final = "frontend_registered"
ISSUE_FRONTEND_REGISTRATION_FAILED: Final = "frontend_registration_failed"

# --- Legacy (bespoke) entities used by the optional import step ------------

LEGACY_COUNTER: Final = "counter.coffee_log_cup"
LEGACY_TODO: Final = "todo.coffee_shot_log"
LEGACY_BEANS_SELECT: Final = "input_select.coffee_current_beans"

LEGACY_PROBE_ENTITIES: Final[tuple[str, ...]] = (
    LEGACY_COUNTER,
    LEGACY_TODO,
    LEGACY_BEANS_SELECT,
)

LEGACY_LAST_ENTITIES: Final[dict[str, str]] = {
    MAINTENANCE_FILTER: "input_datetime.coffee_last_filter_change",
    MAINTENANCE_CLEAN: "input_datetime.coffee_last_clean",
    MAINTENANCE_DESCALE: "input_datetime.coffee_last_descale",
}

LEGACY_CUPS_AT_LAST_ENTITIES: Final[dict[str, str]] = {
    MAINTENANCE_FILTER: "input_number.coffee_cups_at_last_filter_change",
    MAINTENANCE_CLEAN: "input_number.coffee_cups_at_last_clean",
    MAINTENANCE_DESCALE: "input_number.coffee_cups_at_last_descale",
}
