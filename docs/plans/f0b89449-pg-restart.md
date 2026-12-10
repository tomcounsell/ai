# Two bug fixes: a check's Postgres restart (#3689) and the sentry routine's fix tasks

This page exists only because the plan stage needs a file (rule 9). The last
fix commit deletes it. Two commits, each a fix with its test.

## 1. VALOR-PH (#3689): the task's Postgres is killed mid-shutdown, then refused mid-recovery

**Observed** (Captain, task 1d21c2f8c519, `pg/postgres.log`, times +07):
20:48:59 the task's own server gets the fast shutdown at the start of
`check_services` and never logs `shutting down` or `database system is shut
down` (the checkpointer was mid-checkpoint; the one before took 318 s with
772,153 files to sync). `pg_ctl stop -m fast -w -t 60` timed out,
`_stop_postgres` ignored it, and `stop_services` reaped the server (SIGTERM,
2 s, SIGKILL). At 20:56:45 the restart found it "not properly shut down":
27 s syncing the data directory and 54 s of redo, ready at 20:58:07. `pg_ctl
start -w -t 60` gave up at about 20:57:45 (13:57 UTC, the Sentry event) and
`_start_postgres` raised `Refused`, though the server came up 22 s later.
The routine's port hypothesis is wrong: the server listened on 5478 at once.

**Fix** (`core/workspace.py`): both `pg_ctl` waits use one constant,
`PG_WAIT_S = 600`, in place of `-t 60`. A fast shutdown then finishes its
checkpoint before the reap, so no crash recovery follows; a restart after a
real crash (a killed kernel) waits for recovery instead of refusing a server
that is coming up. 600 s is about 7 times the observed recovery. No retry,
no new check. `_stop_postgres` keeps falling through to the reap when
`pg_ctl` still fails: that path is the existing cleanup.

**Tests** (`tests/test_pg_wait.py`, `_service_run` replaced by a fake
`pg_ctl` that takes its `-t` and a needed duration, so nothing sleeps):
- a stop whose shutdown needs 90 s succeeds, and `stop_services` then
  reports the server `stopped`, not reaped;
- a start whose recovery needs 82 s (the observed case) returns, no `Refused`;
- a start that never gets ready within the wait still raises `Refused`
  naming `postgres.log`;
- `pg_ctl status` 0 still returns without a start.

Commit closes #3689.

## 2. The sentry routine tells a turn to start a fix task, which no turn can

**Observed:** runs that filed #3678, #3682, #3683, #3687, #3688 and #3689
each failed at `python -m core routine sentry --finding` (the turn's
database settings point at its own Postgres, rightly); a chat session
started each fix by hand. Task 7b7bfad2c2eb named this and left it;
`routines/sentry/routine.toml` is unchanged since.

**Fix:** reuse the weekly reviews' path. The `FIX <key>[,<key>] <now|week>
<text>` harvest in `routines/audit/runner.py` moves to `core/findings.py`
as one function over one note (parse, keys under the routine's prefix,
`start_fix`), called by the audit runner as now and by `task_runner`
(`core/routines.py`), which harvests its routine's ended runs (the `run`
ids of its `routine.ran` rows, `task.ended` `decided`, not yet named by a
`harvested` row on the objective) before starting the new run. A task
routine's fix starts with the FIX line's text as its finding, a child of
the project's dev room session (`dev_room`), else of the objective. The
sentry instruction now says: for each E, file the issue, then put
`FIX sentry:VALOR-N week <instruction naming the issue>` in the `Done:`
note. Keys `sentry:VALOR-N` match the hand starts already made.

**Tests** (`tests/test_audit_routine.py` stays green unchanged; new cases
in a sentry/task-runner test): an ended sentry run whose note has a FIX
line starts one fix with that key under the dev room at the next firing;
the same note is harvested once; a key a task holds starts nothing; a
line whose key lacks the `sentry:` prefix starts nothing; a run that ended
merged or stopped starts nothing.

Docs: `docs/routines.md` Findings section names the task runner's harvest.

## Out of scope

Why that cluster has 772k files to sync (its project suite's
databases); the 24 h lag before a sentry fix starts (next 06:00 firing; a
session can still start one sooner by hand).
