# Weekly reviews: a dry run, an audit, a real run (task 727cd906)

Tom, #valor-dev 2026-12-08 15:25 UTC: dry-run the weekly security and
dependency reviews (P-058) on one client project as if real, watch and audit
them to improve how they run, then run again for real with every issue
reaching that project's dev room. The first scheduled run is Wed 9 Dec 12:00
UTC. Client and Mac names stay out of this repository; the operator notes
live in the private Valor folder.

## Run 1: dry, as if real (build stage, before any code change)

- On the Mac that hosts the project, confirm its checkout is on main's head
  (its update job was holding for running jobs at 15:00 UTC); if not, let
  that Mac's own update job land it first.
- Start both review tasks by a one-off script on that Mac (not committed),
  calling what the runner calls: `routines.ensure` for each routine's
  objective, `runner.instruction(...)` for the exact instruction, the same
  `gh.packages`/`gh.commits` reads, then `_routine_project` with
  the same parent, routine, ceiling, model and project. The one difference is
  the marker: `{"sdlc": 1, "audit_dry": {...}}` instead of `"audit"`.
  `harvest`, `_last_note` and `_started_today` select on `audit` only, so
  run 1's FIX lines start no fix task, run 2 does not read run 1's note as
  last week's, and run 2 on the same date still starts. No spec edit, no
  routine stopped, nothing posted anywhere.
- Watch each task to its end: turns, wall time, spending, what it read and
  ran (scanners, gh, Sentry), what it could not read, what it missed or got
  wrong, false positives (check each finding against the code), whether the
  note's FIX/FIXED lines carry the right prefix and parse with `FIX`/`FIXED`
  as written, and whether it read the project's own practice for raising
  issues (its CLAUDE.md, CONTRIBUTING, past fix PRs, dev room).
- Trace the path a FIX line would take: `dev_room(spec)` resolves to the
  dev room's session; a fix task, as background work (`Brief.routine` set),
  reports to that session; find whether that session posts it to the room or
  holds it. If it holds it, that is the arrival defect below.

## Audit fixes (build stage)

Each defect found is a commit with a test in `tests/test_audit_routine.py`
(or the module's own test file); each instruction change edits
`routines/security/routine.toml`, `routines/dependencies/routine.toml` or the
runner's `FIX_GOAL`/`NOW`/`WEEK`, with `docs/routines.md` kept true. Which
fixes exist depends on run 1; the ones already suspected:

- **Parsing.** A note that writes FIX lines as list items, in backticks or in
  a code fence would silently start nothing (`^\s*FIX`). If run 1 writes them
  any way the regexes miss, the regexes take that form.
- **Arrival.** Every finding a real run's fix task takes on reaches the dev
  room, through the fix task's report to the dev room's session. If the
  session holds a routine child's report quietly, the fix is in the fix
  task's goal (it says the room is told what was found and what was done)
  or in how that session treats a finding task's report, whichever is the
  one mechanism that already decides it. No new path to the room.
- **Instructions.** Whatever run 1 got wrong because the instruction misled
  it (wrong scope, a tier misread, a false positive the instruction invited,
  wasted turns), fixed in words, goal-oriented as Tom's 05:51 correction
  asks.

Merge is the kernel's. After merge, each of the four Macs takes the head
through its own update job; confirm each is on it.

## Run 2: real (after merge and rollout)

- Set `audit_day = "tuesday"` in the project's private spec; the next
  15-minute firing of each routine on that Mac starts both reviews through
  the runner itself. Once both tasks have started, remove the line again
  (default Wednesday). Tomorrow's firing then starts again (new date) with
  run 2's note as last week's, and held keys start no second fix.
- Watch as in run 1; then confirm each fix task started (`audit.harvested`)
  and that each finding's message is in the dev room (read it with
  `valor-slack read`). One that did not arrive is a defect, fixed the same
  way and the arrival re-checked.

## Out of scope

Other projects' runs; new spec fields; any check, gate or guard; changing
the cadence tables beyond what run 1 shows wrong; messaging anyone at the
client directly; posting anything but the fix tasks' own reports.

## Tests

- A test per defect, at its boundary: each FIX/FIXED form the note used and
  a near miss that must not start a task (wrong prefix, prose mentioning
  "FIX"); a fix task's goal or the session's handling naming the dev room.
- Existing tests whose assumptions move are updated, not deleted.
- `uv run pytest -q -n auto` under 5 minutes; `ruff check` clean;
  `tests/test_bloat.py` passes.

## Done

The report for Tom's thread: run 1's findings and mistakes, what changed,
run 2 against run 1 (time, spending, findings, false positives), and what
reached the dev room. Done for real once Tom has seen a run's issues in that
room; the spec is back to its default before the turn ends.
