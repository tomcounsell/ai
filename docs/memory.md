# Memory

Serves Mission item 5 and the Evidence item "Tom's feedback, both
directions": a preference Tom stated in one task reaches the Brief of a
later task in the same project that never stated it.

Memory is popoto [20]'s Postgres backend (pinned to a commit of its main, 1.11.0, until that release is tagged), owned by `valor_memory`,
which holds no privilege on `events` or `documents`. `VALOR_MEMORY=off` means no import, no ingest,
and no section.

**Where it lives.** The store moves to the shared Postgres that all four
Macs reach, one Mac per client ([machine.md](machine.md), The shared memory
store), so working standards travel between clients while client facts stay
on their Mac (docs/business.md, constraint "Generic across businesses").
Every record carries its client (its project spec's `client`), its project,
and its ledger (`<machine>/<kernel database>`, since ledger ids are unique
only within one ledger). The store's connection string is the setting
`memory_dsn` (`VALOR_MEMORY_DSN`), apart from the kernel's; its host is
chosen with a second Mac's install, and the main Mac's cutover leaves it
unset. Until it is set, the store is the schema `memory` in the
Mac's own kernel database, as memory's role.

- **Memory grants nothing.** Retrieved content can act as instructions to
  a model [7], so nothing read from memory changes a ceiling or a
  grant: the port, `core/memory.py`, returns a string.
- **Memory never writes the ledger**, but for facts (below). The port
  reads the ledger as `valor_kernel` and hands `memory/` plain data. Once the turn's slot is
  released, `run_turn` ingests the rows memory has not taken: the
  `task.started`, answers, and feedback of tasks that have run a turn, the
  `corrections` stream (which `core/` owns and renders whole into every
  Brief), and each `turn.ended`'s transcript text entries without the
  turn's prompt, tool uses, or tool results, and the `memory` stream of
  standard-of-working marks. One unit per row, keyed by ledger and ledger
  id, under an advisory lock; `python -m core memory ingest` runs the same
  by hand.
- **Raw entries**, no model call: raw turn ingestion beat LLM extraction
  on judged accuracy in popoto's measurement [20]. Chats are the one
  exception (Chat facts, below).
- **Chat facts.** Tom, Tom's Desk 2026-12-31, "Approve" on "Say yes to
  start saving chats as facts in Valor's recall". Ingest also takes each
  chat message: a person's `message.received` once intake has bound it to
  a task and that task has run a turn, so it has its project (one bound
  to none makes nothing), each of Valor's
  `telegram`, `slack`, `whatsapp` and `imessage` `send_message`
  and `email.send` sends once its outcome is `done` (a refused, held or
  failed send never is; a call's are left out), and the kernel's
  `notice.sent` notices from before 2026-11-01. Each is kept verbatim (its
  first 1500 characters, as the extraction was tested) as a
  `ChatTurn` in the memory store (shared by the Macs when `memory_dsn` is
  set), with the project and client of the task it was bound to or sent
  from, as popoto's consolidation input; a `ChatTurn` is never recalled
  itself. A thread is the turns of one chat, project and client that reply
  to one another, or else run on within two hours, so one extraction never
  sees two projects' or clients' turns. Once a thread has had no turn for
  fifteen minutes, `python -m core memory chats` (started detached after a
  turn or a watch run that finds one due, so no turn waits on it, one run
  per store at a time) runs popoto's `consolidate_thread` on it with
  muse-ember on OpenRouter (the kernel's `OPENROUTER_API_KEY`, read from
  1Password by `judgement-keys`), asking again only when the thread changed. Each fact
  becomes a recall record of origin `chat_fact` in the thread's project and
  client, keyed by the ledger id of the thread's last turn, so recall and
  search find it as any record and a task begun before that turn does not;
  a regrown thread's records are replaced, never added to. The model calls
  hold no lock; each thread's records are written under ingest's. A
  failed call writes nothing and the thread is tried again. A rebuild
  makes the chat facts again, at the model's cost.
- **Recall.** A working session's Brief gains a Remembered section after
  the corrections: BM25 over the task's instruction, among the records of
  the task's own project (its spec's `repo`), plus the records Valor has
  judged to be standards of working, from any client, all from before the
  task began, less corrections, ten records within 4000 estimated tokens,
  in ledger order (the task's own ledger's records first, then other
  ledgers' by time). No fixed rule decides which records are standards of
  working; Valor judges each one and records it with `python -m core memory
  mark <record>`, a `memory.marked` row on the ledger's `memory` stream, so
  a rebuild keeps it. Each record is quoted and escaped as data, labelled
  by its name (`<ledger>/<key>`, which a mark or a correction names) and
  its row's provenance; a transcript entry is always the turn's. Fresh
  sessions and tasks with no project get none; a failure renders `Memory:
  unavailable: <reason>`. A Mac that cannot reach the store (its server
  does not accept a connection within two seconds) runs the turn without
  recall, does not wait, and its Brief records `Memory: recall skipped:
  the store could not be reached (<reason>)`; the ingest after the turn is
  skipped too, and its rows are taken by the next ingest that reaches it.
- **Search.** Tom, 2026-10-27: "memory search is critical. it should be
  a readily avialable skill just like chat history search". Any turn, a
  chat session or a task in any stage, runs `valor-record memory "<words>"
  [--limit N] [--offset N] [--json]`. The kernel answers it on the turn's
  gateway token, as it answers the rest of `valor-record` ([harnesses.md](harnesses.md),
  Reading the project's record): `core/record.py`'s `memory` verb takes the
  project and client from the asking task's spec and calls
  `core/memory.py` `search`, which runs recall's own candidates and BM25
  ranking (`memory/recall.py`). The scope is recall's: the project's
  records on this Mac's ledger, plus standards of working from any client
  and ledger, a confined record only for its own client, never a
  correction. Unlike recall it has no start-of-task bound, so a long chat
  session finds what was ingested after it opened. A page is ten records
  (at most fifty) and stops before the one that would pass recall's 4000
  estimated tokens, saying the offset of the next; each record prints as
  its Remembered entry, quoted as data. It reads only: no ingest, no
  write. Memory off, or a store that cannot be reached, answers with the
  reason. A chat message's own words are not a record (a turn's prompt is
  left out of its transcript entries), only the facts drawn from its
  thread; `valor-record messages --search` finds the words.
- **The project's summary.** Recall and search find a record by its
  words; neither says where a project stands. The `summary` routine
  ([routines.md](routines.md)) keeps a page per project, rebuilt on a
  night after work on it from the previous page and the record since, a
  `summary.written` row on the ledger, not a memory record. Every working
  and chat session of the project gets the latest in its Brief, after the
  other chats' memory, as "Where the project stands"; fresh sessions and
  tasks with no project get none. It is built from every task in the
  project's reach, team rooms and DMs the spec takes alike, as other chats'
  memory is, so its label says it is Valor's own: never posted, sent or
  quoted, and the record wins where they differ.
- **The old system's memory.** `scripts/cutover_export_memory.py` reads an
  old Redis (or a dump restored into a throwaway one) and dates each record
  from the best source it holds: its Telegram message, an extraction's
  message or session, a document's file date, a date in its fields, and
  with `--telegram` the chat's own history; failing those, an upper bound
  (the record that superseded it, its first outcome), labelled `(no later
  than)`. `scripts/memory_import_prep.py EXPORT... OUT/ [--imported
  ROWS]` chooses the old records Tom kept (human and agent, not
  superseded, no session summaries), maps each to its project, moves one
  whose own Telegram group or extraction label names another project,
  drops by `claude -p` those not worth recalling on a future task, and
  deduplicates the rest (near-exact by word overlap, paraphrases by
  `claude -p`), keeping each record already imported on some Mac as its
  group's keeper, past every filter; it writes `import.jsonl` and a
  `report.md`, listing every move and drop and the dated, bounded and
  undated counts per project, that Valor reviews first. `python -m core
  memory import FILE` then appends one `memory.imported` row per line on
  the `memory` stream for the projects this Mac serves, once per old
  `memory_id`; ingest makes each a record of origin `imported` in the
  line's own project and client, recalled like any other, its time its
  `occurred_at` when it has one, which its label shows. A line for a
  `memory_id` already imported here whose date, project or client differ
  appends a second row, served here or not; ingest replaces the first
  row's record under the same key and ledger id (marks and confinements
  still name it, recall's bound does not move), or deletes it when the
  line moves it to a project this Mac does not serve. A rerun appends
  nothing.
- **Measuring recall.** Tom, 2026-11-08: "I'd like to better measure its
  effectiveness at long term, episodic, and seasonal memory". A private set
  of dated questions (long-term: a superseded decision, the current one
  gold; episodic: before or after a dated event; seasonal: a monthly or
  weekly cycle, and a topic quiet for two to five months that comes back;
  client confinement), each with the day it is asked, is replayed against
  the four Macs' stores as they stood that day: `python -m core memory
  bench QUESTIONS DUMP... --out DIR --scratch DSN` loads `pg_dump -Fc -n
  memory` files into a scratch database (never the live store), ranks the
  records by time so recall's own candidates and ranking
  (`memory/bench.py`) see only the records from before each question,
  and scores whether a gold record is in the top ten and reaches the
  Brief, with and without undated imports, and whether any other client's
  record reaches it. It writes the same questions as a fixture for
  popoto's `dated` benchmark, which compares BM25 alone with hybrid
  retrieval. The questions, gold answers and results stay in the private
  Valor folder; the routine `memory-bench` re-runs it on the 1st of each
  month against a fixed question set, new calendar questions scored as a
  set of their own.
- **A client fact in the wrong Brief.** A fact about one client that turns
  up in another client's Brief is recorded as a correction naming the
  record it came from (`python -m core correct TEXT --record <record>`),
  and once ingested that record stops being recalled outside its client,
  marked or not.

## Facts

Issue #3684 (docs/plans/project-facts.md). Tom, 2026-11-09: "Keep this
issue entirely focused on data and management of truth about a project
over time." What is true about a project, dated, with where it came from:

- **A fact** (`memory/facts.py` `Fact`) is a claim of a free-text kind
  (projects differ: code, customers, stakeholders), with its source
  (`commit:<sha>`, `telegram:<chat>/<message>`, a ledger row) and that
  source's date, optional `reported` and `evidence` values with why they
  differ, and a popoto `ValidityField` opened at `since`, when it became
  true, not when it was written. It is inferred until a person's answer
  confirms it (`fact confirm`, naming that answer's ledger row, of any
  ledger); an inferred fact is still read, labelled inferred. A superseded
  fact may be confirmed too: it was true in its interval.
- **Supersession** closes the old fact at the new one's `since` and chains
  them (popoto's `save_and_invalidate`); both stay. Intervals are
  half-open: at that instant the new fact holds. Chains are linear: a fact
  already superseded is refused, naming the fact that superseded it, and a
  date before the old fact's own start is refused. A merge is one
  supersede of several live facts at once (`old` a list; the row's
  `merges` names them all), each closed by it; `fact unmerge` undoes it
  (People, below).
- **An entity** (a person, decision, event, concept) has aliases, stored
  case- and space-folded, unique in the project: adding one under a name
  it already has returns it with any new aliases; an alias another entity
  holds is refused. Identity over time is an alias, entered by hand.
- **Links** join facts and entities by kind (`about`, `decided`, ...), and
  a popoto `CoOccurrenceField` walks them, within a depth of at most six.
- **A source** records when a read was last tried, last succeeded, and how
  far it got.

Every write is a row on the `memory` stream (`fact.added`,
`fact.superseded`, `fact.confirmed`, `entity.added`, `entity.aliased`,
`link.added`, `source.read`) carrying its project (the spec's `repo`), its
client and its provenance, taken at once by `core/memory.py`
`fact_write`, so a later write can supersede or link it, and by every
ingest after, so a rebuild from the ledger restores them. They make no
record: recall and search do not read them. Each write has a key (the
hash of what it asks, unless given), and a key already on the stream
appends nothing, so a batch cut short is applied again whole. Reads and
writes are of the asking project's and client's facts only; any other is
"no such fact". These, and the `desk` fact a desk opened writes
(`valor-record desk open`, `core/desk.py` `open_desk`), are memory's
writes to the ledger from a turn, and they go through the gateway rather
than an effect, since effects run after the turn and the writer reads
back what it wrote.

A turn runs `valor-record facts [--as-of DATE] [--kind K]`, `--history
FACT`, `--related FACT_OR_ENTITY [--depth N]`, `sources`, and writes with
`fact add|supersede|confirm|unmerge`, `entity add|alias`, `link`, `source`. On the
Mac that serves a project, `python -m core facts --project NAME_OR_FILE
apply FILE` applies a JSONL file of the same writes (`{"op": "fact", "as":
"f1", ...}`, a later line naming it `@f1`), each keyed by the file's hash
and its label. The ledger it names is `<machine>/<database>`, the
machine its jobs' `VALOR_MACHINE` or, unset (an ssh shell), the Mac's
computer name, the same one; a Mac whose `VALOR_MACHINE` is not its
computer name runs it in the kernel job's environment, or the rows are
taken under another ledger name and the kernel takes them again under its
own. Nothing renders facts into a Brief.

**A project's repo moves.** Every row in memory (record, fact, entity,
alias, link, source) is keyed by its project, the spec's `repo`, so when a
spec's `repo` changes its memory is moved with `python -m core memory move
FROM TO`, in the kernel job's environment, never by SQL: a project column
changed by SQL leaves each row's key naming the old repo, and a supersede
of such a fact found no chain and failed (2026-12-04). The command writes a
`memory.moved` row and ingests it: every row of `FROM`, and every row of
`TO` whose key its fields no longer give, is made again under `TO` and the
old row deleted, facts chain by chain at their own dates, so history,
`--as-of` reads and heads are as they were. The move stands: a row taken
later for `FROM` (a task started before the spec changed, another Mac's
ledger on a shared store, a rebuild) is kept under `TO`, and recall for a
task of `FROM` reads `TO`. Running it again changes nothing.

Turn-written text reaches a later task's Brief only as a record labelled
as that turn's, escaped, scoped to its project or judged a standard of
working, and kept out of fresh sessions; the effect ceiling bounds it, as
with any input a turn reads.

The backup's digests cover `events` and `documents`, not the schema
`memory`: its records are rebuilt by ingesting the ledger again
([machine.md](machine.md), Backups). On the shared store, a rebuild ingests
all four Macs' ledgers, each Mac's kernel ingesting its own: what is taken
is kept per ledger, so one Mac's ingest never passes over another's rows.
A store written before records named their ledger and client is dropped
by `python -m core migrate` and rebuilt by the next ingest.

## People

P-005, issue #3622 (docs/plans/089fc115-person-dossier.md); Tom's call,
2026-11-16. Case (observed, 2026-11-10): a client's DM reply reached a
session that knew nothing of the report Valor had sent them, and it denied
sending it. A dossier per person, per project and client like every fact,
built on Facts with no model of its own:

- **A person** is an entity of kind `person`, under every alias, their
  channel ids among them (`<channel>:<sender id>`, an email
  `email:<lowercased address>`). Facts `--about` them carry free-text
  kinds a dossier shows first, in order: `team` (`internal` or
  `external`), `role`, `organisation`, `culture`, `hours` (working hours
  and zone), `style` (how they like to be written to), `rules` (rules of
  engagement), `trust` (a kind of decision they let Valor make alone,
  P-055), `decision`, `question` (one held for them, asked only when it
  blocks work), `delivered`; any other kind follows. An answered
  `question` is superseded with a `decision` that is the answer's pair,
  verbatim (`fact add --kind decision --answer ROW`: what they read and
  what they gave, written confirmed by that row; a decision claim typed
  without `--answer` is refused, `core/record.py` `decision`; Tom,
  2026-12-30), citing where it was settled (the ops role's end-of-day
  sweep closes any left open), so the live dossier says what was settled,
  and when.
- **No open loops.** What someone asks for, is owed or is promised is a
  task or a wait, not a fact (Tom, 2026-12-30: they "belong in a task
  system, not memory"). The `owed` and `ask` facts written before are
  moved by `python -m core people loops --hand` on each Mac: per repo
  (specs sharing one share its facts), the live ones its ledger wrote
  (another Mac's in the shared store are that Mac's), handed on as a
  message from Valor, unverified, into a chat of the project on whichever
  Mac serves it, by the hand-on's route (`remote.hand_in`; that Mac's
  kernel opens the chat's session when none is open): its product room,
  else Tom's own DM among its chats, else its first chat naming one chat;
  a chatless project, a spec's listing it in `projects`; else the operator
  chat. With them go the senders of the last 30 days that no alias names,
  of a spec placed here. A session holding the facts (its own project, on
  this Mac) closes each: done, superseded by `delivered` citing the send,
  or by a `decision` that is the person's answer (`--answer ROW`); else
  by a `moved` fact naming the task or wait it made. Any other session
  makes the task, the named wake or the `delivered` fact with the fact's
  name in it, and each later run asks that Mac (`people closed`) what
  names each fact handed, and closes it here with that task, wait or
  delivery; one nothing names stays live. A fact is handed once
  (`loops.handed`, docs/data.md); `people loops` alone prints each
  repo's live and closed counts (Case: 2027-01-01, task 345d1149, 56 facts
  held where no session of their project could take them).
- **A page is kept short** (Tom, 2026-12-30: "a scheduled pruner should
  compact those sheets so they can't grow indefinitely"). Each Sunday the
  `pages` routine ([routines.md](routines.md)) compacts every person
  whose page is over 1,000 tokens (`memory.LIMIT`, of the facts' entries a
  turn reads; a page's entries leave out why a fact was superseded). One
  light-seat call (`memory.COMPACTING`) is given their page facts this
  Mac's ledger wrote, by kind, numbered within each, never a `team` fact
  or a confirmed one (a person's own answer stays word for word), and asked
  for at most as many notes as fit half the limit. Each note merges
  repeats, keeps the newer of two where one replaced the other, or
  shortens one; the substance of `role`, `style`, `rules` and `trust` is
  kept. A note's kind is its group's and its numbers find only that
  group's facts. Each note is its own write, a supersede of every fact it
  came from (`old` a list: the row's `old` is the first, `merges` all of
  them, each closed by it, and the note's back link names the first), so
  each source's history ends at the note and a source a note already took
  is refused as any superseded fact is, the run's other notes going on.
  While a page is still over and the last call shrank it, up to three
  calls. Nothing is deleted: `valor-record fact unmerge NOTE` (the
  `unmerge` write) supersedes the note with its first source again and
  adds the others back, each marked `undoes` NOTE, and the next
  compaction is told never to put those back in one note.
- **Internal** is a live `team` fact `internal`, or the operator by name
  or alias (`persona/identity.toml`); anyone else, unmarked included, is
  external. Internal ranks 0.5 higher on a loose match.
- **The lookup** (`memory/facts.py` `people`, `core/memory.py` `people`):
  an exact name or alias returns that person; otherwise each word of the
  description, filler dropped, scores where it best appears: a name 3, a
  `team`, `role` or `organisation` claim 2, any other live claim 0.5; the
  best five, each with its live facts as `entry` prints them, dated and
  sourced. A description that names no one ("who's on this team",
  "everyone": every word filler) is the roster: every person, internal
  first, then by name, each with only who they are (`team`, `role`,
  `organisation`), so a call asked who is on the team says names (Tom's
  call, 2026-11-16, P-034). A turn runs `valor-record person WORDS`; a call
  has a `person` tool. Facts are written as Valor works, from 2026-11-16
  (the persona's "Know the people"), and each project's past record was
  read in once on 2026-11-16 (P-034), on the Mac that holds it.
- **A page on the person being answered** (Tom, 2026-12-30: "the sheets
  on people must be in context when addressing people"). A person's page
  is written from their live `team`, `role`, `organisation`, `culture`,
  `hours`, `style`, `rules` and `trust` facts only (`memory/facts.py`
  `PAGE`), never what is asked, owed, decided or held. Each watch run
  writes the page of each person in the Mac's projects whose page facts
  changed, by one call on the light seat (`memory.PAGE_WRITING`), to
  `settings.pages_dir` (the kernel key directory, which a turn's profile
  denies), its first line the digest of the facts it was written from;
  a page whose facts have changed since, or not yet written, is read as
  those facts. These bring a page into context, sealed
  `<confidential>` (for internal use only: never quoted, shown or
  mentioned to anyone) with one line to record anything new learned about
  how to work with them (`memory.SEALED`, `REMIND`): a chat prompt, for
  each sender of a message meant for Valor in it (woken, not an aside),
  found by their channel id, then their name; a message reaching a
  running turn, for its sender, once a turn, unless the prompt gave it,
  from the pages read as the turn starts; and a call, for each
  participant found by name as they join, read off the call's loop. A
  sender no alias finds gets one line instead (`memory.NO_PAGE`): look
  them up, alias them their channel id, and only if no one is there add
  them. A message Valor writes first has the page too (Tom, 2026-12-30:
  "whenever you are writing to that person"): a chat prompt with a wake
  due adds the page of the chat's correspondent (an email thread's
  senders; any other chat's one sender, as in a DM) and of each person
  the wake's own note names by a whole name or alias (`memory.named`);
  writing first to anyone else mid-turn (a new email, a DM it starts), a
  turn runs `valor-record page NAME`, which prints the sealed page or how
  to start one. Someone only mentioned in another's message brings
  nothing, and no Brief carries a page or dossier (`tests/test_facts.py`).
  No one is shown their own dossier or page; asked what Valor knows about
  them, a person hears their name, role and organisation (persona text,
  not a filter).