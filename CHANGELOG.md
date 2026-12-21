# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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

[Unreleased]: https://github.com/tfranovic/ha-coffee-tracker/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/tfranovic/ha-coffee-tracker/compare/v0.1...v0.1.1
[0.1.0]: https://github.com/tfranovic/ha-coffee-tracker/releases/tag/v0.1
