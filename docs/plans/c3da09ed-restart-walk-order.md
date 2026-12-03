# Weekly restart: every Mac gets a turn before any is retried

A bug fix (rule 9): one commit with its tests. This page only records the
diagnosis and the tests.

## What happened (observed, 2026-12-03, the Cowboy's ledger and each Mac's log)

The slot ran 07:00-08:30 UTC, and no Mac had the sudoers line.
`restart.sent` went to the Pirate at every firing from 07:00:23 to
08:13:00, 15 times. The Pirate ended `not set up` each time, about 10 s
after its turn. The Bald and the Captain were never sent a turn: their
logs show only `nothing_due`, and their health has no `restart.last`. The
Cowboy went once, at 08:18, when 12 minutes were left. That was too little
for anyone but the last Mac (`LAST_FIT`).

**Cause** (`routines/weekly_restart/runner.py`, `orchestrate`):
- A `not set up` Mac becomes `due` again once
  `now - last.at >= RETRY`.
- `due` is taken in `ORDER`, so a retried Mac ahead in the order beats
  every Mac that has not had a turn.
- The firings were 306-311 s apart, so the Pirate was due again at every
  firing and took it.

The review of e1a05a13c15d predicted a 10-minute retry and the Pirate and
the Bald alternating. Neither happened: the retry was effectively 5
minutes, and the Pirate alone took every firing. Its premise did hold,
though: the retry is measured on the Mac's own end time (`last.at`), so
whether a 300 s interval gives a 5-minute or a 10-minute retry depends on
seconds of launchd jitter.

## The fix

1. **Order of the due Macs.**
   - A Mac never sent a turn in this occurrence comes first, in `ORDER`.
   - Then the retries, oldest turn first (`restart.sent.at`). Two Macs
     still not set up therefore take turns, and neither starves the other.
   - Every Mac gets one turn before any Mac gets a second. A Mac that is
     set up restarts. One that is not ends `not set up` once in that
     round, which health and the watch report once.
   - The `fits` filter and the Cowboy's `LAST_FIT` are unchanged.
2. **Retry time.** A `not set up` Mac is due again once
   `now - since >= RETRY`, where `since` is the Cowboy's own
   `restart.sent.at`, on the Cowboy's clock. It is no longer measured from
   the Mac's `last.at`. The next firing after a turn is always at least
   300 s later, so the retry is the documented 5 minutes, whatever the
   jitter or the Mac's clock. `RETRY` and the docs stay at 5 minutes,
   which is the intended design: Tom sets a Mac up in the room and it goes
   at the next firing.
3. **Leftover `restart-go`.** `_go` removes the file when `launchctl
   kickstart` fails:
   `... && launchctl kickstart ... || { rm -f ~/.config/valor/restart-go; false; }`.
   The command still exits non-zero, so `restart.unreachable` and the
   notice are unchanged.
4. **Docs.** Bring these in line with the new order and retry:
   - the `core/restart.py` docstring, step 2;
   - `docs/machine.md`, The weekly restart;
   - `docs/rollout.md`, "tried again five minutes later";
   - the line in `docs/plans/e1a05a13-weekly-restart.md`.

**No-gos:** no new check, guard, cap or state. Nothing changes in `local`,
the fits, the unreachable path, the sudoers line or the slot.

## Tests (`tests/test_restart.py`)

- **Today's replay.**
  - Setup: four Macs, the Pirate and the Bald not set up (each ends
    `not set up` 10 s after its turn), the Captain set up (back 8 minutes
    after its turn), the Cowboy set up. Firings every 5 min 10 s across a
    90-minute slot.
  - Expect turns in order: Pirate, Bald, Captain, then the Cowboy
    restarting.
  - All four get a turn, and no retry comes before the Cowboy's.
- **All four not set up** (the real 2026-12-03 state), at the same
  cadence. The turns go Pirate, Bald, Captain, Cowboy, then Pirate, Bald,
  and so on: each Mac's n-th turn comes before any Mac's (n+1)-th.
- **Retry on the Cowboy's clock.** A lone `not set up` Mac whose end is
  10 s after its turn:
  - not retried 4:59 after its turn;
  - retried 5:00 after it.
- **Failed kickstart.** Run `_go` in `/bin/sh`, with a temporary `HOME` and
  a stand-in `launchctl` on `PATH`:
  - when `launchctl` exits 1, the command exits non-zero and leaves no
    `restart-go`;
  - when it exits 0, the file holds `until` and `update`.

  This replaces the string-only `_go` test.
- **Existing tests whose bounds move:**
  `test_a_mac_not_set_up_lets_the_next_go_and_is_tried_again_while_none_restarts`
  now expects the Captain, never tried, ahead of the Pirate's retry. Its
  retry step then asserts the Pirate after the Captain's turn.
- The full suite and `ruff check` are green.

## After merge

Roll out to the four Macs through each Mac's own
`launchctl kickstart gui/$(id -u)/com.valor.routine.update`. Then read each
Mac's checkout commit and confirm that `com.valor.routine.weekly_restart`
is loaded. Restart nothing, and leave sudoers and FileVault untouched.
