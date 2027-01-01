# Desk card buttons say what they do (task 264a2e4b)

**Case.** Tom, #valor-dev, 2027-01-01 09:26 UTC (1798795582.331109): a Slack desk card
recommending "Accept the risk, no guard" had buttons Approve / No / Later / Answer in
words; "Approve" meant *do not* build the guard, the opposite of how it reads. "This
cannot be left ambiguous for future cards."

**Where the words come from today (observed in the code).** The wake note's `Recommend:`
line, or the wording call's `recommendation` (`core/desk.py` `_lines`, `WORDING`, `_row`),
becomes the row's Recommendation; `_buttons` turns an Approve row into Options
`<recommendation> | Not yet` with Proposed the recommendation. The canvas already shows
those Options as its buttons (`canvas_shown`, `docs/desk-standard-prompt.txt`), so its
buttons are worded already. Only the Slack card ignores them: `bridges/slack/cards.py`
`BUTTONS` is a fixed Approve / No, and `desk_answer.pair` / `desk.given` record "Approve" /
"No". There is no place for a card writer to state the alternative.

## What is built

1. **The alternative is the writer's to state.** A wake note (and a held question's
   claim) takes an `Alternative: <the other answer, worded as a button>` line, read by
   `_lines` beside `Recommend:` and kept as written, like `Command:`. The wording call's
   JSON gains `alternative`: the alternative as the text states it, worded as a button,
   `""` when the text states none; it never invents one. On an Approve row with both,
   Options become `<recommendation> | <alternative>` (in `_row`, so Tom's and a person's
   desk get the same; `_typed` keeps them unless the note has its own `Options:` lines).
   A `|` in the alternative becomes `/`, as `_buttons` already does for the recommendation.
2. **No stated alternative reads "Not yet"**: the second button stays "Not yet", which
   beside a first button that *is* the recommendation can only mean "not that, for now".
   An Approve row with no recommendation at all has nothing to approve, so `_buttons`
   makes it an Input card (answered in words), never a bare "Approve".
3. **The Slack card's buttons are the card's own buttons**: one per Options value (the
   list the canvas draws, one helper shared with `canvas_shown`), in order; then the
   Proposed as its own button when it is not among them (a Drop card's "Dismiss", so
   the card never recommends what it cannot take); then Later and Answer in words. An
   Input card shows only those last two. Each worded button has its own action id,
   `desk:pick:<n>` (Slack refuses two equal ids in one block); the handler routes every
   `pick:` id to one path. A label over Slack's 75 characters is cut with "…".
4. **A tap records the button's words verbatim.** The button's value carries its index
   and a short digest of its words, never the words (the value is capped at 2000
   characters). `record_desk_answer` takes choice `pick` with that index: it finds the
   words in the row's buttons as drawn now, and raises `Changed` (card redrawn, nothing
   recorded) when the index is gone or the digest differs. It writes the words as the row's
   Answer, and `pair` records them as what Tom gave. "The same answer again" compares the
   choice *and* the Answer it writes, so tapping the recommendation, then the alternative
   inside the undo window, replaces the first. `given` returns a Slack row's Answer as
   written, so the record built from the Sheet matches the tap's. `answer_words` says
   "Approved: X" only when X is the Proposed; the alternative reaches the waiting work as
   its own words.
5. **Cards already out keep working.** The old `desk:approve` / `desk:no` ids are still
   handled, writing the row as today (the Proposed, "Not yet"). Their pair records what the
   row got (the Proposed's words, "Not yet"), the same as the Sheet-built record: that card's
   shown words say "Valor recommends: X", so the Approve under it was a tap for X. `face` is
   unchanged, so an open card is not refused on rollout; it is redrawn with worded buttons
   on its next redraw.
6. **The toms-desk skill** card section asks for `Alternative:` beside `Recommend:`, says
   both are the buttons Tom taps, how a card with no alternative reads, and what a tap
   reaches the session as. `docs/bridges/slack.md` and `docs/desk-standard.md` follow.
   The canvas prompt is unchanged: its buttons are already the Options; its bare
   "Approve" default now never fires for an Approve row (item 2).

## Out of scope

Canvas regeneration; new columns; other front ends; a check of any kind.

## Tests (documented behaviour)

- A card whose note has `Recommend: Accept the risk, no guard` and `Alternative: Build
  the guard` renders exactly those two as its first buttons, then Later, Answer in words.
- A tap on each records its words verbatim (ledger `gave`, row Answer, `given` from the
  Sheet), and `answer_words` gives "Approved: Accept the risk, no guard" / "Build the guard".
- The recommendation tapped, then the alternative within the undo window: the second is
  recorded and replaces the first.
- No alternative: the recommendation and "Not yet"; "Not yet" records "Not yet".
- Choose card with three options: three buttons with distinct action ids, each recording
  its own words.
- Drop card: a "Dismiss" button beside the Options; tapping it records "Dismiss".
- Input card, and Approve with no recommendation: only Later and Answer in words.
- The wording call's `alternative` fills Options; a note's own `Alternative:` wins; a
  note's `Options:` lines win over both on a person's desk; a `|` in it becomes `/`.
- A pick whose index or digest no longer matches the row raises `Changed`, nothing recorded.
- A 1,500-character recommendation: the card's button values stay small and the tap
  records the whole words; its label is cut at 75 on the card.
- A legacy `desk:approve` / `desk:no` tap still writes the row as today, and its pair's
  gave equals the Sheet-built record's.
- Existing tests that assert Approve / No labels are updated.

## Rollout

Merge; each of the four Macs takes it through its own update job; confirm each Mac's
commit and that the card bridge restarted. Report for 1798795582.331109 with a rendered
card block.
