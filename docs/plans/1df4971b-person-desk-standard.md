# Someone else's desk on the desk standard

Tom, 2026-12-30 (email): the person and he will "act directly on the cards
on the canvas, not email you back answers". Today a person's desk is a
6-column read-only "Desk" grid (`write_desk`, `PERSON_HEADER`) that the
watch rewrites whole, and nothing is read back from it, so an answer on a
card goes nowhere. Tom's Desk already has what is needed: the Items tab
(A to AC), `reconcile_items` writing A to R by Key, and `deliver`. This
change gives a person's desk the same tab and the same two functions. It
adds no second mechanism and no guard.

## Build (code, `core/desk.py`)

1. **One reconcile, any Sheet.** `read_items` and `reconcile_items` take
   `sheet` (default `SHEET`). Tom's Desk is unchanged.
2. **An Items tab when missing.** `items_tab(sheet, google)` adds an
   "Items" tab when the Sheet has none: the `ITEMS_HEADER` row with the
   standard's Z1 to AC1 formulas (`USER_ENTERED`), validation (D and E
   Yes/No, G from its list, U a checkbox), row 1 frozen, 1000 rows. It
   follows the same pattern as `desk_answer.publish_computer`'s tab.
3. **`keep` per desk:** `asks(person=…)` → `items_tab` →
   `reconcile_items({machine: rows}, g, sheet)` →
   `deliver(conn, decided, set(), False, by=<name>)`. The reconcile writes
   only A to R, so S to Y are never touched. An answered row is never
   rewritten, and a hand-typed row (a Key that is no Mac's) is neither
   rewritten nor delivered.
4. **`deliver(…, by="Tom")`.** `by` names who decided: "On "…", Ben
   decided: …". For a `fact:` row when `by` is not Tom, the question fact
   is superseded by a `decision` fact about that person, whose source is
   the row's link (`…/edit#gid=<tab>&range=A<row>`, carried in the
   decided record as `link`). The supersede happens only while that fact
   is still live, so a later pass or a re-read adds nothing. The fact's
   `desk` report then goes to the project's product room session, as a
   From Tom's Desk report does. Post rows go to the sessions waiting in
   their thread, as they do now. Tom's path is unchanged: his session
   supersedes his held questions.
5. **A person's card.** A row with no type is an **Input** card. A note's
   or claim's `Type:` and `Options:` lines set it otherwise; both are
   added to `LABELS`, so they never show in Context. An Input card's
   Recommendation goes, word for word, into its Context as a
   "Recommendation: …" paragraph. Today `card` drops it, which Tom's
   Input cards suffer too.
6. **`open_desk`** makes the Sheet with Items as its first tab. It shares
   it with the person as `writer`, with no Drive email, and fills it by the
   reconcile. Building the canvas stays a step in the browser (the
   skill's steps).
7. **Removed:** `write_desk`, `PERSON_TAB`, `PERSON_HEADER`, `SHOWN`, and
   `WIDTHS` with its formatting. Items is the data tab and the canvas is
   the view.
8. **Docs:**
   - `docs/desk-standard.md`: a person's desk is this standard, and its
     **rows come only from the record** (a wait or `question` fact with a
     `Desk:` line). A row typed onto Items is never Valor's.
   - The `desk.py` module docstring, the person-desk section of the
     `toms-desk` skill (making a desk, the canvas, how answers come back),
     and `docs/machine.md`'s desk paragraph.

## Migrating the live desk (build stage, by hand)

The client's details are in the Valor folder (`projects/<client>/`).

1. Make a Drive copy of the Sheet first.
2. Add the Items tab with `items_tab`.
3. Seed rows from the session's `desk rows --json` file when it exists:
   `card()` rows under their real keys. Otherwise seed the 4 current rows
   under keys `check:1` to `check:4`.
4. Make the person a writer (`permissions.update`, which sends no email).
5. In valor@yuda.me's browser: Insert > Create a canvas with
   `desk-standard-prompt.txt` (`{{NAME}}` the person's first name). Then
   rename the tabs: the old canvas to "Cards (old)", the old grid to
   "Desk (old)", and the new canvas to "Desk".
6. Check the canvas against the standard's checklist, items 1 to 10, with
   a screenshot. Tap a choice on one row, check that S, W, X and Y are
   set on that row only, then Undo. Send the fix-up prompt if any item
   fails.
7. Blank A to Y of any `check:` rows, so the watch's first pass after the
   merge fills that space with the real rows.

From step 5 until this Mac rolls forward, the old `keep` fails on this
Sheet. It is the watch's last step, after its own work (seen by the
session, accepted).

## Out of scope

- The Slack card path for a person.
- An At your computer tab for a person.
- Restoring the 8 rows written by hand (task 5619e324f421 does it as facts).
- Moving any other person's desk.
- Formatting the Items tab.

## Tests (`tests/test_desk.py`)

- `keep` on a Sheet with no Items tab adds the tab with its header,
  formulas and validation, and writes A to R by Key.
- After S, T, W, X and Y are set on a row, a pass whose row text changed
  leaves them as they were. An answered row is not rewritten.
- Read-back: an answered `fact:` row supersedes the question with a
  `decision` fact citing the row link, and sends a desk report naming the
  person to the product room session. A second pass makes no second
  supersede and no second report. A fact that is already superseded is
  not touched.
- A post row's answer reaches the session waiting in its thread, naming
  the person.
- The words for Dismiss, Other plus a note, and Hand to.
- Another client's desk and Tom's Desk get none of the person's answers.
  Tom's reports still say "Tom decided".
- A hand-typed row is not rewritten and not delivered.
- An untyped row is an Input card with its Recommendation in Context.
  `Type:` and `Options:` lines are honoured and hidden.
- `open_desk` shares the new Sheet as writer, sends no email, and makes
  Items its first tab.
- The existing desk and desk_answer tests still pass, with the tests that
  covered `write_desk` moved to Items.
