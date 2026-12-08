# P-058: weekly security and dependency reviews

Tom, #valor-product 2026-12-08 03:28/04:03/04:05 UTC: a weekly security
review and a weekly dependency review of every software repo in active
work, Wednesdays unless a project says otherwise, every default cadence one
step faster. Mission item: Tom's ask (rule 2). No governance: the reviews
report and start ordinary tasks; nothing blocks a merge.

## Two premises in the pitch that the code does not hold

- `valor-record act start` is a chat session's alone (`chat_tasks.performers`
  returns none for a task with no chat), and its `--key` dedupes within one
  turn (`<turn>/act/<key>`), not across weeks.
- The one mechanism that starts a routine's fix task deduped across runs is
  `core/findings.py` (`start_fix`, `holder`, `cleared`). Rule 4: use it.

So the review task lists its findings in its `Done:` note, and the runner,
which holds the database, starts their fix tasks through `start_fix`.

## What is built

1. **`audit_day` on `Spec`** (`core/workspace.py`, docstring): `monday`..
   `sunday` or `off`, any other value refused, absent = `wednesday`. No
   private spec sets it until all four Macs run the merge (older Macs refuse
   unknown keys); the rollout note says so.
2. **`routines/security/routine.toml`, `routines/dependencies/routine.toml`**,
   runner `audit`, ceiling `act`, model `frontier`, mission item and need as
   above. Each instruction carries its cadence table from the pitch verbatim
   (S1-S16, D1-D15, quiet repos D1-D5), the per-stack tools (uv audit,
   pnpm/npm audit, cargo audit, trufflehog, osv-scanner, Semgrep/Bandit high
   confidence, `sentry-cli` on the spec's `SENTRY_PROJECT` for S5 only),
   change-driven items run only when their files changed, low and dev-only
   hits counted not listed, unreadable items (no admin) marked so, and the
   note's form (below). Schedule `interval = 900`, not daily 03:00: fix
   tasks start when a review ends, so a KEV or live secret waits minutes,
   not a day.
3. **`routines/audit/runner.py`**, registered as `audit` in
   `_routine_runners`. Each firing, for the routine `R` (security or
   dependencies):
   - **Start.** For each `Spec.here()` not `off` whose audit day is today
     (UTC date, from 12:00 UTC), grouped by repo URL (first spec by name stands for the
     repo): skip a repo already started today (marker `audit.day`); dependencies skips one
     whose GitHub dependency-graph SBOM lists no package but the repo itself
     (a failed read, 403/404 or graph off, starts the review anyway and is
     named in `Ran`'s summary);
     count default-branch commits in 30 days (`gh api`, Valor's token).
     Both reviews start on every repo (Tom, 2026-12-08 14:27: "2 per repo
     means 2 separate scans"); only dependencies skips an empty graph. One
     SDLC task per repo through `ctx.start_project`, parent the objective,
     marker `{"sdlc": 1, "audit": {"repo", "day", "active"}}`, instruction =
     the routine's, plus the tiers due (weekly; monthly when the date is the
     month's first audit day, day ≤ 7; quarterly on that day in
     Jan/Apr/Jul/Oct), active or quiet, and last week's note for that repo
     (the latest ended audit task's `task.ended` text) quoted as data.
   - **Harvest.** Every audit task of this routine (marker `audit`) that
     ended with a `decided` note and has no `audit.harvested` row; the row
     is written on it once its fixes are started, so a note ending during a
     firing is read by the next one, and a re-read is harmless (`start_fix`
     returns the holder). A task that ended merged, stopped or failed has
     no note: nothing starts, nothing clears.
     Lines `FIX <key> <now|week> <text>` start fixes; lines `FIXED <key>`
     clear. Keys not prefixed `R:<owner/repo>:` are ignored. Each FIX goes
     through `start_fix` with project = that spec and parent = the dev
     room's session (`intake.session_for` on `board`, else the first chat
     whose role is `engineer`), else the run's objective (the operator chat
     hears it). Each fix gets a goal; how it is raised and landed follows
     the project's own practice, and where that is unclear it reports
     rather than pushes (Tom, 2026-12-08 05:51). A `now` fix acts at once. `cleared` = the FIXED keys that
     `held_ended(R:<repo>:)` holds, so a `nothing new` note, or a week an
     item did not run, clears nothing (findings.py: the run saw it gone).
     `_cleared_after` counts a clear only from a `routine.ran` whose `run`
     started after the fix task, so a firing that clears names as its
     `run` the latest-started review task whose note it harvested (a week
     after any fix it clears); otherwise its `run` is the first task it
     started, or None.
   - `Ran`: `started`/`finished`/`nothing_due` with counts.
   `start_fix` gains `project` and `parent` arguments; a given `project`
   replaces the routine's, so the `routine.project` refusal applies only
   when none is given, and `verify` is unchanged. `findings.instruction` is
   reused.
4. **The note**, which the instruction asks for. The review task changes
   no code: it reports, and fixes are the runner's tasks. `Done:` then new
   since last week, fixed, still open with age, not readable, then one line
   per finding to fix (`FIX`) and per held finding now gone (`FIXED`). Key
   grammar, so the same finding keys the same each week:
   `R:<owner/repo>:vuln:<GHSA or CVE id>`, `R:<repo>:pkg:<ecosystem>/<name>`
   (abandoned, yanked, outdated, licence, new dependency),
   `R:<repo>:secret:<detector>:<path>:<first commit>`,
   `R:<repo>:code:<rule id>:<path>` (S3, S13), `R:<repo>:config:<item>`
   (S4-S16 by item number). A quiet repo with no new alert and no lockfile
   change stops at once with `Done: nothing new`. Once-only items (D8) run
   when last week's note has no `D8 done` line.
5. **Spend.** `routines.report` rolls up the objective tree: the review
   tasks. Fix tasks sit under the dev room's session, so their spend is
   read by their marker (`finding.source` = the routine) with
   `tasks.tree_spending`; `docs/routines.md` says so, for the 4-Wednesday
   revert signal.
6. **Docs**: `routines/README.md`, `docs/routines.md`, `docs/rollout.md`
   (`brew install trufflehog osv-scanner`; audit_day after all four Macs).

## Out of scope

The nightly sentry routine and the review stage, any check that blocks a
merge, posts beyond what the project's own practice calls for, dashboards, new stores,
paid GitHub features, any spec field but `audit_day`, P-057's catch-up.

## Tests

- `tests/test_workspace*`: audit_day each weekday and `off` parse; `Friday`,
  `""`, `3` refused; absent = wednesday.
- `tests/test_audit_routine.py` (fake gh, fake `start_project`, real DB as
  `test_verify_routine.py`): non-audit day starts nothing; a spec's own day
  starts; two specs on one repo start one task; `off` starts none; quiet repo
  gets both; empty SBOM gets security only; second firing the same day
  starts nothing; monthly tier on day ≤ 7, not on day 8; quarterly in April's
  first audit day, not May's, not April 8+; a spec on another Mac starts
  nothing; harvest starts one fix per FIX key in the dev room's session with
  the spec's project; a key still held next week starts none; a `now` key's
  instruction acts at once and a `week` one is not urgent, both following the
  project's practice; every FIX line starts its task; the same FIX key
  two weeks running starts one task; a `nothing new` note clears nothing; an
  unlisted, unfixed held key stays held; a `FIXED` key is cleared
  (`findings.holder(key)` is None afterwards, and a recurrence starts a new
  task); a note ending after one firing's read is harvested by the next,
  and a harvested note is not read twice; a task
  ended merged or stopped (no note) starts and clears nothing; a failed
  SBOM read starts the review and is named in the summary; a foreign-prefix
  line is ignored; no board and no engineer chat falls back to the
  objective; `start_fix` with a project and a routine with none starts.
- `tests/test_verify_routine.py` still passes; `tests/test_bloat.py` passes;
  both routine.toml files load (`routines.load`).

## Done

Tom acts on a note or fix task from a real run (date recorded). Review 14
days after the first Wednesday: new findings surfaced, fix tasks landed,
no posts beyond KEV and secrets.
