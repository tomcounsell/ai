# The Delegation page on the dashboard

Tom, #valor-dev, 2026-12-30 11:52 UTC: "a valor systems dashboard page
that shows these aggregated stats", the delegation stats of that thread's
opening post, now that every Claude Code turn records its agent tree on
`turn.ended` (`agents`, docs/harnesses.md, Transcripts).

## What is built

1. **`core/delegation.py`, a read model.** `facts(conn, since, until)` reads
   this Mac's record the way the task page does: the `task` documents
   (`parent_id`, project, `chat`, `routine`, `created_at`) and each task's
   `turn.started`/`turn.ended` rows through `runs.turns`-style folding, from
   one `events` query by type and time. It returns metadata only, every
   field named: per task a local key (an index, not its id), parent key,
   project, kind (`chat`, `routine` or `task`, classified here from the
   task document's `chat` and `routine` fields; `ui.kind` stays as it is),
   created; per turn its task key, start, end, metered cost, and the raw
   `turn.ended` payload's `agents` list stripped to `id, parent, depth,
   type, steps, tokens, usd_micros, parent_step, started, ended`. It does
   not reuse `runs.turns`, whose `agents` is `tree()`'s three-number
   summary. Also `tree_since`, the first `turn.ended` here carrying `agents`.
   `summary(all_facts, filters)` computes:
   - **Depth.** Per turn, the deepest subagent. Per request (a task started
     from a chat, or a root task with its child tasks), the longest chain
     below it: task levels down to a task, plus that task's deepest subagent.
   - **Breadth.** Direct children per agent (subagents per agent within a
     turn, child tasks per task). The most running at once comes from
     overlapping `started`/`ended` within a turn, and from overlapping child
     tasks (first turn start to last turn end).
   - **Shape.** The share of turns, and of requests, with no delegation.
     Then the median, p90 and max of depth, breadth and subagents per turn.
   - **Delegation both ways.** Subagents per turn and child tasks per request.
   - **Tokens and cost.** Main versus subagents (from the tree), and each
     request tree's metered total.
   - **The tenth step.** On each subagent's own recorded `steps`: subagents
     that end at or before step 10 vs those that pass it (count, tokens,
     cost); and the children a subagent starts (parent not `main`) at its
     own step ≤ 10 vs > 10 (`parent_step`).
   - **Filters.** Window, Mac, kind, project, agent type (subagent stats of
     that type only), and the step split (`steps` ≤ 10 or > 10). Each is a
     query parameter.
2. **All four Macs.** `gather(conn, since, until, ssh=remote.ssh)` returns
   this Mac's `facts` and, in parallel, each other Mac's. The Macs are the
   project specs' `machine` values (`workspace.Spec.all()`, iCloud-synced to
   every Mac): `spec.machine or settings.default_machine` over every spec,
   less `settings.machine`; today the 19 specs name all four Macs. Each Mac
   is read live over the existing route (`core/remote.py`,
   as `desk_answer` does) with `python -m core delegation --since --until`,
   which prints that Mac's `facts` as JSON. No copy is kept, so there is no
   second store and no new routine. `remote.ssh` gains a `timeout` parameter
   (default its 300 s) on its existing kill path, and the page passes 20 s,
   so a hung peer's ssh is killed, not orphaned. A Mac that times out or
   fails is named on the page with its reason, and the stats say which
   Macs they cover.
3. **`/delegation` in `ui/app.py`**, a nav entry "Delegation":
   - **Window.** Defaults to the last 30 days, with a preset link for
     1 Nov–29 Dec and a GET form of two dates, read as UTC days, the end
     day inclusive (until = the next day's 00:00, exclusive). The module docstring's "no
     forms" becomes "no form that changes anything".
   - **Filters.** Chip links for Mac, kind, project, agent type and the
     step split.
   - **Stat tiles.** The no-delegation share, median/p90/max depth and
     breadth, tokens and cost.
   - **Charts.** Plain inline-SVG bar charts of the depth and breadth
     distributions per turn and per request, made with the dataviz skill's
     method and colours and no chart library.
   - **Tables.** A per-project table and a per-agent-type table.
   - **Page text.** It says plainly that subagent data starts on the day
     tree recording went live (each Mac's `tree_since`), that earlier runs
     show tasks only, and that there is no backfill. It also says "All four
     Macs: …", or which Macs were not reached.
4. **Docs.** ui/README.md (Scope, and Imports: `core/` read models and
   `core.remote` for the peers' read), docs/data.md's readers line for
   `turn.ended`, and core/README.md for the new module and command.

## Readings taken (stated in the delivery)

- **Request:** a task a chat started (or a root task), together with its
  subtree.
- **"Before/after a subagent's tenth step"** (where the memory notes would
  start): a subagent's own steps. Those that stay within 10 steps vs those
  that pass step 10, and what subagents start before vs after their own
  step 10. Tokens are recorded per agent, not per step, so one agent's
  cost can't be cut at step 10; the page says so.

## Out of scope

Backfill. Codex and pi turns have no tree, so they count as tasks only.
Cut-short turns have no tree either. No move of `ui.kind`. No new routine, store, check or gate.
No content of any kind, and no task ids, cross Macs.

## Tests (`tests/test_delegation.py`, `tests/test_ui.py`)

- **Tree and request fixture.** A chat → task → child task, with a nested
  tree (depth 2) and two overlapping siblings, gives the right per-turn and
  per-request depth, breadth, concurrency, shape (median/p90/max) and
  no-delegation share.
- **Filters.** Each one gives its own subset: kind, project, agent type,
  and Mac. The step split: a subagent with 10 steps counts as within, one
  with 11 as past; a child under a subagent at `parent_step` 10 counts as
  before, at 11 as after; a child of `main` counts in neither.
- **Window bounds.** With the 1 Nov–29 Dec preset, a turn at 29 Dec 23:59
  UTC is included and one at 30 Dec 00:00 is excluded. The
  1 Nov–29 Dec preset with pre-tree turns gives task stats and an empty
  subagent part, and the page carries the "subagent data starts …" text.
- **Peers.** With a fake ssh, one peer's facts are merged and one failing
  peer is named as not reached. A real `remote.ssh` on a command slower
  than its timeout returns `NO_ROUTE` and leaves no process running. Planted prompt and output strings in a
  turn's rows appear nowhere in `facts` or its JSON.
- **The command.** `python -m core delegation` prints the facts as JSON.
- **The page.** It renders under its filters, escapes values, and shows
  both notes.
