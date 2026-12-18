# Ready steps are served in the order they became ready (task 8166497b)

A bug fix: the kernel's scheduler starves a fresh task behind older tasks
that keep stepping.

## Cause (observed, Valor the Cowboy, 2026-12-18, `~/Library/Logs/valor/kernel.log`)

`Kernel.schedule` (`core/serve.py:1213-1227`) ranks ready harness steps
foreground first, then by `tasks.queue(open_ids, moves)`, whose base order
is task **start order** (`core/tasks.py:807`); only `ranked[:free]` start,
`free = max_turns (2) - running`. A continuing task writes rows each step,
is ready again the moment its step ends, and outranks every task started
after it. So 5a6318556706 (ready 14:59 UTC) was never named in the log
while 6aaf3f4be1fe and 748083f77c94 (started earlier) took step after
step at "queue position 1 of N ready"; it first appears at line 11362.
Rollout holds (`restart_due`/`restarting`) start nothing; the kernel
restarts with empty `seen`/`idle`, and the start-order ranking puts the
same older tasks first again. 0a25ae8cb1d6 and 991be83fcab8 (10:02-12:00)
are the same shape.

## Fix

- `schedule` ranks non-idle ready steps by when they became ready: the
  step's `latest` (the task's latest non-quiet row id, already in the
  ready tuple), oldest first. Writers' placements (`task.placed`, the
  reconciler's proposal) still apply as moves over that base, through the
  existing `tasks.queue(order, moves)`; foreground before background and
  idle-behind-the-rest are unchanged. The order comes from ledger rows,
  so it survives a rollout hold and the kernel restart after it.
- `router.queue_line` counts "ahead" with the same base order (open tasks
  by latest non-quiet row), so the writer's line matches what the kernel
  runs.
- Docs: `core/README.md` and the `serve.py` module docstring say "the
  order they became ready (latest row), moved by placements" instead of
  "start order". `tasks.queue`'s docstring says `order` is the caller's.

No new check, gate, limit, or setting. No plan for `max_turns`.

## Out of scope

Slot count; a step's own duration; aging beyond ready order. A steer to a
waiting task gives it a later row, so it goes behind steps ready before
the steer: accepted, it became ready again then.

## Tests

- `tests/test_serve.py`, replaying the case: `max_turns=1`; older tasks A
  and B continuing (each step writes rows, `moved`); fresh task C ready
  after A's and B's last rows but before A's running step ends. C gets the
  next slot ahead of A and B. Across a hold: set `restart_due` while A
  runs, let it end (nothing starts, the chat-only path), then a new
  `Kernel` (the restart: empty `seen`/`idle`) starts C first.
- A placement still wins: C placed after A runs after A when both ready.
- Foreground before background and an idle task behind ready work keep
  passing (`test_an_idle_task_gives_the_slot_to_other_ready_work`).
- `tests/test_kernel.py`: the queue-line test, and
  `test_queue_order_is_start_order...` renamed to the order it now asserts.
- Full suite under 5 minutes.

Stakes: the kernel's scheduler on every Mac; reversible by revert, no
data change. A bug fix (CLAUDE.md rule 9): 0 critique, 0 review rounds.
Roll out through each Mac's own update job
(`launchctl kickstart gui/$(id -u)/com.valor.routine.update`).
