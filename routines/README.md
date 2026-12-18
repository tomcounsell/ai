# routines

Every scheduled task and runner.

## Scope

- Each routine is a directory holding `routine.toml`, and a runner module when its work is not a plain task. `python -m core routine NAME --plist` prints the launchd plist; none is committed. Every update installs and loads the job of a routine that has none on that Mac (`core/permissions.py`).
- Routines with runner modules: `expiry` (lists what is past ninety days, held in the record for Tom, deletes nothing) `verify` (the suite at the branch head, whose red groups start fix tasks through `core/findings.py`), `hours` (Valor's working time on each client project placed on the Mac, from the record, written to the project's Google Calendar), `invites` (accepting Google Calendar invites with a Meet or Zoom link and waking the project's call chat minutes before each call), `weekly_restart` (runner `restart`: in the weekly restart event's slot Tom accepted, the main Mac, last in its `VALOR_RESTART_ORDER`, gives each Mac its turn, one at a time with itself last; hold, drain, FileVault's one-time unlock; `core/restart.py`), `review` (at 02:00, each Mac's open items reported to the sessions that hear them, which close, hand on, answer on a default past its deadline, or keep each one; an ended session's leftover waits handed to its chat's live session once; another Mac's project's items relayed there over ssh where this Mac has no operator session; starts no task), `chrome` (everyday Chrome kept open with every needed profile bridged, a staged update applied 06:00-07:00 with profiles and tabs brought back, and tabs checked after the weekly restart; `core/chrome.py`), `summary` (each project's page on where it stands, rebuilt on a night after work on it, or after a kernel delivery, merge or end, from each day's deliveries, merges and ended reports and the rest of its record, every entry shortened to one length when the whole is past the cap, so a busy day's end is kept, and carried in its sessions' Briefs, posted to no one), `audit` (runner of `security` and `dependencies`: from 12:00 UTC, a review task per repository on the Mac and `audit_day` (default Wednesday) of its first spec by name across all Macs, and the fix tasks its note lists, started through `core/findings.py` in the project's dev room, which hears each one's report), and `watch` (the Macs in `VALOR_WATCH` read over ssh with `python -m core health`, a broken one's nightly upgrade held and, a watch later, fixed with `health --fix`, which restarts only a failing database and services that are not running, and each Mac it reads or itself with under 15 GB free reported once a day, on the main Mac every read Mac's `needs` kept on the "At Valor's Macs" tab of Tom's Desk (`core/desk.py`), not in chat, each Mac's waits on Tom saved to `~/Desktop/Valor/asks/<Mac>.json` and put by the main Mac on its "At Tom's laptop" tab, the decisions Tom writes on its cards delivered by each Mac to what waits on them, and a read target whose update fails (never its own Mac, which a peer reads) repaired by a `valor` task, a branch `python -m core realign` kept given a task to land or drop it). `sentry` (the nightly review of the `valor` Sentry project's issues) and `memory-bench` (the monthly re-run of the private memory measurement) have none: each names the kernel's `task` runner (`core/routines.py`), which starts one SDLC task with the instruction, only on the Mac the project is placed on, after starting a fix task for each `FIX <routine>:<key>` line in its ended runs' notes (`core/findings.py`, in the project's dev room), since a turn cannot start one.
- Every routine is an objective in `core/` with an effect ceiling. A routine is never a bare script.
- Extraction follows the mission rule: a routine exists on a demonstrated second need, and one unused for ninety days is deleted by default.

Governed by [docs/routines.md](../docs/routines.md); launchd on the machine is [docs/machine.md](../docs/machine.md).

## Imports

- May import: `core/`.
- Imported by: `core/__main__.py`, the composition root, which runs a routine's runner module. launchd starts routines; `tests/` exercises them.

## Effect classes

- A routine's ceiling is set when its objective is committed and never widens at run time.
- Most routines are `read` (sweeps, reports) or `propose` (drafts, branches, proposed memory). `conditions` is `propose`: it reads businesses' data and drafts agenda items for the next strategy meeting, and sends Tom nothing.
- An `act` inside a routine is performed like any other `act`: when requested inside the routine task's ceiling. A routine's turn is offered no send (only a chat session sends); its result is a quiet report held in the record, except a task started as a child of the chat session that hears it (a weekly review's fix task under its dev room), whose result wakes that session. The expiry sweep's deletion merge lands as any merge does, when its delivery passes and the merge predicate holds.
- Spend is metered on each run's task and the routine's spending over its period is reported; money never stops a routine.

## Not here

**Governance is restrained by structure, not sentiment.** Before any check, gate, hook, validator, review round, approval step, isolation, sandbox rule, denial, allowlist, refusal, capability removal, or verification layer is added, the change names the mission item it serves and the incident that already happened without it; missing either, it is not added. A bug fix never adds a guard; it fixes the code. Adding governance needs Tom's grant, one per instance, written in the plan file that adds it. Every guard is ledgered with the incident it prevents, the mission item it serves, and a ninety-day expiry; a guard that has not fired by expiry is listed for Tom, and deleted unless he keeps it. The reviewer asks whether the diff adds governance; a yes with no grant in the plan file is a refused merge. The same paragraph, in the same words, sits at the top of `CLAUDE.md`, in the persona rendered into every turn, and in the Not-here section of every directory README. No restraint skill, no hook that blocks hooks, no governance dashboard: each is the disease presenting as the cure.

- Long-running services (bridges, the kernel process). Those are started by launchd but live in their own directories.
- Watchdogs that kill or restart other processes on heuristics. Stop and recovery are `core/`.
- Scripts that run outside an objective in `core/`.
- Scheduling logic inside `tools/` or `bridges/`.
