# Each turn's agent tree on `turn.ended`

Tom, #valor-dev, 2026-12-30: "stores the whole tree of agent stats and
persists it with our historical runs metadata ... just metadata". Today a
turn's subagents are known only while its folder lives (`runs.subagents()`
reads `agent-*.meta.json` for the live page); once cleanup removes the
folder, only the stored transcript copies remain, without the meta files,
so depth and type must be rebuilt by matching calls.

## What is built

1. **`transcripts.agents(t, copied)`** in `core/transcripts.py`, run in a
   worker thread after `copy()` on the same session directory, opened the
   same way (`workspace.open_turn_dir` / `open_turn_file`, no link
   followed). It reads only what Claude Code writes, and only the part of
   each file new this turn: past the `offset` `copy()` recorded for it
   (whole when its prefix changed). From each new row it keeps `timestamp`;
   from assistant rows also `message.id`, `message.model`, `message.usage`
   and the ids of `tool_use` blocks. Rows are decoded in memory; nothing
   of `content`, tool input, tool result, `description` or `name` is kept.
   - **Meta.** One function, `transcripts.agent_meta(m)`, maps an
     `agent-<id>.meta.json` to `{type, depth, finished, tool_use_id}`;
     `runs.subagents()` uses it too (keeping its glob and `description`
     for the live page), so the file has one parser.
   - **Steps.** A step is one distinct `message.id` whose model is not
     `<synthetic>` (rows Claude Code writes itself, not API calls); its
     usage counts once. `model` is the agent's own steps' `message.model`
     (the last one), the meta's `model` only when it has no step.
   - **Times.** `started`/`ended`: the first and last new row's
     `timestamp`, of any type.
   - **Parent.** The file whose new assistant row holds the `tool_use` with
     the meta's `tool_use_id` (`main` or `agent-<id>`); `parent_step` is
     that row's step counted within this turn, as `steps` is. A subagent
     continued from an earlier turn takes `parent`, `parent_step` and
     `started_in` (that turn's id) from the task's earlier `agents`
     record; with none (a session older than this feature), a byte search
     of the files for the `tool_use_id` names the parent and
     `parent_step` is null. Nothing re-parses old parts of a file.
   - **Gaps.** An agent file with no meta, or a meta it cannot read, keeps
     its entry with `type`/`depth` null (`parent` from a `tool_use` match
     where one exists) and is named under `agents_skipped` with why, as
     `copy()` lists `skipped`. A subagent file with nothing new is not in
     this turn's tree.
2. **The record.** `turn.ended` gains `agents`, ordered by start: `{id,
   parent, depth, type, model, started, ended, steps, tokens: {input,
   cache_write, cache_read, output}, usd_micros, parent_step, finished}`
   (`started_in` when continued). The first entry is `main` (depth 0, this
   turn's steps). Claude Code reports tokens per call but no cost per
   subagent, so `usd_micros` prices each step with `spending.cost` at
   `spending.charge_prices(model)`, the gateway's formula; the metered
   total stays `metered_usd_micros`. Only Claude Code turns with a
   transcript get `agents`. `no_agents` with the reason only when the
   session directory cannot be read or the reader raises; `turn.ended` is
   written either way. `_ended`'s first fallback keeps `agents`; the bare
   one drops it, as it drops everything else.
3. **Readers.**
   - `valor-record task` prints a `turn.ended` row without `agents` on its
     JSON line, then one indented line per agent: `└ agent-a1b2 valor:web
     claude-haiku-5-5, from step 3 of main, 7 steps, 10.4K in / 1.1K out,
     $0.01, 34s`.
   - The dashboard's task modal (`runs.turns`, the reader of `turn.ended`
     beside `fresh.py`'s costs) gets an `agents` column: the count, the
     deepest depth, and the subagents' cost.
4. **Docs.** `docs/harnesses.md` Transcripts and `core/README.md` describe
   `agents`.

## Out of scope

- **Backfill:** not done. The delivery says what could be rebuilt. The
  stored transcript copies hold each Agent call's `toolUseResult`
  (`agentId`, `agentType`, `resolvedModel`, totals) and each subagent's
  rows, which is enough for the tree since copies began. The meta files of
  folders still on disk give `spawnDepth` directly.
- **No tree** for turns ended by `_cut_short` or a recovery reap. They copy
  no transcript today, and that does not change here.
- **Codex and pi turns**: no tree.
- Storing the meta files as transcript documents.
- Any check, gate or limit. This adds none.

## Stakes

Every turn's end writes through this path, and its rows are kept forever.
A bug that raised there would leave turns unended, and a field that held
content would keep it for good. So: critique 2, review 1.

## Tests (beside the transcript tests in `tests/test_kernel.py`; `tests/test_record.py`)

- A turn with nested subagents: main starts A at step 2 and B at step 3,
  and A starts C at its step 1. The fixture files are in Claude Code's
  shapes, built from a real session. `agents` gives each agent's parent,
  depth, type, model, parent_step, steps (repeated `message.id` rows count
  once), tokens, and `started` from a first row that is not an assistant's.
- No content: prompts, outputs, tool inputs, descriptions and names carry
  marker strings; none appears anywhere in the serialized row.
- `<synthetic>` rows add no step, model or cost; a meta with no `model`
  takes the agent's rows' model.
- A second turn of the same session counts only rows past the offset, and
  `parent_step` counts within it. An untouched subagent is absent. A
  continued one whose spawning row is before the offset takes its parent
  from the earlier record, and, with no earlier record, from the byte
  search with `parent_step` null.
- An agent file with no meta stays in the tree with nulls and is listed in
  `agents_skipped`; the others keep everything. An unreadable session
  directory gives `no_agents` and `turn.ended` is still written. A Codex
  turn has no `agents`.
- `runs.subagents()` still shows type, depth, finished and description.
- `usd_micros` equals `spending.cost` of the summed usage at the model's
  price.
- `valor-record task` prints the tree lines and leaves `agents` out of the
  JSON line.
- The full suite passes in under 5 minutes.

## Rollout

Merge, then each Mac's update job
(`launchctl kickstart gui/$(id -u)/com.valor.routine.update`). Check one
real turn's `turn.ended` on each Mac for `agents`. Report two plain lines
for thread 1798619784.465809.
