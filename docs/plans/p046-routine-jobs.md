# P-046: every update installs each routine's job

A defect (rule 9): one fix commit with a test. This file exists only because
the plan stage needs one; the fix commit deletes it, so main gets no plan file.

## Cause (confirmed in the code, 2026-11-30)

`core/permissions.py` `ensure`, every update's check of this Mac's setup,
calls `gone()`, which boots out a routine job whose routine was deleted. Nothing
writes a routine job that is missing. Routine jobs are only ever written by hand
at rollout (`docs/rollout.md` step "core routine NAME ... --plist >"). So no
routine added after a Mac's rollout reached it. On the four Macs (checked over
ssh today) `summary` and `memory-bench` are on none. `sentry` is only on the
Cowboy, and `watch` only on the Cowboy and the Captain.

**Cowboy `hours`, "never run":** its plist was written from a task's sandbox
shell and carries that task's scratch Postgres settings (`VALOR_PGHOST=127.0.0.1`,
`VALOR_PGPORT=5445`, `VALOR_PG_PASSFILE` in the deleted workspace
`valor-tasks/2c7b30edba4c`). Every 02:00 run fails in `db.connect` with
"connection refused" (`~/Library/Logs/valor/routine-hours.log`). It is a
defect, caused by the same hand install. The code fix removes the hand step,
and the plist itself is fixed during rollout.

## Change

1. `core/permissions.py`: beside `gone()`, a missing `com.valor.routine.<name>.plist`
   for each routine in `settings.routines_dir` is written from `routines.plist(routines.load(name))`.
   That runs in the kernel's process, so the job gets the kernel's interpreter,
   checkout and `PLIST_ENV` settings, which `PLIST_ENV`'s comment says must match
   the kernel's. On all four Macs today the kernel's settings are the ones the
   routine jobs carry. It is recorded in `fixed` as `<label>: installed`, and
   the existing loop loads it, since it is not loaded. A plist already in place
   is left as it is: no rewriting, and no new check.
2. Docs: the `permissions.py` docstring, the `routines/README.md` line, and the
   `docs/rollout.md` routine step (the kernel's first update installs the
   routine jobs; no routine plist is printed by hand).
3. Delete this plan file in the same commit.

Out of scope: rewriting existing routine plists when the toml's schedule or
the env changes, and backfilling the Cowboy's missed November hours. The
delivery names both.

## Tests (`tests/test_permissions.py`)

- A routines dir with two loadable routines, one plist present: `ensure`
  writes the missing one, whose `Label`, `ProgramArguments` (launcher,
  interpreter, `-m core routine NAME`) and schedule match `routines.plist`.
  `fixed` names it, `reload` is called for it, and the present plist is
  byte-for-byte unchanged. A second `ensure` installs nothing.
- A deleted routine's job is still removed in the same call, and is not
  installed again.
- With no routines directory, nothing is installed (the existing test still holds).
- `test_every_committed_routine_keeps_its_job` still holds. An empty agents
  dir with the committed routines gets one plist per routine, `summary` among them.

## Rollout (after merge)

On each of the four Macs, `core update --wait`. Then `launchctl print
gui/$UID/com.valor.routine.summary` and `python -m core routines`. On the
Cowboy, delete the bad `hours` plist and boot out its job before the update,
so the update reinstalls it from the kernel's settings. Then run
`python -m core routine summary` once by hand on each Mac (otherwise the
first run is 01:30 tonight), and `hours` on the Cowboy. Confirm a summary
file for each project placed on each Mac.
Side effect to report: `memory-bench`, Tom's monthly measurement, is installed
for the first time and fires on 1 December 07:00 on the Mac where `valor` is placed.
