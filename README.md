# Coffee Tracker

A Home Assistant custom integration that tracks the cups of coffee your machine
pulls: lifetime and period totals, a per-shot ledger with bean types, and
filter / cleaning / descaling maintenance counters — plus a bundled dashboard
card and dashboard strategy.

> **Under construction.** The full documentation (install, entities, services,
> events, troubleshooting) lands with the 0.1.0 release. The migration
> procedure below is complete and ready to follow.

## Migrating from the bespoke helper setup

If you built the counter/helpers/scripts/template-sensors version of this
tracker by hand, the integration can adopt it. Follow these steps **in order** —
step 6 is the one that preserves your long-term statistics history, and it only
works if step 5 was done first.

1. **Install the integration** (HACS custom repository, or copy
   `custom_components/coffee_tracker/` into your config directory) and restart
   Home Assistant.
2. **Add the config entry**: *Settings → Devices & services → Add integration →
   Coffee Tracker*. Give the machine a name (for example `Coffee Machine`).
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
   step — and only this step — carries your whole cups-per-day/week history
   over to the new sensor. Home Assistant offers to migrate the statistics; say
   yes.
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
9. **Switch the dashboard** to the bundled strategy (*Settings → Dashboards →
   Add dashboard → Coffee Tracker*), or keep your hand-built view and repoint
   its cards at the new entity IDs.

## Known divergences from the bespoke build

These are deliberate design decisions, not bugs.

- **Deleting a shot in the to-do UI does not decrement the cup total.** The
  ledger records *what* you drank; `total_cups` records *how many*. Ledger
  edits are retags and cleanup — use `coffee_tracker.undo_cup` (or the *Undo
  cup* button) to correct a miscount. This also keeps migration honest, where
  the counter said 13 and the ledger only had 5 rows.
- **You cannot create a to-do item.** `todo.add_item` is not supported on the
  shot log: a row created that way would have no matching increment and the two
  numbers would drift apart forever. Log cups with
  `coffee_tracker.log_cup`, the *Log cup* button, or `coffee_tracker.import_shots`.
- **The calendar, weekday and hourly views can lag live state by up to about an
  hour.** They read Home Assistant's long-term statistics, which are compiled
  roughly five minutes past each hour, so a cup pulled at 10:10 shows up in
  those charts after about 11:05. The tiles and the shot list are live; only the
  statistics-based charts lag.
- **Uninstalling does not remove the Lovelace resource.** Home Assistant cannot
  unregister a static path, and removing the resource row while another config
  entry still needs it would break that dashboard. If you uninstall Coffee
  Tracker entirely, delete the `/coffee_tracker/coffee-tracker-frontend.js`
  resource by hand under *Settings → Dashboards → ⋮ → Resources*.
