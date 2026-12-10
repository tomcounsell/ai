# A nightly backup and an update froze two Macs' ledgers (task 99962267)

## What happened (observed 2026-12-10, over ssh)

Not the disk. At 03:00 ICT (20:00 UTC) the nightly backup (`core backup`) and the
update routine both fire. On the Pirate the backup opened its exported-snapshot
transaction and read `events` (ACCESS SHARE, held until pg_dump ends); 6 s later the
kernel's rollout to 064cc9248 ran `db.migrate`, whose `DROP TRIGGER IF EXISTS … ON
events` queued for ACCESS EXCLUSIVE behind the backup; 2 s later pg_dump's own
`LOCK TABLE … ACCESS SHARE` queued behind the migrate. The backup waits on pg_dump,
pg_dump on migrate, migrate on the backup: a deadlock through a client process that
Postgres cannot see. Every later read or write of `events` queued behind it. The
kernel's loop was itself awaiting the migrate, the bridges' writes hung (a client's
three DMs at 10:24, 10:30 and 11:02 sat as blocked inserts), and so did every routine
and `core health`.
The Captain froze the same way at 03:00 (its pg_dump was cancelled at 10:23 ICT);
the Bald's backup finished before its migrate and escaped.

Why no one was told: the health probe (`DO $$BEGIN END$$`) touches no table, so it
passed. `health` then hung on its first ledger read, and the Cowboy's watch, whose ssh
gave up after 300 s, filed the Pirate (03:16) and the Captain (03:11) as
*unreachable*, which is reported only after 24 h.

The disk: the Pirate filled briefly at about 20:00 ICT on 12-09 (ENOSPC in
kernel.log, slack.log and Postgres `DiskFull`). The watch had reported "14 GB left" to
the operator session at 19:34. The kernel and bridges survived and retried, with one
defect: `serve._log` is a bare `print`, so ENOSPC on stderr raised inside job
callbacks ("--- Logging error ---"; a callback stopped before parking its task and
setting the wake).

## Done in this turn (ops, recorded here)

On the Pirate: cancelled the three blocked inserts of the client's DM (the chat is now
placed on the Captain; they were later recorded and bound `none`, so the Pirate did not
answer them), then cancelled the stuck migrate. pg_dump finished (12-09 dump written),
the kernel rolled to f9d937169 and restarted all five jobs (11:18 ICT), routines and
health processes returned, and it posted a scheduled brief at 11:18.
The Pirate was down 03:00–11:17 ICT, the Captain 03:00–10:23.

## Build

1. **Migrate never needs ACCESS EXCLUSIVE when nothing changed, and never waits
   without bound** (bug: fix and test). `core/schema.sql`: the three
   `DROP TRIGGER IF EXISTS` + `CREATE TRIGGER` pairs become `CREATE OR REPLACE
   TRIGGER` (SHARE ROW EXCLUSIVE, which does not conflict with readers such as the
   backup and pg_dump). `db.migrate` sets `lock_timeout` (`MIGRATE_LOCK_TIMEOUT_S` =
   30) on its connection. A migrate that still needs a strong lock (a verdict
   constraint change, an ownership fix) fails within 30 s instead of queuing the whole
   ledger behind it, and the rollout's existing failed-step path retries it at the next
   tick, reporting after three failures.
2. **`serve._log` never raises** (bug: fix and test): an `OSError` writing stderr is
   dropped, so a full disk cannot break a job callback or the loop.
3. **Health says when the ledger is frozen** (extends `core/health.py`, the one
   mechanism). `probe` also reads one row of `events` under `statement_timeout`
   (`PROBE_READ_S` = 20); a timeout fails the probe with "the ledger did not answer in
   20 s", not curable, so `healthy` is false. `report`'s ledger reads run under the
   same timeout, and the report carries `took_s`.
4. **A health that does not return is broken, not unreachable.** `remote.ssh` returns
   a distinct status when it connected but the command ran past 300 s. The watch treats
   that as broken (hold, then `--fix`, then `watch.failed` reported once), naming the
   timeout. No route stays unreachable.
5. **A held rollout is visible** (Tom, 12-10). The kernel writes one `rollout.held` row
   per merge when it first holds new jobs. Health reports `held: {sha, since}` while no
   `rollout.restarting`, `ended` or `failed` follows it, and holds of over
   `HOLD_STUCK_S` (2 h) make `healthy` false. A failed migrate already shows as
   `update` (`failing_update`), now that it fails instead of hanging.
6. **Ops** (no code): check the outage's catch-up on the Pirate (03:00–11:17) and the
   Captain (03:00–10:23). Compare each placed chat's Slack, Telegram and email history
   with `message.received`: none lost, none answered twice. Find what filled the disk at
   20:00 on 12-09, with evidence: tasks and workspace sizes then (62 folders, 20 GB in
   `~/valor-tasks` against 12 folders and 3 GB on 12-02), the weekly-review fix tasks,
   cargo builds, and compare with 04e12032's steady state of 23 GB free. Remove the
   finished task folders with Valor's own remove command, and nothing of a running task.
7. Merge, then roll out through each Mac's own update job, outside 02:30–03:30 ICT, and
   confirm each Mac's health on the new code.

## Out of scope

Moving the backup or update schedule (item 1 removes the conflict). Restarting
Postgres to clear a frozen ledger. New alerts for low disk (the watch's existing
daily report fired). The client chat's placement (done on the Captain).

## Governance

No new check, gate or guard. Items 1–2 are bug fixes. Items 3–5 extend health and the
watch's existing classification. One honest note: a Mac newly classed broken (a frozen
ledger, a stuck hold, a health past 300 s) also fires the existing `nightly.hold` guard
for that Mac, which is that guard's documented purpose; its reach over conditions
grows, and no new guard is added.

## Tests

- Base code fails, fix passes: with a session holding the backup's shape (REPEATABLE
  READ, exported snapshot, `events` read) and a second queuing `LOCK TABLE events IN
  ACCESS SHARE MODE`, `db.migrate` completes, both sessions finish, and an insert into
  `events` from a third session is never blocked past the timeout.
- Migrate facing a real conflicting lock (another session holding ACCESS EXCLUSIVE, or
  a pending verdict-constraint change behind an open reader) raises within the lock
  timeout, and the kernel's rollout writes `rollout.failed` at step `migrate`. A fresh
  and a current database both migrate, and the triggers still refuse UPDATE, DELETE and
  TRUNCATE and still notify.
- `_log` with stderr raising `OSError(28)` returns; the job's `finished` callback still
  parks the task and sets the wake.
- `probe`: healthy database, then None; `events` behind a queued ACCESS EXCLUSIVE,
  then an error within `PROBE_READ_S`, `curable` false and `report` unhealthy; the
  serve loop does not restart Postgres for it.
- `remote.ssh`: a command past its timeout gives the timed-out status, and the watch
  records broken and reports once after `--fix`; no route is still unreachable.
- Hold: `rollout.held` under 2 h is healthy with `held` shown; over 2 h is unhealthy;
  followed by `rollout.restarting`, `ended` or `failed` it is not held. One row per
  merge, however many wakes hold it.
- Existing health, watch, migrate and rollout tests are updated where their
  assumptions move. Full suite under 5 minutes.
