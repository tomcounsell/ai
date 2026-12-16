# Each repository reviewed once, by one Mac (task 720929c0)

Bug from the first weekly run, 2026-12-09 (P-058). Observed (task ed32bd34eb65's
read of each Mac's ledger): `tomcounsell/work-vault` got both reviews on the
Cowboy and on the Pirate, and each raised its live-secret finding as `now`.

## Cause

Three specs name that repository: `work-vault` (machine Cowboy),
`yudame-legal` and `yudame-services` (both Pirate). The `audit` runner
(`routines/audit/runner.py`, `runner()`) reads `workspace.Spec.here`, this
Mac's specs only, and picks "the first spec by name" per repository among
them. So the dedupe works within one Mac and never across Macs: the Cowboy
picks `work-vault`, the Pirate picks `yudame-legal`, and both start. No other
repository is shared across Macs today (checked every spec's `repo` and
`machine`), so work-vault is the only one hit.

## Fix

- `runner()` reads `workspace.Spec.all` (the `projects` default) and, sorted
  by name, gives each repository to its first spec across every Mac. That
  owner alone decides: the repository is reviewed only where the owner is
  placed (`spec.placed_here`) and only on the owner's `audit_day`. A
  non-owner spec's machine or day no longer starts anything. For work-vault
  the owner is `work-vault`, the Cowboy's: the project named for the repo.
- Docstring of `routines/audit/runner.py` and `docs/routines.md` (the
  "each project placed here" paragraph) say the same in a sentence.
- No spec change and no new field.

## Tests (`tests/test_audit_routine.py`)

- Two specs share a repo, the first by name placed elsewhere, the second
  here: this Mac starts nothing.
- The same pair with the first here, the second elsewhere: one review here.
- The owner here has `audit_day = "off"` while a later spec here says
  Wednesday: nothing starts (the owner's day governs, so no Mac reviews a
  repo twice a week through different days).
- Existing tests unchanged, including "a project placed on another Mac
  starts nothing" and "one task per repo when specs share it". Full suite.

## Operational steps (after merge)

- Roll out to the four Macs through each Mac's update job; confirm each is
  on the merge head.
- Close the Pirate's open work-vault fix task(s) from its run (keys
  `security:tomcounsell/work-vault:...`), read from the Pirate's ledger over
  SSH, with `valor-record act stop <task> --why "duplicate: work-vault is
  reviewed on the Cowboy; the file was purged by cb41861ae7e7" --by valor`
  run on the Pirate. The Cowboy's two work-vault secret tasks stay: they are
  the owner's, and key rotation after the purge is unconfirmed, which they
  may still need to ask for. The report names that.

## Out of scope

The queued fix-task backlog, a client repo's 404, `now` misuse on one client project,
and leftovers counted instead of fixed (all in ed32bd34eb65's report).
No guard is added; this changes how the owner is chosen.
