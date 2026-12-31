# Routine fix tasks starved by foreground work (task 75549d93)

A bug fix: the build commit carries the fix and its test and deletes this file.

## Case and cause

On the Cowboy, 2026-12-31: the 01:34 UTC security review started nine fix
tasks, three marked `now` ("act on it at once"). By 13:05 none had stepped
while foreground tasks kept stepping (observed in kernel.log, reported by the
request). `Kernel.schedule` (`core/serve.py` ~1270) ranks ready steps by
`(background, idle, queue position)`, and `tasks.background` makes every task
under a `Brief.routine` background. With two slots and a steady stream of
foreground steps, background never reaches a slot. abec49ee0 fixed the order
inside a class, not across it.

## Fix: one rule, "background unless urgent or waited"

In `Kernel._ready`, a harness step's background flag becomes
`await tasks.background(conn, task_id) and not waited`, where `waited` is that
the task's latest non-quiet row (the one `since` already takes) is older than
`BACKGROUND_WAIT = 1 hour`. `tasks.background` returns False for a task
whose own or an ancestor's `task.started` marker carries `finding.now`.
Nothing else changes: the ranking key, the queue order (latest row oldest
first, so an aged step goes ahead of foreground steps ready after it),
placements, idle-last, `max_turns`.

- **Urgent marked at start.** `findings.Finding` gains `now: bool = False`;
  `start_fix` writes `"now": true` into the marker's `finding` when set; the
  audit runner's `goal` (`when == "now"`) and `_kev_finding` set it.
- **Why ageing and not reserved slots.** A reserved slot gives background
  half the Mac whenever any routine work exists, even while Tom's work waits;
  ageing costs foreground nothing until a background step has waited an hour,
  then serves it once in ready order. It is the smaller change: one
  comparison in `_ready`, no new set or count.
- **Why one hour.** A routine step then waits at most an hour plus the time
  a slot takes to free; a fix of nine steps on a busy Mac finishes within the
  day instead of never. Not a setting: a constant beside the code, named in
  `docs/routines.md`.
- **A promoted step runs as foreground** (in `self.harness`), so a rollout
  waits for it instead of cancelling it. Otherwise on a busy Mac a merge every
  hour would cancel it and its wait would start over.
- **The three live tasks.** They were started before `finding.now` existed;
  the ledger is append-only, so they are not re-marked. Ageing serves them:
  they have waited past the hour, so after rollout each takes the next slot
  in ready order.

## Out of scope

Re-marking already-started tasks; changing `max_turns`; the background-turn
cancellation on rollout for unpromoted steps; any new setting, check or gate.

## Tests (tests/test_serve.py, tests/test_audit_routine.py)

1. **The replay:** `max_turns=1`, two foreground tasks that keep stepping
   (each step writes a row, so one is always ready), a routine fix task with
   `finding.now`: it gets the next slot. Fails on the old code.
2. **Non-urgent ageing:** same stream, a routine task without `now`: no step
   while its latest row is under an hour old; with its rows' `at` set back
   past `BACKGROUND_WAIT` it gets the next slot, ahead of foreground steps
   ready after it. Fails on the old code.
3. **Boundaries:** a `now` marker on the routine-carrying parent makes its
   child foreground; a `finding` marker without `now` stays background; the
   existing foreground-first test (`test_ready_work_runs_foreground_first...`)
   still passes, so fresh background still waits behind foreground.
4. **Marker:** the audit harvest's `now` line and a KEV match start a fix
   whose `task.started` carries `finding.now`; a `week` line's does not.
5. Full suite under 5 minutes; lint clean.

## Delivery

Merge, roll out through each Mac's update job, then on the Cowboy confirm
from `kernel.log` / the ledger that 37d2dddc3939, 660deecf714e and
094053ca393c took a step. Two plain lines for #valor-dev.

Stakes: the kernel's scheduler on every Mac; a mistake reorders all work, but
it is one comparison and reverts with one commit.
Governance: none added (ordering only; no check, gate, limit or setting).
