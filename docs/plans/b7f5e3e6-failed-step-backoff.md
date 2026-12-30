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

## Fix (`core/serve.py`, `Kernel._step`)

Before the post-step read, record the step's own rows as seen:
`self.seen[task_id] = max([latest, *written])`. The read that follows then
sets it exactly as now (from `latest`, up to the first row another writer
added). If the read raises, the step's own rows stay seen, so neither the
park nor its clearing steps the task again before `retry_due`, a wake, or
another writer's row. The one cost: if another writer's row came in below
the step's last row and the read then failed, that row waits for the
task's next row, retry or wake, not the next tick. That is acceptable for
a read that failed. It adds no new check or guard: it moves an existing
assignment earlier, so it is a bug fix and not governance.

## Tests (`tests/test_serve.py`)

- New, beside the red test: a chat session whose turn fails, and whose
  kernel read after the step raises once (a `tasks.brief` the step's tail
  calls, monkeypatched to raise one time), is stepped once in 6 ticks, has
  one `step.failed` and no `task.ended`. Without the fix it fails `2 == 1`
  (seen in the reproduction).
- The same with `serve_tick_s` small enough that `parked` clears between
  ticks (the `op` fixture's 0.2 s, with a sleep past it between ticks): still
  one call. This covers the production path where the clear, not a new row,
  unparks the task.
- Unchanged and still green: the red test itself, `test_a_retry_due_keeps_the_place_its_last_row_gave`,
  and the rest of `tests/test_serve.py`, `tests/test_usage_limit.py` and
  `tests/test_judgement.py` (the retry readers). Then the full suite under
  `-n auto`.

## Out of scope

- Why the verify run's database failed (load, or a full disk on that Mac):
  there is no evidence left. The disk side is task 9ce8c9c1's.
- Any retry or timeout around `db.connect`.
- Repeat-until-green test helpers.

This plan file is removed in the fix commit, since a bug fix is a commit with its test.
