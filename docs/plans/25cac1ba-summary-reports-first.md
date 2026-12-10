# The nightly summary reads a day's reports first (bug fix, task 25cac1ba)

A bug fix (hard rule 9): this file exists for the plan stage only and the
fix commit deletes it, so the merged diff is one commit with its test.

## The defect

`routines/summary/runner.py` `material()` joins the window's blocks oldest
first and returns `"\n".join(lines)[:MATERIAL]` (40,000). On a busy day the
evening is dropped silently, and that is when merges and releases land.
Observed on a client project's record (task 4d917881cb75, 2026-12-10): 9 Dec
material 238,930 characters with the release at 211,454 (17% seen); 3 Dec
164,459 with the merge at 47,640 (24% seen). The summary carried "built, not
merged" for 7 nights and a chat session answered a client from it.

## The fix

1. **Reports first, never cut.** `material()` gets the window's reports:
   for the reach's tasks, rows in `[first 00:00, last+1 00:00)` Bangkok of
   `task.delivered` (its `summary`), `task.ended` with `kind: decided` (its
   `text`, the ended report), and each merge as `core/outcomes.merges`
   finds it (task, head/squash sha, target branch, time). Read in
   `routines/summary/runner.py` with one query for the rows (merges via
   `outcomes.merges` over the ledgers of tasks with a done outcome in the
   window; reuse, no second merge parser). They go in a section
   "# Delivered, merged and ended" under each day, whole, before the
   blocks; the final `[:MATERIAL]` no longer applies to them.
2. **The rest fills what remains.** Budget = `MATERIAL` minus the reports'
   length (never below 0). Each day's block text gets an equal share of
   the budget, a short day's unused share passing to the others; a day cut
   to its share keeps its start and ends with one line saying so:
   `[cut: N of M characters of this day's record not shown; its
   deliveries, merges and ended reports are whole above]`. Nothing is
   dropped without that line.

No new check, gate or guard: this changes what one prompt is given.
Docstrings of `material()` and the module, and `routines/README.md` if it
describes the material, updated to match.

## Tests (`tests/test_summary.py`)

1. **The 9 Dec shape:** one day, blocks totalling ~240,000 characters, a
   task delivered (and merged) late in the day so its turn text sits past
   character 200,000: the delivery summary and the merge's sha are in the
   material, and the cut line is present. Fails on today's code.
2. An ended report (`task.ended` decided) late in a big day is whole in
   the material.
3. Two days, one small and one huge: the small day appears whole, the huge
   day is cut with the line, and the second day is not dropped.
4. A small day: no cut line, material as before (blocks whole).
5. Reports outside the window, or of a task outside the reach, are absent.

Existing summary tests stay green; full suite and lint before handing on.

## Out of scope

Routing merge reports to a project's product room (fix 2 of task
4d917881cb75, Tom's pick). Closing the stale 25 Nov wait.

## Rollout

Merge, then each Mac's own update job
(`launchctl kickstart gui/$(id -u)/com.valor.routine.update` on each).
