# At your computer: no phone cards for desk items that need the computer

Tom, Telegram DM 2026-12-30 (messages 12381, 12390, and his 👍 on the proposal): items
that need him at his computer stop popping up on his phone; Yudame Tools shows them in
its menu bar with a count, so they are there when he sits down. Nothing observes or
detects him: the app only reads a list.

## How an item is known to need the computer (one rule, `core/desk.py`)

- **An Items row needs the computer when its Copy cell is set** (`card` fills it from the
  ask's `Command`: a note's `Command:` line or the wording's command). That is the one
  signal desk.py already carries for "run this at a Mac". `desk.at_computer(item)`.
- **Every open row of the At Valor's Macs tab** needs the computer by definition. It
  already has no Slack card (cards come from Items only); it joins the list.
- "The canvas" in the request: the canvas is where every Items card is answered at a
  computer, and nothing on a row says "canvas only". An item whose part is on the canvas
  or elsewhere at a computer is written with a `Command:` (or Copy) line, which the
  toms-desk skill now says. No second marker.

## What changes

1. `core/desk_answer.py` `_open`: a row `desk.at_computer` is never offered, so it gets no
   Slack card, no "Later" re-offer and no next-card after a tap. It stays on the Items
   tab and the canvas as now.
2. `bridges/slack/cards.py`: a card already posted whose item now needs the computer is
   marked "This one needs your computer: it waits in Yudame Tools' menu bar and on your
   desk Sheet." (`AT_COMPUTER`), not "No longer waiting on you." (decided from the
   card's stored item, in `tick` and in `_start_over`).
3. **The list**, a tab "At your computer" on Tom's Desk Sheet, rewritten by the main
   Mac's watch after `reconcile_items` (`desk_answer.publish_computer`), only when it
   differs; the tab is added on first write if missing. Header: Key, Title, Project,
   Where, Link, Since. Rows: each Items row that is a card (Type in `CARDS`), open (not
   answered, not closed, not tax-hidden) and `at_computer`, Title its Title, Where "Your
   computer", Link the thread from Links, else the Sheet; then each open Macs row, Title
   "On <Mac>: <Why>", Where the Mac, Link its Context when a link, else the Sheet.
   Oldest first. Held (FYI) rows are not on it. Yudame Tools reads it with the user's
   own Google sign-in (it already holds the Sheets scope), read-only.
4. **App task**: the builder starts it with `valor-record act start --project
   yudame-tools`, naming this tab's layout as the contract: a menu-bar item with the
   count (hidden at 0), each title opening its Link, the Sheet set once in the app's
   settings, read with `values.get` only, refreshed on a timer; nothing about the user
   is read or sent. Its tests are that task's.
5. Docs: the toms-desk skill (a `Command:` item has no phone card; where it shows),
   `docs/desk-standard.md` (the new tab), desk.py's docstring.

## Out of scope

Presence detection of any kind. A Telegram card path. A new note label. Changing what
the canvas shows. The weekly restart event's list (it is the slot Tom is at the Macs).
`desk add`/`done` refreshing the list at once: it follows within one watch run (30 min).
This adds no governance: no check, gate or guard; it changes which cards are posted.

## Tests

`tests/test_desk_answer.py`: a Copy item is not in `open_items` while a plain one is;
whitespace-only Copy counts as none; "Later" on a plain card still re-offers next day
and a Copy item is never offered; a posted card whose item gained a Copy is marked with
`AT_COMPUTER`, one that went away still says "No longer waiting on you."; restart marks
likewise. `publish_computer`: open Copy cards and open Macs rows are listed with their
links (thread, Context, Sheet fallback); answered, closed, held, tax, plain, and done
Macs rows are not; an unchanged list writes nothing; a missing tab is added; another
person's desk Sheet is never touched. Watch runner test: the main Mac publishes, another
Mac does not. Full suite stays under 5 minutes.
