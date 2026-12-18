# Ready steps are served in the order they became ready (task 8166497b)

A bug fix (CLAUDE.md rule 9). This file exists only for the plan stage's
signal: the build deletes it and carries the cause in its commit message,
so nothing under `docs/plans/` merges.

## Cause (observed, Valor the Cowboy, 2026-12-18)

`Kernel.schedule` (`core/serve.py:1213-1227`) sorts ready harness steps by
(background, idle, `tasks.queue` position), whose base order is task
**start order** (`core/tasks.py:807`), and starts `ranked[:free]`
(`max_turns` 2). A continuing task writes rows each step, is ready again
the moment it ends, and outranks every task started after it.

- 5a6318556706: `judge.decided` precise at 14:59 UTC (row 240087), state
  plan, ready from then; its first `turn.started` is 19:51 (row 242772);
  kernel.log names it first at line 11362. Meanwhile 6aaf3f4be1fe and
  748083f77c94 started step after step at "queue position 1 of N ready",
  across the holds for 47d9872d5 and 21580b2ef.
- **Not foreground-first** (the critique's question, checked): 5a6318556706,
  6aaf3f4be1fe, 748083f77c94, 0a25ae8cb1d6, 991be83fcab8 and 42aca09cde99
  all have parent 8218ec044080 (the #valor-dev chat session, started by the
  kernel, no routine) and `routine` None (`valor-record tasks --json`), so
  `tasks.background` is the same (foreground) for all of them; 011d891ddba4
  and f5683c8d6a5c are routine None too. Same class, so start order decided.
- A rollout hold starts nothing; the restarted kernel ranks by start order
  again, so the hold did not cost the place, the base order did.

## Fix

- `schedule`'s base order for `tasks.queue` is every open task by its
  latest non-quiet row id, oldest first (ties by id): a ready step's
  `latest`; a running task's the `latest` its step started at; a task with
  no step now, the latest `_ready` read. `_ready` records it in
  `self.since[task_id]` where it computes `latest`; tasks never read (the
  chats-only early return) sort after, in start order, so placements
  anchored to them still apply. Placements (`task.placed`, the
  reconciler's) apply as moves over it, as now. Foreground first and
  idle-behind-the-rest unchanged.
- `router.queue_line` uses the same base order (open tasks by latest
  non-quiet row from the rows `open_ids` already returns).
- Docs: `core/README.md` queue paragraph, `serve.py` module docstring,
  `docs/machine.md:176-177`, `tasks.queue`'s docstring ("`order`, the
  caller's base order").

No new check, gate, limit, or setting.

## Deliberate, tested

A task made ready with no new row (`router.retry_due`, `session.wake_due`)
keeps the place its last row gave it, so it goes ahead of steps that
became ready while it backed off or slept: it was ready first, and the
delay was the kernel's or its own wait, not a new place.

## Tests

- `tests/test_serve.py`, replaying the case: `max_turns=1`; older A and B
  continuing (each step writes rows, `moved`); fresh C ready after their
  rows while A runs. C gets the next slot ahead of A and B. Across a hold:
  `restart_due` set while A runs, nothing starts, then a new `Kernel` (the
  restart: empty `seen`/`idle`/`since`) starts C first.
- A placement anchored to a running task: C placed after running A goes
  after A's next ready step.
- A retry due with no new row keeps its earlier place (`retry_due`
  monkeypatched true) ahead of a step ready later.
- Unchanged and passing: `test_an_idle_task_gives_the_slot_to_other_ready_work`,
  the queue-line test, `test_queue_order_is_...` (renamed: `tasks.queue`
  itself is unchanged, only its `order`).
- Full suite under 5 minutes.

Stakes: the kernel's scheduler on every Mac; reversible by revert, no
data change. 0 critique and review rounds (bug fix). Roll out through each
Mac's own update job.
