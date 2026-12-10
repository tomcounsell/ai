# The backup and the migrate take turns on one advisory lock (task 464434ae)

A bug fix: one commit with its test. This page exists because the plan stage asks for one.

## Case (observed)

On 2026-12-09 at 20:00 UTC (03:00 Bangkok, 10 Dec), on the Captain:
- `core backup` (`core/backup.py:dump`) opened a REPEATABLE READ transaction, exported its snapshot, and ran `digests()`. That read `events` and `documents` and kept ACCESS SHARE on both. Then it waited in Python on `pg_dump --snapshot`.
- The update's `db.migrate` ran `core/schema.sql`. Its `DROP TRIGGER ... ON events` needs ACCESS EXCLUSIVE, so it queued behind the backup.
- `pg_dump`'s `LOCK TABLE events IN ACCESS SHARE MODE` queued behind the migrate.

Postgres can't see this cycle, because one of the waits is in Python. Every later query on `events` queued behind it.

Evidence:
- The Captain's `backup.log` has no dump after `20261208T200001Z`.
- Its `kernel.log` shows the 064cc9248 rollout only after the backup was killed.
- The Pirate froze the same way (task 99962267).

## Why the first plan's reorder was wrong (critique)

Computing the digests after `pg_dump` removes the cycle, but it opens a window. A migrate that commits between the snapshot export and `pg_dump`'s own locks makes `pg_dump` exit 0 and write the replaced triggers and indexes as a bare `;`, because their old OIDs are gone. The restore check compares only rows and digests, so it would pass.

Root cause: a dump needs the schema to hold still from its snapshot to its locks. Every rollout's migrate rewrites that schema, and the nightly backup and update both fire at 03:00. The two jobs have to take turns.

## Fix

Use the mechanism the kernel already uses to make jobs take turns: a Postgres advisory lock, here keyed `hashtextextended('schema', 0)`, as `findings`, `memory` and `bridge` already do. It goes in `core/db.py` as `SCHEMA_LOCK`, used by both jobs.

- **`backup.dump`** takes `pg_advisory_lock(SCHEMA_LOCK)` on its connection, and commits, *before* it opens the REPEATABLE READ transaction. So if it waits on a running migrate, its snapshot is taken after that migrate commits. It holds the lock through `pg_dump` and the digests, then unlocks.
- **`db.migrate`** takes `pg_advisory_lock(SCHEMA_LOCK)` as the first statement on its owner connection, before `schema.sql`. It holds the lock through `verdict_constraint` and the rest, until the connection closes.

The current order stays: snapshot, then digests, then `pg_dump`.

Why there is no cycle:
- **A migrate arrives mid-backup.** It waits on the advisory lock and holds no table lock, so `pg_dump`'s ACCESS SHARE is granted, the dump finishes, and then the migrate runs.
- **A backup arrives mid-migrate.** It waits on the advisory lock, holding no table lock and no snapshot, until the migrate commits.

Both waits are inside Postgres, where `pg_locks` shows them and the deadlock detector covers them. The kernel's own queries never touch the advisory lock, so they are not blocked. The cost is that a rollout landing during a backup waits until the dump ends: minutes on the Captain's 2.6 GB ledger.

**Is this a guard?** No. It refuses nothing, adds no timeout and checks nothing. It makes two writers of one resource (the schema a dump reads and a migrate rewrites) take turns, which is the cause of both the deadlock and the window. Without it, a fix of the order alone trades a hang for a silently incomplete backup.

## Same pattern elsewhere (swept)

No other place has Python holding a transaction open while waiting on a subprocess that touches the kernel database:
- `db.connect()` is autocommit.
- The rollout's backup and migrate (`serve.py` `_apply`) run one after the other with no transaction open, so the two calls take the advisory lock in turn.
- `memory.bench` and `backup.restore` run `pg_restore` into scratch databases.

One case is close but not a cycle: `__main__._unfinished` and `workspace.reclaim` keep an `events` read open across `workspace.remove`, whose `pg_ctl stop` touches only the task's own cluster. No case of it has been recorded, so it is named here and left alone.

## Coordination with task 99962267

That task owns the migrate's statements (`CREATE OR REPLACE TRIGGER`, a lock timeout) and health reporting, so neither is done here. `core health` hanging on a blocked query is a defect, and it is theirs (their item 3).

One interaction: Postgres applies `lock_timeout` to advisory locks too. With their 30 s timeout, a migrate that lands during a backup fails, and the update's existing retry tries again at the next tick. That is correct behaviour. Their tests should expect it, and this plan says so for their builder.

## Tests (`tests/test_backup.py`, scratch cluster, real `pg_dump`)

The scratch `SCHEMA` gains the real append-only trigger function and `events_append_only` trigger, plus one index on `events`.

1. **A migrate that arrives mid-backup waits, and the dump is whole.**
   - Setup: a `pg_bin` shim whose `pg_dump` marks that it started, then waits for a go-file before running the real one.
   - Run `dump()` on a thread. While the shim waits, a second thread runs a migrate stand-in that takes `SCHEMA_LOCK` the way `db.migrate` does, then `DROP/CREATE TRIGGER` and `DROP/CREATE INDEX` on `events`.
   - Assert the stand-in is still waiting on the advisory lock (`pg_locks`, `granted = false`, locktype `advisory`) and holds no relation lock.
   - Release the shim and join both threads, each with a test-only timeout, so old code fails instead of hanging.
   - Assert the migrate finished after the dump.
   - Assert the restore of the dump matches its manifest and still has `events_append_only` in `pg_trigger` and the index in `pg_indexes`.
2. **A backup that arrives mid-migrate snapshots after it.** A session holds `SCHEMA_LOCK` in an open transaction that drops and recreates the trigger, and inserts one event. `dump()` runs on a thread and waits. The session commits and unlocks. The dump's manifest counts the event, and the restore still has the trigger.
3. **`db.migrate` takes the lock.** With `SCHEMA_LOCK` held by another session, `db.migrate(fresh=False)` against the scratch cluster, on a thread, does not finish. It finishes once the lock is released. This uses the existing migrate test fixture if one exists; otherwise it is folded into test 1, with the real `db.migrate` as the stand-in.
4. The existing round-trip test passes unchanged.

On the base commit, test 1 fails: the old code leaves no advisory wait, and the DDL either deadlocks within the test timeout or yields a dump without the trigger. This is checked once by hand.

## Out of scope

- The migrate's statements, its timeout, and health reporting (task 99962267).
- The backup's schedule.
- The `reclaim` case above.

## After merge

- Roll out to the four Macs through each Mac's own update job: `launchctl kickstart gui/$(id -u)/com.valor.routine.update` over ssh.
- On the Captain, check its kernel runs the merge, then run `python -m core backup` by hand.
- Confirm a new `valor_rebuild-2026121*.dump` with its manifest, and that the kernel answered throughout.
- Report to #valor-dev in plain lines: the cause, what changed, the backup run.
