# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.2] - 2026-12-28

### Added

- The tooltips on the weekday, hourly and beans charts show each bar's share of
  all the cups the chart counts, including cups in hours the hourly chart hides.

### Fixed

- Chart tooltips no longer stick out past the edge of the card.

## [0.2.1] - 2026-12-27

### Added

- `custom:coffee-tracker-add-beans-card`, a field and button that add a bean type
  and select it. The generated dashboard shows it under *Current Beans*.
- `custom:coffee-tracker-shots-card`, a shot history where the beans are picked
  from a drop-down of the available types. It replaces the to-do list card on the
  generated dashboard, and shows each shot at the local time it was logged.

### Fixed

- The charts update right after a shot is retagged or re-timed from the new card.

## [0.2.0] - 2026-12-27

### Added

- `coffee_tracker.log_cup` takes an optional `time_zone`, so a cup logged abroad
  keeps the local time it was pulled at.
- `custom:coffee-tracker-log-card`, a Log Cup tile that sends the time zone of
  the device it is tapped on. The generated dashboard uses it.

### Changed

- The calendar, weekday and hourly views count each shot at the local time where
  it was logged. They read the shot ledger, so they are live, and use long-term
  statistics only for history from before the ledger's first shot.

### Fixed

- Those views no longer shift cups to another hour or day when the browser and
  Home Assistant are in different time zones.
- Weekday labels are no longer a day off in browsers far ahead of UTC.
- Editing a shot in the to-do list keeps the UTC offset it was logged with.

## [0.1.1] - 2026-12-21

### Fixed

- The bundled card and dashboard strategy are now added to the dashboard
  resources in storage mode. The check read `mode` instead of Home Assistant's
  `resource_mode`, so it always fell back to `add_extra_js_url`.

## [0.1.0] - 2026-08-26

First release.

### Added

- Config flow with one entry (and one device) per coffee machine, plus an
  optional one-shot import of an existing counter/helpers/scripts setup.
- Store-backed coordinator: the shot ledger, the bean list, the maintenance
  records and the authoritative lifetime total, with all derived statistics
  recomputed from the ledger and the current time (no persisted period state,
  so restarts cannot drift).
- 20 entities per machine: 10 sensors (lifetime/today/week/month totals and
  cups-since / days-since per maintenance type), a beans selector, five buttons,
  three editable maintenance datetimes and the shot ledger as a to-do list.
- Five services — `log_cup`, `undo_cup`, `log_maintenance`, `add_bean_type` and
  the idempotent `import_shots` (which returns an `{imported, skipped,
  total_cups}` summary).
- Four events — `coffee_tracker_cup_logged`, `coffee_tracker_cup_undone`,
  `coffee_tracker_maintenance_logged` and `coffee_tracker_shots_imported`.
- Optional maintenance thresholds (cups and/or days per type) surfaced as
  `threshold_cups`, `threshold_days` and `warning` attributes on the six
  cups-since / days-since sensors.
- Options flow for the chart window, the calendar span, the thresholds and bulk
  editing of bean types — applied without reloading the entry.
- Bundled frontend module (plain JS, no build step): the
  `coffee-tracker-card` statistics card with calendar, weekday, hourly and beans
  views, its visual editor, and the `coffee-tracker` dashboard strategy that
  generates a full five-section dashboard per machine.
- Automatic frontend serving and Lovelace-resource registration, updated in
  place on a version bump, with an `add_extra_js_url` fallback and a repairs
  issue when both paths fail.
- Config-entry diagnostics with bean names and shot IDs redacted.
- Local-midnight and days-since-anniversary listeners so period and days-since
  values roll over without polling.

[Unreleased]: https://github.com/tfranovic/ha-coffee-tracker/compare/v0.2.2...HEAD
[0.2.2]: https://github.com/tfranovic/ha-coffee-tracker/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/tfranovic/ha-coffee-tracker/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/tfranovic/ha-coffee-tracker/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/tfranovic/ha-coffee-tracker/compare/v0.1...v0.1.1
[0.1.0]: https://github.com/tfranovic/ha-coffee-tracker/releases/tag/v0.1
