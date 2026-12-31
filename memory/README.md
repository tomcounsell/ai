# memory

What Valor remembers across sessions.

## Scope

- Episodic memory: raw records of Tom's words (task instructions, answers, feedback), the corrections stream, and the text entries of each turn's transcript, taken from the ledger after each turn. Every record carries its ledger, client, and project, so the four Macs can share one store.
- Standards of working: the records Valor marked (`memory.marked` rows), and the records a correction confined to their client.
- Recall: the Remembered section of a working session's Brief, found by BM25 among the task's own project's records and the standards of working from any client, all from before the task began, quoted and escaped as data.
- Search: a turn's `valor-record memory`, recall's own candidates and BM25 ranking with no start-of-task bound, a page at a time (`recall.search`, reached through `core/memory.py` `search`). It reads only.
- Facts: what is true about a project over time (docs/memory.md, Facts): dated facts that supersede one another, entities under every name they have had, typed links, and how far each source was read, in `facts.py`, made from the `memory` stream's fact rows; and a dossier per person, their live facts, found by name or loose description (`facts.people`, docs/memory.md, People), read only when looked up; and each person's page facts (`facts.pages`: who they are and how to work with them, never what is owed, asked or held), from which `core/memory.py` puts a page in context only for the person being answered or written to first (a wake's correspondent and whom its note names, or `valor-record page NAME`).
- Chat facts: each bound chat message and each of Valor's sent replies kept verbatim as a `ChatTurn` (never a candidate), its threads consolidated by popoto's `consolidate_thread` once quiet for fifteen minutes into `chat_fact` Records of the thread's project and client, which recall and search read as any record (`chats.py`, docs/memory.md, Chat facts).
- Moves: a project whose repo moved (`memory.moved`, `python -m core memory move`) has its rows made again under the new repo, and any taken later kept there (`ingest.move`, `records.moved`).
- `records.py` holds the popoto models and their Postgres backend (schema `memory`, role `valor_memory`, on the store `memory_dsn` names or the kernel database); `ingest.py` turns a ledger row, handed over as plain data, into records, marks, and confinements; `chats.py` keeps chat messages as threads and writes their facts; `recall.py` searches and renders, for recall and for a turn's search; `bench.py` scores recall on private dated questions in a scratch store (`python -m core memory bench`).

Built on popoto's Postgres backend, pinned to a commit of its main (1.11.0). `VALOR_MEMORY=off` means nothing here is imported.

Governed by [docs/memory.md](../docs/memory.md).

## Imports

- May import: popoto. Nothing from `core/`: the port hands over plain data and memory's own DSN, never a kernel connection.
- Imported by: `core/memory.py`, the port, only. Nothing else reaches in.

## Effect classes

Holds none. Writes to memory are kernel-mediated records, not effects on the world, and nothing read from memory grants anything.

## Not here

**Governance is restrained by structure, not sentiment.** Before any check, gate, hook, validator, review round, approval step, isolation, sandbox rule, denial, allowlist, refusal, capability removal, or verification layer is added, the change names the mission item it serves and the incident that already happened without it; missing either, it is not added. A bug fix never adds a guard; it fixes the code. Adding governance needs Tom's grant, one per instance, written in the plan file that adds it. Every guard is ledgered with the incident it prevents, the mission item it serves, a count of what it caught or why it cannot show one, and its term: permanent when it protects clients or outsiders, a trial otherwise, as the plan file that adds it says. No guard expires by the calendar: when the main model changes, one review weighs everything that goes into agent contexts, the guards among them on their catch counts, for what the new model no longer needs or needs differently; a trial guard that caught something becomes permanent and a quiet one is removed, while a permanent one, or one that cannot show a catch, stays unless the new model plainly makes it redundant, with the reason, and the result goes on Tom's Desk as one item, his answer undoing any removal. The reviewer asks whether the diff adds governance; a yes with no grant in the plan file is a refused merge. The same paragraph, in the same words, sits at the top of `CLAUDE.md`, in the persona rendered into every turn, and in the Not-here section of every directory README. No restraint skill, no hook that blocks hooks, no governance dashboard: each is the disease presenting as the cure.

- The effect ledger. That is `core/`, and `memory/` never writes to it; the fact rows are appended by the port, `core/memory.py` `fact_write`.
- Conversation threads and transcripts. Harness transcript capture is `harnesses/`.
- Retrieval tooling for outside sources (search, ingestion). That is `tools/`.
- A second store. Memory is Postgres, like everything else.
