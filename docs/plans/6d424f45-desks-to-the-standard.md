# Tom's Desk and a client's board moved to the desk standard

Tom, #valor-product, 2026-12-29 07:21 UTC: "looks good enough to build and
try. plan to improve as feedback comes in from anyone using this", approving
`docs/desk-standard.md` and the move its report described (§5: the refresh
appends and updates by Key, answers read from S–Y, Priority becomes the two
ratings, every card has options and a proposal). This is that move.

## Build (code, in this repo)

1. **Items tab replaces "At Tom's laptop"** (`core/desk.py`). `asks` yields
   rows in the standard's A–R; `reconcile_laptop` becomes `reconcile_items`:
   a live ask's row is updated in place by Key (A–R only, never S–Y, never
   Z–AC), a new ask is appended, a gone ask's unanswered row gets R =
   `<date>: settled elsewhere`, an answered one is left as the record. No row
   is blanked, moved or reused, so `PLACED`, `_placed`, `save_placed` and
   `read_placed` go (a row number no longer stands for anything). A nudge on
   a Key whose row is already answered is a new row, Key `<key>#<n>`.
   Reads go to `A1:AC`, by header name.
2. **Ratings and card fields.** `WORDING` returns type (Approve, Choose, Do,
   Input), title, question, context, options (Choose; no bare date or
   number), proposed (word for word a button), then, command, urgent,
   important, in place of needed/recommendation/priority. A note's
   `Urgent:`/`Important:` lines win; an old note's `Priority:` maps 1 → Urgent
   Yes, 2 → No/Yes, 3 → No/No. Unworded fallback: Type Approve, Proposed
   "Approve", the recommendation as Context's last line. A `Hold:` row is Type
   FYI, Title "On hold: <title> (<why>)", so it is no card anywhere.
   Links N = `Thread: <Answer here>`; Copy P = command; Asked since Q keeps
   today's `YYYY-MM-DD HH:MM:SS` (the wait an answer is to).
3. **Answers.** Taken from S (with T, V): rows whose Status (AB) is
   Answered, Handed or Dismissed, R blank, and either the ask is live or X is
   within 3 days (`deliver` stays idempotent, so a Mac that missed a run
   still hears it). Words: `On "<Question>", Tom answered: <S>` plus note and
   hand-to. The Slack front end (`desk_answer`, `bridges/slack/cards.py`)
   reads Items (cards: card types, Status Open, not tax), keeps project
   grouping with order by Label rank then Order then Asked since (Z read
   from the sheet), and writes S (Approve → Proposed, No → "Not yet", note →
   "Other" + T), W "Tom", X now UTC, Y "Slack", under the `TAB` lock.
4. **Person desks** keep their 6 read-only columns, Priority derived from
   the label (Do now/Delegate 1, Schedule 2, Drop 3). At Valor's Macs is
   unchanged.
5. **Skill and docs.** toms-desk SKILL.md: Items tab, `Urgent:`/`Important:`
   note lines, canvas from `docs/desk-standard-prompt.txt` (its own
   `canvas-prompt.txt` goes). `docs/desk-standard.md` gets one line: feedback
   from anyone using a desk goes as a row on Valor's backlog Sheet; the
   standard and prompt change in one commit, and each desk's canvas takes the
   change by the fix-up prompt.

## Sheets (done by hand in the build, not in the repo)

- **Tom's Desk:** add Items (header, Z1–AC1 formulas, validation, 1000
  rows), seed the live laptop rows by Key with ratings from Priority; build
  the canvas with Gemini (valor@yuda.me's browser, `{{NAME}}` = Tom), rename
  it Desk; old canvas renamed "Old desk", the laptop tab left as written
  and renamed "At Tom's laptop (old)" after rollout.
- **The client board** (Valor's account in that Workspace; gws sign-in,
  else the browser): Drive copy as a backup first; add an Items tab mapped
  per the report's §5 (all rows, every answer in S–Y with who/when/where);
  rate open items; canvas by Gemini; old canvas renamed. Its Decisions tab
  is left untouched. Nothing sent to its owner.

## Out of scope

Macs items as Do cards; person desks on Items; any code reading the client
board; new checks or gates (none added).

## Tests (`tests/test_desk.py`, `tests/test_desk_answer.py`)

Reconcile: new ask appended; live row updated by Key after rows are sorted
or one inserted above it; S–Y never written; gone unanswered → R, gone
answered → kept; nudge after an answer → `#2` row; Hold → FYI. Ratings: each
of the four quadrants from the call and from Priority 1/2/3; a note's lines
beat the call. Answers: Answered/Handed/Dismissed delivered with their words;
closed and old (>3 days, ask gone) not; Undo-cleared S not. Slack: order
across two projects and four labels, tax skipped, each choice's S/W/X/Y.
Person desk Priority from label. Existing ccf4e86d tests (no bare ids, one
project at a time, no empty lines) stay green, updated to the new columns.

## Rollout and done

Merge; on each of the four Macs update and reload every kernel job's
launchctl environment (as 6bd0fe4ce7b6 and ccf4e86db126 did); confirm heads
and one watch run writing Items. Done when Tom has answered a card on the
new canvas.
