# Coffee Tracker

[![hassfest](https://github.com/tfranovic/ha-coffee-tracker/actions/workflows/hassfest.yaml/badge.svg)](https://github.com/tfranovic/ha-coffee-tracker/actions/workflows/hassfest.yaml)
[![HACS](https://github.com/tfranovic/ha-coffee-tracker/actions/workflows/hacs.yaml/badge.svg)](https://github.com/tfranovic/ha-coffee-tracker/actions/workflows/hacs.yaml)
[![Tests](https://github.com/tfranovic/ha-coffee-tracker/actions/workflows/test.yaml/badge.svg)](https://github.com/tfranovic/ha-coffee-tracker/actions/workflows/test.yaml)

Track the cups your coffee machine pulls, in Home Assistant, without a pile of
helpers.

One config entry per machine gives you lifetime and period totals, a per-shot
ledger tagged with the beans you used, filter / cleaning / descaling counters
with optional thresholds, five services (so an NFC tag can log a cup in one
line), a bundled statistics card and a dashboard strategy that builds the whole
dashboard for you.

![The bundled card's calendar view: a year of cups as a GitHub-style heatmap](docs/images/card-calendar.png)

## Screenshots

The bundled `coffee-tracker-card` has four views. The dashboard strategy places
all four on the generated dashboard, next to tiles for the counters, the bean
selector and the maintenance buttons. The images below use generated demo data.

| Weekday | Hourly |
|---|---|
| ![Cups by weekday](docs/images/card-weekday.png) | ![Cups by hour of day](docs/images/card-hourly.png) |

| Beans | Calendar (dark theme) |
|---|---|
| ![Cups per bean type, from the shot ledger](docs/images/card-beans.png) | ![Calendar view in a dark theme](docs/images/card-calendar-dark.png) |

---

## Contents

- [Screenshots](#screenshots)
- [Install](#install)
- [What you get](#what-you-get)
- [Services](#services)
- [Events](#events)
- [Maintenance thresholds](#maintenance-thresholds)
- [NFC shortcut](#nfc-shortcut)
- [Dashboard strategy](#dashboard-strategy)
- [The card](#the-card)
- [Options](#options)
- [Migrating from the bespoke helper setup](#migrating-from-the-bespoke-helper-setup)
- [Known divergences](#known-divergences)
- [Troubleshooting](#troubleshooting)

---

## Install

**Requirements:** Home Assistant **2025.12.0** or newer. No Python packages, no
YAML: the integration is set up entirely from the UI.

### HACS (recommended)

1. Open **HACS** → ⋮ (top right) → **Custom repositories**.
2. Add `https://github.com/tfranovic/ha-coffee-tracker` with the category
   **Integration**.
3. Search HACS for **Coffee Tracker**, open it and click **Download**. Pick the
   latest release.
4. **Restart Home Assistant** (*Settings → System → ⋮ → Restart*).
5. *Settings → Devices & services → **Add integration** →* search for
   **Coffee Tracker**, and give the machine a name (for example
   `Coffee Machine`). If the old helper-based setup is still present, the flow
   offers to import it: see
   [Migrating from the bespoke helper setup](#migrating-from-the-bespoke-helper-setup).

Updates show up in HACS like any other integration; download, then restart.

### Manual

1. Download the source of the [latest release](https://github.com/tfranovic/ha-coffee-tracker/releases/latest).
2. Copy `custom_components/coffee_tracker/` into your Home Assistant `config/`
   directory, so that you end up with
   `config/custom_components/coffee_tracker/manifest.json`. The File editor or
   Samba apps, or `scp` through the Terminal & SSH app, all work.
3. Restart Home Assistant, then add the integration as in step 5 above.

### After installing

- The bundled frontend module (card, card editor and dashboard strategy) is
  served and registered automatically. You do not need to add a Lovelace
  resource by hand.
- Add a ready-made dashboard: *Settings → Dashboards → Add dashboard →*
  **Coffee Tracker** (see [Dashboard strategy](#dashboard-strategy)).
- Point your NFC tag, button or shortcut at `coffee_tracker.log_cup` (see
  [NFC shortcut](#nfc-shortcut)).

### Uninstall

*Settings → Devices & services → Coffee Tracker → ⋮ → Delete*, then remove the
repository in HACS (or delete `config/custom_components/coffee_tracker/`) and
restart. See also the Lovelace-resource note under
[Known divergences](#known-divergences).

---

## What you get

One device per config entry, with 20 entities. Entity IDs are prefixed with the
machine name you chose (`Coffee Machine` → `coffee_machine`).

| Entity | Type | Notes |
|---|---|---|
| `sensor.<machine>_cups_total` | sensor | Lifetime cups. `state_class: total_increasing`, unit `cups`. This is the one long-term statistics are built on. |
| `sensor.<machine>_cups_today` | sensor | Resets at local midnight. |
| `sensor.<machine>_cups_this_week` | sensor | Resets Monday morning. |
| `sensor.<machine>_cups_this_month` | sensor | Resets on the 1st. |
| `sensor.<machine>_cups_since_filter_change` | sensor | Cups since the last water-filter change. Attributes: `threshold_cups`, `warning`. |
| `sensor.<machine>_cups_since_clean` | sensor | As above, for cleaning. |
| `sensor.<machine>_cups_since_descale` | sensor | As above, for descaling. |
| `sensor.<machine>_days_since_filter_change` | sensor | Whole days, `unknown` until first logged. Attributes: `threshold_days`, `warning`. |
| `sensor.<machine>_days_since_clean` | sensor | As above. |
| `sensor.<machine>_days_since_descale` | sensor | As above. |
| `select.<machine>_beans` | select | The bean type new cups are tagged with. |
| `button.<machine>_log_cup` | button | Logs one cup. |
| `button.<machine>_undo_cup` | button | Removes the newest cup. |
| `button.<machine>_log_filter_change` | button | Stamps a filter change. |
| `button.<machine>_log_clean` | button | Stamps a cleaning cycle. |
| `button.<machine>_log_descale` | button | Stamps a descale. |
| `datetime.<machine>_last_filter_change` | datetime | Editable, for correcting a date. |
| `datetime.<machine>_last_clean` | datetime | Editable. |
| `datetime.<machine>_last_descale` | datetime | Editable. |
| `todo.<machine>_shot_log` | todo | The shot ledger, newest first. One item per cup: summary = beans, due = when. |

The period sensors are pure functions of the shot ledger and the current time —
they are recomputed on every restart, so downtime cannot make them drift.

The four cup sensors carry `total_increasing`; the six *since* sensors
deliberately carry **no** `state_class`, because they reset whenever you log
maintenance and would otherwise pollute long-term statistics.

---

## Services

All five take an optional target. With exactly one machine configured you can
omit it; with several, pass `config_entry_id` or `device_id`.

### `coffee_tracker.log_cup`

Appends a shot and increments the totals.

```yaml
action: coffee_tracker.log_cup
data:
  beans: Redhawk City Drug   # optional; defaults to the current selection
  time_zone: Europe/Zagreb   # optional; defaults to Home Assistant's time zone
```

`time_zone` is where you are logging the cup. The charts count every cup at the
local time where it was logged, so 11:00 in Zagreb lands in the 11 am bar even
when Home Assistant runs on New York time.

An unknown `beans` value is added to the bean list but does **not** change the
current selection — it is a per-cup override.

### `coffee_tracker.undo_cup`

Removes the newest shot by timestamp (whatever its bean type) and decrements the
total, never below zero. A no-op when there is nothing to undo.

```yaml
action: coffee_tracker.undo_cup
```

### `coffee_tracker.log_maintenance`

Stamps a maintenance job as done *now* and snapshots the current cup total,
resetting that job's cups-since and days-since counters.

```yaml
action: coffee_tracker.log_maintenance
data:
  maintenance_type: filter    # filter | clean | descale
```

### `coffee_tracker.add_bean_type`

Adds a bean type (trimmed, deduplicated on exact match) and selects it.

```yaml
action: coffee_tracker.add_bean_type
data:
  name: Redhawk City Drug
```

### `coffee_tracker.import_shots`

Bulk-imports shots. **Idempotent**: a candidate is skipped when a stored shot
has the same instant (compared in UTC) and the same trimmed bean name, so
re-running an import changes nothing. Fires no per-shot events — only one
summary event. Returns a response.

```yaml
action: coffee_tracker.import_shots
data:
  shots:
    - when: "2026-08-19T15:17:54-04:00"
      beans: Redhawk City Drug
    - when: "2026-08-20T09:02:00-04:00"
      beans: Redhawk City Drug
  set_total: 13     # optional; otherwise max(current total, ledger length)
response_variable: result
```

`result` is `{"imported": 2, "skipped": 0, "total_cups": 13}`.

---

## Events

Every mutation that matters fires an event on the bus, so you can automate on
top of the integration without polling states.

| Event | Payload |
|---|---|
| `coffee_tracker_cup_logged` | `entry_id`, `uid`, `beans`, `when` (ISO 8601), `total_cups` |
| `coffee_tracker_cup_undone` | `entry_id`, `uid`, `beans`, `total_cups` (`uid`/`beans` are `null` when only the total was corrected) |
| `coffee_tracker_maintenance_logged` | `entry_id`, `maintenance_type`, `last` (ISO 8601), `cups_at_last` |
| `coffee_tracker_shots_imported` | `entry_id`, `imported`, `skipped`, `total_cups` — one per import, never per shot |

Example — announce every milestone cup:

```yaml
automation:
  - alias: Coffee milestone
    triggers:
      - trigger: event
        event_type: coffee_tracker_cup_logged
    conditions:
      - condition: template
        value_template: "{{ trigger.event.data.total_cups % 100 == 0 }}"
    actions:
      - action: notify.persistent_notification
        data:
          title: Coffee milestone
          message: >-
            That was cup number {{ trigger.event.data.total_cups }}
            ({{ trigger.event.data.beans }}).
```

---

## Maintenance thresholds

Set a cups threshold, a days threshold, or both, per maintenance type in the
options flow (*Configure → Charts and maintenance thresholds*). Leave a field
blank to disable it.

The thresholds surface as attributes on the *since* sensors:

- `threshold_cups` / `threshold_days` — the configured value, or `null`.
- `warning` — `true` once **either** threshold is reached
  (`cups_since >= threshold_cups` or `days_since >= threshold_days`).

Both sensors for a maintenance type report the same `warning`, so you can key
off whichever is more convenient.

```yaml
automation:
  - alias: Water filter needs changing
    triggers:
      - trigger: state
        entity_id: sensor.coffee_machine_cups_since_filter_change
        attribute: warning
        to: true
    actions:
      - action: notify.mobile_app_phone
        data:
          title: Coffee machine
          message: >-
            {{ state_attr('sensor.coffee_machine_cups_since_filter_change', 'warning')
               and 'Time to change the water filter' }}
            ({{ states('sensor.coffee_machine_cups_since_filter_change') }} cups,
            {{ states('sensor.coffee_machine_days_since_filter_change') }} days).
```

---

## NFC shortcut

Stick an NFC tag on the machine and have it call the service directly:

```yaml
automation:
  - alias: Coffee tag
    triggers:
      - trigger: tag
        tag_id: <your-tag-id>
    actions:
      - action: coffee_tracker.log_cup
```

The same one-liner works from an iOS Shortcut, a Zigbee button, or anything else
that can call a service. These log in Home Assistant's own time zone unless they
pass `time_zone`.

---

## Dashboard strategy

The integration ships a dashboard strategy that builds a full dashboard from
your entities — no YAML to maintain, and it follows entity renames.

**Via the UI**: *Settings → Dashboards → Add dashboard →* pick **Coffee
Tracker**.

**Via YAML**, if the dialog does not offer it:

```yaml
strategy:
  type: custom:coffee-tracker
```

Optionally pin it to one machine:

```yaml
strategy:
  type: custom:coffee-tracker
  entry_id: 01JABCDEF0123456789ABCDEFG
```

Without `entry_id` it generates one view per Coffee Tracker device. Each view
has five sections: **Cups** (period tiles plus log/undo buttons), **Activity**
(calendar, weekday and hourly charts), **Beans** (the selector, a field to add beans, the per-bean
chart and the shot history), **Maintenance** (three groups of last-done, cups
since, days since and a log button with a confirmation) and **Trends** (two
statistics graphs on the total sensor).

Entities are matched by their translation key first and by entity-ID suffix as a
fallback, so renaming an entity — including the statistics rename in the
migration below — does not break the dashboard. If an entity genuinely cannot be
found, that section is replaced by a card naming what is missing rather than
rendering broken tiles.

The hour window and calendar span come from the options flow: the coordinator
mirrors them onto `sensor.<machine>_cups_total` as `chart_start_hour`,
`chart_end_hour` and `calendar_months`, and the strategy reads them from there.

---

## The card

`custom:coffee-tracker-card` has four views. Add it from the card picker
("Coffee Tracker Card") and use the visual editor, or write YAML:

```yaml
type: custom:coffee-tracker-card
view: calendar
entity: sensor.coffee_machine_cups_total
title: Coffee
months: 12
```

| Option | Type | Default | Applies to | Meaning |
|---|---|---|---|---|
| `entity` | string | **required** | all | The total sensor for `calendar`/`weekday`/`hourly`; the **to-do entity** for `beans`. |
| `view` | string | `calendar` | all | `calendar`, `weekday`, `hourly` or `beans`. |
| `title` | string | none | all | Card header. `null` hides it. |
| `months` | number | `12` | `calendar` | How far back the calendar goes. |
| `days` | number | `365` | `weekday`, `hourly` | How much history to aggregate. |
| `start_hour` | integer 0–23 | `0` | `hourly` | First hour shown. Must not exceed `end_hour`. |
| `end_hour` | integer 0–23 | `23` | `hourly` | Last hour shown. |
| `color` | string | `#a9714b` | `weekday`, `hourly` | Bar colour. |

Every view reads the shot ledger through `todo.get_items`, so it is live. The
`calendar`, `weekday` and `hourly` views find the ledger on the same device as
the total sensor, and count each shot at the local time where it was logged. For
history from before the ledger's first shot they use the sensor's long-term
statistics, in Home Assistant's time zone.

Hover over or tap a bar in the `weekday`, `hourly` and `beans` views to see its
cups and their percentage of all the cups the view counted. In the `hourly` view
that includes cups outside the hours shown.

### The Log Cup card

`custom:coffee-tracker-log-card` is a tile that calls `coffee_tracker.log_cup`
with the time zone of the device you tap it on. The generated dashboard already
uses it. On a hand-built dashboard, use it in place of a plain tile for the *Log
cup* button, because a button press cannot carry a time zone:

```yaml
type: custom:coffee-tracker-log-card
entity: button.coffee_machine_log_cup
name: Log Cup
```

### The bean and shot history cards

Both are on the generated dashboard. On a hand-built one, add them as:

```yaml
type: custom:coffee-tracker-add-beans-card   # adds a bean type and selects it
entity: select.coffee_machine_beans
```

```yaml
type: custom:coffee-tracker-shots-card       # change beans or time, or delete
entity: todo.coffee_machine_shot_log
title: Shot History
```

The shot history offers the available beans as a drop-down, and shows and edits
each shot at the local time where it was logged.

---

## Options

*Settings → Devices & services → Coffee Tracker → Configure.*

**Charts and maintenance thresholds**

| Option | Default | Meaning |
|---|---|---|
| First hour shown | `0` | `chart_start_hour` for the hourly view. |
| Last hour shown | `23` | `chart_end_hour`. Must not be earlier than the first. |
| Calendar months | `12` | `calendar_months` for the calendar view. |
| `filter` / `clean` / `descale` cups threshold | unset | Cups before `warning` flips. |
| `filter` / `clean` / `descale` days threshold | unset | Days before `warning` flips. |

**Bean types** — add, rename or remove bean types in bulk. Removing the selected
type moves the selection to the first remaining one.

Changing options does **not** reload the entry: the entities keep their state
and never blip to `unavailable`.

---

## Migrating from the bespoke helper setup

If you built the counter/helpers/scripts/template-sensors version of this
tracker by hand, the integration can adopt it. Follow these steps **in order** —
step 6 is the one that preserves your long-term statistics history, and it only
works if step 5 was done first.

1. **Install the integration** (see [Install](#install)) and restart Home
   Assistant.
2. **Add the config entry**: *Settings → Devices & services → Add integration →
   Coffee Tracker*. Give the machine a name (for example `Coffee Machine`).
   > **Check the bean list before importing.** Options added to
   > `input_select.coffee_current_beans` with `input_select.set_options` (which
   > is what the old *Add Bean Type* script did) only last until the next
   > restart: they are never written to the helper's stored settings. Open
   > *Settings → Devices & services → Helpers → Coffee Current Beans* and make
   > sure every bean is listed there before you import. Bean names that appear
   > in the shot ledger are added back automatically either way.

3. **Accept the import step.** Because the bespoke entities still exist, the
   flow offers *Import the existing data*. Leave it enabled. The import runs
   exactly once, right after the entry is set up, and reads:

   | Bespoke helper | Becomes |
   |---|---|
   | `counter.coffee_log_cup` | the lifetime total |
   | `input_select.coffee_current_beans` | the bean list and current selection |
   | `input_datetime.coffee_last_filter_change` / `_clean` / `_descale` | the three `datetime.*_last_*` entities |
   | `input_number.coffee_cups_at_last_*` | the internal cups snapshots |
   | `todo.coffee_shot_log` | the shot ledger |

   Anything missing or unavailable is skipped with a `WARNING` in the log
   naming the entity; the import never aborts setup. Nothing is deleted — the
   old helpers keep running so you can compare.
4. **Verify the totals.** Check that `sensor.<machine>_cups_total` matches
   `counter.coffee_log_cup`, that the shot history in the new `todo.*_shot_log`
   matches the old list, and that the three maintenance dates carried over. If
   something is off, remove the config entry and start again from step 2 — the
   import is idempotent, so re-running it cannot double-count.
5. **Delete the bespoke `sensor.coffee_cups_total` template helper first.**
   Two entities cannot share an entity ID, so the old template sensor has to go
   before the new one can take its name. Delete the template sensor (or the
   whole template block) and reload template entities.
6. **Rename the integration's total sensor to `sensor.coffee_cups_total`.**
   *Settings → Devices & services → Coffee Tracker → the total sensor → gear
   icon → Entity ID*. Long-term statistics are keyed on the entity ID, so this
   step — and only this step — carries your whole cups-per-day/week history over
   to the new sensor. Home Assistant offers to migrate the statistics; say yes.
7. **Repoint the NFC shortcut** at `coffee_tracker.log_cup` instead of
   `counter.increment` / `script.log_coffee`:

   ```yaml
   action: coffee_tracker.log_cup
   data: {}
   ```

   With one machine configured no target is needed. Tap the tag once and check
   that the total goes up by one and a new row appears in the shot log.
8. **Retire the bespoke build** once you are happy, in this order:
   `automation.coffee_shot_ledger`, the four scripts (`script.log_coffee`,
   `script.log_filter_change`, `script.log_machine_clean`,
   `script.log_machine_descale`), the three `utility_meter` helpers
   (`sensor.coffee_cups_today` / `_this_week` / `_this_month`), the remaining
   template sensors (`sensor.coffee_cups_since_*`, `sensor.coffee_days_since_*`),
   `counter.coffee_log_cup`, `input_select.coffee_current_beans`, the three
   `input_datetime` helpers, the three `input_number` helpers, the `local_todo`
   config entry behind `todo.coffee_shot_log`, and finally the hand-registered
   `coffee-stats-card` Lovelace resource (*Settings → Dashboards → ⋮ →
   Resources*).
9. **Switch the dashboard** to the bundled strategy, or keep your hand-built
   view and repoint its cards at the new entity IDs.

---

## Known divergences

These are deliberate design decisions, not bugs.

- **Deleting a shot in the to-do UI does not decrement the cup total.** The
  ledger records *what* you drank; `total_cups` records *how many*. Ledger edits
  are retags and cleanup — use `coffee_tracker.undo_cup` (or the *Undo cup*
  button) to correct a miscount. This also keeps migration honest, where the
  counter said 13 and the ledger only had 5 rows.
- **You cannot create a to-do item.** `todo.add_item` is not supported on the
  shot log: a row created that way would have no matching increment and the two
  numbers would drift apart forever. Log cups with `coffee_tracker.log_cup`, the
  *Log cup* button, or `coffee_tracker.import_shots`.
- **The Trends graphs and the period sensors use Home Assistant's time zone.**
  Only the calendar, weekday and hourly views count a cup at the local time where
  it was logged, so a late-night cup abroad can fall on a different day in each.
  The Trends graphs also lag by up to about an hour, because long-term statistics
  are compiled roughly five minutes past each hour.
- **The calendar, weekday and hourly views count ledger rows.** Deleting a shot
  removes it from them, although the cup total is unchanged.
- **Uninstalling does not remove the Lovelace resource.** Home Assistant cannot
  unregister a static path, and removing the resource row while another config
  entry still needs it would break that dashboard. If you uninstall Coffee
  Tracker entirely, delete the `/coffee_tracker/coffee-tracker-frontend.js`
  resource by hand under *Settings → Dashboards → ⋮ → Resources*.

---

## Troubleshooting

**"Custom element doesn't exist: coffee-tracker-card"**

The frontend module did not get registered. In order:

1. Check *Settings → System → Repairs* for **"Coffee Tracker cards could not be
   registered"**. If it is there, both registration paths failed; add
   `/coffee_tracker/coffee-tracker-frontend.js` manually under *Settings →
   Dashboards → ⋮ → Resources* as a **JavaScript module** and restart.
2. Otherwise check the log for the `INFO` line
   `Coffee Tracker frontend registered as /coffee_tracker/coffee-tracker-frontend.js?v=… via …`.
   It names the path taken (`lovelace_resource` or `extra_js_url`). If it is
   there, the module *is* registered and you are looking at a stale browser
   cache — hard-reload once (Ctrl/Cmd + Shift + R).
3. Confirm the file is served: open
   `https://<your-ha>/coffee_tracker/coffee-tracker-frontend.js` directly.

**The charts are empty or behind**

The Trends graphs need long-term statistics, which are compiled about five
minutes past each hour. A brand-new install has nothing to show there until the
first compilation. The other charts and every tile are live.

**A period sensor did not roll over**

Enable debug logging and look for the boundary recompute lines:

```yaml
logger:
  logs:
    custom_components.coffee_tracker: debug
```

You should see `boundary recompute (midnight)` shortly after local midnight and
`next days_since flip scheduled for …` whenever a maintenance date changes.

**Anything else**

Download diagnostics (*Settings → Devices & services → Coffee Tracker → ⋮ →
Download diagnostics*) and attach them to an issue. Bean names and shot IDs are
redacted; counts, timestamps, options and the computed statistics are not.

---

## Licence

MIT © 2026 Tin Franovic
