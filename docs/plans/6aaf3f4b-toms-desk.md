# Tom's Desk: the board named, a card canvas, a skill and a phrase

Task 6aaf3f4b. Tom, #valor-product, 2026-12-18 07:49-07:57 UTC: a canvas tab on
the Sheet, built with the Gemini side panel, one card at a time, top priority
first, filterable, everything needed to decide or act on the card; a name and a
skill; a phrase any thread uses to send an item there; the canvas method in the
Sheets skill for every project. Name "Tom's Desk", phrase "put it on my desk"
(Valor proposed, Tom 👍).

## What Google offers (read 2026-12-18)

Google calls it a **Sheets canvas**: "Create canvas" in the Ask Gemini side
panel (also Insert > Create a canvas). It "lives as a tab", is "a read-write
interface for your spreadsheet data", and edits in it "instantly update your
source sheet" (support.google.com/docs/answer/17035851; workspaceupdates
2026-08). So it is what Tom describes. Limits: none on mobile, edit access to
write, no API or Apps Script to make or regenerate one: only the Gemini UI.
Observed today: Valor's own account has Insert > Create a canvas on this
Sheet. Google does not say whether a button on a card can set one named cell.
Editing a card's field writes that field's cell, so the design needs nothing
more than that.

## What is built

1. **Rename.** The Sheet's title becomes "Tom's Desk" (Sheets API
   `batchUpdate` title, done once by the build). `core/todo.py` becomes
   `core/desk.py`, and `python -m core todo add|done` becomes
   `python -m core desk add|done`.
   - In the same commit as the CLI: `persona/conduct.md`'s command line,
     docs (`machine.md`, `routines.md`, `data.md`, routines README), the
     watch runner, `health.py`, `gws.py`, settings comments and tests.
   - Only the board is renamed. The local `todo` lists in `core/checks.py`
     and `core/rollout.py` stay as they are.
   - The tabs keep their names and purposes.
2. **Two new laptop columns.** The header becomes Needed, Context,
   Recommendation, Command, Project, Waiting since, Answer here, Key,
   Priority, Decision (the two new columns after Key, so the writer before
   this change, which writes A to H, leaves them alone). **Priority** is 1 now, 2 soon or 3 whenever. It comes from
   the note's `Priority:` line, else from the wording call (`WORDING` returns
   `priority`), else it is 2. **Decision** is the cell Tom writes on the card.
   - **The writer never moves a live row and never writes Decision.**
     `reconcile_laptop` updates a row in place, matched by Key, in columns A
     to I only. A new row goes into the first blank row, else at the end,
     written whole with an empty Decision, so a gone ask's Decision never
     stands under the next one's key. A gone row's cells, its Decision
     included, are cleared in place. Nothing is compacted (blank rows read
     as nothing), so no live row ever moves. A row Tom added by hand with a
     Decision is returned once and blanked in the same run. The canvas hides blank rows and
     does the sorting (Priority, then Waiting since), not the sheet.
   - So a card edit, whether the canvas binds it by position or by Key, lands
     on the row it was made on. A Decision typed between the reconcile's read
     and its write is not overwritten, because column J is never written.
   - The one full write, with header and all columns, is the first one onto a
     tab with the old header. Its Decision column does not exist yet.
3. **A decision reaches its task.** `reconcile_laptop` returns the filled
   Decisions by Key. The runner writes them to
   `<asks_dir>/desk/decisions.json`. That is a subfolder, so `load()`, which
   reads `<asks_dir>/*.json`, never takes it for a Mac (tested).
   - **Delivery comes first.** In `_laptop`, the order is
     `desk.deliver(conn, decisions)` for this Mac's keys, then
     `desk.asks()`, then `save`, then on the main Mac `reconcile_laptop` and
     the decisions file. So an answered ask drops in the same run.
   - **A question row** (`<Mac>:q:<task>:<question>`) gets
     `session.answer(task, text, by="tom", via="Tom's Desk",
     question_id=...)`. A `LookupError` (already answered, or it now asks
     another question) is dropped. The answer ends the wait, so the row goes.
   - **Each post wait names its session.** `record.waits` adds `session`,
     the chat session's task id, to each post wait (tested).
   - **A post row** (`<Mac>:post:<chat>:<thread ts or post>`) stands for
     every post wait in that thread. `deliver` re-runs `record.waits` for this
     Mac's specs and matches the waits whose computed key (the same function
     `asks()` uses, split out as `desk.key(w)`) is the row's key.
     - Each distinct session among them gets one `notices.request` (kind
       `desk`, the session as reporter, text "Tom decided on Tom's Desk:
       <text>" with the row's Needed line), its about key
       `desk:<row key>:<digest of text>`. So a session hears it once, and
       never twice.
     - A wake is not spent by a report. So `asks()` drops a post wait set at
       or before a `desk` report on its row key. The whole row clears, with
       every wake it stands for. A nudge set after the decision is a new ask
       and shows again.
   - **A Decision that can't be placed is never lost.** Three cases go to
     the session of the chat it came from (the question's reporting
     session, the post's chat), else the operator chat's session (`intake.operator_session`) as one
     `notices.request`, kind `desk`, with the row's Needed line and the
     text, its about key `desk:<row key>:<digest>`, so it is reported once:
     - a question that is already answered or replaced (`LookupError`);
     - a post row with no matching wait left (aged out, or its session
       stopped);
     - a hand row with no Mac in its key, which the main Mac reports.
     That session reads it and acts. The row then clears as its ask does; a
     hand row is cleared by `desk done`.
   - **Timing.** A row of the main Mac is delivered and drops in one run.
     Another Mac reads `decisions.json` on its next run after the sync, and
     its row leaves on the main Mac's run after that: up to about an hour.
     The canvas hides a decided row at once, so Tom sees no wait. The skill
     says so.
   - **On the Macs tab**, acting means setting Status to `done` on the card,
     as `desk done` and Tom already do.
4. **The canvas tab.** The build makes it in Valor's browser (valor@yuda.me)
   with the Gemini side panel, over both tabs. The prompt is kept word for word
   in the skill, so the canvas can be regenerated. It shows one card: the
   first open item for the chosen filter. Filters are project, and laptop
   versus Valor's Macs. A laptop card shows Needed, Context, Recommendation,
   Command (copyable), Project, Waiting since, an "Answer here" link, and an
   editable Decision field; rows with a Decision are hidden. A Macs card shows
   Mac, Step, Command, Why and Context, with a Done control. Tom is shared as
   editor already.
5. **Skill `skills/valor/skills/toms-desk/SKILL.md`.** What Tom's Desk is,
   adding an item (a wait on Tom set from the thread, with the note in the
   row's format: first line, `Recommend:`, `Command:`, `Priority:`; a physical
   step is `desk add`), what a good card holds (enough to decide without
   opening the thread, no bare ids, a recommendation), reading answers (the
   `desk` report and the answered question), and regenerating the canvas.
   - **It stays until answered.** A post row shows for `board.STALE_DAYS`
     after its wake was set. So while the item is open, the session that put
     it there sets its wake again before then, as `converse.md` already says
     for open waits, and the card never drops off unanswered.
   - **The canvas prompt** says to find a card's row by Key before writing
     its Decision. The trial checks what an edit is bound to on the real
     canvas, and the skill states the result.
6. **The phrase.** One paragraph in `skills/sdlc/converse.md`, the text every
   chat session in every project gets: "put it on my desk" from Tom means put
   the item under discussion on Tom's Desk now, per the skill, and say it is
   there. That replaces the "At my laptop" sentence.
7. **product-sheet skill.** A "Canvas tab" section: every project or client
   Sheet with more data than a person reads in the tabs gets a canvas tab,
   made with "Create canvas" in the Gemini side panel as the friendly UI over
   the data tabs. Keep its prompt in the Sheet's companion Doc so it can be
   regenerated. It is read-write, needs edit access, is not on mobile, and has
   no API.

Out of scope: an Apps Script or AppSheet UI, a canvas on mobile, any new check
or gate (none is added), and changing the Macs tab's reconcile.

## Tests (tests/test_desk.py, renamed from test_todo.py)

- **Writing the tab:**
  - `reconcile_laptop` never writes column J.
  - A live row keeps its sheet row when a row above it goes; the gone row is
    blanked in place.
  - A new row is appended.
  - A new ask in a gone decided row's slot is written with an empty Decision; a decided hand row is returned once and blanked; no live row moves.
  - The return value is exactly the filled Decisions, by Key.
- **Priority:**
  - A `Priority:` line is read, and so is the wording call's priority.
  - A missing priority is 2.
- **Unplaced decisions:** a Decision on a row with no matching wait, on an
  answered question, and on a hand row each make one report to the operator
  session, never two.
- **Each post wait names its session:** `record.waits` gives `session`.
- **The decisions file:** `load()` ignores `desk/decisions.json`.
- **Delivering a question row:**
  - It answers that task's question with `via="Tom's Desk"`.
  - An answered or changed question raises nothing.
  - Keys from another Mac, and blank Decisions, are ignored.
- **Delivering a post row:**
  - Two post waits in one thread, from two sessions, with one Decision: each
    session gets one `desk` report.
  - Run twice, there are still two reports, never two to one session.
  - The next `asks()` has no row for that thread.
  - A wake set after the report shows again.
- **The runner:** delivery runs before `asks()` in `_laptop`. On the main
  Mac, its own answered row is gone in the same run.
- **The CLI:** `desk add` and `desk done` keep the old behaviour; the
  existing todo tests move over.
- **The phrase:** `test_kernel` asserts the converse text names it.

## Rollout and done

Merge, then `/update` on the four Macs, then the title rename and canvas built
in the browser. One real card is acted on end to end by Valor (a hand row,
then cleared). Done when Tom opens Tom's Desk at his laptop and acts on a
card, recorded with the date.

Stakes: a Decision lost or misdelivered leaves Tom's answer unheard or
answers the wrong question. That is fixable, but it erodes his trust in the
board.

## As built (2026-12-18)

- The Sheet was already titled "Tom's Desk" and its laptop tab renamed
  "At Tom's laptop" by Tom; main followed (9a4a06006). This branch keeps
  both names.
- The canvas tab "Desk" was made in Valor's browser with the Gemini side
  panel from `skills/valor/skills/toms-desk/canvas-prompt.txt`. Its first
  version read a fixed range, so a row added below was not shown. A second
  prompt made the range open-ended, and that is folded into the kept
  prompt. A decision typed on a test card wrote its own row's Decision cell.
