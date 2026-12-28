# One desk standard: a client's decision board and Tom's Desk as one thing

Tom, #valor-product thread 1798468649.882099, 2026-12-28: combine a client
executive's Decision Board (data tab + Gemini canvas) and Tom's Desk into one
standard for every desk sheet, starting from the board's canvas, and write the
Gemini prompt that rebuilds it; test it on two blank copies. Copies only: the
board is in use, and Tom's Desk and the toms-desk skill stay as they are until
Tom approves the standard. Client names stay out of the repo and the prompt.
A standard and a prompt; no check, gate or hook, so no grant.

## What was found (2026-12-28, read from a working copy)

- The board: tab "Decisions", 28 columns (Updated, Row ID, Code, Section,
  Order, Type, Title, Question, Context, Picture, Options, Proposed, Then,
  Links, Note prompt, Task detail, Task link | Answer, Note, Done, Ask
  instead, Priority, Answered by, Answered at | Task handled, Status, Answer
  source, Open tasks). Canvas writes only R–X and AA (`safeUpdate` skips
  B–Q); Open tasks is a formula. Types in use: Choose, Approve, Do, Task,
  Record (decided elsewhere), FYI. Lists every Now card at once; Dismiss is
  an option written to Answer; answers stay "in place" 30 min, then move to
  a Decided log.
- **Board defects to fix in the standard, not copy:** its canvas reads a
  fixed `Decisions!A1:AB40`, and the tab has 50 rows, so rows 41+ never show
  (Tom's Desk hit the same bug on 12-18); its trash icon deletes the row,
  against "old rows stay as the record"; the answerer's name is hard-coded.
- Tom's Desk: canvas "Desk" over "At Tom's laptop" (rows rebuilt by the
  watch, matched by Key, Decision column never written by Valor) and "At
  Valor's Macs"; one card at a time, filters, decisions delivered to the
  waiting task by `core/desk.py`.

## What is built

1. **The standard**, `docs/desk-standard.md` (≤ 2 pages): one data tab
   **"Items"**, an append-only running list (a closed row stays as the
   record; Valor never deletes or reorders rows, only appends and updates
   its own cells by Key); one canvas tab **"Desk"**.
   - Valor's columns A–Q (Key, Card, Updated, Section, Order, Type, Title,
     Question, Context, Options, Proposed, Then, Links, Project, Waiting
     since, Asked where, Closed); the person's columns R–W (Answer, Note,
     Done, Hand to, Answered by, Answered at); X Answered where (canvas
     writes "Desk"); Y Status and Z Open tasks are formulas. The canvas
     writes only R–X. Valor writes only A–Q, except on a **Record** (a
     decision made elsewhere, which the canvas never answers): there Valor
     writes R Answer, S Note, V Answered by, W Answered at and X Answered
     where (the channel, e.g. "Slack DM"), so who, when and where hold for
     every answer.
   - **Y and Z are one `ARRAYFORMULA` each in the header row** (Y1, Z1),
     over whole columns, so an appended row gets its Status and Open tasks
     with no per-row formula.
   - Sections Now / Coming next / Bench / FYI; types Approve, Choose, Do,
     Input, Record (decided elsewhere: shown in the log, nothing to answer),
     FYI, Task (under its Card; the card stays "Waiting on tasks" until each
     is Done or dismissed). Dismiss on every card and task, never delete.
   - On / off rules: what puts an item on a desk (a wait or held question
     naming that person, or "put it on my desk"), at most 5 open cards in
     Now (a default, listed in the report as a decision Tom may change) (the rest wait in Coming next), what takes it off (answered with
     tasks closed, dismissed, or Valor closes it as settled elsewhere).
   - One person or a team's leads: one Sheet per person, each with only
     their own rows; the canvas's name is the one per-person value.
2. **The canvas layout**, from the board: its header, counts, card anatomy
   (question, context box, options as one-tap buttons with Proposed tagged,
   Then line, link chips, note), colours and empty states; changed to show
   **one Now card at a time** (top first, "1 of N", Next/Previous) with
   Project and Type filters, Coming next & Bench collapsed, Decided log, FYI.
3. **The Gemini prompt**, `docs/desk-standard-prompt.txt`: exact tab and
   column names, allowed values, order, Tailwind colours, labels, empty
   states and the cell each control writes, open-ended range; every write
   finds its row by Key **at the moment of writing** (from the data as it is
   then, never a row index kept from load); `{{NAME}}` (and
   `{{TITLE}}`) the only blanks. With a ten-line checklist and a fix-up
   prompt.
4. **Two blank test Sheets** under valor@yuda.me, shared with tom@yuda.me:
   Items headers, validation and formulas set by gws, the same made-up rows
   in each (no client content), prompt pasted in each through Valor's
   browser; each result scored against the checklist; fix-up prompt run
   where it differs; screenshots and differences recorded.
5. **The report** (`.valor/done.md`): the five parts Tom asked for, with
   which account holds each Sheet (the board's working copy is under
   Valor's account in the client's Workspace, named only in the report);
   test copies under valor@yuda.me. Part 5 lists the `core/desk.py` and skill changes the move
   would need (append-only Items in place of the rebuilt laptop tab; Macs
   steps as Do cards with Where), as follow-up, not built here.

## Out of scope

Changing the client's board, Tom's Desk, `core/desk.py` or the toms-desk
skill (after Tom approves, as its own task); any message to the client;
setting up a Cloud OAuth client in the client's organisation.

## Tests

On each test Sheet, made-up rows covering: a Choose, Approve, Do with two
tasks (one done, one dismissed → card closes; one open → "Waiting on tasks"),
Input with a note, a Record answered in Slack, an FYI, a dismissed card,
Coming next and Bench rows, two projects (the filter), and a row appended
after the build at row 60 (the open range shows it, and its Status and Open
tasks fill from the header formulas). **Rows move under an open canvas:**
with the canvas open, sort Items by Title and insert a row above the top
card's row, then answer that card without reloading; R–X land on that Key's
row and no other row changes. The Record row shows who, when and where from
R/V/W/X written by Valor. A–Q cells unchanged after every canvas action;
Undo clears R–X; empty desk shows its empty state. Both Sheets scored against the
checklist and against each other.
