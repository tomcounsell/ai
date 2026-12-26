# A desk per person: only urgent and important in the chat, the rest on their desk

Tom, Telegram DM, 2026-12-26 02:02 UTC (message 12336): it is fine to say "I
have 8 things to run by you at some point", and keep a sheet of items on
someone's "desk" like Tom's, so a message stays short, mentions only what is
both urgent and important, and is not drowned by less critical content.
Follows task 6ee65aa4 (one thing per chat message). Wording and a
generalised Tom's Desk; no hook, check, gate or review step, so no grant.

Done when Tom has seen the report and a client contact's desk is in use.

## What is built

1. **One row source, a person parameter** (`core/desk.py`). `asks` takes
   `person` (default Tom, as now) and the specs to read (default every spec
   here). A wait is on a person as it is on Tom today, generalised: Tom's
   test is unchanged (`toms(chat)` or the note names him); anyone else's is a
   `Desk: <name>` line in the wake note (the name or an alias from their
   dossier). An explicit line, not any mention, because the desk is shown to
   that person: a note written before this never reaches a client by naming
   them. The wording call stays Tom's only; another person's row is the
   note's own lines (`_lines`), as a `Recommend:` note is for Tom now.
2. **Held questions are rows too.** Each spec's live `question` facts about
   the person (`memory.facts_read`, kind `question`, `about` holding them;
   for Tom, about the operator) become rows keyed `fact:<project>:<fact>`:
   Needed and Recommendation from the claim (`_lines`), since the fact's
   `since`, Answer here its source when a link, else the project's product
   room. Superseded by its `decision` fact (ops role, already), it drops
   off. Facts are read per project and client, so no other client's row can
   come in. Tom's laptop tab gets his this way; a Decision on a fact row is
   a `desk` report to the project's product room session, else the
   operator's (`deliver`, without the `UNPLACED` text).
3. **Where a desk is and who sees it.** A person's desk is a `desk` fact
   about them in the project (claim: the Sheet id), so it is scoped to the
   project and client like every fact: one store, no spec field. `python -m
   core desk open --project P --person NAME --folder FOLDER [--email E]`
   returns the live one if there is one (one per person), else creates a
   Sheet "<Name>'s desk" as the project's Google account (`Account.of`),
   puts it in FOLDER (the project's backlog Sheet's folder, the
   `product-sheet` skill says where), shares it with E as a commenter, and
   writes the fact. `desk rows --project P --person NAME` prints the rows
   without writing, to read before sharing and for the report.
4. **Kept current.** The watch's `_laptop`, after Tom's tab, writes each
   desk of each spec placed on this Mac: one tab `Desk`, header Needed,
   Context, Recommendation, Priority, Waiting since, Answer here, sorted by
   Priority then since, rewritten whole only when it differs (`_table` and
   `_put` take a sheet id). Read-only for the person: they answer where the
   link points. A spec sits on one Mac, so there is no cross-Mac file.
5. **Wording, replacing 6ee65aa4's "one line plus a numbered page"**:
   - yudame/skills `writing/references/chat.md` by PR, with
     `tests/check_writing.py`: a chat message mentions only what is both
     urgent and important, one at a time; everything else waiting on the
     reader goes on their desk sheet (else an attached file), and the chat
     may say so in one line ("I have 8 things to run by you at some point;
     they're on your desk sheet", with the link). A low-priority item never
     rides along in a message about an urgent one. The numbered-page
     sentence goes.
   - `skills/sdlc/roles/ops.md`: "Fewer questions" and the morning brief
     use that rule in place of "one short line saying how many, with every
     question numbered in an attached page" and "the held questions as one
     line with their numbered page"; urgent and important is Priority 1.
   - `persona/voice.md` "Writing in a team chat or a DM": the rest go on the
     person's desk or in a made thing. `persona/conduct.md` is untouched
     (at its word cap).
   - `toms-desk` skill: a section "Someone else's desk" (open it, the
     `Desk:` line, what a row holds since they read it, held questions as
     `question` facts written for them to read, never link a desk before
     Tom has seen the first one); description names "put it on X's desk".

## Out of scope

No canvas or Decision column on another person's desk; no Sheet created or
link sent to anyone in this task (opening the first waits on Tom); no desk
for people with nothing waiting; no change to Tom's Macs tab.

## Tests

`tests/test_desk.py`, made-up names, facts read through a patched
`memory.facts_read`/`people`: a post wait with a `Desk:` line is a row on
that person's desk and not Tom's; a note that only mentions them is not; a
held `question` fact is a row, and superseded it is gone; a gone wait's row
is gone; two rooms of one project give one desk, and `desk open` twice
returns the first Sheet; a second spec of another client with the same
person name and a waiting row adds nothing to the first's desk; the tab is
sorted by priority and written only when it differs; Tom's tab gets his
held question facts and a Decision on one reaches the product room's
session. `tests/test_kernel.py`'s ops and persona wording tests move to the
new lines and assert the numbered-page lines are gone.
