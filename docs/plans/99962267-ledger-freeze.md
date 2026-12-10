# A nightly backup and an update froze two Macs' ledgers (task 99962267)

## What happened (observed 2026-12-10, over ssh)

Not the disk. At 03:00 ICT the backup and the update routine both fire. The backup
(`core/backup.py` 164-168) opens a REPEATABLE READ snapshot and reads `events`
(`digests`) before starting pg_dump, holding ACCESS SHARE until the dump ends. 6 s later
the Pirate's rollout ran `db.migrate`, whose `DROP TRIGGER … ON events` queued for
ACCESS EXCLUSIVE behind it. pg_dump's `LOCK TABLE … ACCESS SHARE` then queued behind the
migrate. The cycle runs through a client process, so Postgres cannot detect it, and
every later read or write of `events` queued too: the kernel loop (awaiting migrate),
the bridges (a client's three DMs were blocked inserts) and `core health`. The Captain
froze the same way (03:00–10:23). The Bald's backup finished first.

Why no one was told: the probe (`DO $$BEGIN END$$`) touches no table and passed, then
`health` hung on its first ledger read. The Cowboy's watch gave up after 300 s and filed
the Pirate and the Captain as unreachable, which it reports only after 24 h.

The disk filled briefly at about 20:00 ICT on 12-09; the watch had reported 14 GB left
at 19:34. The kernel and bridges survived it, and the code says why: Slack's
`state.set` raises `OSError`; gap fill catches it at `bridge.py:384` and the next tick
retries (slack.log 530-563, 2826); receive catches at 333. One defect: `serve._log` is a
bare `print`, so ENOSPC on stderr raised inside job callbacks (kernel.log about
1591-1630), cutting off `finished` before it parked the task and set the wake.

## Done in this turn (ops)

On the Pirate: I cancelled the three blocked inserts of the client's DM, then the stuck
migrate. The DM is now placed on the Captain; the inserts were recorded again at
11:17:54 and bound `none`, so the Pirate did not answer them. pg_dump finished and wrote
the 12-09 dump. The kernel rolled to f9d937169 and restarted its five jobs at 11:18.

## Build

1. **Migrate does not lock out readers, and gives up quickly** (bug). In `schema.sql`,
   the three `DROP TRIGGER IF EXISTS` + `CREATE TRIGGER` pairs become `CREATE OR REPLACE
   TRIGGER` (SHARE ROW EXCLUSIVE, which does not block readers; Postgres 14+). The
   indexes already take SHARE. `db.migrate` sets `lock_timeout` to
   `MIGRATE_LOCK_TIMEOUT_S` = 5. That alone breaks the cycle, because it needs migrate's
   ACCESS EXCLUSIVE request in the middle; the backup's order stays. A migrate that
   still needs a strong lock (a verdict-constraint change, an ownership fix) fails
   within 5 s while a backup runs. The rollout's failed-step path then retries it each
   tick, stalling inserts at most 5 s each try, and reports after three failures.
2. **`serve._log` never raises:** an `OSError` writing stderr is dropped.
3. **Health sees a frozen ledger.** `probe` also reads one `events` row under a
   `statement_timeout` of `PROBE_READ_S` = 20. A timeout fails the probe ("the ledger
   did not answer in 20 s"); it is not curable, so it is unhealthy, and serve's restart
   path leaves it alone. `report`'s ledger reads use the same timeout.
4. **Health ends on the target.** `python -m core health` limits itself to
   `HEALTH_LIMIT_S` = 120 (`signal.alarm`). Past it, it prints what it has with
   `healthy: false` and `timed_out`, then exits, so hung health processes no longer pile
   up and the watch receives a report it can classify as broken. Item 3 already returns
   a frozen ledger in about 20 s; this limit covers other hangs (launchctl, lsof,
   tailscale, git). The ssh 300 s limit still means unreachable. Worst case per broken
   host is 3 × 120 s.
5. **A held rollout is visible** (Tom, 12-10). When the kernel first holds a merge, it
   writes one `rollout.held` row (`effect_id`, `sha`). `_rolled` adds `rollout.held` to
   its named set, so a kernel that starts on a commit containing the sha (after a
   restart, or when a later restart covers it) ends it (`by: started`) and nothing
   stays held. Health shows `held: {sha, since}` for the oldest open hold. A hold over
   `HOLD_STUCK_S` = 6 h is unhealthy. Measured over 30 days of restarting rows (minutes
   from merge or update request to restart): Pirate n=72, median 4, p95 265; Captain
   n=73, median 50, p95 3920, with healthy holds up to 1 h 55; Bald n=72, max 10;
   Cowboy n=116, max 2717. The only longer ones were today's freezes and one Captain
   update that failed three times, so 6 h is 3× the longest healthy hold.
6. **The watch names the cause.** `_broken` names the probe (now including the frozen
   ledger), the services, `held` as "update <sha> held since <t>", and `timed_out` as
   "health did not finish in 120 s".
7. **Ops** (no code). Check the outage's catch-up: on the Pirate 03:00–11:17 and the
   Captain 03:00–10:23, compare each placed chat's Slack, Telegram and email history
   with `message.received`, so none is lost or answered twice. With evidence, find what
   filled the disk on 12-09: `~/valor-tasks` grew from 12 folders and 3 GB (12-02) to 62
   folders and 20 GB, against the weekly-review fix tasks, cargo builds and 04e12032's
   steady state of 23 GB free. Remove finished task folders with Valor's own remove
   command.
8. Merge, then roll out through each Mac's update job outside 02:30–03:30 ICT, and
   confirm each Mac's health on the new code.

## Out of scope

Reordering or moving the backup or update. New low-disk alerts. The client chat's
placement, which is done on the Captain.

## Governance

No new check, gate or guard: items 1, 2 and 4 are bug fixes, and items 3, 5 and 6
extend health and the watch's existing classification. A Mac newly classed broken
(frozen ledger, a hold over 6 h, health timed out) also fires the existing
`nightly.hold` guard for that Mac, as that guard is documented to do. Its reach grows;
no guard is added.

## Tests

- **Migrate, with the backup's exact order:** session A takes REPEATABLE READ, exports
  a snapshot and reads `events`. Migrate runs in a thread. Session B runs `LOCK TABLE
  events IN ACCESS SHARE MODE` with its own `lock_timeout` of 10 s. Base: B times out,
  so the test fails, and A's rollback frees the thread, which is joined with a timeout.
  Fix: B and migrate both complete in seconds.
- **Migrate against a real conflict:** a pending verdict-constraint change behind an
  open reader raises within 5 s, and the kernel writes `rollout.failed` at `migrate`.
  Fresh and current databases both migrate. The triggers still refuse UPDATE, DELETE
  and TRUNCATE, and still notify.
- **`_log`:** with stderr raising `OSError(28)`, it returns, and `finished` still parks
  the task and sets the wake.
- **`probe` and `report`:** a healthy database returns None. `events` behind a queued
  ACCESS EXCLUSIVE gives an error within `PROBE_READ_S`, `curable` false and unhealthy.
  Health past its limit prints `timed_out` and exits.
- **Hold:** one `rollout.held` per merge across wakes. Under 6 h is healthy with `held`
  shown; over 6 h is unhealthy. Restarting, failed or ended ends the hold. A kernel
  start on a commit containing the sha writes `rollout.ended` and the hold ends. A
  superseded merge covered by a later restart is not held.
- **Watch:** the message text for a frozen ledger, a stuck hold and a timed-out health.
  Each is broken, then `--fix`, then `watch.failed` reported once. No route is still
  unreachable.
- Existing tests are updated where their assumptions move. Full suite under 5 minutes.
