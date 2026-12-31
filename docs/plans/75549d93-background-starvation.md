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

## Fix: one rule, "background unless urgent or waited", in the scheduler

`tasks.background` stays as it is ("carries `Brief.routine`"): its other
caller, `routines.catches` (core/routines.py:820), leaves background tasks'
verdict rows out of the guard catch table, and that must not change. The
scheduling class is decided in one place, `Kernel._ready` (core/serve.py
~1319), for a harness step:

    background = await tasks.background(conn, task_id) and not (urgent or waited)

- `urgent`: a new small helper, `tasks.urgent(conn, task_id)`, true when the
  task's own or an ancestor's `task.started` marker carries `finding.now`
  (same recursive walk as `routine_of`).
- `waited`: the `at` of the row `since` already takes (the latest non-quiet
  row) is older than `BACKGROUND_WAIT = 1 hour`. This is time since the
  task's last row, not since it became ready: a step ready again on
  `retry_due`/`wake_due` with an old latest row is promoted at once, which is
  acceptable (it has waited). `docs/routines.md` states the bound as "an hour
  after its last row".

Nothing else in the scheduler changes: the ranking key, the queue order
(latest row oldest first, so an aged step goes ahead of foreground steps
ready after it), placements, idle-last, `max_turns`.

- **Urgent marked at start, one place per path.** `findings.start_fix` gains
  `now: bool = False` and writes `"now": true` into the marker's `finding`
  when set. `harvest_note` passes `now=(when == "now")`, which covers the
  weekly audit reviews (`routines/audit` `harvest`) and task routines
  (`harvest_runs`) alike; `kev_check` passes `now=True`. `Finding` is
  unchanged, so verify's, sentry's and the hand path's call sites are
  untouched and start no `now` fix.
- **Why ageing and not reserved slots.** A reserved slot gives background
  half the Mac whenever any routine work exists, even while Tom's work waits;
  ageing costs foreground nothing until a background step has waited an hour,
  then serves it once in ready order. It is the smaller change: one
  expression in `_ready`, no new set or count.
- **Why one hour.** A routine step then waits at most an hour after its last
  row plus the time a slot takes to free; a nine-step fix on a busy Mac
  finishes within the day instead of never. A constant beside the code, not
  a setting.
- **A promoted step runs as foreground** (in `self.harness`), so a rollout
  waits for it instead of cancelling it; otherwise a merge every hour would
  cancel it and its wait would start over. Its verdict rows are still
  classed by `tasks.background`, unchanged, for the catch table.
- **The three live tasks** (37d2dddc3939, 660deecf714e, 094053ca393c) were
  started before `finding.now` existed and the ledger is append-only, so they
  are not re-marked. Ageing serves them in ready order alongside the other
  six 01:34 tasks and the foreground stream, two slots at a time; each later
  step waits up to an hour again once its own rows are fresh. They may not be
  first; the confirmation allows for it.

## Out of scope

Re-marking already-started tasks; changing `max_turns`; `tasks.background`
and the catch table; the rollout cancellation of unpromoted background turns;
any new setting, check or gate.

## Tests (tests/test_serve.py, tests/test_audit_routine.py)

1. **The replay:** `max_turns=1`, two foreground tasks that keep stepping
   (each step writes a row, so one is always ready), a routine fix task whose
   marker carries `finding.now`: it gets the next slot. Fails on the old code.
2. **Non-urgent ageing:** same stream, a routine task without `now`: no step
   while its latest non-quiet row (the one `since` takes) is under an hour
   old; with that row's `at` set back past `BACKGROUND_WAIT` it gets the next
   slot, ahead of foreground steps ready after it. Fails on the old code.
3. **Boundaries:** a `now` marker on the routine-carrying parent makes its
   child foreground for scheduling; a `finding` marker without `now` stays
   background; `tasks.background` is still True for a now-marked routine
   task (so the catch table is unchanged); the existing foreground-first test
   still passes, so fresh background still waits behind foreground.
4. **Marker, both paths:** an audit harvest with a `FIX ... now` line
   (`harvest_note` via `goal(keys, "now", said)`) and a KEV match
   (`kev_check` via `_kev_finding`) each start a fix whose `task.started`
   carries `finding.now`; a `week` line's fix does not; verify's findings
   (`Finding` unchanged) do not.
5. Full suite under 5 minutes; lint clean.

## Delivery

The build commit deletes this file (hard rule 9) and says "Governance: none
added". Merge, roll out through each Mac's update job, then on the Cowboy
confirm in each task's ledger (a step row after `task.started`, not only
`kernel.log`) that 37d2dddc3939, 660deecf714e and 094053ca393c took a step,
waiting with a wake for slots to free before reporting. Two plain lines for #valor-dev.

Stakes: the kernel's scheduler on every Mac; a mistake reorders all work, but
it is one comparison and reverts with one commit.
Governance: none added (ordering only; no check, gate, limit or setting).
