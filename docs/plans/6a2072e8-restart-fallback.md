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
   - The copy reads the `restart.restarting` event of the same
     `request_id`, never an older request's.
   - `health.needs` turns `done` with `not_updated` into one item, worded as
     the update's outcome, not a disk alert: "its weekly restart was done
     without the macOS update ({labels}): it did not {download|install}".
     softwareupdate's own output stays in the ledger event only. The watch
     reports needs to the operator session, which speaks in Tom's DM, and
     Tom said no low-disk alerts (2026-12-02).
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
   - `prune` keeps the newest N by name, verified or not, so a keep of N
     holds a verified dump only for N-1 more dumps. Counts below keep the
     newest verified dump through at least one unverified dump.
   - **The Cowboy:** `VALOR_BACKUP_KEEP` 7 → 3 (dumps of 1.03 GB, about
     3.1 GB); the verified 2 Dec dump lasts until the third night after it.
   - **The Captain:** 30 → 2 (2.2 GB each, about 4.4 GB); its 9 and 10 Nov
     dumps go at the next prune.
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
   - Record the free space before and after, and whether the update fits:
     the 3.18 GB download stays staged, so the need is 3.18 + 11.34 GB.
   - Not verifiable here: whether `softwareupdate --install --restart`
     with too little space exits non-zero before the reboot (the fallback
     runs) or reboots and fails during the install (then `NOT_BACK_UPDATE`
     reports it); and whether a failed install leaves the staged download
     on disk. Named as open in the report.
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
- **Install fails, then authrestart fails:** the `Mac` fake takes several
  refused tokens and never refuses the `-l` setup check. Ended `failed`, the
  reason names both, the hold is lifted.
- The fallback's stdin is the plist, not the password line the install got;
  the password is in no event.
- Health: with an older request's `not_updated` in the ledger, a later
  request that updated cleanly ends `done` with no need.
- **A normal update or plain restart:** `done` with no `not_updated` gives no
  need (the existing tests still pass).
- The current parametrized failed-download/install test is replaced by
  these.
- Full suite and `ruff`.

No governance added: this removes a skip, and the backup change is a setting.
