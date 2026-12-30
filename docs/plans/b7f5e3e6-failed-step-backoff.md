# A failed chat step waits out its backoff even when the kernel's read after it fails

Verify red at 1420a70cb, task b7f5e3e6:
`tests/test_serve.py::test_a_chat_session_whose_turn_fails_waits_for_its_backoff`
failed under `-n auto` with the runner called twice (`assert (2 == 1)`). It
passes alone, in 48 parallel copies under CPU load, and in a full suite run
(1715 passed), so the cause is environmental. The same run's other reds
(`test_call`, `test_desk_answer`) point to a loaded or failing database. The
run's own logs are gone with its check directory.

## Cause

Observed in a reproduction, 2026-12-31: one exception in `Kernel._step`
*after* `router.step` returns (its `db.connect`, `ledger.read` or
`tasks.brief`) gives exactly `assert (2 == 1)` and the log line
`job failed: RuntimeError(...)`. When that happens:

1. `self.seen[task_id]` is never set, because it is assigned only after that read.
2. `_start`'s `finished` parks the task at `latest`, the row from *before*
   the step.
3. On the next tick, the step's own `step.failed` row is newer than the
   park, so the task is unparked. `latest > seen` lets `_ready` step it
   again at once, skipping `router.retry_due`'s backoff. In production
   `parked` also clears every `serve_tick_s`, so the backoff is skipped even
   without a new row.

So a database blip during a chat outage turns the 60 s to 900 s backoff
into a retry on every wake, and `STEP_TRIES` ends the session within
seconds. That is the failure the test's docstring says must not happen.

## Fix

Only the branch that walks the step's rows (a status other than `moved`,
`idle` or `parked`) changes. For those three, a failed read leaves `seen`
as it is today, so a moved step whose read raises is still stepped again
in its new state.

- `core/ledger.py`: `WRITTEN` collects each written row's id, type and
  payload (a dict from id to `{"type", "payload"}`), not just the id. Its
  only reader is `Kernel._step`.
- `core/serve.py`, `Kernel._step`: before the post-step read, and only in
  that branch, set `seen` from the written rows alone. Walk them in id
  order above `latest`, skip quiet rows (`ledger.quiet`), and stop at a
  `child.reported` row. A chat's own report waits for a turn. The task's
  chat kind is not known before the read, so the walk stops there for
  every task. Then the read and the existing loop run unchanged. When the
  read works, they set `seen` exactly as now, from `latest`. When it
  raises, the step's own rows stay seen. Neither the park nor its clearing
  then steps the task before `retry_due`, a wake, or another writer's row.
- The one cost: if another writer's row lands between the step's own rows
  and the read then fails, that row waits for the task's next row, retry
  or wake. That is acceptable for a read that failed.

This moves an existing assignment earlier and adds no check or guard, so
it is a bug fix and not governance.

## Tests (`tests/test_serve.py`)

To inject a failed read, wrap `serve.tasks.brief` so that it raises once,
on its first call after the runner has run. The runner sets a flag, so the
calls `_ready` and `router.step` make before it are not touched. The call
that raises is the one in `_step`'s tail.

- A chat session whose turn fails, with that read raising once, is
  stepped once in 6 ticks. It has one `step.failed` and no `task.ended`.
  Without the fix it fails `2 == 1`, as the reproduction showed.
- The same, with a sleep past `serve_tick_s` between ticks, so
  `Kernel.tick` clears `parked`. It is still stepped once. The `op`
  fixture sets `serve_tick_s=0.2` on the shared settings object that
  `serve` reads (`bridges.configure` sets it in place, `tests/bridges.py:51`);
  `tick` clears `parked` once `serve_tick_s` has passed since `parked_at`.
  The builder confirms both still hold when writing the test.
- Boundary: a runner that writes a row moving the task to a new state and
  returns `moved`, with that read raising once, is stepped again in its
  new state within a few ticks.
- Boundary: a chat runner that writes its own `child.reported` and then
  fails, with that read raising once, is stepped again for the report: it
  is not left seen.
- Unchanged and still green: the red test,
  `test_a_retry_due_keeps_the_place_its_last_row_gave`, the rest of
  `tests/test_serve.py`, `tests/test_usage_limit.py` and
  `tests/test_judgement.py`. Then the full suite under `-n auto`.

## Out of scope

- Why the verify run's database failed (load, or a full disk on that Mac):
  there is no evidence left. The disk side is task 9ce8c9c1's.
- Any retry or timeout around `db.connect`.
- Repeat-until-green test helpers.

The fix commit removes this plan file: a bug fix is a commit with its test.
