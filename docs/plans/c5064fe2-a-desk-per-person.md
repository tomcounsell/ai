# A desk per person: only urgent and important in the chat, the rest on their desk

Tom, Telegram DM, 2026-12-26 02:02 UTC (message 12336): it is fine to say "I
have 8 things to run by you at some point", and keep a sheet of items on
someone's "desk" like Tom's, so a message stays short, mentions only what is
both urgent and important, and is not drowned by less critical content.
Follows task 6ee65aa4. Wording and a generalised Tom's Desk; no hook, check,
gate or review step, so no grant.

Done when Tom has seen the report and a client contact's desk is in use.

## What is built

1. **One row source, a person parameter** (`core/desk.py`). `asks` takes
   `person` (default Tom, unchanged) and the specs to read. Tom's waits are
   found as today. Anyone else's: a post wait whose note has a `Desk: <name>`
   line (their name or a dossier alias). Opt-in, because the desk is shown
   to them: nothing written before this reaches a client. Another person's
   row is the note's own lines (`_lines`); the wording call stays Tom's.
2. **Held questions, opted in.** Live `question` facts about the person
   (`memory.facts_read`, kind `question`) are rows keyed
   `fact:<project>:<fact>`: Needed and Recommendation from the claim
   (`_lines`), since its `since`; superseded by its `decision` (ops role,
   already), it drops off. For Tom, every one about him (his private notes
   are his). For anyone else, only a claim holding a `Desk: <name>` line:
   private notes stay private (ops role, "the client never sees").
   **One row per item:** a post wait whose note names the fact (`Fact:
   <fact name>`) replaces that fact's row, on Tom's tab and on a desk.
   **Memory off or unreachable** (`Unavailable`): that run has no fact rows,
   wait rows are written as now, and Tom's tab never fails for it.
   On Tom's tab, `reconcile_laptop` treats `fact:` like `q:`/`post:` (never
   as a row added by hand), and `deliver` sends a Decision on one as a `desk`
   report to the project's product room session, else the operator's.
3. **One desk per person per client.** A desk covers every spec of one
   client (`Spec.client`; a spec with none is its own), matching the person
   by folded name or alias in each. Its Sheet id is a `desk` fact about the
   person, written in each of the client's projects it covers: facts are
   scoped by project and client, so one store, no spec field, and no row of
   another client can come in. `python -m core desk open --project P
   --person NAME --folder FOLDER [--email E]` returns the live one found in
   any of the client's projects, else creates "<Name>'s desk" in FOLDER (the
   client's product folder, as the `product-sheet` skill says) and shares it
   with E as a commenter. `desk rows --project P --person NAME` prints the
   rows, writing nothing.
4. **As the project's account.** Every read and write of a desk, including
   its creation, runs gws with `Account.of(project).env` (a `google`
   callable built per account; `own` stays Tom's Sheet's).
5. **Kept current.** The watch's `_laptop`, after Tom's tab, rewrites each
   open desk of the clients placed on this Mac: one tab, header Needed,
   Context, Recommendation, Priority, Waiting since, Answer here; sorted by
   Priority then since; written only when it differs (`_table`/`_put` take
   a sheet id). Read-only: they answer where the link points. **Answer
   here** for another person is the post's link, or a fact's source when it
   is an http link; else "Reply to Valor in our chat". Never a room that is
   not theirs.
6. **Wording, replacing 6ee65aa4's "one line plus a numbered page"**:
   - yudame/skills `writing/references/chat.md` by PR, with
     `tests/check_writing.py`: a chat message mentions only what is both
     urgent and important, one at a time; everything else waiting on the
     reader goes on their desk sheet (else an attached file), and the chat
     may say so in one line ("I have 8 things to run by you at some point;
     they're on your desk sheet", with the link). A low-priority item never
     rides along with an urgent one. The numbered-page sentence goes.
   - `skills/sdlc/roles/ops.md` "Fewer questions" and the morning brief use
     that rule in place of the numbered-page lines; urgent and important is
     Priority 1. A question meant for the desk is written with its `Desk:`
     line, in words the person may read.
   - `persona/voice.md` team-chat section: the rest go on the person's desk
     or in a made thing. `persona/conduct.md` untouched (at its word cap).
   - `toms-desk` skill: "Someone else's desk" (open it, the `Desk:` and
     `Fact:` lines, rows they read, no link before Tom has seen the first).

## Report

Per project placed here, each person with live waits or question facts
naming them, as read-only counts (`valor-record waits`, `facts --kind
question`), and which would show on a desk today. No Sheet made, no link sent.

## Out of scope

Canvas or Decision on another's desk; desks for people with nothing waiting;
Tom's Macs tab.

## Tests

`tests/test_desk.py`, made-up names, facts through a patched `facts_read`:
a `Desk:` wait is a row on that person's desk, not Tom's; a mention alone is
not; a question fact with `Desk:` is a row and superseded is gone; a
pre-existing question fact with no `Desk:` line is not; a wait with
`Fact: <name>` replaces that fact's row (also on Tom's tab); two projects of
one client give one desk and `desk open` twice returns the first; another
client's same-named person adds nothing; a spec with `google` set has its
desk read and written as that account; memory unavailable leaves the wait
rows and Tom's tab written; a Decision on a `fact:` row through
`reconcile_laptop` is returned by key, not blanked, and reaches the product
room's session; the tab is sorted and written only when it differs.
`tests/test_kernel.py`'s ops and persona wording tests move to the new lines
and assert the numbered-page lines are gone.
