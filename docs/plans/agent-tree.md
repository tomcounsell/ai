# Each turn's agent tree on `turn.ended`

Tom, #valor-dev, 2026-12-30: "stores the whole tree of agent stats and
persists it with our historical runs metadata ... just metadata". Today a
turn's subagents are known only while its folder lives (`runs.subagents()`
reads `agent-*.meta.json` for the live page); once cleanup removes the
folder, only the stored transcript copies remain, without the meta files,
so depth and type must be rebuilt by matching calls.

## What is built

1. **`transcripts.agents(t, copied)`** in `core/transcripts.py`. It runs in a
   worker thread after `copy()`, once the turn's processes are reaped, on
   the same session directory, opened the same way (`workspace.open_turn_dir`
   / `open_turn_file`, no link followed). It reads only what Claude Code
   writes:
   - each `subagents/agent-<id>.meta.json`: `agentType`, `spawnDepth`,
     `model`, `toolUseId`, `finished`;
   - in every session file (the main one and each agent's), the assistant
     rows' `message.id`, `message.model`, `message.usage`, `timestamp`, and
     the ids of the `tool_use` blocks. No text, no tool input, no tool
     result, no description.

   The parent of a subagent is the file whose assistant row holds the
   `tool_use` with its meta's `toolUseId` (`main` or `agent-<id>`).
   `parent_step` is the 1-based step of the parent at that row. A step is
   one distinct `message.id`, since Claude Code writes one row per content
   block with the same usage. Each step's usage is counted once.
   Steps, tokens and the start and end times count only the part of each file
   that is new in this turn: past the `offset` that `copy()` records for it
   (the whole file when its prefix changed). A subagent file with nothing new
   is not in this turn's tree. Parents are looked up across the whole file,
   so a subagent continued from an earlier turn still finds its parent.
2. **The record.** `turn.ended` gains `agents`, a list ordered by start:
   `{id, parent, depth, type, model, started, ended, steps, tokens:
   {input, cache_write, cache_read, output}, usd_micros, parent_step,
   finished}`. The first entry is `main` (depth 0, its steps this turn).
   Claude Code reports tokens per call but no cost per subagent, so
   `usd_micros` prices each step's usage with `spending.cost` at
   `spending.charge_prices(model)`, the gateway's own formula. The
   metered total stays `metered_usd_micros`. Only Claude Code turns with a
   transcript get `agents`. When reading fails, the row gets `no_agents`
   with the reason, and `turn.ended` is written as before (the same rule
   `copy()` follows). `_ended`'s first fallback keeps `agents`; the bare
   fallback drops it, as it drops everything else.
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
  once), tokens and start and end.
- No content: the fixture's prompts, outputs, tool inputs and descriptions
  carry marker strings, and none appears anywhere in the serialized
  `agents`.
- A second turn of the same session counts only rows past the last copy's
  offset. A subagent untouched this turn is absent. One continued this turn
  keeps its parent.
- A missing meta file and an unreadable file each give `no_agents` with the
  reason, and `turn.ended` is still written. A Codex turn has no `agents`.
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
