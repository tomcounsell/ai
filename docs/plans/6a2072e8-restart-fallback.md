# The weekly restart goes on when the macOS update cannot

Task 6a2072e8, follow-up to a176f452. Deadline: merged and on all four Macs
before the first slot, Thu 3 Dec 07:00 UTC.

**Why.** Tom asked for a weekly restart (2026-12-01). The macOS update only
rides along with it. As built, `local()` in `routines/weekly_restart/runner.py`
ends the turn `failed` when the download fails, and also when
`softwareupdate --install --restart` exits non-zero. Either way the Mac is not
restarted that week. Observed 2026-12-03 00:16 UTC: the Cowboy has 8.5–8.9 GiB
free, and 26.7.3 needs 11.34 GB to install.

## Build

1. **Fallback in `local()`.**
   - **Download fails:** the turn goes on with no update. The request's
     `update` is `[]`, so the hold, the drain and `NOT_BACK` all stay as now.
     The turn restarts with `fdesetup authrestart`.
   - **Install fails** (`softwareupdate --install ... --restart` returns
     non-zero, so the Mac is still up): in the same request and hold, run
     `restart_argv([], who)` with the plist on stdin.
   - **Both cases:** the reason (the last 200 characters of the output, never
     the password) goes on that `restart.restarting` event as `not_updated`.
   - **Fallback also fails:** the turn ends `failed`, its reason naming both
     failures, which lifts the hold as today.
2. **Health.**
   - When `open_request` ends the request `done` after the boot, it copies
     the latest `not_updated` of that request's `restart.restarting` events
     into the `restart.ended` payload.
   - `restart.last()` returns it.
   - `health.needs` turns `done` with `not_updated` into one item: "its
     weekly restart was done, but the macOS update was not installed:
     {reason}". The watch already reports needs (the Cowboy's own, and
     each peer's over ssh).
3. **Text.** Update step 6 of the `core/restart.py` docstring and the
   `routine.toml` instruction to say that a failed update still restarts.
4. **Rollout after the merge.** On each Mac, start its own update job over ssh
   (`launchctl kickstart gui/$(id -u)/com.valor.routine.update`).
   - Confirm `~/src/ai` is at or past the merge.
   - Confirm the `weekly_restart` routine fired after it: its log line, or
     `launchctl print`'s last exit.
   - Not `core update` over ssh, which reaches the wrong database.
5. **Backups (operations, no code).** Every Mac keeps its dumps on its boot
   disk. Keep counts sized to stay near 3 GB:
   - **The Cowboy:** `VALOR_BACKUP_KEEP` 7 → 3 (dumps of 1.03 GB).
   - **The Captain:** 30 → 1 (2.2 GB). First run `python -m core restore` on
     its newest dump; set 1 only if that passes, otherwise keep the last
     dump that passes.
   - **The Pirate:** 30 → 6 (0.48 GB).
   - **The Bald:** stays at 30 (0.08 GB).
   - **Where:** set in `com.valor.backup.plist` (bootout and bootstrap that
     job) and in `com.valor.kernel.plist`. The kernel's copy takes effect at
     its next load, which is today's restart; do not reload the kernel now.
   - **The Cowboy's 9 Nov dump:** delete it and its manifest. First confirm
     from the a176f452 record that the 2 Dec dump passed its restore.
   - **Docs:** update the Backups section of `docs/machine.md` with the
     per-Mac counts.
6. **The morning's 2.5 GB (operations).** Measure over ssh: task folders by
   growth and task state, `/tmp` and `pg_scratch` restore clusters, logs.
   - Clear only what is finished: a folder whose task ended, through the
     kernel's own removal. Leave alone any folder whose task is running or
     whose Postgres is up.
   - Record the free space before and after, and whether 11.34 GB now fits.
7. **The list for Tom (findings, no deletion).**
   - The pre-staged 27.2.1: its size, and the exact admin command or System
     Settings path that removes it, checked against Apple's documentation.
   - The apps the Brief names, and `~/.cache/codex-runtimes`, each with its
     size, last-used date (`mdls kMDItemLastUsedDate`), and whether Valor's
     code, launch agents, Brewfile or `docs/local-models.md` use it.
   - The list goes in the done report, for the session to post in the
     restart thread.

## Out of scope

- A free-space check before the install.
- Changes to the slot's fit times.
- The review debts from e1a05a13 (the 10-minute retry, a stale `restart-go`
  file).
- Deleting apps, Postgres data or the pre-staged update.
- Any use of sudo, and any restart of a Mac.

## Tests (`tests/test_restart.py`)

- **Download fails:** no `failed` end. The last call is `sudo -n fdesetup
  authrestart -inputplist` with the plist stdin. The request's `update` is
  `[]`, and `restart.restarting` carries `not_updated` with no password.
- **Install fails:** the next call is authrestart with the plist. The request
  stays open, so the hold holds. After a later boot, `open_request` ends it
  `done` with `not_updated`, and health shows the one need.
- **Install fails, then authrestart fails:** ended `failed`, the reason names
  both, the hold is lifted.
- **A normal update or plain restart:** `done` with no `not_updated` gives no
  need (the existing tests still pass).
- The current parametrized failed-download/install test is replaced by
  these.
- Full suite and `ruff`.

No governance added: this removes a skip, and the backup change is a setting.
