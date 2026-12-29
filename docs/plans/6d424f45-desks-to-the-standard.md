# Tom's Desk and a client's board moved to the desk standard

Tom, #valor-product, 2026-12-29 07:21 UTC: "looks good enough to build and
try. plan to improve as feedback comes in", approving `docs/desk-standard.md`
and the move its report's §5 described; this is that move, cuts named below.

## Build (code)

1. **Items replaces "At Tom's laptop"** (`core/desk.py`). `asks` yields A–R
   rows; `reconcile_laptop` becomes `reconcile_items`, reading `A1:AC` by
   header. A live ask's row is the latest with Key `<key>` or `<key>#n`:
   unanswered (S, V, R blank) → A–R rewritten in place only when a cell
   other than Updated (C) differs, C then today; answered (S or V) → never
   rewritten, and a `<key>#n+1` row added only when the ask's since differs
   from that row's Q to the minute. New rows take the first blank row in the
   1000-row grid (never INSERT_ROWS). Gone and unanswered → R =
   `<date>: settled elsewhere`; gone and answered → kept. No row blanked,
   moved or reused; `PLACED` and its helpers go. Nothing written when
   nothing differs.
2. **Fields and ratings.** `WORDING` returns type (Approve, Choose, Do,
   Input), title, question, context, options, proposed, then, command,
   urgent, important. **An Approve card's Options hold the recommended
   action as its own button** ("Grant both read grants | Not yet"), Proposed
   that text, so the answer carries it. Unworded: Approve with
   `<recommendation> | Not yet`, else Do with `Done | Not yet`. A note's
   `Urgent:`/`Important:` win; `Priority:` 1 → Yes/Yes, 2 → No/Yes,
   3 → No/No. `Hold:` → FYI "On hold: …". N `Thread: <link>`, P command, Q
   `YYYY-MM-DD HH:MM:SS`. No option a bare date or number.
3. **One answer record**, `desk.answer(row)`: key = A with `#n` stripped,
   needed = I, since = Q, text = `Approved: <S>` (Approve/Do, S not Not yet,
   Other or Dismiss), `<S>` (Choose, Input), `Not yet.`, T (Other),
   `Dismissed.`, `Handed to <V>`, then `Note: <T>` if any. Reconcile takes
   rows with Status Answered, Handed or Dismissed, R blank, ask live or X
   within 3 days; per base key the row with the latest Q wins (earlier ones
   went out on earlier runs). So `deliver`, `_decided`, `_post_waits` and
   `asks` see base keys only.
4. **Slack** (`desk_answer`, `bridges/slack/cards.py`): cards from Items
   (card types, Status Open, not tax), by project, then Label (Z) rank,
   Order, Q. Choices: approve → S = Proposed; no → `Not yet`; note →
   `Other` + T; **later → nothing on S–Y** (hidden for the day, as now). S,
   W `Tom`, X now, Y `Slack` written by Key under `TAB` at `_pass_on`,
   after the 10 s undo, then the record built by `desk.answer` from that
   row; the remote-Mac `desk answered` path the same. `face` = Question +
   Proposed. Other callers: `routines/watch/runner.py`, `core/__main__.py`.
   Person desks keep 6 columns, Priority from the label.
5. **Docs.** `docs/desk-standard.md`: the exception reads "a Record, and a
   card answered in a Slack DM (Y `Slack`), have S–Y written by Valor"; one
   line: feedback from anyone using a desk is a row on Valor's backlog
   Sheet, standard and prompt change in one commit, each canvas takes it by
   the fix-up prompt. toms-desk SKILL.md to Items; its `canvas-prompt.txt`
   goes.

## Cutover

**Tom's Desk:** Items made before rollout (header, Z1–AC1, validation, 1000
rows); roll out; first run appends; each undelivered Decision on the old
tab copied to its row (S `Other`, T, W Tom, X, Y Desk); Gemini canvas
(`{{NAME}}` Tom), renamed Desk; old canvas "Old desk", old tab
"At Tom's laptop (old)". Report: the old canvas no longer takes answers.

**Client board.** `google-sign-in --what gws` for Valor's account there
failed on 2026-12-29: "No OAuth client configured" (an admin step). But
valor@yuda.me has edit access to it (checked: `canEdit` true), so the rows
move by the Sheets API; Gemini runs in that Workspace account's browser.
Drive copy first. Items from Decisions: Row ID→Key, Code→Card, Updated→C,
Order, Type, Title, Question, Options, Proposed, Then as named; Context +
Picture + Task detail→Context; Links + Task link→Links; Answer, Note,
Done, Answered by, Answered at → S, T, U, W, X; Ask instead→Hand to;
Answer source→Answered where; Priority, Section→Urgent/Important rated by
Valor for open items; Note prompt, Task handled, Status, Open tasks dropped
(formulas). Canvas built, old one renamed, Decisions untouched. **Last
pass** after the canvas is live: any Decisions answer newer than its Items
row copied over; the report names that time as when the old canvas stops
counting. Nothing sent.

## Cuts from §5

Macs steps stay their own tab (read on the go, Tom 2026-12-14). Person desks
stay read-only. No code reads the client board: its rows are not `asks`
rows, nothing waits on them in the ledger; joining them is its own item.

## Tests

Reconcile: append in the grid; update by Key after a sort or an insert
above; C unchanged when nothing else is; S–Y never written; answered, same
since → no row, no rewrite, one delivery; later since → `#2`; `#2` on a q:
wait answers the task; `#2` on a post wait reaches its session; base and
`#2` both answered → the `#2`; gone → R or kept; Hold → FYI. Ratings: four
quadrants, Priority 1/2/3, note lines win. Answers: each Status's words;
Approve on q: passes the recommended action; closed, old, Undo-cleared not.
Slack: approve/no/note write S–Y; later writes none, delivers nothing; undo
in 10 s leaves S blank; Slack then reconcile → one delivery; two projects,
four labels, tax skipped. The seven ccf4e86d tests (project grouping,
heading kept, empty fields, canvas order, wording stands alone, note
worded, held question) moved to the new columns.

## Rollout and done

Merge; four Macs updated, every kernel job's launchctl environment reloaded
(as 6bd0fe4ce7b6, ccf4e86db126); heads confirmed; one run writes Items.
Done when Tom has answered a card on the new canvas.
