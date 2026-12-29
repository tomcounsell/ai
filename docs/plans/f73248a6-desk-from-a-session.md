# A person's desk, opened from a chat session

Tom approved on his desk, 2026-12-29: "Yes, open John's now, then Eric's
and Max's in their own rooms." The room sessions could not: `core desk
rows/open` died with "Operation not permitted" on the kernel's Postgres
socket (observed on the Captain 12-29, and in task 61d8e0f8ea86 on 12-28).
Two defect fixes, no check, gate or review step added, so no grant.

## The cause (observed in the code)

A turn's sandbox profile denies the kernel's Postgres, socket and TCP
(`core/workspace.py` ~607, `deny network-outbound` on `pg_socket`): a turn
reaches the ledger only through the gateway's record
(`/t/<token>/record/<verb>`, `core/record.py`), which is why every
`valor-record` verb works. `core desk rows/open` (`core/__main__.py` ~1475)
call `db.connect()` themselves, so in a turn they hit the denial. The
denial is right and stays; the desk commands were on the wrong path.

## What is built

1. **The desk as record verbs** (`core/record.py`, `core/gateway.py`,
   `tools/valor_record.py`). `GET record/desk?person=NAME` returns
   `desk.rows(conn, spec.name, NAME)`; `POST record/desk` with `{person,
   folder, email}` returns `desk.open_desk(...)`'s Sheet id and link. The
   project is the turn's own (the grant's), as for every verb, so no
   `--project`. `valor-record desk rows NAME` prints the rows as the CLI
   did; `valor-record desk open NAME --folder F [--email E]` prints the
   link. The kernel runs it, so the specs and the project's Google account
   are read where they always are (the watch's `desk.keep` runs there too).
2. **`core desk rows/open` removed** (one mechanism): the skill
   (`toms-desk`, "Someone else's desk"), `docs/machine.md` and the
   usage text in `core/__main__.py` name `valor-record desk` instead.
3. **Empty is unset** (`core/settings.py` `_env`): `os.environ.get(name)
   or default`, so `VALOR_PGPORT=""` (and every other int setting) takes
   its default instead of `int("")` crashing at startup. The builder greps
   the `_env` callers for any that read "" as meaningful and keeps those.

Two commits, each with its test: (a) `_env`; (b) the desk verbs.

## Then, live

4. **Roll out** to all four Macs after merge: each Mac's own update (the
   Cowboy by itself; the Bald, Captain, Pirate over ssh with the kernel
   job's environment, as task ee0f0d2cc8e3 did), checking each reports the
   merged commit and its gateway restarted.
5. **Hand the desks to their rooms.** The record is scoped to the turn's
   project, so this task (project valor) cannot open a Solace or Mastery
   desk; each room's session does, on its own Mac. Steer
   (`valor-record act steer --in <room> --from 260545 --by tom`):
   Solace #operations (slack:T0B5VPVKD5J/C0CNWBZ929F) for John; Mastery
   #product-strategy (slack:T06N9P4SVSA/C0CEMV9NWFP), or the room their
   items were asked in, for Eric and Max. The note: run `valor-record desk
   rows NAME`; each item must read for that person with nothing internal
   (fix the wait's note or fact first if not); open it in the client's
   product folder beside the backlog Sheet with their email; then send one
   line, "I have N things to run by you at some point; they're on your desk
   sheet" with the link, nothing riding along. If a task's steer is refused
   (task 3e534f228df6 was), the exact commands go in `.valor/stop.md` for
   the Valor session to run. Nothing is sent by this task.

## Out of scope

The sandbox profile; ssh's macOS privacy on `~/Desktop/Valor`; the desk's
rows, wording or sharing rules (c5064fe28a48's, unchanged).

## Tests

- `_env`: an empty `VALOR_PGPORT` gives 5432; a set one is read; unset
  gives the default; an empty `VALOR_SERVE_TICK_S` parses.
- record `desk` GET: a person's rows for the turn's project and its
  client's other projects; another client's rows never; an unknown verb
  body still `NotFound`; a task with no project `NotFound`.
- record `desk` POST: opens once, the second call returns the same Sheet
  (fake Google); a person with no dossier is a `NotFound` with the reason,
  not a 500; a body missing `person` or `folder` is a `NotFound`.
- gateway: `POST record/desk` reaches `record.answer` with the body (as
  `facts` does); GET still refuses other POST verbs.
- `valor_record.py`: `desk rows` and `desk open` build the right request
  and print the rows / link.
- The existing usage test (`tests/test_kernel.py` ~2101) moves to the new
  command; the full suite stays under 5 minutes.
