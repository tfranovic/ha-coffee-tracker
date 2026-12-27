"""Store-backed coordinator for the Coffee Tracker integration.

The coordinator is the single writer of the config entry's ``Store``. Every
mutation follows the same shape: mutate ``self._data`` -> ``async_delay_save``
-> ``async_set_updated_data(self._compute())`` -> fire the documented event.

All derived maths lives in :meth:`CoffeeTrackerCoordinator._compute`, which is
pure with respect to ``self._data`` and ``dt_util.now()``. Nothing period
related is persisted, so a restart or a reload cannot drift.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import (
    ServiceValidationError,
    UnsupportedStorageVersionError,
)
from homeassistant.helpers.event import (
    async_track_point_in_time,
    async_track_time_change,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_IMPORTED,
    ATTR_SKIPPED,
    ATTR_TOTAL_CUPS,
    CONF_CALENDAR_MONTHS,
    CONF_END_HOUR,
    CONF_START_HOUR,
    DEFAULT_BEANS,
    DEFAULT_CALENDAR_MONTHS,
    DEFAULT_END_HOUR,
    DEFAULT_START_HOUR,
    DOMAIN,
    EVENT_CUP_LOGGED,
    EVENT_CUP_UNDONE,
    EVENT_MAINTENANCE_LOGGED,
    EVENT_SHOTS_IMPORTED,
    KEY_BEANS,
    KEY_BEANS_OPTIONS,
    KEY_CUPS_AT_LAST,
    KEY_CURRENT_BEANS,
    KEY_LAST,
    KEY_MAINTENANCE,
    KEY_SHOTS,
    KEY_TOTAL_CUPS,
    KEY_UID,
    KEY_WHEN,
    MAINTENANCE_TYPES,
    SAVE_DELAY,
    STORAGE_KEY_FMT,
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
    threshold_cups_key,
    threshold_days_key,
)

_LOGGER = logging.getLogger(__name__)

SECONDS_PER_DAY = 86400

type CoffeeTrackerConfigEntry = ConfigEntry[CoffeeTrackerCoordinator]


@dataclass(frozen=True, slots=True)
class ShotStat:
    """A single logged shot."""

    uid: str
    when: datetime
    beans: str


@dataclass(frozen=True, slots=True)
class MaintenanceStat:
    """Derived state for one maintenance type."""

    last: datetime | None
    cups_at_last: int
    cups_since: int
    days_since: int | None
    threshold_cups: int | None
    threshold_days: int | None
    warning: bool


@dataclass(frozen=True, slots=True)
class CoffeeStats:
    """The full derived state published to every entity."""

    total_cups: int
    cups_today: int
    cups_this_week: int
    cups_this_month: int
    current_beans: str | None
    beans_options: tuple[str, ...]
    shots: tuple[ShotStat, ...]
    maintenance: Mapping[str, MaintenanceStat]
    start_hour: int
    end_hour: int
    calendar_months: int


@dataclass(frozen=True, slots=True)
class ImportResult:
    """Summary of an :meth:`CoffeeTrackerCoordinator.async_import_shots` run."""

    imported: int
    skipped: int
    total_cups: int


def _localise(value: datetime) -> datetime:
    """Return ``value`` as an aware datetime, assuming local time when naive."""
    if value.tzinfo is None:
        return value.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return value


def _keep_zone(value: datetime, previous: datetime) -> datetime:
    """Express a corrected timestamp at the UTC offset of the shot it replaces.

    A shot's offset records the local time where it was logged, which the charts
    bucket by. An edit arrives in the editor's zone, so it must not relocate the
    shot. Shots logged in Home Assistant's own zone use that zone's rules, so a
    correction across a DST change gets the right offset.
    """
    value = _localise(value)
    if previous.utcoffset() == dt_util.as_local(previous).utcoffset():
        return dt_util.as_local(value)
    return value.astimezone(previous.tzinfo)


def _parse_when(value: Any) -> datetime | None:
    """Parse a stored/imported timestamp into an aware datetime, or ``None``."""
    if isinstance(value, datetime):
        return _localise(value)
    if isinstance(value, str):
        parsed = dt_util.parse_datetime(value)
        if parsed is not None:
            return _localise(parsed)
    return None


def _coerce_int(value: Any, default: int = 0) -> int:
    """Coerce a stored value to ``int``, falling back to ``default``."""
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _optional_int(value: Any) -> int | None:
    """Coerce an option value to ``int``; ``None``/blank stays ``None``."""
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _option_int(options: Mapping[str, Any], key: str, default: int) -> int:
    """Read an integer option, falling back to ``default`` when unset."""
    value = _optional_int(options.get(key))
    return default if value is None else value


def _empty_data() -> dict[str, Any]:
    """Return the seed shape for a fresh config entry."""
    return {
        KEY_SHOTS: [],
        KEY_BEANS_OPTIONS: [],
        KEY_MAINTENANCE: {
            maintenance_type: {KEY_LAST: None, KEY_CUPS_AT_LAST: 0}
            for maintenance_type in MAINTENANCE_TYPES
        },
        KEY_TOTAL_CUPS: 0,
        KEY_CURRENT_BEANS: None,
    }


def _log_unsupported_version(key: str, major: int, minor: int | None) -> None:
    """Log the branded, actionable refusal for a store from a newer release."""
    _LOGGER.error(
        "Cannot load %s from storage version %s: it was written by a newer "
        "version of Coffee Tracker; upgrade the integration or restore a "
        "backup (refusing to truncate the shot ledger)",
        key,
        major if minor is None else f"{major}.{minor}",
    )


class CoffeeTrackerStore(Store[dict[str, Any]]):
    """Store subclass carrying the migration hook from day one."""

    async def async_load(self) -> dict[str, Any] | None:
        """Load the stored data, branding Home Assistant's own version refusal.

        ``Store._async_load_data`` enforces ``_max_readable_version`` itself and
        raises :class:`UnsupportedStorageVersionError` *before* it would ever
        call :meth:`_async_migrate_func`, so a **major** version newer than
        ``STORAGE_VERSION`` never reaches the guard below — only a too-new minor
        version does. Log the Coffee Tracker-branded, actionable error on that
        path too, then let Home Assistant's error propagate so setup fails
        loudly instead of truncating the shot ledger.
        """
        try:
            return await super().async_load()
        except UnsupportedStorageVersionError as err:
            _log_unsupported_version(self.key, err.found_version, None)
            raise

    async def _async_migrate_func(
        self,
        old_major_version: int,
        old_minor_version: int,
        old_data: dict[str, Any],
    ) -> dict[str, Any]:
        """Migrate stored data to the current version.

        Version ``(1, 1)`` is the only shape that has ever shipped, so this is
        an identity migration. Anything newer than the running code is an error
        rather than a silent truncation of the shot ledger. In practice only a
        too-new *minor* version arrives here; a too-new major is refused by
        ``Store`` itself (see :meth:`async_load`).
        """
        if old_major_version > STORAGE_VERSION or (
            old_major_version == STORAGE_VERSION
            and old_minor_version > STORAGE_MINOR_VERSION
        ):
            _log_unsupported_version(self.key, old_major_version, old_minor_version)
            raise ValueError(
                f"Unsupported coffee_tracker storage version "
                f"{old_major_version}.{old_minor_version}"
            )
        return old_data


class CoffeeTrackerCoordinator(DataUpdateCoordinator[CoffeeStats]):
    """Own the Store, all mutations and the derived statistics."""

    config_entry: CoffeeTrackerConfigEntry

    def __init__(self, hass: HomeAssistant, entry: CoffeeTrackerConfigEntry) -> None:
        """Initialise the coordinator for a config entry."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=None,
        )
        self._store = CoffeeTrackerStore(
            hass,
            STORAGE_VERSION,
            STORAGE_KEY_FMT.format(entry_id=entry.entry_id),
            minor_version=STORAGE_MINOR_VERSION,
        )
        self._data: dict[str, Any] = _empty_data()
        #: True while a debounced Store write is still outstanding.
        self._pending_save = False
        self._unsub_midnight: CALLBACK_TYPE | None = None
        self._unsub_flip: CALLBACK_TYPE | None = None
        #: Populated by ``async_setup_entry`` from the manifest version.
        self.sw_version: str | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def async_load(self) -> None:
        """Read the Store, normalise it, publish stats and arm the listeners."""
        stored = await self._store.async_load()
        self._data = self._normalise(stored)
        self.async_set_updated_data(self._compute())
        self.config_entry.async_on_unload(self.async_shutdown_listeners)
        self._async_schedule_boundaries()

    async def async_flush_pending_save(self) -> None:
        """Write an outstanding debounced Store save out immediately.

        ``Store.async_delay_save`` only flushes on ``EVENT_HOMEASSISTANT_STOP``
        / ``EVENT_HOMEASSISTANT_FINAL_WRITE``, never on a config entry unload.
        Without this, any mutation made inside the ``SAVE_DELAY`` window is lost
        when the entry is unloaded or reloaded, because the reload builds a new
        ``Store``/coordinator that re-reads the still-stale file. ``async_save``
        also cancels the pending debounce, so this never double-writes.
        """
        if not self._pending_save:
            return
        self._pending_save = False
        await self._store.async_save(self._data_to_dict())

    @callback
    def async_shutdown_listeners(self) -> None:
        """Cancel the time-boundary listeners."""
        if self._unsub_midnight is not None:
            self._unsub_midnight()
            self._unsub_midnight = None
        if self._unsub_flip is not None:
            self._unsub_flip()
            self._unsub_flip = None

    @callback
    def async_options_updated(self) -> None:
        """Recompute after an options change without reloading the entry."""
        self.async_set_updated_data(self._compute())

    async def _async_update_data(self) -> CoffeeStats:
        """Return freshly computed statistics (there is nothing to fetch)."""
        return self._compute()

    @property
    def store_data(self) -> dict[str, Any]:
        """Return the JSON-serialisable Store payload (for diagnostics)."""
        return self._data_to_dict()

    # ------------------------------------------------------------------
    # Persistence helpers
    # ------------------------------------------------------------------

    def _normalise(self, stored: dict[str, Any] | None) -> dict[str, Any]:
        """Return a well-formed internal state from raw Store contents."""
        data = _empty_data()
        if not stored:
            return data

        shots: list[dict[str, Any]] = []
        for raw in stored.get(KEY_SHOTS) or []:
            if not isinstance(raw, Mapping):
                continue
            when = _parse_when(raw.get(KEY_WHEN))
            if when is None:
                _LOGGER.warning(
                    "Dropping stored shot with an unparsable timestamp: %s",
                    raw.get(KEY_WHEN),
                )
                continue
            beans = str(raw.get(KEY_BEANS) or "").strip() or DEFAULT_BEANS
            uid = str(raw.get(KEY_UID) or "") or uuid4().hex
            shots.append({KEY_UID: uid, KEY_WHEN: when, KEY_BEANS: beans})
        shots.sort(key=lambda shot: shot[KEY_WHEN])
        data[KEY_SHOTS] = shots

        data[KEY_BEANS_OPTIONS] = _dedupe(stored.get(KEY_BEANS_OPTIONS) or [])

        stored_maintenance = stored.get(KEY_MAINTENANCE) or {}
        for maintenance_type in MAINTENANCE_TYPES:
            raw_entry = stored_maintenance.get(maintenance_type) or {}
            data[KEY_MAINTENANCE][maintenance_type] = {
                KEY_LAST: _parse_when(raw_entry.get(KEY_LAST)),
                KEY_CUPS_AT_LAST: max(0, _coerce_int(raw_entry.get(KEY_CUPS_AT_LAST))),
            }

        data[KEY_TOTAL_CUPS] = max(0, _coerce_int(stored.get(KEY_TOTAL_CUPS)))

        current = stored.get(KEY_CURRENT_BEANS)
        current = str(current).strip() if current is not None else ""
        data[KEY_CURRENT_BEANS] = current or None
        return data

    def _data_to_dict(self) -> dict[str, Any]:
        """Serialise the internal state into the Store's JSON shape."""
        return {
            KEY_SHOTS: [
                {
                    KEY_UID: shot[KEY_UID],
                    KEY_WHEN: shot[KEY_WHEN].isoformat(),
                    KEY_BEANS: shot[KEY_BEANS],
                }
                for shot in self._data[KEY_SHOTS]
            ],
            KEY_BEANS_OPTIONS: list(self._data[KEY_BEANS_OPTIONS]),
            KEY_MAINTENANCE: {
                maintenance_type: {
                    KEY_LAST: (
                        entry[KEY_LAST].isoformat()
                        if entry[KEY_LAST] is not None
                        else None
                    ),
                    KEY_CUPS_AT_LAST: entry[KEY_CUPS_AT_LAST],
                }
                for maintenance_type, entry in self._data[KEY_MAINTENANCE].items()
            },
            KEY_TOTAL_CUPS: self._data[KEY_TOTAL_CUPS],
            KEY_CURRENT_BEANS: self._data[KEY_CURRENT_BEANS],
        }

    @callback
    def _async_persist(self) -> None:
        """Debounce a Store write and publish freshly computed statistics."""
        self._store.async_delay_save(self._data_to_dict, SAVE_DELAY)
        self._pending_save = True
        self.async_set_updated_data(self._compute())

    def _sort_shots(self) -> None:
        """Keep the ledger sorted ascending by timestamp."""
        self._data[KEY_SHOTS].sort(key=lambda shot: shot[KEY_WHEN])

    def _validate_maintenance_type(self, maintenance_type: str) -> None:
        """Raise when ``maintenance_type`` is not one of the known types."""
        if maintenance_type not in MAINTENANCE_TYPES:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_maintenance_type",
                translation_placeholders={"maintenance_type": str(maintenance_type)},
            )

    # ------------------------------------------------------------------
    # Derived statistics
    # ------------------------------------------------------------------

    def _compute(self) -> CoffeeStats:
        """Compute the published statistics. Pure; the only derived-math site."""
        now = dt_util.now()
        day0 = dt_util.start_of_local_day(now)
        week0 = day0 - timedelta(days=day0.weekday())
        month0 = day0.replace(day=1)

        shots = tuple(
            ShotStat(uid=shot[KEY_UID], when=shot[KEY_WHEN], beans=shot[KEY_BEANS])
            for shot in self._data[KEY_SHOTS]
        )
        total_cups = max(0, int(self._data[KEY_TOTAL_CUPS]))
        options = self.config_entry.options

        maintenance: dict[str, MaintenanceStat] = {}
        for maintenance_type in MAINTENANCE_TYPES:
            entry = self._data[KEY_MAINTENANCE][maintenance_type]
            last: datetime | None = entry[KEY_LAST]
            cups_at_last = int(entry[KEY_CUPS_AT_LAST])
            cups_since = max(0, total_cups - cups_at_last)
            days_since = (
                None
                if last is None
                else max(0, int((now - last).total_seconds() // SECONDS_PER_DAY))
            )
            threshold_cups = _optional_int(
                options.get(threshold_cups_key(maintenance_type))
            )
            threshold_days = _optional_int(
                options.get(threshold_days_key(maintenance_type))
            )
            warning = (threshold_cups is not None and cups_since >= threshold_cups) or (
                threshold_days is not None
                and days_since is not None
                and days_since >= threshold_days
            )
            maintenance[maintenance_type] = MaintenanceStat(
                last=last,
                cups_at_last=cups_at_last,
                cups_since=cups_since,
                days_since=days_since,
                threshold_cups=threshold_cups,
                threshold_days=threshold_days,
                warning=warning,
            )

        return CoffeeStats(
            total_cups=total_cups,
            cups_today=sum(1 for shot in shots if shot.when >= day0),
            cups_this_week=sum(1 for shot in shots if shot.when >= week0),
            cups_this_month=sum(1 for shot in shots if shot.when >= month0),
            current_beans=self._data[KEY_CURRENT_BEANS],
            beans_options=tuple(self._data[KEY_BEANS_OPTIONS]),
            shots=shots,
            maintenance=maintenance,
            start_hour=_option_int(options, CONF_START_HOUR, DEFAULT_START_HOUR),
            end_hour=_option_int(options, CONF_END_HOUR, DEFAULT_END_HOUR),
            calendar_months=_option_int(
                options, CONF_CALENDAR_MONTHS, DEFAULT_CALENDAR_MONTHS
            ),
        )

    # ------------------------------------------------------------------
    # Time-boundary listeners
    # ------------------------------------------------------------------

    @callback
    def _async_schedule_boundaries(self) -> None:
        """Arm the local-midnight tick and the days-since flip timer."""
        if self._unsub_midnight is None:
            self._unsub_midnight = async_track_time_change(
                self.hass, self._handle_midnight, hour=0, minute=0, second=0
            )
            _LOGGER.debug(
                "%s: midnight recompute listener armed (local time zone %s)",
                self.config_entry.entry_id,
                dt_util.DEFAULT_TIME_ZONE,
            )
        self._async_schedule_flip()

    @callback
    def _async_schedule_flip(self) -> None:
        """(Re-)arm the single point-in-time listener for the next day flip."""
        if self._unsub_flip is not None:
            self._unsub_flip()
            self._unsub_flip = None
        when = self._next_flip_time()
        if when is None:
            _LOGGER.debug(
                "%s: no maintenance timestamps set; days_since flip timer idle",
                self.config_entry.entry_id,
            )
            return
        self._unsub_flip = async_track_point_in_time(self.hass, self._handle_flip, when)
        _LOGGER.debug(
            "%s: next days_since flip scheduled for %s",
            self.config_entry.entry_id,
            when.isoformat(),
        )

    def _next_flip_time(self) -> datetime | None:
        """Return the earliest upcoming ``days_since`` anniversary, if any."""
        now = dt_util.now()
        candidates: list[datetime] = []
        for maintenance_type in MAINTENANCE_TYPES:
            last: datetime | None = self._data[KEY_MAINTENANCE][maintenance_type][
                KEY_LAST
            ]
            if last is None:
                continue
            elapsed = max(0, int((now - last).total_seconds() // SECONDS_PER_DAY))
            candidates.append(last + timedelta(days=elapsed + 1))
        return min(candidates) if candidates else None

    @callback
    def _handle_midnight(self, now: datetime) -> None:
        """Recompute period sensors at local midnight."""
        _LOGGER.debug(
            "%s: boundary recompute (midnight) at %s",
            self.config_entry.entry_id,
            now.isoformat(),
        )
        self.async_set_updated_data(self._compute())

    @callback
    def _handle_flip(self, now: datetime) -> None:
        """Recompute at a ``days_since`` anniversary and re-arm the timer."""
        self._unsub_flip = None
        _LOGGER.debug(
            "%s: boundary recompute (days_since_flip) at %s",
            self.config_entry.entry_id,
            now.isoformat(),
        )
        self.async_set_updated_data(self._compute())
        self._async_schedule_flip()

    # ------------------------------------------------------------------
    # Mutations
    # ------------------------------------------------------------------

    async def async_log_cup(
        self, beans: str | None = None, *, time_zone: str | None = None
    ) -> ShotStat:
        """Append a shot, increment the total and fire ``cup_logged``.

        ``time_zone`` is where the cup is logged. It only decides the UTC offset
        ``when`` is stored with, never the instant.
        """
        # ``None`` (unset or unknown zone) makes ``now`` use the local zone.
        tzinfo = await dt_util.async_get_time_zone(time_zone) if time_zone else None
        explicit = beans is not None and beans.strip() != ""
        name = (
            beans or self._data[KEY_CURRENT_BEANS] or DEFAULT_BEANS
        ).strip() or DEFAULT_BEANS
        if explicit and name not in self._data[KEY_BEANS_OPTIONS]:
            # A per-shot override widens the option list but never changes the
            # current selection.
            self._data[KEY_BEANS_OPTIONS].append(name)

        shot = {KEY_UID: uuid4().hex, KEY_WHEN: dt_util.now(tzinfo), KEY_BEANS: name}
        self._data[KEY_SHOTS].append(shot)
        self._sort_shots()
        self._data[KEY_TOTAL_CUPS] = max(0, int(self._data[KEY_TOTAL_CUPS])) + 1
        self._async_persist()

        self.hass.bus.async_fire(
            EVENT_CUP_LOGGED,
            {
                "entry_id": self.config_entry.entry_id,
                "uid": shot[KEY_UID],
                "beans": name,
                "when": shot[KEY_WHEN].isoformat(),
                ATTR_TOTAL_CUPS: self._data[KEY_TOTAL_CUPS],
            },
        )
        return ShotStat(uid=shot[KEY_UID], when=shot[KEY_WHEN], beans=name)

    async def async_undo_cup(self) -> ShotStat | None:
        """Remove the newest shot and decrement the total (floored at zero)."""
        shots: list[dict[str, Any]] = self._data[KEY_SHOTS]
        total = max(0, int(self._data[KEY_TOTAL_CUPS]))
        if not shots and total == 0:
            return None

        removed: ShotStat | None = None
        if shots:
            # The ledger is kept sorted ascending, so the newest shot by
            # timestamp is the last element regardless of bean type.
            raw = shots.pop()
            removed = ShotStat(
                uid=raw[KEY_UID], when=raw[KEY_WHEN], beans=raw[KEY_BEANS]
            )
        self._data[KEY_TOTAL_CUPS] = max(0, total - 1)
        self._async_persist()

        self.hass.bus.async_fire(
            EVENT_CUP_UNDONE,
            {
                "entry_id": self.config_entry.entry_id,
                "uid": removed.uid if removed else None,
                "beans": removed.beans if removed else None,
                ATTR_TOTAL_CUPS: self._data[KEY_TOTAL_CUPS],
            },
        )
        return removed

    async def async_log_maintenance(self, maintenance_type: str) -> None:
        """Stamp ``now`` and snapshot the total for a maintenance type."""
        self._validate_maintenance_type(maintenance_type)
        now = dt_util.now()
        total = max(0, int(self._data[KEY_TOTAL_CUPS]))
        self._data[KEY_MAINTENANCE][maintenance_type] = {
            KEY_LAST: now,
            KEY_CUPS_AT_LAST: total,
        }
        self._async_persist()
        self._async_schedule_flip()

        self.hass.bus.async_fire(
            EVENT_MAINTENANCE_LOGGED,
            {
                "entry_id": self.config_entry.entry_id,
                "maintenance_type": maintenance_type,
                "last": now.isoformat(),
                KEY_CUPS_AT_LAST: total,
            },
        )

    async def async_set_maintenance_last(
        self, maintenance_type: str, value: datetime
    ) -> None:
        """Correct the ``last`` timestamp without touching ``cups_at_last``."""
        self._validate_maintenance_type(maintenance_type)
        self._data[KEY_MAINTENANCE][maintenance_type][KEY_LAST] = _localise(value)
        self._async_persist()
        self._async_schedule_flip()

    async def async_import_maintenance(
        self,
        maintenance_type: str,
        *,
        last: datetime | None = None,
        cups_at_last: int | None = None,
    ) -> None:
        """Seed one maintenance record from the legacy helper setup.

        Import-only counterpart of :meth:`async_log_maintenance`: it can set
        ``cups_at_last`` (which a user-facing date correction must never do) and
        tolerates either half of the pair being absent.
        """
        self._validate_maintenance_type(maintenance_type)
        record = self._data[KEY_MAINTENANCE][maintenance_type]
        if last is not None:
            record[KEY_LAST] = _localise(last)
        if cups_at_last is not None:
            record[KEY_CUPS_AT_LAST] = max(0, int(cups_at_last))
        self._async_persist()
        self._async_schedule_flip()

    async def async_add_bean_type(self, name: str) -> bool:
        """Add a bean type (trimmed, deduped) and select it. True when new."""
        trimmed = (name or "").strip()
        if not trimmed:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_bean_name",
                translation_placeholders={"name": str(name)},
            )
        added = trimmed not in self._data[KEY_BEANS_OPTIONS]
        if added:
            self._data[KEY_BEANS_OPTIONS].append(trimmed)
        self._data[KEY_CURRENT_BEANS] = trimmed
        self._async_persist()
        return added

    async def async_set_bean_options(self, names: Sequence[str]) -> None:
        """Replace the bean list wholesale and re-point the current selection."""
        options = _dedupe(names)
        self._data[KEY_BEANS_OPTIONS] = options
        current = self._data[KEY_CURRENT_BEANS]
        if current not in options:
            self._data[KEY_CURRENT_BEANS] = options[0] if options else None
        self._async_persist()

    async def async_select_beans(self, name: str) -> None:
        """Select an existing bean type."""
        trimmed = (name or "").strip()
        if trimmed not in self._data[KEY_BEANS_OPTIONS]:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_bean_name",
                translation_placeholders={"name": str(name)},
            )
        self._data[KEY_CURRENT_BEANS] = trimmed
        self._async_persist()

    async def async_import_shots(
        self, shots: Sequence[Mapping[str, Any]], set_total: int | None = None
    ) -> ImportResult:
        """Idempotently merge shots into the ledger and rebuild the total."""
        seen = {
            (dt_util.as_utc(shot[KEY_WHEN]), shot[KEY_BEANS].strip())
            for shot in self._data[KEY_SHOTS]
        }
        imported = 0
        skipped = 0
        for candidate in shots:
            when = _parse_when(candidate.get(KEY_WHEN))
            if when is None:
                _LOGGER.warning(
                    "Skipping imported shot with an unparsable timestamp: %s",
                    candidate.get(KEY_WHEN),
                )
                skipped += 1
                continue
            beans = str(candidate.get(KEY_BEANS) or "").strip() or DEFAULT_BEANS
            key = (dt_util.as_utc(when), beans)
            if key in seen:
                skipped += 1
                continue
            seen.add(key)
            self._data[KEY_SHOTS].append(
                {KEY_UID: uuid4().hex, KEY_WHEN: when, KEY_BEANS: beans}
            )
            if beans not in self._data[KEY_BEANS_OPTIONS]:
                self._data[KEY_BEANS_OPTIONS].append(beans)
            imported += 1

        self._sort_shots()
        if set_total is not None:
            total = max(0, int(set_total))
        else:
            total = max(
                max(0, int(self._data[KEY_TOTAL_CUPS])), len(self._data[KEY_SHOTS])
            )
        self._data[KEY_TOTAL_CUPS] = total
        self._async_persist()

        # Deliberately one summary event, never per-shot events.
        self.hass.bus.async_fire(
            EVENT_SHOTS_IMPORTED,
            {
                "entry_id": self.config_entry.entry_id,
                ATTR_IMPORTED: imported,
                ATTR_SKIPPED: skipped,
                ATTR_TOTAL_CUPS: total,
            },
        )
        return ImportResult(imported=imported, skipped=skipped, total_cups=total)

    async def async_update_shot(
        self,
        uid: str,
        *,
        summary: str | None = None,
        when: datetime | None = None,
    ) -> None:
        """Retag and/or re-time one ledger row. ``total_cups`` is untouched."""
        shot = next((row for row in self._data[KEY_SHOTS] if row[KEY_UID] == uid), None)
        if shot is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_shot",
                translation_placeholders={"uid": str(uid)},
            )
        if summary is not None:
            trimmed = summary.strip()
            if not trimmed:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="invalid_bean_name",
                    translation_placeholders={"name": str(summary)},
                )
            # A retag is per shot: it does not widen ``beans_options``.
            shot[KEY_BEANS] = trimmed
        if when is not None:
            shot[KEY_WHEN] = _keep_zone(when, shot[KEY_WHEN])
        self._sort_shots()
        self._async_persist()

    async def async_delete_shots(self, uids: Iterable[str]) -> None:
        """Delete ledger rows. ``total_cups`` is deliberately unchanged."""
        drop = set(uids)
        if not drop:
            return
        self._data[KEY_SHOTS] = [
            shot for shot in self._data[KEY_SHOTS] if shot[KEY_UID] not in drop
        ]
        self._async_persist()


def _dedupe(names: Sequence[str] | Iterable[Any]) -> list[str]:
    """Trim, drop empties and dedupe (order preserving, case sensitive)."""
    out: list[str] = []
    for raw in names:
        trimmed = str(raw).strip()
        if trimmed and trimmed not in out:
            out.append(trimmed)
    return out
