# Tom's Desk: cards that stand alone, grouped by project, no filler lines

Tom, #valor-product, 2026-12-29 05:56 UTC (voice note): walking his desk
in the Slack DM cards, items cite labels he cannot open ("P ninety seven"),
jump project to project at random, and print "None given" when there is no
recommendation. "Anything that's not absolutely critically useful to answer
the question should be removed."

Observed 2026-12-29 (Tom's DM and the laptop tab, 8 live rows): cards with
"Valor recommends: None given" (two held-question rows), bare "P-027",
"P-091", "P-215", "(Q1)/(Q2)"; an "Answer here" cell holding a whole room
description; DM order hopping across four projects, by priority then age.

What drives the walk-through: `bridges/slack/cards.py` posts one card at a
time from `desk_answer.open_items` (`_open` sorts by priority, then age);
the canvas follows `skills/valor/skills/toms-desk/canvas-prompt.txt`. Both
read the laptop tab, which `core/desk.py` `asks` writes.

## Build

1. **Every row is worded** (`core/desk.py` `asks`). Today a session note
   with `Recommend:` and context lines, and every held-question fact, skip
   the wording call and are shown raw: that is where the bare labels come
   from. Every Tom row now goes through `WORDING` (cached by digest, as
   now). The note's `Recommend:` and `Command:` lines go to the call as
   the stated recommendation and command: the call rewords the
   recommendation to the same meaning in Tom's terms (an id only beside its
   words), since it is what Approve passes on (`desk_answer.words`); the
   command is kept exactly. The text adds when and where it was raised.
   The `if not (recommend and rest)` test (desk.py:486) goes: every Tom
   wait is worded. Held-question facts get a wording text (project, claim,
   since, where) and a digest, cached in `words` like waits. Person desks
   (`person` set) stay on the unworded `_lines` path: out of scope.
   - **A held question stays.** A fact row is kept whatever the call's
     `ask` says, as a task question in Tom's own chat is now: Tom owes it
     until its fact is superseded.
   - **When the call fails**, the row is today's `_lines` row (first line,
     the rest as context, the note's own Recommend), not one sentence.
2. **`WORDING` rewritten**: needed is one line; context two or three short
   sentences in Tom's terms saying what is being decided and why, no bare
   id, number or letter for something he cannot see (name it in words; an
   id only beside its words); when it rests on something the text does not
   explain, the context names the event that raised it (who, when, where)
   so the thread link carries the rest. recommendation `""` when the text
   gives none (a "Default:" counts as one). Changing the prompt changes
   every digest, so every live row is worded again on its next watch run.
3. **No filler**: `_row` writes `""`, not "None given"; `cards.blocks`
   leaves out the "Valor recommends" line, the context and the link when
   empty; `desk_answer.words` drops the "None given" case. `blocks` shows
   the whole Context (every line, up to 600 characters), not its first
   line cut to 300, so the why and what-if-nothing reach the DM card. "None" or "0"
   written as a recommendation stays.
4. **`_where`** for a room: the chat's link (`record.link`), else the room
   description's first phrase, never the whole description.
5. **Grouped by project**: `desk_answer._open` orders projects by their
   most urgent item (priority, then oldest), all of one project's items
   together, priority then age within. A Slack card opens with the
   project's name as a heading line when it differs from the project of
   the latest `desk.card` event, open or closed (a new `desk_answer.last`
   query; `card(conn)` returns only an open one, and the previous card is
   closed by the time `_show` runs). No earlier card: a heading. The
   heading is stored in the `desk.card` event (`carded`, a `heading`
   field) and passed to `blocks`, so every redraw through `_mark` (an
   answer, Undo, `Changed`) keeps it.
6. **Guidance**: the toms-desk skill's card and held-question sections,
   `skills/sdlc/converse.md`'s wake-note paragraph and the canvas prompt
   say 1-5 in their words. The canvas prompt groups cards by project under
   one heading, and with Recommendation empty shows no "Valor recommends"
   box and no "Go with the recommendation" button (other empty fields
   hidden too). The canvas is regenerated in Valor's browser.
7. **Live cards**: after rollout, read the 8 rows once the watch has
   re-worded them; any still failing gets its source note or fact claim
   rewritten from the item's record (thread, backlog row, ledger), then
   counted. Items Tom answered today leave on their own.
   - Rewording changes `face()` of the open Slack card. A tap on it then
     raises `Changed`, and `_answer` redraws that card with the new words
     and its buttons (cards.py:244). Confirm in the DM after rollout that
     the open card shows the new wording, not a stuck card.

Merge; `core update --wait` in each kernel job's launchctl environment on
the four Macs (the Cowboy via ssh localhost with PATH=/opt/homebrew/bin);
confirm heads.

## Tests (tests/test_desk.py, tests/test_desk_answer.py, slack cards)

- A session note with `Recommend:` and context is worded; its command is
  kept exactly, and its recommendation goes to the call (a `Recommend:`
  line with a bare id reaches the call and the row holds the call's words).
- A held-question fact row is worded, and kept when the call says `ask`
  false.
- The wording call fails: a note with `Recommend:` and context lines is
  today's `_lines` row, context included.
- No recommendation: the row's cell is empty, the card has no
  "Valor recommends" line, Approve's words are "Approved."; a
  recommendation of "None" is shown as "None".
- Empty context and a non-link "Answer here" leave no line on the card.
- `_where` gives a link or a short name, never a long room description.
- Open items come project by project (A's 2 and 3 before B's 1 when A
  holds the only 1), priority then age within; a held item still drops out.
- The heading shows on the first card of a project's run only, including
  when the previous card (same or other project) is already closed.
- A card whose Context has two lines shows both.
- A redrawn card (after an answer, and on `Changed`) keeps its heading.
- A person's desk row is not worded.
- A canvas prompt hides the recommendation box and its button when empty.
- The prompt states the stand-alone, no-bare-id and empty-recommendation
  rules (documented wording).
- Existing tests expecting "None given" or "No recommendation was given"
  are updated.

## Out of scope

Person desks' layout (one client each already); the Macs tab; any new
check or filter for ids (the wording does it, no validator); PDFs made
per card (a link to the thread or an existing PDF is enough).

Public repo: tests use made-up projects and people; no client names.
