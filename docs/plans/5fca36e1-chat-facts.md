# Chats saved as facts in recall

Tom, Tom's Desk 2026-12-31, button "Approve" on: "Say yes to start saving
chats as facts in Valor's recall, as a Valor task." Answers to this task's
questions (2026-12-31): facts go into today's recall (the Brief's
Remembered section and `valor-record memory`), same project and client
only; live recall on meaning search is not built; past chats are read once
per project, then new threads as they go quiet; extraction is muse-ember
through OpenRouter, as tested; Popoto is pinned to a fixed main commit, no
PyPI release. Done when Tom uses it on a real project (hard rule 5).

## What is built

1. **Popoto pinned to main.** `pyproject.toml`: `popoto[postgres]` from
   `git+https://github.com/tomcounsell/popoto@a03946d69953965dc588400fd34258f4583020d2`
   (1.11.0 on main, untagged), `uv.lock` updated. Recall's private imports
   (`fields._tokenizer.tokenize`, `context_assembler._estimate_tokens`)
   still exist there. The full suite runs on the new pin before anything else
   is built.
2. **Chat turns, Popoto's model.** `memory/records.py` gains `ChatTurn`, a
   popoto model declaring the `_memory_*` fields `consolidate_thread` needs,
   as the harness's `Turn` (`recall-eval/consolidate.py`). `agent_id` is
   `<ledger>|<project>|<client>`, so a thread is only ever read within its
   project. Each turn is one `message.received` row, or one of Valor's sends
   (`effect.intent` `*.send_message`) to a chat. A chat's project is
   the one intake gives it (the same spec `chats` match, reused, not
   rewritten). A chat that matches no project gives no turns. Its threads are
   built as in the harness: a reply chain's root, else the chat's run, cut at
   2 hours without a message. ChatTurns are never recall candidates: they
   are consolidation's input only.
3. **Facts made by Popoto's extraction.** New `memory/chats.py` and
   `core/memory.py` `chats(conn)`: under ingest's advisory lock, take the
   new message and send rows, then run `consolidate_thread` with a
   `ChatExtractionProvider` (default `CONSOLIDATION_PROMPT`) on every thread
   quiet for 15 minutes. Its `ConsolidationState` hash skips unchanged
   threads with no model call. The model is `meta/muse-ember-1.1` on
   OpenRouter, Meta's endpoint, reasoning minimal, temperature 0, as tested,
   on the kernel's own `OPENROUTER_API_KEY`. The builder checks whether each
   Mac's kernel has that key, and if not loads it from the Valor env vault
   item as the kernel's other judgement keys are loaded. Threads run
   concurrently, 8 at most.
4. **Facts as recall records.** Each fact a thread yields is mirrored into a
   `Record`: origin `chat_fact`, the thread's project and client, `ledger`
   this Mac's ledger, `key` `<ledger id of the thread's last turn>.<n>`
   (message rows make no Records, so the key is free and keeps the
   `<id>.<n>` form `recall._index` parses), `ledger_id` that same id, and
   `meta` with the chat, thread, the source turns' ledger ids and the
   thread's last time. The start-of-task cutoff then holds: a fact from a
   thread that ended after a task began is not in that task's Brief.
   When a thread is consolidated again, the Records of its earlier facts are
   deleted before the new ones are written, so a fact is never duplicated.
   A provider failure writes nothing and the thread is tried again next
   time. `recall.candidates` already takes every own-project Record on the
   own ledger, so the facts are in both the Brief and `valor-record memory`
   with no change to ranking. `recall.label` gives `chat_fact` "from a chat,
   <room or chat>, <date>". These are not `facts.py`'s dated facts
   (`valor-record fact`). They stay recall records only.
5. **When it runs.** `after_turn` runs `chats` after `ingest`, and fails as
   ingest fails (stderr, rows untaken, picked up next time). `python -m core
   memory chats` runs it by hand. The backfill is that command, run once per
   Mac at rollout, `VALOR_MEMORY=off` respected. A store rebuild
   (docs/memory.md) drops the chat facts and the next `chats` makes them
   again, at the same cost.
6. **Docs.** `memory/README.md` Scope, `docs/memory.md` (what recall holds,
   rebuild), `core/README.md` CLI list.

## Measurement (private, in `~/Desktop/Valor/projects/popoto/recall-eval/`)

The same sample (seed 20261231, 100 turns) and stories 18 and 19. Facts are
made by this branch's `memory/chats.py` over the pulled data into a scratch
store, not by the harness's script. Each turn's incoming message is ranked
by Valor's own recall search (`recall.search`, BM25 over the same
candidates), once without chat facts and once with them. Its top 3 are
judged by the same Haiku judge and rubric, giving % relevant and turns
showing anything. The Brief's top 10 is also reported. For each story
message: the rank of the right message or of a fact sourced from it. Cost
per message: the backfill's OpenRouter spend divided by the messages it
read, and the first live day's spend per new message on the Cowboy.
Latency: extraction seconds per thread (p50/p95), the time from a message
to its fact being searchable (quiet window + extraction + next ingest), and
search time with and without facts. The report says plainly if the gain
from meaning search does not carry over to keyword recall. Nothing from the
pull is committed. Data is deleted after the run.

## Not built

Live recall on meaning search (not in Tom's words). Chat messages as recall
records in their own words. Any change to ranking, limits, or confinement
rules. A prompt change in Popoto. A PyPI release. No check, gate, or guard
is added.

## Tests (made-up names, scratch store, stub `complete`)

- A quiet thread in project A's chat yields `chat_fact` Records with A's
  project and client, its last turn's ledger id, and the fact text. Valor's
  sends are in the thread as "Valor".
- Recall for an A task started after the thread has the fact. One started
  before the thread's last turn does not. `valor-record memory` finds it.
- Project B's task, the same client's other project, and another client's
  task never see it. A DM mapped to A is not in B. A chat matching no project
  makes no turns and no facts.
- A thread active within 15 minutes is not consolidated. An unchanged thread
  calls the model once across two runs. A grown thread replaces its fact
  Records: the count is the new count, never old plus new. An empty fact
  list leaves none. A raising `complete` writes nothing and retries next
  run.
- `VALOR_MEMORY=off` takes nothing. An unreachable store is skipped as
  ingest skips it. A fact's text is quoted and escaped in the Brief like any
  record.
- Existing memory, recall, and search tests pass on the new popoto pin.
