# Tom's Desk and a client's board moved to the desk standard

Tom, #valor-product, 2026-12-29 07:21 UTC: "looks good enough to build and
try. plan to improve as feedback comes in from anyone using this", approving
`docs/desk-standard.md` and the move its report's §5 described. This is that
move, with two cuts (below) named to Tom in the delivery.

## Build (code)

1. **Items replaces "At Tom's laptop"** (`core/desk.py`). `asks` yields A–R
   rows; `reconcile_laptop` becomes `reconcile_items`, reading `A1:AC` by
   header. Per live ask, its row is the latest with Key `<key>` or `<key>#n`:
   - unanswered (S and V blank, R blank): A–R rewritten in place, only when
     a cell other than Updated (C) differs; C then set to today;
   - answered (S or V filled): never rewritten. If the ask's Asked since
     differs from that row's Q to the minute (a later wait, today's rule),
     a new row `<key>#n+1` is added; else nothing.
   New asks go into the first blank row inside the 1000-row grid (a values
   update to that row, never INSERT_ROWS). A gone ask's unanswered row gets
   R = `<date>: settled elsewhere`; an answered one stays as the record. No
   row is blanked, moved or reused, so `PLACED`, `_placed`, `save_placed`,
   `read_placed` go. Nothing written when nothing differs.
2. **Ratings and fields.** `WORDING` returns type (Approve, Choose, Do,
   Input), title, question, context, options (Choose; no bare date or
   number), proposed (word for word a button), then, command, urgent,
   important. A note's `Urgent:`/`Important:` lines win; an old `Priority:`
   maps 1 → Yes/Yes, 2 → No/Yes, 3 → No/No. Unworded: Type Approve, Proposed
   "Approve". `Hold:` → Type FYI, Title "On hold: …". N = `Thread: <link>`;
   P = command; Q keeps `YYYY-MM-DD HH:MM:SS`.
3. **One answer record.** `desk.answer(row)` builds the decided entry from
   the row alone: needed = Question (I), since = Q, text = words from S/T/V
   (`Approved: <Proposed>` when S = Proposed on Approve, `Not yet.`,
   T for Other, `Dismissed.`, `Handed to <V>`, note appended). Every path
   uses it: the reconcile (rows with Status Answered, Handed or Dismissed, R
   blank, ask live or X within 3 days), Slack (`desk_answer` writes S/T, W
   "Tom", X now, Y "Slack" by Key under `TAB`, then builds from that row),
   and the remote-Mac `desk answered` path; `_write`'s check is on Q. So a
   Slack answer read back by the reconcile has the same digest and text.
   Slack cards read Items (card types, Status Open, not tax): project
   grouping, then Label (Z) rank, Order, Asked since.
4. **Callers:** `core/desk_answer.py`, `bridges/slack/cards.py` (item
   fields), `routines/watch/runner.py`, `core/__main__.py` (`desk rows`).
   (`core/health.py` uses only `desk_answer.last_up`; checked.) Person desks
   keep 6 columns, Priority from the label.
5. **Skill and docs.** toms-desk SKILL.md to Items and the new note lines;
   canvas from `docs/desk-standard-prompt.txt` (its `canvas-prompt.txt`
   goes). One line in `docs/desk-standard.md`: feedback from anyone using a
   desk is a row on Valor's backlog Sheet; standard and prompt change in one
   commit, and each canvas takes it by the fix-up prompt.

## Cutover (Sheets, in this order)

Tom's Desk: (1) make Items (header, Z1–AC1, validation, 1000 rows) before
rollout; (2) roll out, the first run appends the live asks; (3) each filled
Decision on the old tab not in `DECIDED` copied to its Items row as S
("Other") and T, W Tom, X its time, Y Desk; (4) Gemini canvas (`{{NAME}}`
Tom), renamed Desk; old canvas "Old desk" and old tab "At Tom's laptop
(old)", kept. The report says the old canvas no longer takes answers.
Client board (Valor's account in that Workspace): Drive copy first; Items
per §5 with every row and answer in S–Y; rate open items; canvas; old
canvas renamed; Decisions untouched; nothing sent.

## Cuts from §5, and why

- Macs steps stay their own tab, not Do cards: Tom reads them on the go at
  the Macs (2026-12-14); a card in his laptop walk would bury them.
- Person desks stay read-only, 6 columns: no person has a canvas yet.
- No code reads the client board: its account has no command-line sign-in
  (2026-12-28); its answers don't yet reach waiting work. Next step named.

## Tests

Reconcile: append inside the grid; update by Key after a sort or an insert
above; C unchanged when nothing else is; S–Y never written; answered with
ask live and same since → no new row, no rewrite, one delivery; later since
→ `#2`; gone unanswered → R, gone answered → kept; Hold → FYI. Ratings:
four quadrants from the call and Priority 1/2/3; note lines win. Answers:
each Status delivered with its words; closed, old, Undo-cleared not; Slack
answer then reconcile → one delivery. Slack: two projects, four labels, tax
skipped. ccf4e86d tests moved to the new columns:
`test_open_items_come_one_project_at_a_time_the_most_urgent_projects_first`,
`test_a_card_names_its_project_once_at_the_start_of_its_run_and_keeps_it_when_redrawn`,
`test_an_empty_field_leaves_its_line_out_and_a_recommendation_of_none_stays`,
`test_the_canvas_takes_one_project_at_a_time_and_hides_an_empty_recommendation`,
`test_the_wording_asks_for_a_card_that_stands_alone_and_an_empty_recommendation_when_none`,
`test_a_session_note_is_worded_its_command_kept_and_its_row_kept_whatever_the_wording_says`,
`test_a_held_question_is_worded_and_stays_on_the_desk_whatever_the_wording_says`.

## Rollout and done

Merge; on each of the four Macs update and reload every kernel job's
launchctl environment (as 6bd0fe4ce7b6, ccf4e86db126); confirm heads and one
run writing Items. Done when Tom has answered a card on the new canvas.
