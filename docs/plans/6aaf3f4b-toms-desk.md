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
   `python -m core desk add|done`. Persona (`conduct.md` "At Valor's Macs"
   bullet), docs (`machine.md`, `routines.md`, `data.md`, routines README),
   tests and settings comments are renamed with it. The tabs keep their names
   and purposes.
2. **Two new laptop columns.** `Priority` (1 now, 2 soon, 3 whenever) and
   `Decision`, which Tom writes on the card. The wording call (`WORDING`) also
   returns `priority`. A session's own row takes a `Priority:` line. If neither
   gives one, the row is 2. Rows are ordered by priority, then oldest first.
   `reconcile_laptop` carries a row's Decision over when it rewrites the row,
   so the 30-minute rewrite never wipes what Tom wrote.
3. **A decision reaches its task.** On the main Mac, `reconcile_laptop` writes
   every filled Decision, by its row's key, to `<asks_dir>/decisions.json` (the
   synced folder). Each Mac's watch then delivers its own keys:
   - A question row (`q:<task>:<question>`) gets `session.answer(task, text,
     by="tom", via="Tom's Desk", question_id=...)`. `LookupError` (already
     answered, or another question now) is dropped.
   - A post row goes to the session waiting on that post, as `notices.request`
     with kind `desk` and text "Tom decided on Tom's Desk: <text>". The about
     key is the row key plus a digest of the text, so it is delivered once. The
     session takes it like any reply from Tom: it acts, and its wake is spent.

   The ask is then gone from `record.waits`, so the row is deleted at the next
   reconcile. On the Macs tab, acting means setting Status to `done` on the
   card, which is what `todo done` and Tom already do.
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
6. **The phrase.** One paragraph in `skills/sdlc/converse.md`, the text every
   chat session in every project gets: "put it on my desk" from Tom means put
   the item under discussion on Tom's Desk now, per the skill, and say it is
   there. That replaces the "At my laptop" sentence.
7. **product-sheet skill.** A "Canvas tab" section: every project or client
   Sheet with more data than a person reads in the tabs gets a canvas tab,
   made with "Create canvas" in the Gemini side panel as the friendly UI over
   the data tabs. Keep its prompt in the Sheet's notes so it can be
   regenerated. It is read-write, needs edit access, is not on mobile, and has
   no API.

Out of scope: an Apps Script or AppSheet UI, a canvas on mobile, any new check
or gate (none is added), and changing the Macs tab's reconcile.

## Tests (tests/test_desk.py, renamed from test_todo.py)

- A Decision survives `reconcile_laptop` rewriting its row, and goes when the
  ask goes.
- Order: priority, then oldest. A missing priority defaults to 2. A
  `Priority:` line, and the wording call's priority, are both read.
- `decisions.json` holds exactly the filled Decisions, by key.
- Delivery on a question row answers that task's question with
  `via="Tom's Desk"`. An already answered question or a changed one raises
  nothing.
- Delivery on a post row writes one `desk` report to the waiting session. Run
  twice, it still writes one. Another Mac's keys are ignored, and so is a
  blank Decision.
- The CLI's `desk add` and `desk done` keep the old behaviour. The existing
  todo tests move over.
- `test_kernel` asserts the converse text names the phrase.

## Rollout and done

Merge, then `/update` on the four Macs, then the title rename and canvas built
in the browser. One real card is acted on end to end by Valor (a hand row,
then cleared). Done when Tom opens Tom's Desk at his laptop and acts on a
card, recorded with the date.

Stakes: a Decision lost or misdelivered leaves Tom's answer unheard or
answers the wrong question. That is fixable, but it erodes his trust in the
board.
