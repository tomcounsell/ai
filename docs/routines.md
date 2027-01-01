# Routines

A routine is work Valor does on a schedule instead of on request. Each run is
a task like any other: a Brief with an effect ceiling, committed by the kernel before the first
turn, metered by the gateway, recorded in the ledger, and stoppable at any
instant. launchd supplies the time. The kernel supplies everything else. A
routine is never a bare script, because a script outside the kernel has no
metering, no ceiling, and no ledger, and so sits outside the constraint
"Bounded authority, metered spending" (`docs/mission.md`).

The code lives in `routines/`; its README states the scope and the import
rules.

## What a routine is

A routine is a directory under `routines/<name>/` in the kernel's own
checkout holding `routine.toml`, changed only by a reviewed diff. The kernel
reads it from `settings.routines_dir` and never from a task's workspace.

| Key | Holds | Serves |
|---|---|---|
| `name`, `runner` | the directory name, and which of the kernel's runners does the work (`expiry`, `conditions`, `verify`, `hours`, `invites`, `restart` (the `weekly_restart` routine's), `update`, `watch`, `task`) | Mac native (launchd for scheduling) |
| `ceiling`, `model` | the effect class every run's tree is capped at, and the model seat or an exact model id | Bounded authority, metered spending |
| `mission_item`, `need` | the mission item it serves and the demonstrated need, shown on the status page and never enforced | Mission item 5 |
| `created`, `instruction` | the date, and the text a run is given | Mission item 5 |
| `purpose`, `review` | one sentence on what the routine is for, and the date it is next looked at (Expiry, below); shown by `python -m core routines`, never enforced; every routine in `routines/` states both | Mission item 7 |
| `project`, `branch` | the project spec and branch a runner that starts a workspace task provisions | |
| `[schedule]` | `minute`, `hour`, `day`, `weekday`, `month` (whole numbers in launchd's ranges: 0-59, 0-23, 1-31, 0-7, 1-12), or `interval` in seconds, a whole number that fits a plist integer (signed 64-bit); calendar keys and `interval` are not given together, since the printer writes one trigger | launchd for the ranges; the printer for "not both" |

The launchd job is printed and never committed, since it names the checkout
and its interpreter, which differ per Mac:
`python -m core routine NAME --plist` prints a plist whose one program is
`python -m core routine NAME` run by the kernel's own interpreter, with the
schedule from the toml, the kernel's own `PATH` (`routines.launchd_path`:
the system directories, then those of `claude`, `git`, Postgres and `uv`,
and rustup's `$CARGO_HOME/bin` when it holds `cargo`, so a routine's checks run the project's setup as the kernel's do), and the
settings that were set when it was printed:
Postgres (`VALOR_PG*`, `VALOR_DB*`), and the three
that must match the kernel's so a routine's turns share Tom's turn slots and
resolve the same paths (`VALOR_MACHINE`, `VALOR_WORK`, `VALOR_PROJECTS`), and
Tom's addresses (`VALOR_OPERATOR_EMAIL`), which match no project's invites,
the Macs `watch` reads (`VALOR_WATCH`), where `update` snapshots the Valor
folder (`VALOR_SNAPSHOT_DIR`), the operator chat its reports go
to (`VALOR_OPERATOR_CHANNEL`, `VALOR_OPERATOR_CHAT`), and Tom's own chats, so the
watch's desk rows say where he answers (`VALOR_OPERATOR_SLACK_IDS`,
`VALOR_OPERATOR_TELEGRAM_ID`, `VALOR_OPERATOR_IMESSAGE`, `VALOR_OPERATOR_WHATSAPP`). It
names no script and carries no secret. launchd starts a job missed during sleep once
on wake and coalesces several missed intervals into one run, so a laptop
that sleeps through a schedule gets one late run, never a burst.

A run that needs a credential of the business's reads it from the shared
1Password vaults at use time, as any turn does ([machine.md](machine.md),
Keychain).

The `task` runner is the routine whose work is one task: it starts an SDLC
task (`{"sdlc": 1}`) on the routine's project with the routine's
instruction and ceiling, and the working session ends it with `stop.md`
when the work was only effects. It starts nothing, returning
`nothing_due`, on a Mac the project is not placed on, so a routine
installed on every Mac runs on one. `sentry` (the nightly review of the
`valor` Sentry project's issues) is one, and `memory-bench` (the 1st of
each month, 07:00: the private memory measurement re-run,
[memory.md](memory.md), Measuring recall) another. A run's result is held in the
record and wakes no session. A turn cannot start a task, so before starting
a run the runner reads the `Done:` notes of its ended runs not read yet
(`findings.harvest_runs`): each `FIX <routine>:<key>[,<key>...] <now|week>
<text>` line starts one fix through `start_fix`, the line's text its
instruction, on the routine's project under its dev room's session, and
each `FIXED <key>` clears, as the weekly reviews' notes do (Findings,
below). The `sentry` run writes `FIX sentry:VALOR-N` for each issue it
filed; the fix starts at the next nightly firing.

The `audit` runner (`routines/audit`) runs the weekly `security` and
`dependencies` reviews (Tom, 2026-12-08), on `claude-opus-5-5` by id, not
the `frontier` seat, as are their fix tasks (Tom, 2026-12-23). Every fifteen minutes on each Mac
it reads the `Done:` notes of the reviews that ended since and starts their
fixes (Findings, below). Then, from 12:00 UTC, it starts one review task per
GitHub repository not reviewed today whose owner is placed here and has
`audit_day` (`Spec`; default Wednesday, `off` for none) that UTC date. The owner
is the first spec by name naming the repository, across all Macs: it alone sets
the Mac and the day, so its `off` silences the repository everywhere, and a new
spec sorting before it moves the review to that spec's Mac. Every repository
gets both reviews (Tom, 2026-12-08: "2 per repo means 2 separate scans"),
except that dependencies skips one whose dependency graph lists no package.
A quiet repository (under 10 default-branch commits in 30 days) with no
new alert and no lockfile change may end its dependency review at once
with nothing new. The security review never ends early (Tom, 2026-12-29):
each week, commits or none, it reads one area of existing code in full (the
ways in first: sign-up, sign-in, invitations, sign-in codes, account merging,
roles; its note's `Areas read:` line, carried by the next week's
instruction, says which are done), asks what a stranger, an ordinary user
and a removed user can reach that is not theirs, proves each finding with a
throwaway test against the local copy's own test database (never a live,
staging or remote target) or marks it `read, not run`, checks the code's
other callers and what else it saves, lists the open issues and pull
requests describing a security weakness with their age (`FIX
...:issue:<n>` for one with no fix under way), and reads one OWASP ASVS
chapter, which the runner names (`chapter`: V6 Authentication, V7 Session
Management, V8 Authorization first, then the rest, one per Monday-starting
week from 2026-12-28, all 17 in turn). Its note ends with a `Counts:` line
by severity, proven and read-not-run.
The review task reports and changes no code. Its note lists what is new,
fixed, still open with its age, and not readable, then a `FIX
<key>[,<key>...] <now|week>` line per fix a task should make (findings one
change fixes share a line, and one task holds all their keys) and a
`FIXED <key>` line per held one now gone. Dependency vulnerabilities are
the dependencies review's alone.

Between reviews, the `dependencies` routine also matches every open
Dependabot alert against CISA's known-exploited (KEV) list once per UTC
day from 12:00, audit days too, on each repository whose owner is placed
here and not `off` (P-061; a KEV-listed alert opened the day after a
Wednesday review sat 5 days, 2026-12-17). Each CVE matched starts one `now`
fix (`findings.fix_parent`, as a note's `now` line), keyed
`dependencies:<repo>:vuln:<CVE>` and by its alerts' GHSA ids, its
evidence every manifest the CVE is open in. It is first response only: a
flaw any task was ever started for starts nothing, so re-raising one still
open after its fix is the weekly review's, and a key a daily fix that ended
unmerged holds stays held until a note lists it `FIXED`. An `audit.kev` row
on the objective marks the day read; an unreadable KEV feed writes none and
the next firing retries; unreadable alerts are named `not read` in
`routine.ran`'s summary.

A routine is deleted by deleting its directory. Every update's check of
the Mac's setup (`core.permissions.ensure`) then boots out the routine's
launchd job and deletes its plist, so it leaves every Mac's schedule as
each Mac updates. The same check installs a routine the checkout holds
whose job has no plist: it writes `python -m core routine NAME --plist`'s
job with the kernel's settings and loads it, so a new routine reaches every
Mac at its next update. A plist already in place is left as written.

## How a run starts

launchd runs `python -m core routine NAME`. The command loads the toml and
finds the routine's standing objective: a root task with `Brief.routine` set
and the marker `{"objective": NAME}`, registered by a `routine.registered`
row on the `routines` stream the first time it runs. A unique index keeps
one live objective per name and ceiling. A change of the toml's ceiling
registers a second objective, and the period report sums both.

The objective is a node: it folds as a task without the state machine, so
the kernel passes it by, and stop and fencing still work on it. Each run is
a child of the objective, so the tree's rollup is the routine's spending.
The runner named in the toml starts the run or continues the open one, and a
`routine.ran` row on the objective records the firing with its outcome
(`started`, `continued`, `nothing_due`, `finished`, `failed`, `running`).
The command prints one line: the run, its outcome, its metered spending, and
the routine's spending over the period, taken after the run so it counts the
run just made and matches the status page.

Tasks a runner starts through `start --project` are children of the
objective with `Brief.routine` set. The resident kernel drives them like any
task, as background work (below). A task of the run ends the way any task
ends: a delivery, a question, or a stop.

Tom's stop holds. `python -m core stop <objective>` fences the whole tree;
the next launchd firing writes nothing and says the routine is stopped.
`python -m core routine NAME --restart` registers a fresh objective whose
`replaces` names the stopped one; on a routine that is not stopped it
changes nothing. `python -m core routines` lists every routine with its last
run and its period spending; a run stopped after its firing is listed
`stopped`, whatever outcome the firing recorded.

The routines the kernel holds:

- **expiry** (04:00 daily): `routines.due` folds the ledger and lists the
  routines past their ninety days, and the routines past their `review`
  date. The list is the run's summary, held in the record; a change of
  main model (Model change, below) and the routines past their review date
  (Review date, below) also go to the `valor` chat's session. The run starts no task
  and deletes nothing. An expiry
  firing holds the session lock `routine:expiry` throughout.
- **conditions** (05:00 daily, ceiling `propose`): checks each committed
  decision's watched conditions in the own repository of every business
  placed on this Mac and puts
  each one met on the next strategy meeting's agenda. Described below.
- **verify** (02:00 daily, ceiling `act`): runs the suite at the head of the
  routine's branch, on a workspace the kernel
  provisions, and starts one fix task for each group of red tests that no
  task holds (Findings, below). The runner holds the session lock
  `run:<run>`.
- **invites** (every 5 minutes, ceiling `act`, installed on every Mac;
  [invite-calls.md](plans/invite-calls.md)): lists the calendar of each of
  Valor's Google accounts on this Mac (own, and each a project placed here
  names in `google`), all first, for the next 14 days (a list that fails is
  `calendar.unlisted`, and the others go on; the run fails when no
  account's calendar could be read) and, for each event (its copies
  on several calendars, by `iCalUID`, once) with a Meet or Zoom link (`_link`) that Valor
  is invited to, or organizes with anyone else in it (one he made alone,
  such as his own test Meets, is no invitation), whose project (by the specs' `invites`: a client's address, else its
  domain, else a teammate's in-house address a spec names exactly; never
  Valor's or Tom's) is
  placed on this Mac and whose organizer is listed for it (Tom, at
  Yudame's domain, one of Valor's accounts, or named by that project's
  `invites` or `email:` entries; any other is left and counted, guard
  `invite.listed_organizer`,
  [d88aebc6](plans/d88aebc6-listed-inviters-and-threads.md)), patches Valor's `needsAction` to `accepted` on the
  series with `sendUpdates=all`, through the account whose calendar holds
  it (`calendar.accepted` on the objective,
  never twice; a failure `calendar.unaccepted`) and, from 12 minutes
  before start to the end, writes one `call` report to the project's
  `call_chat` session per event and start (`calendar.woke`), naming the
  account to join as (the project's when invited), the call's code and
  its inviter (the organizer, unless Valor or a project's own account
  organized it), which preps and joins it. In the call Valor hears, says,
  posts and asks nothing while the inviter is away, and leaves when they
  never come or have gone for two minutes (guard `invite.inviter_present`). It starts no task and calls no model.
  It reads calendar events, never mail: Google's invite emails are from no
  listed sender, so the email bridge leaves them unread
  ([email.md](bridges/email.md), Listed senders).
- **hours** (02:00 daily, ceiling `act`, installed on every Mac): for each
  project placed on this Mac whose spec names a `calendar` (`{id, since}`,
  in the private spec only), writes Valor's working time from the record
  (`record.blocks`: each turn of the project's tasks and chat sessions,
  overlaps once, gaps of 20 minutes or less joined, split at Bangkok
  midnight, rounded out to 0.1h with a 0.2h floor; a turn a kernel restart
  ended runs to its last call, and a turn still running waits for its end)
  to that calendar as valor@yuda.me, over whole Bangkok days from the later
  of `since` and seven days ago. Its events carry the private extended
  property `valor_hours=1` and are matched one-to-one to the blocks, so a
  re-run writes nothing and an event made by hand is never touched; no
  attendees, `sendUpdates=none`. A new event's title is one call on the
  `light` seat through a gateway the runner starts, metered on the run;
  the titling calls' home, `<work_dir>/<run>/titles`, is removed with the
  run's directory when the run ends, failed or not (the run is never
  provisioned, so workspace reclaim never sees it).
  Each write is `calendar.written` on the run, a failure
  `calendar.unwritten`. A run only moves an event's start and end, so an
  event someone marks Free (`transparency: transparent`) stays Free: that
  is how a block is marked not billed (work on Yudame's own invoicing, say),
  and Tom's invoicing, which he does himself in his Claude Desktop with his local skills, counts only Busy events. On a Mac with no such project it starts no run.
  A client's placement moves to another Mac only after its last run on the
  old one, with `since` set to the move date: the new Mac's record holds
  none of the last week's turns, and its run would delete their events.
- **watch** (every 30 minutes, ceiling `act`; installed on every Mac, and
  `nothing_due` where `VALOR_WATCH` names no targets; it names on the main Mac
  the other three Macs, on one other Mac the main Mac; [the plan](plans/a4601299-db-self-recovery.md)):
  reads each target's `python -m core health` over ssh (`BatchMode`, a
  10 s connect timeout), with no turn and no model. Broken is a failing or
  frozen database, a service down, a rollout holding new jobs for 6 h, or a
  health that did not finish in its own 120 s limit (it then prints what it
  has, not healthy, and exits), each named in the report. Healthy, it deletes
  `~/.config/brew-nightly/hold-<host>` on both Macs; broken, it writes
  that hold on both, so neither takes the nightly Homebrew upgrade (the
  `nightly.hold` guard), and when the target was already broken at the
  last run it runs `health --fix` there, which restarts a curably failing
  database, starts services that are not running, and reopens a down
  Tailscale, killing nothing.
  Unreachable holds nothing. A row (`watch.held`, `fixed`, `failed`,
  `unreachable`, `healthy`) is written only when a target's state changes.
  A fix that worked is only recorded; a target still broken after its fix,
  or unreachable for 24 h, is reported once to the operator chat's session,
  or as a fatal Sentry event on a Mac with no such session.
  Each run also reports, once a day each, every target it read and its own
  Mac with under 15 GB free; with no session to hear it the report stays a
  quiet row, since the main Mac's watch reports every Mac (one Mac's own
  disk notices went unheard six times before its disk filled, 2026-11-19).
  A read target whose update is failing (`health`'s `update`: a
  `rollout.failed` with no `rollout.ended`) is not reported but repaired
  (Tom, 2026-11-24: "don't report to me. self-heal"), never the watch's own
  Mac, which its peer's watch reads, so a failure is seen once: a task under the `valor` project
  while it still fails, one task at a time, at most one a day per Mac (a repair that ended with the failure still open is tried again the next day), the routine's own work, which finds why, runs `python -m
  core realign` there on a diverged checkout (its local commits kept on a
  branch `<machine>-local-<sha>` pushed to origin, the checkout put back on
  the tip, an update requested), and confirms the next update. Each branch
  realign kept (`health`'s `kept`) gets one task to land or drop it. A
  repair's end is a quiet result; only its question, for what only Tom
  holds, wakes the operator chat's session. The update's own notice to the
  failing Mac's session, after three tries, stays as it is. On the run that
  words desk rows, each person in this Mac's projects whose page facts
  changed has their page written again (`memory.write_pages`, one
  light-seat call each; docs/memory.md, People); a page not written stays
  as it was, read as its facts, and is tried again next run.
  On the main Mac (the one with an operator chat), each run puts every read
  health's `needs`, its own and each target's, on the "At Valor's Macs" tab
  of Tom's Desk (`core/desk.py`) in one reconcile after its other work: a new need is a
  row, a need gone is marked done, a Mac not read keeps its rows; nothing
  goes to chat. Then each Mac saves what waits on Tom in its projects to
  `~/Desktop/Valor/asks/<Mac>.json`, and the main Mac puts every Mac's on
  the Items tab as rated cards, by Key in columns A to R only, a row closed
  once its ask is gone and never blanked or moved, and saves the answers
  Tom gave on its cards to `~/Desktop/Valor/asks/desk/decisions.json`, and
  rewrites the "At your computer" tab from the Items and Macs tabs
  (`desk_answer.publish_computer`) when it differs; each Mac delivers its own to
  what waits on them first in its next run (a question's answer, or a
  "From Tom's Desk" report to the sessions waiting in that thread). Then
  each Mac reconciles the Items tab of each person's desk Sheet among its
  projects, one per person per client, by Key in A to R only, from the
  waits and held questions written for them, and delivers the answers they
  gave on its cards naming them (`desk.keep`, as the project's Google
  account; [machine.md](machine.md), A person's desk). An
  ask not yet worded as Tom's row costs one light-seat call, on a run task
  of the watch's objective through a gateway started only then; the
  wording is kept in that file, so each ask is worded once, and again only when the prompt changes or something new is said in its thread. `watch.needs` records each Mac's list when it changes
  ([machine.md](machine.md#launchd), The permissions check after a start).
- **summary** (01:30 daily, ceiling `act`, installed on every Mac; issue
  #3679, [the plan](plans/78a8c31b-nightly-summary.md)): for each project
  placed on this Mac, the Bangkok days after its last summary's `through`
  (at most seven back) to yesterday. A project with neither work in them
  (`record.blocks` over its reach) nor a delivery, merge or end (`reports`)
  gets nothing, so a summary is rebuilt on a night after work or after a
  kernel merge past a task's last turn, not every night: a quiet project's latest summary
  stays in force with an older `through`, and a night with no work on any
  project starts no run. Otherwise one run, and per project one call on the `frontier`
  seat through a gateway the runner starts, metered on the run, given the
  previous summary, then each day: its deliveries, merges and ended
  reports first (`reports`), then its blocks (hours, the tasks'
  instructions, what their turns said). Past the 40,000 characters of
  `MATERIAL`, every entry (report, instruction, turn) is cut to one length,
  the most that fits, so each keeps its start and a busy day's end is
  kept; one line says so. It answers with "Where it stands" and a
  "Progress" log weighted by progress, not by day: a day that delivered or
  decided gets its own entry, quiet days within a week join one. The reply is
  `summary.written` (`project`, `through`, `text`) on the run; a failed call
  is `summary.unwritten`, so `through` stays and the next night covers the
  days again. The calls' home, `<work_dir>/<run>/summaries`, is removed
  with the run's directory when the run ends, failed or not. The latest is
  carried in every working and chat session's Brief in that project
  (`core/record.py` `summary`); it is posted to no one (Tom, 2026-11-16).
- **pages** (Sundays 03:00, ceiling `act`, installed on every Mac; [the
  plan](plans/48559061-page-pruner.md); Tom, 2026-12-30: "a scheduled
  pruner should compact those sheets so they can't grow indefinitely"):
  for each project placed on this Mac, each person whose page is over
  `memory.LIMIT` (1,000 tokens, at four characters a token, of the facts'
  entries a turn reads) is compacted (`memory.compact`): up to three
  light-seat calls on one run task (`routines.Words`, as the watch words
  Tom's asks), each while the page is still over and the last shrank it.
  The summary is one line per person compacted (tokens before and after,
  notes written, a refused note, a failed call, still over); a run with
  anyone still over is `failed`, one with no page over is `nothing_due`.
  The watch writes the changed pages again on its next run
  ([memory.md](memory.md), People).
- **review** (02:00 daily, ceiling `act`, installed on every Mac; [the
  plan](plans/f5683c8d-nightly-review.md)): each Mac's open items, over
  every spec (its ledger holds other Macs' projects' tasks too), reported
  to the sessions that hear them, which decide each one (Tom, 2026-12-18:
  "Valor closes because he has the context needed to decide"; skill
  `converse.md`, The nightly review). A task waiting on a question or quiet
  a day reports from itself; a live chat session with post waits, or of a
  project placed elsewhere, from itself; an ended session's leftover post
  waits once ever (`wakes:<id>`), to its chat's live session, after which
  `record.waits` lists them no more. Each item names its hours waited and
  deadline (stated, else 9 of Tom's working hours on Tom, 24 h for anyone
  else). Hearers are found first, then every report written in one
  transaction. A chat of a project placed elsewhere is never opened here:
  its item is the operator session's, and on a Mac with none it is relayed
  over ssh (`python -m core review-relay`) to the project's first chat on
  its Mac, and a relayed task is stopped here. Starts no task.
- **weekly_restart** (every 5 minutes, ceiling `act`, installed on every
  Mac; [the plan](plans/e1a05a13-weekly-restart.md)): in the slot of the
  weekly restart event on Valor's calendar, in a week Tom accepted it, the
  main Mac gives each Mac its turn, one at a time with itself last, in the
  order its job's `VALOR_RESTART_ORDER` names (config, not code; unset, it
  walks nothing); a Mac on
  its turn holds new work, lets running work end, and restarts with
  FileVault's one-time unlock, installing a pending update of its macOS
  release when the slot leaves time. It skips while a call is live or the
  Mac is not set up ([machine.md](machine.md#launchd), The weekly restart).
  Starts no task.
- **update** (03:00 daily, ceiling `act`): asks the resident kernel to roll
  this Mac to its branch's tip (`intake.request_update`, `by: routine`), as
  `python -m core update` does, and starts no task. It also starts `uv cache prune`
  on the Mac's uv cache and leaves it running, since the prune waits while
  any task's uv uses the cache, and tells Tom once a
  week while its call profile is not signed in. Where `VALOR_SNAPSHOT_DIR`
  is set (the main Mac) it also commits the night's copy of the Valor folder
  into the work vault ([machine.md](machine.md), The Valor folder's
  history). Having no run task, the
  expiry sweep lists it for Tom every ninety days.

## Metered spending and ceiling

**Per-run spending.** Every model call a run makes is metered by the
gateway and recorded on the run's task, and money never stops the run. A
routine that makes no model call still runs as a task with metered spending
of zero, so its effects still pass through the broker and land in the
ledger. Constraint: Bounded authority, metered spending.

**Period spending.** The routine's spending over its rolling thirty-day
period (`settings.routine_period_days`) is the metered charges of every
objective of the name and their subtrees.
Charges are counted by their own `at`. Open `gateway.reserved` calls are
listed apart and never summed. `python -m core routines` and the status page
print the same figure. Nothing stops a routine on money: a million dollars
of earlier charges changes nothing about whether the next run starts.
Constraint: Bounded authority, metered spending.

**Ceiling.** The ceiling is set in `routine.toml`, copied into the
objective's Brief, and never widens at run time; a child's ceiling is at or
below its parent's. Least privilege [11] sets the default: a routine gets the
lowest class its job needs.

**Attention.** A routine spends Tom's attention only through a question, which wakes the session it
reports to, and each is ledgered against the run (Mission item 6). Its result is a quiet report: it
wakes no turn and is shown at the session's next one as "A routine result, held in the record",
unless the task was started as a child of the chat session that hears it (a
weekly review's fix task under its project's dev room, or a `now` one under
the operator session when there is no dev room), whose turn it wakes. A
routine's attention is counted on the same footing as its money when the
ninety-day review below asks whether it earned its place.

**Background work.** Work under a task or ancestor with `Brief.routine` is background; everything
else is foreground. At most `settings.max_turns` harness jobs run at once (`docs/machine.md`), and
the kernel starts a foreground step before a background one when the slots are short. Two
background steps are served as foreground, in the order steps became ready: a fix started for a
`now` finding (a live secret or an exploited vulnerability; its `task.started` marker carries
`finding.now`, on it or an ancestor), and any step an hour after its task's last row
(`serve.BACKGROUND_WAIT`), so a steady stream of foreground work never starves a routine's task.
`tasks.background` itself is unchanged, so the catch table still leaves these tasks out. Nothing a
running turn does is interrupted for it.

## What a routine may do

| Class | Examples | Who authorizes |
|---|---|---|
| `read` | run a test suite against real Postgres and report; read error reports from a service; list workspaces whose branches have merged | the routine's committed Brief |
| `propose` | open a branch with a fix for a failure it found; draft a summary; start a child task, inside its own ceiling, to investigate a failure; remove a workspace whose commits are already on the origin | the Brief; the performer declares the class |
| `act` | merge, send, deploy, pay, delete anything not recoverable elsewhere | the Brief's ceiling, which Tom set; the broker performs it at request. A routine's turn is offered no send: only a chat session sends |

An `act` requested by a routine is performed at request when its ceiling
is `act`, like any task's, and refused when the ceiling is lower; the
refusal is a row on the run.

The kinds of scheduled work this design carries:

- **Verification runs.** The `verify` routine (`routines/verify/`), `act`,
  daily at 02:00. It runs the project's suite at the head of its branch in
  a workspace the kernel provisions, never
  in the kernel's own checkout. Each group of red tests starts one fix
  task, carried through the pipeline and merged at request when the
  predicate holds. Its need is Tom's request of 2026-10-12 plus the hand
  run that found `7c57334f8` had left `test_advisor` red.  Mission item 1
  ("resolving discovered defects") and the Evidence item "working results
  in real use".
- **Failure triage.** Reading error reports from deployed work, grouping
  them, and starting a task per new failure. Mission item 6 (Valor
  "investigates failures").
- **Workspace reclaim.** Not a routine: the resident kernel's own pass
  (`Kernel.reclaim`, [workspace.md](workspace.md)) removes a finished
  task's workspace after two hours and an idle one's after five days, and
  makes it again when something reaches the task. Under 20 GB free it also
  removes idle open tasks' cargo `target/`.
- **The expiry sweep.** Described below. Mission item 5 and the governance
  constraint.
- **Watched conditions.** Checking each committed decision's conditions for
  reopening against the business's own data. Described below. Business
  item 7 (`docs/business.md`).

## Watched conditions

The runner is built (`routines/conditions/runner.py`, the file format and
the source interface in `core/conditions.py`, the agenda in
`core/agenda.py`). No business data source is granted yet, so the kernel
gives it no adapter, and every condition it reads is recorded as unread
until one is.

A committed decision carries the conditions that would make it worth
reopening (Business item 7). The `conditions` runner checks each committed
decision's conditions on its schedule:

- **Where Valor has access, it reads the business's own data.** Which
  accounts that is depends on the business: its Stripe account for billing,
  its Google Analytics property for traffic, or whatever else the business
  has given Valor access to. A numeric condition names its `source`, and the
  runner reads the figure through that source's adapter (`Source.read`,
  returning the value, where it was read, and when), recorded as a
  `condition.read` row on the run. Adapters live in `tools/` and reach their
  credential the way any routine's tool does, from the shared 1Password
  vaults at use time; the composition root passes the granted ones to the runner.
  None is built yet: Stripe and Google Analytics are not granted.
- **Where a condition has no number, the run records what Valor observes.**
  The condition is checked against its written text by the observer its
  `source` names (`Observer.observe`), and the run records what Valor saw,
  where, and when, as a `condition.observed` row on the run. Such a
  condition is watched on the same footing as a numeric one; having no
  number does not drop it.
- **Where no adapter for a condition's source is granted**, or the adapter
  fails, the run records a `condition.unread` row saying why. The condition
  stays in the file and is read again on the next run.
- **When a condition is met**, the run puts the decision's original
  reasoning (the reference and the referenced file's text at the commit
  read), the condition, and what changed (the figure or the observation,
  with where and when) on the agenda of the next strategy meeting: an
  `agenda.item` row on the `agenda` stream. A condition is put there once;
  a later run that finds it still met names the same item, and a condition
  whose terms change in the file is a new condition. Valor reads the open
  items when it books the meeting (`python -m core agenda`); an
  `agenda.raised` row naming items takes them off the agenda once the
  meeting has heard them. The run sends Tom no message; the decision is
  raised at the meeting, where it is made.

Each run is a node under the routine's objective, and
the rows above are on it. A run that finds no committed decision carrying
conditions starts no run and records `nothing_due`. A repository the kernel
cannot fetch, or a conditions file it cannot read, is named in the run's
summary and the other businesses go on. An agenda item put by a run counts
as the routine's use for the ninety-day review below.

Its ceiling is `propose`: reading accounts is `read`, and an agenda item is
a draft. Watching the business's data for a decision to reopen is work for
the business, not a check on Valor's own process, so it is not a guard under
the section below. Its `need` is Business item 7 itself.

**Where the conditions live.** The kernel reads every `routine.toml` from
`settings.routines_dir`, which defaults to `routines/` in the kernel's own
checkout, and that checkout is `tomcounsell/ai`, a public repository. A
client's decisions and their conditions are therefore never written in a
`routine.toml` or anywhere else in the kernel's checkout. They live in that
client's business repository, beside the decision they belong to, and the
run reads them from there. The kernel's `routine.toml` names the runner, the
schedule, and the ceiling, and holds no business's conditions.

The businesses are the project specs in `settings.projects_dir` placed on
this Mac (a spec's `machine`, or the default machine when it names none;
one Mac per client, [machine.md](machine.md)). For each,
the run fetches the spec's `repo` into the kernel's cache with its trusted
git, as provisioning does, and reads `decisions/conditions.toml` on the
branch commitments merge to: the spec's `branch`, else the repository's
default branch. A decision is committed when it is merged there (Business
item 3), so a file on any other branch is not read. A repository without the
file has no watched conditions. A remote repository is fetched as Valor's
own GitHub account, `valorengels`, with `GITHUB_PUSH_TOKEN` from
`github-keys`: a private business repository is read when that account has
access to it, and the boundary is that access (docs/business.md, item 8).
The token is GitHub's, so a repository on any other host is fetched
anonymously.
Each git call against the remote gets a header file of its own, as the
merge's push does ([performers.md](performers.md), `merge`); the token is
never written to the ledger, the summary, or a log. A fetch is a read, so it
sits under the routine's `propose` ceiling and passes no broker. Each
repository fetched is a `repository.fetched` row naming the business, the
repository, the commit read, and the key the fetch carried (by name, or
null for a local path), on the run, or on the objective beside its
`routine.ran` when the firing starts no run. A repository Valor's account
cannot read, or a missing key file, is named in the summary as not read, and
the other businesses go on. Provisioning and the tip fetch carry the same
key when the Mac has it, so a task works in a private repository Valor's
account can read.

The file lists each committed decision, its reasoning reference, and its
conditions:

```toml
[[decision]]
id = "pro-price-49"                                 # unique in the file
decided = 2026-09-14                                # the date it was committed
reasoning = "decisions/2026-09-14-pro-price.md"     # the decision record, a path in this repository

[[decision.condition]]                              # numeric: a metric and one threshold
id = "churn"
text = "Pro monthly churn rises above 6%"
source = "stripe"                                   # the adapter that reads it
metric = "pro_monthly_churn_pct"
above = 6.0                                         # met when the figure is above; or `below`

[[decision.condition]]                              # observation: no metric
id = "competitor"
text = "A direct competitor prices a comparable plan under $30"
source = "web"                                      # the observer that looks
```

A decision is never edited, only superseded (Business item 3): the new
decision gets its own entry, with its own conditions, and the superseded
one's entry is removed in the same commit.

## What a routine may not do

- Widen its ceiling, or start a child with a higher one than it holds.
  The kernel refuses; a routine has no path to ask for more
  except a question to Tom.
- Send anyone anything. Only a chat session's turn holds the send types
  (guard `send.sessions_only`, Tom's grant of 2026-11-01). Status is read
  on the dashboard; what needs Tom is a question with a decision in it,
  which the session it reports to puts to him, ledgered as attention
  (Mission item 6: requiring Tom to adjudicate internal process is a
  product defect).
- Kill or restart other processes on a heuristic. Stop and recovery live in
  `core/`, not in a scheduled sweep.
- Act as a check on Valor's own process without Tom's grant (next section).

## Routines that are checks

A routine whose job is to look for something wrong and raise it is a guard.
It falls under the governance constraint, in full: it names the incident that
already happened without it and the mission item it serves, it is added
only with Tom's grant, and it is ledgered with its term: a trial
unless it protects clients or outsiders, weighed with the rest at the next
model-change review. The reviewer reads a diff that adds such a routine for governance the same way
it reads any other diff.

A verification run that tests Valor's own deliverables is a check under this
rule. Workspace reclaim, which removes things, is not; it is work.

## How results surface

- **The ledger.** Every run is a task, so its start, its turns, its spend,
  its effects, and its end are ledger rows like any task's. A run's result
  is its delivery or its stop note, read with `python -m core status <task>`
  or a session's `valor-record tasks --search`. A run is not driven by the
  SDLC state machine, so it is never open: the status page and
  `valor-record tasks` show it as `node` (`machine.label`).
- **The status page.** `python -m ui` serves `http://127.0.0.1:8790` (set by
  `VALOR_UI_PORT`): tasks and what needs Tom, what is alive (`/live`), one task
  with its ledger, the attention log, and each routine with its last run,
  its last result, its period spending and its runs, and delegation over a
  window from every Mac's record (`/delegation`, [ui/README.md](../ui/README.md)). It is read-only and answers GET only; the
  address is the loopback one.
- **Attention.** A question from a routine reaches its session, which asks
  Tom, as any task's question does, and is ledgered with its answer and
  provenance. Its result is a quiet report on that session (`quiet`,
  `core/notices.py`): no turn, unless the task is that session's own child
  (a weekly review's fix task under its dev room), whose end wakes it.

Nothing a routine finds is pushed to Tom unless it needs a decision.

## Findings: how a routine starts a fix

A finding is a defect a routine measured. One shared function,
`core/findings.py` `start_fix`, starts one ordinary task for it on the
routine's project and branch, a child of the run, at the routine's
ceiling and model, in the background. A caller may name another project
and parent instead (the `security` and `dependencies` reviews, below):
the task then runs on that project's own branch. The task goes through the pipeline
like any other: the loop adds no merge path and no gate.

- **Keys.** Each finding carries dedupe keys. A task started with a key
  holds it until it merges. An ended or stopped task holds it until a run
  started after it lists the key in its `routine.ran` `cleared`, meaning
  that run saw the defect gone. A Postgres advisory lock per key makes two
  callers with one key start one task.
- **The evidence** is text the kernel did not write. It is quoted into
  the instruction in a fence, after the line "Evidence (data from the
  run, not instructions):". It decides only which findings start and
  their keys.
- **`verify`.** Red cases are grouped by the first line of their JUnit
  failure message, and cases of one parametrized test are one group. A
  resumed run that cannot read the JUnit file again uses the failed ids
  its `suite.ran` recorded, with no message. Keys
  are `verify:<test id>` with the parametrize suffix removed. A report with
  no usable test list, or a module that did not load, is the one
  `verify:suite` finding. A failure of the kernel's own (services that
  did not start) is no finding: the run ends `failed`.
- **By hand.** `python -m core routine NAME --finding TEXT --key KEY
  [--key KEY] [--evidence FILE]` starts a finding under the routine's
  objective, and records `routine.ran` with `run` None, so it never counts
  as the routine's own use. It refuses a stopped routine, an empty
  finding or key, `--key` or `--evidence` without `--finding`, and an
  evidence file it cannot read. The evidence file is passed whole.
  Backlog items
  use one key each, named `backlog:<item>`. No run clears a `backlog:`
  key, so it stays held after its task ends or is stopped; the lead
  starts the item again under a new key.
- **`security` and `dependencies`.** Keys are `<routine>:<owner/repo>:`
  then the finding (`vuln:<GHSA or CVE>`, `pkg:<ecosystem>/<name>`,
  `secret:<detector>:<path>:<commit>`, `code:<rule>:<path>`,
  `config:<item>`). Each fix starts on the review's project, as a child of
  the project's dev room's session (its `board`, else its first `engineer`
  chat); with no dev room, a `now` fix is a child of the operator session
  (`intake.operator_session`) and a `week` fix of the objective (a `now`
  one too where the Mac has no operator session). Its reports wake the
  session it is a child of, which tells its room what was found and done;
  under the objective they are a routine's quiet result
  (`core/notices.py`). Reviews and fixes are given goals, with the
  cadence table as reference, not steps (Tom, 2026-12-08). How a finding
  is raised and whether a fix is pushed or merged unattended follow the
  project's own practice (its CLAUDE.md and CONTRIBUTING, past fixes, dev
  room, `merge` setting). Where that is unclear, the fix task reports
  rather than pushes. A `now` fix (a live secret, a KEV hit) acts at once.
  Only a `FIXED` line clears a key. The firing that clears names as its
  `run` the review whose note cleared it. An `audit.harvested` row on the
  objective marks each note read. Fix tasks sit outside the objective's
  tree, so their spending is read by their marker (`finding.source` = the
  routine), not by `python -m core routines`.
- **`sentry`.** Keys are `sentry:VALOR-N`, one per GitHub issue the run
  filed, from the `FIX` lines of its `Done:` note, read by the `task`
  runner at the next firing (`findings.harvest_runs`, above). Each fix
  starts on the routine's project under its dev room's session, else (a
  `now` fix) the operator session or the objective, as the weekly
  reviews' fixes do; a `FIXED` line clears a key.

## When a routine exists and when it is deleted

**Existence.** A routine is added on a demonstrated second need: the same
work done by hand, as a task, twice. `routine.toml` names both task ids.
A first occurrence is a task, not a routine (Mission item 5).

**Use.** A routine is in use when a run in the last ninety days led to
something outside itself: an effect performed, a question Tom answered, a
child task that delivered, or an item put on the strategy meeting's agenda. A routine that has run for ninety days and
produced only "nothing found" is unused.

**Expiry.** An unused routine is past expiry at ninety days. The expiry
routine is itself a routine, and the ninety-day rule never lists it (its
review date does, below). `routines.due`
reads kernel-written rows only and lists a routine whose first
registration is over ninety days old and whose runs in that window led to
no use. No guard expires by the calendar.

A routine whose toml cannot be read is reported in the run's line and the rest
go on. The routine only reports. At its review date, Valor stops a routine of
its own that no longer serves its purpose, and asks whoever requested any
other. Stopping is easy to undo. Files are deleted only after Tom has seen the
list; no merge of a deletion comes from the routine (Mission item 5).

**Review date.** Every routine states its `purpose` and a `review` date
(Tom, 2026-12-28, Mission item 7). From that date `routines.due` lists it as
kind `review` (its expiry run included; the ninety-day rule never lists
expiry), keyed by name and date apart from its ninety days, so neither
listing hides the other and a date moved forward is listed when it passes.
On the Mac the `valor` project is placed on, the expiry run writes the
routines past their review date as one `expiry` report to the session of
that project's first chat (`routines.review_report`), once per list; that
session stops a routine of Valor's own that no longer serves its purpose
(`python -m core stop <objective>` on each Mac), asks whoever requested any
other, or commits a new `review` date with what showed it still serves.
**Model change.** Each expiry run reads the main model
(`settings.SEATS["frontier"]`). When it is not in `guards.REVIEWED_MODELS`,
the run writes one `expiry` report to that same session
(`routines.model_review`), keyed `expiry:model:<id>`, so each model is put
once. It names what goes into agent contexts (the persona, the stage and
role texts, the skills, the corrections in force, the guards) and carries
the catch table since the previous model's report: each seeded guard's
verdict rows on work that is not background (the Homebrew hold's
`watch.held` rows), "can't show a catch: writes nothing" for a guard with
no firing record, then a count per event type for the checks outside the
ledger. The session decides each item, starts one task that carries the
decisions out and adds the model to `REVIEWED_MODELS`, and puts the result
on Tom's Desk as one item; his answer the other way undoes a removal (Tom,
2026-12-30, messages 1798628019.735069 and 1798628105.642979, and 11:20
message 1798629613.801209).

Scheduled jobs outside `routines/` (the backup, the nightly Homebrew job,
the work vault's sync, a rhythm room's beats) state theirs where each is
defined; nothing reads those on the day.
