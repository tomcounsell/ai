# At your computer: no phone cards for desk items that need the computer

Tom, Telegram DM 2026-12-30 (messages 12381, 12390, and his 👍 on the proposal): items
that need him at his computer stop popping up on his phone; Yudame Tools shows them in
its menu bar with a count, so they are there when he sits down. Nothing observes or
detects him: the app only reads a list.

## How an item is known to need the computer (one rule, `core/desk.py`)

- **An Items row needs the computer when its Copy cell is set** (not blank after strip):
  `desk.at_computer(item)`. `card` fills Copy from the ask's `Command` (a note's
  `Command:` line, else the wording's `command`). Copy gets one meaning: the command he
  runs at a computer. `docs/desk-standard.md`'s Copy row ("a command, an address") is
  changed to say so, and that a set Copy means the item waits at the computer, with no
  phone card.
- **Every open row of the At Valor's Macs tab** needs the computer by definition. It
  already has no Slack card (cards come from Items only); it joins the list.
- **The reading of "the canvas"** (named in the delivery): nothing on a row says "canvas
  only", and every card is answerable on the canvas, so the canvas is not the marker. An
  item moves off the phone by its command: the toms-desk skill says to write `Command:`
  for any part done at a computer (sign in, pay, a settings change: the step itself as
  the command), and `WORDING`'s `command` field gets the same sentence ("what he does at
  a computer, ready to copy or follow; empty when a phone will do"). A Do card with no
  command (e.g. "pay the invoice" worded without one) still reaches his phone. Changing
  `WORDING` changes its digest, so every item is worded once more on the next run (one
  run's light-seat calls).

## What changes

1. `core/desk_answer.py` `_open`: a row `desk.at_computer` is never offered: no Slack
   card, no "Later" re-offer, no next card after a tap. It stays on the Items tab and the
   canvas.
2. `bridges/slack/cards.py`: a posted card is judged by its item's **current** Items row
   (the stored `desk.card` item is the posting snapshot, and `reconcile_items` rewrites
   Copy by Key). `tick` and `_start_over` read every Items row once
   (`desk.read_items`, the same read `open_items` makes; `open_items` takes the rows so
   the Sheet is read once per tick). A card whose key's current row is open and
   `at_computer` is marked `AT_COMPUTER`: "This one needs your computer: it waits in
   Yudame Tools' menu bar and on your desk Sheet." Gone, answered or closed still says
   "No longer waiting on you."
3. **The list**, a tab "At your computer" on Tom's Desk Sheet, rewritten by the main
   Mac's watch right after `reconcile_items` (`desk_answer.publish_computer`), only when
   it differs; the tab is added on first write if missing. Header: Key, Title, Project,
   Where, Link, Since. Rows: each Items row that is a card (Type in `CARDS`), open (not
   answered, not closed, not tax-hidden) and `at_computer`, Title its Title, Where "Your
   computer", Link the first http link in Links, else the Sheet; then each open Macs
   row, Title "On <Mac>: <Why>", Where the Mac, Link its Context when http, else the
   Sheet. **Since is a day, `YYYY-MM-DD`, for both** (Asked since's first 10 characters;
   Added as is); rows sort by Since, then Key. Held (FYI) rows are not on it.
4. **Links are given as the Sheet holds them**: a Slack link may be the bare
   `https://slack.com/archives/<C>/p<ts>` form, which opens a browser (Tom, 2026-12-29);
   the watch has no Slack wire to resolve it. The contract says so, and the app task
   opens such a link as `slack://` (its channel and ts, with the team the app's own
   Slack sign-in knows), else as given.
5. **App task**: the builder starts it with `valor-record act start --project
   yudame-tools`, the tab's layout as the contract: a menu-bar count (hidden at 0), each
   title opening its Link (point 4), the Sheet id set once in settings, read with
   `values.get` only, refreshed on a timer; nothing about the user read or sent. **Its
   first step is to verify** that the app's Google sign-in has a Sheets read scope and
   that Tom's account can read the Desk Sheet (it is shared with him as an editor); a
   missing scope is added there, before the menu. Its tests are that task's.
6. Docs: the toms-desk skill, `docs/desk-standard.md` (Copy's meaning, the new tab),
   desk.py's docstring.

## Out of scope

Presence detection of any kind. A Telegram card path. A new note label. Changing what
the canvas shows. The weekly restart event's list. `desk add`/`done` refreshing the list
at once: it follows within one watch run (30 min). This adds no governance: no check,
gate or guard; it changes which cards are posted.

## Tests

`tests/test_desk_answer.py`: a Copy item is not in `open_items`, a plain one is;
whitespace-only Copy counts as none; "Later" on a plain card re-offers next day, a Copy
item is never offered; a card posted with an empty Copy whose **current row** gained one
is marked `AT_COMPUTER` (stored item unchanged), one whose row went or was answered
says "No longer waiting on you."; restart marks likewise. `publish_computer`: open Copy
cards and open Macs rows listed with their links (thread, Context, Sheet fallback);
answered, closed, held, tax, plain and done Macs rows not; **an Items row asked
2026-12-28T09:00 and a Macs row added 2026-12-27 and one added 2026-12-29 interleave by
day**; an unchanged list writes nothing; a missing tab is added; no person's desk Sheet
is touched. `tests/test_desk.py`: `WORDING` holds the command sentence; the standard's
Copy row says a command and the computer. Watch runner: the main Mac publishes, another
Mac does not. Full suite under 5 minutes.
