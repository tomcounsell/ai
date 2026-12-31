# Chats saved as facts in recall

Tom, Tom's Desk 2026-12-31, "Approve" on: "Say yes to start saving chats as
facts in Valor's recall, as a Valor task." Answers (2026-12-31): facts go into
today's recall (the Brief's Remembered section and `valor-record memory`),
same project and client only; no live recall; past chats read once, then new
threads as they go quiet; muse-ember on OpenRouter, as tested; popoto pinned
to a main commit, no PyPI release. Done when Tom uses it on a real project.

## What is built

1. **Pin.** `popoto[postgres]` from git at
   `a03946d69953965dc588400fd34258f4583020d2` (1.11.0, untagged), `uv.lock`
   updated. The full suite passes on it before anything else is built.
2. **Turns** (`ChatTurn` in `memory/records.py`, with the `_memory_*` fields
   `consolidate_thread` needs, as the harness's `Turn`, plus `project`,
   `client`). Each turn's project and client are its row's task's, by
   `memory._project`, as ingest takes them, so intake's binding decides:
   - a person: a `message.received` whose `message.bound` names a task (bound
     `none`: no turn; `meet`: none, calls have their own notes);
   - Valor: an `effect.intent` of `telegram|slack|whatsapp|imessage|local
     .send_message` or `email.send` with a `done` outcome (refused or held
     sends have none), chat from `result.sent[0].chat_id`; and a
     `notice.sent` with a non-empty `sent` list, chat from `sent[0].chat_id`,
     text the notice's as sent, the same two sources intake's `_SENT` counts.
3. **Threads, one project and client each.** `agent_id` is
   `<ledger>|<chat>|<project>|<client>`, and the thread is the reply root,
   else the run of that chat's turns of that project and client, cut at 2
   hours. A Tom DM carrying a popoto reply and a valor message makes two
   threads, so an extraction only ever sees one project's and client's turns.
4. **Extraction, outside the ingest lock.** `memory/chats.py`,
   `core/memory.py` `chats`. Take: under `memory:ingest`, copy new rows into
   ChatTurns, no model call. Extract: under its own try-lock `memory:chats`
   (a second run returns at once), `consolidate_thread` with a
   `ChatExtractionProvider` (default prompt) on each thread quiet 15 minutes,
   8 at a time. Each thread's Records are written under `memory:ingest`, one
   short write per thread. Unchanged threads make no call (popoto's hash).
   Model `meta/muse-ember-1.1`, Meta's endpoint, reasoning minimal,
   temperature 0, on the kernel's `OPENROUTER_API_KEY`, loaded from the
   Valor env vault item if a Mac's kernel lacks it.
5. **Facts as Records.** Origin `chat_fact`, the thread's project and client,
   key `<last turn's ledger id>.<n>`, `ledger_id` that id (so the start-of-task
   cutoff holds), meta the chat, thread and source ids. `ChatThread`
   (ledger, agent_id, thread, keys) keeps each thread's Record keys. A
   regrown thread deletes those by ledger and key, so after a project move
   too, before writing new ones. A provider failure writes nothing and
   retries next run. Recall's candidates already take them. No ranking
   change. `recall.label` reads "from a chat, <room>, <date>".
6. **When.** `after_turn` takes, then starts `python -m core memory chats`
   detached when a thread is due, without waiting; so does each watch run
   (every 30 minutes), so a quiet Mac's threads still get facts. The first
   run is the backfill. It respects `VALOR_MEMORY=off`. A message is taken
   only once its `message.bound` exists and its task has run a turn (so a
   task started by message has its project), and a send only once its `done`
   outcome does, so a reply whose outcome lands after the turn is taken by
   the next ingest. Turns and Records are kept under `moved(project)`.
7. **Docs.** `memory/README.md`, `core/README.md`, `docs/memory.md`: every
   bound message and sent reply or notice is kept verbatim as ChatTurns in
   the memory store (shared when `memory_dsn` is set), never recalled itself.
   Rebuild remakes the facts at the same cost.

## Measurement (private, in `~/Desktop/Valor/projects/popoto/recall-eval/`)

The same 100 turns (seed 20261231) and stories 18, 19. This branch's
`memory/chats.py` makes the facts into a scratch store. Each turn is ranked
by `recall.search` without and with facts, its top 3 judged by the same
Haiku rubric, plus the Brief's top 10. For each story message, the rank of
the right message or a fact drawn from it. Cost per message is backfill
spend over messages read, then the Cowboy's first live day. Latency is
extraction per thread (p50/p95), message to searchable, and search time. The
report says plainly if the meaning-search gain does not carry over. Nothing
pulled is committed, and the data is deleted after.

## Not built

Live recall, verbatim chat recall, ranking, limit or confinement changes, a
popoto prompt change or release. No check, gate or guard is added.

## Tests (made-up names, scratch store, stub `complete`)

- A quiet thread bound to A yields `chat_fact` Records of A's project and
  client. A task started after has it, one started before does not, and
  search finds it. B's, the same client's other project's, and another
  client's tasks never see it.
- One Tom DM with turns bound to A, then B: A facts only from A turns, and B
  facts only from B turns.
- Valor's done send, its `email.send` reply (joined by chat id) and a
  `notice.sent` are turns. A refused or held send, a `none`-bound message
  and a `meet` message are not.
- A thread active within 15 minutes is not consolidated. An unchanged thread
  calls the model once in two runs. A regrown thread leaves only the new
  count. An empty list leaves none. A raising `complete` writes nothing and
  retries.
- A project move, then growth: one set of Records, under the new project.
- ChatTurn rows (turns and popoto's fact rows) are never candidates.
- While `complete` is blocked: `ingest` and `fact_write` finish, a second
  `chats` returns at once, and `after_turn` has returned.
- `VALOR_MEMORY=off` takes nothing. An unreachable store is skipped. A fact
  is escaped in the Brief. Existing memory tests pass on the pin.
