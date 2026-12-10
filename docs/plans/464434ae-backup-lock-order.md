# The backup and the migrate take turns on one advisory lock (task 464434ae)

A bug fix: one commit with its test. This page exists because the plan stage asks for one.

## Case (observed)

On 2026-12-09 at 20:00 UTC (03:00 Bangkok, 10 Dec), on the Captain, three waits formed a cycle:
1. `core backup` (`core/backup.py:dump`) exported a REPEATABLE READ snapshot and ran `digests()`, which keeps ACCESS SHARE on `events` and `documents`. It then waited in Python on `pg_dump --snapshot`.
2. `db.migrate`'s `DROP TRIGGER ... ON events` needs ACCESS EXCLUSIVE and queued behind the backup.
3. `pg_dump`'s `LOCK TABLE events IN ACCESS SHARE MODE` queued behind the migrate.

Postgres can't see the cycle, because one wait is in Python. Every later query on `events` queued behind it.

Evidence:
- The Captain's `backup.log` has no dump after `20261208T200001Z`.
- Its `kernel.log` shows the 064cc9248 rollout only after the backup was killed.
- The Pirate froze the same way (task 99962267).

## The cause, and why a reorder isn't enough

A dump needs the schema to hold still from its snapshot export to `pg_dump`'s own locks. Every rollout's migrate rewrites that schema, and the backup and the update both fire at 03:00.

If only the order is changed, a migrate that commits inside that window makes `pg_dump` exit 0 and write the replaced triggers and indexes as a bare `;`. The restore check compares only rows and digests, so it passes (critique 1, reproduced on PG18). The two jobs have to take turns.

## Fix

The fix reuses the kernel's existing way of making jobs take turns: a Postgres session advisory lock, as `findings`, `memory` and `bridge` use. It is `SCHEMA_LOCK = "SELECT pg_advisory_lock(hashtextextended('schema', 0))"` in `core/db.py`, with no timeout.

- **`backup.dump`** takes the lock on its connection and commits before it opens the REPEATABLE READ transaction. It holds the lock through the snapshot, the digests and `pg_dump`, then unlocks. The current order inside stays.
- **`db.migrate`** takes the lock as the first statement on its owner connection, before anything else, including 99962267's `SET lock_timeout`. It holds the lock through `schema.sql`, `verdict_constraint`, `memory_schema` and the rest, until the connection closes.

There is no cycle in either direction, because each waiter waits on the advisory lock and holds no table lock or snapshot meanwhile:
- A migrate that arrives during a dump waits. `pg_dump`'s locks are granted, and the migrate runs after the dump finishes.
- A backup that arrives during a migrate waits, and takes its snapshot after the migrate commits.

Both waits are inside Postgres, so `pg_locks` shows them. The kernel's queries never take this lock.

The cost: a rollout that lands during a backup waits until the dump ends, minutes on the Captain. No timeout goes on this wait. A waiter blocks no one, and with a timeout every 03:00 meeting would fail the rollout, step it back (`serve._apply`) and report a failure each night.

**Not a guard.** It refuses nothing, checks nothing and times out nothing. It makes the two jobs that touch one resource, the schema, take turns, and their overlap is the cause.

## Against task 99962267 (built at 0d80e218c, not merged)

That task changes all three triggers to `CREATE OR REPLACE TRIGGER`, which takes SHARE ROW EXCLUSIVE and so is compatible with the backup's reads. It also sets `lock_timeout = '5s'` (`MIGRATE_LOCK_TIMEOUT_S`) on migrate's owner connection.

**What `SCHEMA_LOCK` covers that their change doesn't.** These still take ACCESS EXCLUSIVE, so each recreates the incident's cycle:
- `verdict_constraint`'s `ALTER TABLE events DROP/ADD CONSTRAINT` (`core/db.py:198-200`), whenever `VERDICTS` changes.
- `memory_schema`'s `DROP SCHEMA` and `ALTER ... OWNER`.
- Any DDL added to the schema later.

It also closes the window between the snapshot export and `pg_dump`'s locks, which their change leaves open: `CREATE OR REPLACE` still makes `pg_dump` dump a `;` if it commits in that window.

**`CREATE OR REPLACE TRIGGER`.** It stays. It is the right statement and a weaker lock, not a second mechanism.

**The 5 s `lock_timeout` becomes a second mechanism for this concern (rule 4).** With `SCHEMA_LOCK` in place, it only bounds waits on ordinary kernel transactions, and no recorded case needs that. The Brief also rules out a lock timeout that isn't the fix at the cause. So:
- **If 99962267 merges first:** this commit rebases onto it, puts `SCHEMA_LOCK` before their `SET`, and removes `MIGRATE_LOCK_TIMEOUT_S` together with their test that a migrate behind an open read fails within it. Their test that a migrate during the backup finishes stays, and now runs through the lock.
- **If this merges first:** the delivery tells 99962267's reviewer the same thing: drop the timeout, keep `CREATE OR REPLACE`, and rebase so `SCHEMA_LOCK` stays the first statement.

Health hanging on a blocked query is a defect, and it is theirs (their health items), so it isn't done here.

## Same pattern elsewhere (swept)

No other place has Python holding a transaction open while waiting on a subprocess that touches the kernel database:
- `db.connect()` is autocommit.
- `serve._apply` runs the backup and the migrate one after the other with nothing held, so they take the lock in turn.
- `memory.bench` and `backup.restore` run `pg_restore` into scratch databases only.

`__main__._unfinished` and `workspace.reclaim` keep an `events` read open across `workspace.remove`, whose `pg_ctl stop` touches only the task's own cluster. That is not a cycle, and no case has been recorded, so it is named and left alone.

## Tests (`tests/test_backup.py`, on the `fresh` fixture: real `db.migrate`, real `schema.sql`, real `pg_dump`)

**Shared setup.**
- A `pg_bin` shim whose `pg_dump` marks that it started, then waits on a go-file before running the real one.
- Every test thread is joined with a test-only timeout.
- Teardown always writes the go-file, cancels the waiting backends (`pg_terminate_backend` on the test database's other sessions) and kills the shim's `pg_dump`. On base code, the test then fails and the database is still dropped normally, instead of hanging.

**Tests.**
1. **A migrate that arrives mid-dump.** Run `dump()` on a thread until the shim waits. Then run the real `db.migrate` on a thread, with `machine.constraint_name` and `machine.constraint_sql` monkeypatched to a changed verdict constraint, so it must take ACCESS EXCLUSIVE on `events`.
   - Assert the migrate waits on the advisory lock (`pg_locks`: locktype `advisory`, `granted = false`) and holds no relation lock.
   - Release the shim and join both threads.
   - Assert the migrate finished after the dump and the new constraint is in place.
   - Assert the dump restores, matches its manifest, and has `events_append_only`, `events_no_truncate` and `events_notify` in `pg_trigger`, the old verdict constraint, and `events`' indexes.
2. **A backup that arrives mid-migrate.** A session takes `SCHEMA_LOCK`, then in an open transaction changes the verdict constraint and inserts one event. Start `dump()` on a thread. Assert it waits on the advisory lock before exporting any snapshot. Commit and unlock. Assert the manifest counts the event and the restore has the new constraint and all three triggers.
3. The existing tests pass, including 99962267's mid-backup migrate test if it is merged first.

On the base commit, test 1 fails: there is no advisory wait, and the migrate deadlocks against the shim until the join timeout. This is checked once by hand.

## Out of scope

- The migrate's statements, apart from taking the lock (and, per above, removing the timeout).
- Health reporting.
- The backup's schedule.
- The `reclaim` case.

## After merge

- Roll out by hand, outside the 03:00 window: `launchctl kickstart gui/$(id -u)/com.valor.routine.update` over ssh on each of the four Macs. The first rollout's migrate meets only old-code backups, so it must not land at 03:00.
- On the Captain, confirm its checkout and kernel are at the merge, then run `python -m core backup` by hand.
- Confirm a new `valor_rebuild-2026121*.dump` with its manifest, and that the kernel answered throughout.
- Report to #valor-dev in plain lines: the cause, what changed, the backup run.
