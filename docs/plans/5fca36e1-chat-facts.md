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
   as the harness's `Turn` (`recall-eval/consolidate.py`), plus `project`
   and `client` per turn. `agent_id` is `<ledger>|<chat>`: no project in it,
   so a project move changes no thread. Turns, named by type:
   - a person's message: a `message.received` row whose `message.bound` row
     names a task. Its project and client are that task's, by
     `memory._project`, as ingest takes them, so intake's own binding (team
     spec, Tom's chats defaulting to valor, email by thread owner and
     mailbox) decides. A message bound `none` makes no turn. `meet` messages
     are left out (calls have their own notes).
   - Valor's message: an `effect.intent` of `telegram.send_message`,
     `slack.send_message`, `whatsapp.send_message`, `imessage.send_message`,
     `local.send_message` or `email.send` that has an `effect.outcome` of
     kind `done`. A refused or held send never has one, so it is not a
     turn. Its chat is the outcome's `result.sent[0].chat_id`, so an email
     reply joins its thread's root. Its project is the intent's task's.
   Threads as in the harness: a reply chain's root, else the chat's run, cut
   at 2 hours without a message. A thread's project and client are its last
   turn's. ChatTurns are never recall candidates. They are consolidation's
   input only, and a test confirms it.
3. **Facts made by Popoto's extraction, outside the lock.** New
   `memory/chats.py` and `core/memory.py` `chats(conn)` in two steps.
   - Take: under ingest's lock (`memory:ingest`), write the new rows as
     ChatTurns. These are plain row copies, no model call, so the lock is
     held as long as an ingest holds it.
   - Extract: holding only its own `pg_try_advisory_lock('memory:chats')`, so
     one extraction runs per store and a second returns at once. Run
     `consolidate_thread` with a `ChatExtractionProvider` (default
     `CONSOLIDATION_PROMPT`) on every thread quiet for 15 minutes, 8
     concurrently. The provider calls hold no lock. Each thread's Records
     are then written under the ingest lock, one short write per thread.
     `ConsolidationState`'s hash skips unchanged threads with no model call.
   The model is `meta/muse-ember-1.1` on OpenRouter, Meta's endpoint,
   reasoning minimal, temperature 0, as tested, on the kernel's
   `OPENROUTER_API_KEY`. The builder checks each Mac's kernel has it, and
   if not loads it from the Valor env vault item as the kernel's other
   judgement keys are loaded.
4. **Facts as recall records.** Each fact is mirrored into a `Record`:
   origin `chat_fact`, the thread's project and client, `ledger` this Mac's
   ledger, `key` `<ledger id of the thread's last turn>.<n>`. Message rows
   make no Records, so the key is free and keeps the `<id>.<n>` form
   `recall._index` parses. `ledger_id` is that same id. `meta` holds the
   chat, the thread, the source turns' ledger ids and the thread's last
   time. The start-of-task cutoff holds: a fact from a thread that ended
   after a task began is not in that task's Brief. A new model,
   `ChatThread` (ledger, agent_id, thread → the `key`s of its Records), keeps
   which Records each thread wrote. A regrown thread deletes the Records
   under those keys (`Record.query.filter(ledger=, key=)`, so it finds them
   under any project after a move) before writing the new ones. A fact is
   never duplicated, and a project move (which `ingest.move` already
   applies to Records, keys kept) leaves one set. A provider failure writes
   nothing and the thread is tried next time. `recall.candidates` already
   takes every own-project Record on the own ledger, so the facts are in the
   Brief and `valor-record memory` with no change to ranking. `recall.label`
   gives `chat_fact` "from a chat, <room or chat>, <date>". These are not
   `facts.py`'s dated facts (`valor-record fact`).
5. **When it runs.** `after_turn` runs the take step after `ingest`, then
   starts the extract step as a detached `python -m core memory chats`
   process and returns without waiting for it. A turn's finish never waits
   on a model call. Failures go to stderr as ingest's do, and untaken rows
   are picked up next time. The first run after deploy is the backfill, in
   that background process. `python -m core memory chats` also runs it by
   hand at rollout, and it respects `VALOR_MEMORY=off`. A thread that goes
   quiet is consolidated at the next turn on that Mac after its 15 minutes.
   A store rebuild (docs/memory.md) drops the chat facts, and the next run
   makes them again at the same cost.
6. **Docs.** `memory/README.md` Scope, `core/README.md` CLI list, and
   `docs/memory.md`. It says plainly that every bound chat message's and
   every sent reply's text is now kept verbatim as ChatTurns in the memory
   store (shared by the Macs when `memory_dsn` is set) as consolidation's
   input, never recalled itself, and it covers rebuild.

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

- A quiet thread in project A's chat (bound to an A task) yields `chat_fact`
  Records with A's project and client, its last turn's ledger id, and the fact text. Valor's
  sends are in the thread as "Valor".
- Recall for an A task started after the thread has the fact. One started
  before the thread's last turn does not. `valor-record memory` finds it.
- Project B's task, the same client's other project, and another client's
  task never see it. 
- A thread active within 15 minutes is not consolidated. An unchanged thread
  calls the model once across two runs. A grown thread replaces its fact
  Records: the count is the new count, never old plus new. An empty fact
  list leaves none. A raising `complete` writes nothing and retries next
  run.
- `VALOR_MEMORY=off` takes nothing. An unreachable store is skipped as
  ingest skips it. A fact's text is quoted and escaped in the Brief like any
  record.
- ChatTurn rows (turns and Popoto's `fact`-kind rows) are never recall or
  search candidates.
- A refused send and a held send are not in the thread. An email thread
  holds the counterpart's message and Valor's `email.send` reply, joined by
  the outcome's chat id. A `meet` message makes no turn.
- Tom's DM bound to a valor task lands in valor's recall only. A message
  bound `none` makes no turn.
- A project move after consolidation, then the thread grows: exactly one set
  of `chat_fact` Records, under the new project.
- While an extraction is blocked in `complete`, `ingest` and `fact_write`
  finish, and a second `chats` returns at once. `after_turn` returns before
  the extraction ends.
- Existing memory, recall, and search tests pass on the new popoto pin.
