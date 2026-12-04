# Ops habits: private notes, fewer questions, learned trust, a rhythm (P-055)

**Job:** Tom and each client's lead get an ops lead who moves the work on
without walls of text, repeated questions or piled-up asks. **Case**
(observed, a client's ops room and DMs, 2026-12-03/04, report
1796370630.484509): every message a reply, 8 follow-ups dropped, nearly
every reply ending in a question, an answer left unacknowledged, promises
slipped. **Appetite:** medium (2 days). **Grant:** none needed; nothing
here is a check, gate, approval step or limit.

## What is built

1. **The private notes** (`skills/sdlc/roles/ops.md`, new section). One
   Google Doc per project in Valor's Drive, shared with Tom only
   (commenter), never in the Sheet's folder (that one is shared with
   members), never sent to the client. Sections: open loops (promise or
   ask, who, next step, date), decisions by job or item, what each person
   trusts Valor to decide alone, questions held. It is a view: each turn
   that writes it rewrites it whole from `valor-record waits`,
   `facts --kind owed|ask|decision|trust|question` and `tasks`, each line
   naming its fact, wait or task; something not in the record is recorded
   first (`fact add`/`supersede`), then the Doc rewritten. A loop's next
   step and date live in its fact's claim (superseded as they move), so
   there is no second store and nothing to drift.
   **`sheet.py notes PROJECT --share tom@yuda.me`** (product-sheet skill,
   reusing its `gws` helper and the companion Doc's create-or-replace):
   markdown on stdin, found by `appProperties` `{valor: ops-notes,
   project}`, created in a `Valor working notes` folder or replaced in
   place; prints the URL.
2. **Fewer questions** (ops.md): before asking, answer from the record,
   the notes and past decisions; decide what a `trust` fact covers; hold
   the rest as `question` facts about the person, and ask them all at
   once only when one blocks work, each with a default. No drip.
3. **Learned trust** (persona `conduct.md` "Know the people", ops.md,
   `memory/facts.py` `DOSSIER`, `docs/memory.md`): "you decide", a
   recommendation accepted unchanged, or annoyance at an ask is recorded
   `--kind trust` about that person, naming the kind of decision ("may
   pick suppliers under $X alone"), citing the message. A dossier shows
   `trust` and `question` after `decision`. Asked what Valor knows about
   them, a person still hears only name, role, organisation.
4. **The rhythm, on wakes** (ops.md; `core/session.py`). Two small wake
   changes, so a brief is never lost to another wake:
   - **A named wake:** `wake.md`'s first line `<delay> name: <word>`. Keyed
     by its name: replaced only by a newer wake of the same name, never by
     a no-post wake, never dropped by a reply; a turn whose prompt gave it
     spends it, whatever woke that turn (a message turn too). `waits`
     lists it as its own kind (`named`: name, due, note), so a turn can
     see the chain is alive. `# Your wake-up` says "your `rhythm` wake:
     do its beat and set the next one".
   - **Several wakes in one `wake.md`**, separated by a line `---`, so the
     brief turn can set the next `rhythm` wake and a wake on a question it
     posted. `turn.collected`'s `wake` is a list when there are several
     (one stays a dict; readers take both). Any bad section: none set, the
     error says which.
   One `rhythm` wake per project room. The lead and their zone come from
   the room's line in the private spec (already where a person's zone
   goes). Any turn whose prompt gave it the `rhythm` wake (a message turn
   too) does the beat, then sets the next rhythm wake with a note naming
   the beat. The delay is computed by a command (python `zoneinfo` in the
   lead's zone, skipping weekends, so Friday 17:30 to Monday 06:30 and
   DST come out right), never by mental arithmetic. The sweep, and any
   turn that sees in `waits` no `rhythm` wake pending in a rhythm room,
   sets it again, so a failed or forgetful beat does not end the chain:
   - **Morning brief**, ~06:30 the lead's time on working days: done since
     yesterday, today's plan, what is waiting on whom; give before asking;
     at most the one batch of held questions that now block work. Readable
     on a phone in 30 seconds. It never links or quotes the private notes;
     detail comes in its thread when asked. Monday's adds the week ahead; the first
     working day of a month adds the monthly review.
   - **End-of-day sweep**, ~17:30: every promise and loop gets a next step
     or a date (facts superseded), the notes rewritten; Friday's adds the
     money and pipeline review to the notes. Posts nothing unless a slip
     lands on someone ("No surprises").
5. **Docs:** `docs/harnesses.md` (wake.md row), `skills/sdlc/converse.md`
   (wake paragraph), product-sheet `SKILL.md` (`notes`).

## Out of scope
No question cadence, no approval step, no scheduler or routine, nothing
client-visible, no renderer in the kernel, no client names in this repo.

## Tests
- `tests/test_wake.py`: a named wake survives a later no-post wake and a
  reply in the chat; a same-name wake replaces it; a woken turn spends it;
  two sections in one file both pend; a bad section sets none and errors;
  a one-wake file still writes a dict (old rows read); a named wake and
  a no-post wake pend together (different keys, both reported); a
  same-name wake in a later section of one file replaces the earlier; a
  message turn after it is due spends it and its report names the
  `rhythm` wake and says to do the beat; `record.waits` lists it as
  `named` with its due time.
- `tests/test_facts.py`: a dossier orders `trust`, `question` after
  `decision`; a person's own answer still carries only WHO kinds.
- `tests/test_product_sheet.py`: `notes` creates with the project mark
  and Tom's share when none exists, replaces in place when one does,
  never touches the Sheet's folder (gws stubbed).
- Wording tests: ops.md holds the notes, trust, held-questions and rhythm
  rules; persona lists `trust`.

## Rollout
Merge, every Mac updated. A task on the client's Mac adds the lead and
zone to the room's line in the private spec; the client's ops session is
steered to write the notes, share the link with Tom, and set its first
`rhythm` wake. **Done** when Tom or the lead has used it over a week:
briefs unprompted on working days, every loop with a next step, fewer
questions a day than the 3–4 Dec baseline and none repeated, a trusted
kind of decision not asked again, Tom opened the notes.
