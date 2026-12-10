# Backup holds no table lock while pg_dump runs (task 464434ae)

A bug fix: one commit with its test. This page exists because the plan stage asks for one.

## Case (observed)

On 2026-12-09 at 20:00 UTC (03:00 Bangkok, 10 Dec), on the Captain:
- `core backup` (`core/backup.py:dump`) opened a REPEATABLE READ transaction, exported its snapshot, and ran `digests()`. That read `events` and `documents`, and the transaction kept ACCESS SHARE on both until commit. Then it ran `pg_dump --snapshot` and waited for it in Python.
- The update's `db.migrate` ran `core/schema.sql`. Its `DROP TRIGGER ... ON events` needs ACCESS EXCLUSIVE, so it queued behind the backup's transaction.
- `pg_dump`'s `LOCK TABLE events IN ACCESS SHARE MODE` queued behind the migrate.

Postgres can't see this cycle, because one of the waits is in Python. Every later query on `events` queued behind it. Evidence: the Captain's `backup.log` has no dump after `20261208T200001Z`, and its `kernel.log` shows the 064cc9248 rollout after the backup was killed. The Pirate froze the same way and was freed by task 99962267.

## Fix

In `dump()`, export the snapshot, run `pg_dump`, and only then run `digests(conn)` in the same transaction, before it rolls back. The exported snapshot fixes what the transaction sees, so the digests still describe exactly what the dump holds. Until `pg_dump` returns, the transaction holds no relation lock:
- A migrate waits only on `pg_dump`, which waits on nothing of ours.
- Or `pg_dump` waits on the migrate, which commits first.

Either way there is no cycle. Update the module docstring's sentence on the manifest.

Nothing new is added: no lock timeout, no check, no retry. The change is a reordering at the cause.

## Same pattern elsewhere (swept)

No other place has Python holding a transaction open while waiting on a subprocess that touches the kernel database:
- `db.connect()` is autocommit.
- The rollout's backup and migrate (`serve.py` `_apply`) run with no transaction open.
- `memory.bench` and `backup.restore` run `pg_restore` into scratch databases.

One case is close but not a cycle: `__main__._unfinished` and `workspace.reclaim` keep an `events` read open across `workspace.remove`. Its `pg_ctl stop` stops the task's own cluster and touches no kernel lock. A migrate arriving then waits at most about 10 minutes and doesn't hang. No case of it has been recorded, so it is named here and left alone.

## Coordination with task 99962267

That task fixes the migrate side, so it is not repeated here:
- `CREATE OR REPLACE TRIGGER` plus a lock timeout on migrate.
- The health probe's bounded ledger read.

`core health` hanging on a blocked query is a defect, and it is theirs (their item 3). This fix stands without theirs, and it also covers the DDL theirs still meets: `verdict_constraint`'s `ALTER TABLE`.

## Tests (`tests/test_backup.py`, scratch cluster, real `pg_dump`)

1. **Replay.** `dump()` runs on a thread with a `pg_bin` shim. The shim's `pg_dump` marks that it started, then waits for a go-file before running the real one. While it waits, a second session runs the real `core/schema.sql` trigger statements (`DROP/CREATE TRIGGER ... ON events`) in a transaction. That session sets a test-only `lock_timeout` of 10 s, so the old order fails the test instead of hanging the suite. Then the test inserts one event and one document and commits, releases the shim, and joins the thread.
   - Asserted: the DDL is granted while the backup waits on `pg_dump`.
   - Asserted: the manifest counts exclude the late rows.
   - Asserted: `restore` matches the manifest, so the digests and the dump come from one snapshot.
   - On the old order, the DDL raises `LockNotAvailable` (checked once by hand against the base commit).
2. The existing round-trip test keeps passing unchanged.

## Out of scope

- The migrate's statements and health reporting (task 99962267).
- The backup's schedule.
- The `reclaim` case above.

## After merge

- Roll out to the four Macs through each Mac's own update job: `launchctl kickstart gui/$(id -u)/com.valor.routine.update` over ssh.
- On the Captain, check its kernel runs the merge, then run `python -m core backup` by hand. Confirm a new `valor_rebuild-2026121*.dump` with its manifest, and that the kernel answered throughout.
- Report to #valor-dev in plain lines: the cause, what changed, the backup run.
