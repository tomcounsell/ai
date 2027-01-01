---
name: toms-desk
description: Put an item on Tom's Desk, Tom's decision and action board (a Google Sheet with a card canvas), say what a good card holds, read the decision he writes on a card, and regenerate the canvas; and keep a desk sheet for anyone else Valor works with, of what waits on them. Use when Tom says "put it on my desk", when something waits on Tom's (or someone's) decision or action, when the chat should say "I have N things to run by you", or when a report "From Tom's Desk" arrives.
---

# Tom's Desk

Tom's Desk is one Google Sheet, owned by valor@yuda.me and shared with Tom
as an editor (`SHEET` in `core/desk.py`). Tom opens it at his laptop. It
follows the desk standard (`docs/desk-standard.md`, Tom 2026-12-29), with
these tabs:

- **Desk**, the canvas: one card at a time, one project at a time, each
  card labelled Do now, Delegate, Schedule or Drop. Tom answers with one
  tap, Other with a note, Dismiss, or "Not me, ask…".
- **Items**: everything waiting on his decision, approval or reply, from
  every project on every Mac, and the record of what he answered. The
  watch routine writes it every 30 minutes from each session's waits, by
  Key, in columns A to R only; Tom's answer is in S to Y. No row is ever
  deleted or moved.
- **At Valor's Macs**: steps that need Tom at one of the Macs (a sudo line,
  a privacy grant, a login).
- **At your computer**: what waits on him at a computer (cards with a
  command, and the open Macs steps), rewritten by the watch. Yudame Tools'
  menu-bar icon counts it, and a click opens the canvas, which shows it
  first, read-only, then the cards with a command, then the rest.

## Putting an item on the desk

When Tom says "put it on my desk", or something waits on him:

1. **Post the ask to Tom in the thread.** It has to stand alone. Say what
   he must decide or do, why now, what happens if he does nothing, and your
   recommendation. If the thread already holds that post, use it.
2. **Set a wake on that post in `wake.md`.** Its note is his card:
   - First line: what Tom must decide or do and what it holds up, starting
     with a verb, in plain words.
   - Then the context Tom needs to decide without opening the thread: two
     or three short sentences, one per line, on what is being decided and
     why now, then what doing nothing costs.
   - `Recommend: <your recommendation>`. Always give one, in words he can
     say yes to.
   - `Alternative: <the other answer>`, worded the same way, when there is
     one (Tom, 2027-01-01: "This cannot be left ambiguous for future
     cards"). The two are the card's first two buttons, each its own words:
     "Accept the risk, no guard" and "Build the guard", never a bare
     Approve or No. With no `Alternative:` the second button is "Not yet".
   - Every line in Tom's terms. No bare id, number or letter for something
     he cannot see (a backlog row like "P-097", "Q1", "item 4", "option b",
     a task id): name the thing in words, and keep an id only beside its
     words ("the weekly goal count (P-062)"), or leave it out.
   - Where two or three sentences cannot carry it, link what does: a short
     PDF, or the thread or message that explains it. Or name the event that
     raised it, who, when and where ("raised by the product room on 17
     Dec"), so it jogs his memory.
   - `Command: <the exact command>`, when his part is done at a computer:
     the command to run, else the page to sign in or pay on, or the
     settings path. An item with one gets no card on his phone: it waits
     on his desk Sheet, on its "At your computer" tab, which Yudame Tools'
     menu bar reads (Tom, 2026-12-30). Leave it out when a phone will do.
   - The ratings, which set the card's label (Do now, Delegate, Schedule,
     Drop). The watch rates every card itself; a line overrides it:
     `Urgent: yes` when work or a person is stopped on his answer now, or
     it is due within a working day; `Important: no` when it is routine,
     easy to undo, and your default would do. (An old `Priority: 1`, `2`
     or `3` still reads as Do now, Schedule, Drop.)
   - `File: <a file or a link>`, when a PDF, diagram or video helps him
     decide. Tom is trying three ways of showing one (Tom's Desk,
     2026-12-31: "try all and I'll tell you after using which is best"),
     so use each where it fits while he compares; what the line names
     sets what his Slack card does:
     - a file (PDF, video, anything): it is posted into the card's own
       thread, where Slack previews or plays it, and the card says "1 file
       in the thread";
     - a PNG, JPG or GIF: the same, and the image also shows on the card,
       above the buttons;
     - a link: an "Open the file" link beside "Open the thread". For a
       file he might edit, upload it to Valor's Drive with `gws drive`,
       share it with Tom with no notification email, and give its link.

     The cards come from one Mac, so put a file in the shared Valor folder
     (`~/Desktop/Valor/...`; a path with no folder in front is taken from
     there), never in a task workspace or `$TMPDIR`, which that Mac cannot
     see. Until the folder has synced, the card says the file is not on
     that Mac yet and adds it within about 5 minutes of its arrival.
   - `Hold: <why>`, when he has put it on hold. It stays on the Sheet as
     an FYI line and gets no card. Every tax item has `Hold: tax`.
   - The note names Tom. A post wait in a team room shows on the desk only
     when its note does.
3. **Say it is on his desk**, in one line in the thread.

A step that needs Tom physically at a Mac goes on the Macs tab instead:
`cd ~/src/ai && .venv/bin/python -m core desk add --mac MAC --step STEP
--why WHY --link URL`. Mark it with `desk done KEY` once it is done.

## What a good card holds

Tom decides from the card alone, often between cards from other projects
(Tom, 2026-12-29: "You're almost asking me to hallucinate details"). A
good card has:

- The decision or action, in one line.
- The case for it in two or three short sentences: what is being decided,
  why now, what doing nothing costs.
- One decision per card, so one tap answers one thing. Your
  recommendation, worded as the button he taps ("Grant both read
  grants"), and the alternative, worded as the other button ("Grant the
  start read only"), so each button says what it does and one tap is a
  complete answer, and it covers only what the
  card says: a tap on a grant approves the grant, not a build the context
  describes. When the work needs a go to build, the card asks for that
  go in its own words. A Drop card proposes Dismiss.
- The command, ready to copy, when there is one.
- The link to the thread (or a short PDF), for anything more, or the event
  that raised it.

No bare id, number or letter that points at something Tom cannot open.
No filler: a field with nothing in it is left out, never "None given" or
"none". "None" or "0" stays only when it is the actual recommendation.

The watch words every item on his tab this way, whatever the note says,
keeping your `Command:` as written; write the note well anyway, since it
is what the wording reads.

## Walking Tom through his desk

The cards in his Slack DM and the canvas take one project at a time: all
of one project's items, its name once as a heading, before the next (in
Slack, a divider and a grey line before it, such as "Alpha done · next:
Beta, 3 waiting · 7 left in all"; Tom, 2026-12-31); the
project whose own first card ranks highest first, and within each by
label (Do now, Delegate, Schedule, Drop), then Order, then oldest. A
walk-through in any session (going through his items one by one, in a
chat or a call) does the same:

- Read the Items tab's card rows (Approve, Choose, Do, Input) with no
  Answer, Hand to or Closed.
- Name each project once, when its first item comes up.
- Give each item as its card: what is decided and why, then your
  recommendation. Leave out any line that is empty.
- Never cite a label he cannot open; say what it is.

## Keeping it there until it is answered

A card stays while its wake is pending: until Tom answers, on the card or
in the thread, or the nightly review closes it as settled or hands it on.
Keep the wake set while the item is open, and drop it once it is settled.

## Reading his answer

- **An answer on a card** reaches you as a report "From Tom's Desk:" with
  the pair, verbatim (Tom, 2026-12-30: "the exact words in and out of the
  human that decided at the time"): "Shown to Tom (<where>, <when>):",
  the card's words as he read them (its question, context and "Valor
  recommends: ..."), then what he gave: `Tom chose the button "<label>".`
  (the button's own words: your recommendation, the alternative, "Not yet",
  an option, Dismiss), or "Tom wrote:" and his words (Other,
  "Not mine: ask <name>."), and any note as "Tom also wrote:". The record
  of his decision is that pair and nothing else; the task's answer and
  any decision fact hold it as is. Treat it as his reply in the thread:
  act on it as far as its words go, say in the thread what you did, and
  set that wake no more. Its last line, "Its record, for --from or
  --answer: report:<key>", is what you start, steer or record a decision
  from, so the work carries his words verbatim.
- **The gap is not approved.** When the work you would start from it
  needs more than the card's words cover (a build, when the card granted
  a permission; the rest of a proposal the context only described), name
  the gap, do not start that work, and ask again: a new card, or a plain
  question in the thread, with an `Again: <the gap> | <link to the
  earlier ask>` line in its wake note. The card then opens with "Asked
  again: <the gap> (earlier: <link>)", so each re-ask and the one before
  it are on the desk to see.
  - If the report says the ask was already gone, the item was settled or
    dropped before his decision arrived. Act on it if it still applies,
    else tell Tom where it went.
- **A task's question** answered on a card is recorded as Tom's answer
  "via Tom's Desk". The task carries on like any other answer.
- **From his phone.** Tom also answers with one tap on a card in his Slack
  DM: the card's own worded buttons (your recommendation, then the
  alternative or "Not yet"; a Choose card's options; Dismiss on a Drop
  card), then "Answer in words", or Later, which hides it for the day.
  That reaches you about 10 seconds later, whichever Mac you are on, as the
  pair: the card's words with its buttons, and `Tom chose the button
  "<its words>"` (or his words), with a line naming any field the card
  cut short. A card posted before the buttons were worded still works: its
  Approve is recorded as the recommendation it sat under, its No as "Not
  yet".
  The Items row is written as the canvas would write it.
- **Timing on the canvas.** On the main Mac, a card's answer is delivered on the next
  watch run, about 30 minutes. On another Mac it takes up to about an hour,
  while the decisions file syncs. The canvas hides an answered card at once.

## The canvas

Google calls it a Sheets canvas (Insert > Create a canvas, or "Create
canvas" in the Ask Gemini side panel). It is a tab of the Sheet that reads
and writes the data tabs: a card's edit writes its row's cell.

- It works at a computer only, not in the mobile Sheets app.
- Editing needs edit access.
- There is no API: make it or change it in Valor's own browser
  (valor@yuda.me), in the Gemini side panel.

**To regenerate it**, follow "Making a desk" in `docs/desk-standard.md`
with `docs/desk-standard-prompt.txt`, `{{NAME}}` Tom, its "TOM'S DESK
ONLY" section kept (only Tom's desk has it), and check it against
the standard's checklist. Every write the canvas makes finds its row by
Key, and the watch never writes S to Y, so an answer stays on its row.

## Someone else's desk

**The expectation for every desk** (Tom, 2026-12-30 10:57 UTC, of a
client person's desk: "that is the expectation for all stakeholder, desks
and canvases"): on the desk standard (Items A to AC, keyed rows, the watch
writing A to R only); a Gemini canvas from the prompt, checked against its
Checklist, named Desk and first, old tabs hidden, never deleted; each card
answered in place (type and Send; Other, Dismiss, Add a note, Not me), the
answer read back into the record and reported to the project's ops chat
naming them; the person an editor, shared with no Drive notification; a
card with no thread says "Answer on this card", never reply by email or
chat. **Never write rows onto a desk sheet by hand; add them to the
record**: eight rows typed onto a desk on 2026-12-30 were wiped by the
next 30-minute rewrite.

Anyone Valor works with can have a desk too (Tom, 2026-12-26): one Google
Sheet per person per client, of what waits on them, so a chat message to
them mentions only what is both urgent and important and the rest waits
there ("I have 8 things to run by you at some point; they're on your desk
sheet", with the link). It is the same mechanism as Tom's Items tab, built
from the same waits and held questions, on the same desk standard
(`docs/desk-standard.md`): an Items tab the watch reconciles by Key every
30 minutes, and a **Desk**, its Gemini canvas, always the first tab, where
they answer each card. Tom, #valor-dev, 2026-12-30: the canvas first on
"everyone's by default when you set up and adjust people's desk sheets",
named better than "Cards". The watch keeps it so on every pass: it names
the canvas (whatever Gemini called it) Desk, a grid tab already called
Desk becoming "Desk (old)", moves it first and hides each `(old)` tab,
so leave that to it. It
never holds another client's rows. Its rows come only from the record:
a row typed onto the Sheet (by them, Tom, or another Claude) is never
Valor's, so nothing is done with it; record the item instead.

- **An item goes on it only by a `Desk: <name>` line**, their name or an
  alias from their dossier, because they read it. On a post wait, it is a
  line of the wake note; on a held question, a line of the `question`
  fact's claim. Write the rest of that note or claim for them: first line
  what they must decide or do, then the context, `Recommend:`,
  `Alternative:` and `Urgent:`/`Important:` as for Tom's card, with no
  internal names or private notes. With both `Recommend:` and
  `Alternative:` the card's buttons are those two; else it is Input (they
  type the answer; your `Recommend:` shows in its context) unless you add
  `Type: Approve`, `Choose` or `Do`, with `Options: A | B` for Choose.
  A held question with no `Desk:` line stays private.
- **One item, one row.** When you ask a held question in the chat and set
  a wake on that post, add `Fact: <the fact's name>` to the wake note, so
  the post's row stands for the fact. The same works for Tom's held
  questions, which are on his Items tab without a `Desk:` line.
- **Their answer** reaches you as a report "From Tom's Desk:" with the
  pair, "Shown to <Name> (<Name>'s desk, ...)" and what they gave (as for
  Tom's, above, and covering only its words), to the
  session waiting in a post's thread, or for a held question to the
  project's product room session. A choice, their words, Other with a note,
  or Dismiss on a held question is already in the record: the report's
  "Recorded as decision fact <n>, superseding question <m>" line says so.
  Act on the decision and do not supersede the question again. "Not yet."
  or "Not mine: ask <name>." leaves the question live: ask it again later
  by superseding it with a new date (a fresh card), or put it to the person
  named. Not yet and Dismiss have no button on an Input card; they come
  only when typed.
- **Answered drops off.** A post's row goes with its wake; a question's
  once its fact is superseded by the `decision` fact.
- **Send it only once its canvas matches.** No desk Sheet, and no link
  to one, goes to anyone until you have built its Desk canvas with Gemini
  (`docs/desk-standard.md`, Making a desk) and checked it is a close
  enough match to the ideal canvas (its Checklist). Tom, #valor-dev,
  2026-12-29 16:32 UTC: "you shouldn't send any desk sheets to anyone
  unless you've built the canvas using Gemini for it and checked its a
  close enough match to our ideal canvas".
- **See it before sharing:** `valor-record desk rows NAME` prints what it
  shows now across your project's client, writing nothing. NAME is any
  whole part of their name or an alias (a first name will do), as
  `valor-record person` finds them; one that fits several people lists
  them, so name one.
- **Open it:** `valor-record desk open NAME --folder FOLDER --email EMAIL [--answer TEXT]`
  (their email from their dossier) makes "<Name>'s desk" in FOLDER (the client's
  product folder, next to its backlog Sheet: the `product-sheet` skill) as
  the project's Google account with its Items tab, shares it with them as
  a writer (the canvas writes need it; Drive sends no email), and
  records it, printing its link; then build its canvas (`docs/desk-standard.md`,
  Making a desk, steps 2 to 4) before anyone sees it; run again, it returns the same Sheet,
  shared with `--email` if that address has no access yet (a commenter is
  made a writer; a writer keeps its role). Open the first desk for
  a client's person only once Tom has seen what one looks like.
- **How they answer:** on the card. A row's Links shows its thread, else
  their `--answer` text, else "Answer on this card", the expectation; set
  `--answer` only when Tom asks for another route.
  It is a `desk-answer` fact about them in each of the client's projects,
  and the watch keeps it on every rewrite. Run `desk open --answer` again
  on a live desk to change it; the folder is then unused.

## A client's board

A desk-standard Sheet a client's person answers on its own canvas (an
executive's decision board) that the client made and keeps, not a desk
Valor makes and fills from the record as above.

- **Read and write it as the project's Google account**, the `gws` a
  project turn has, on the client's Mac; never as valor@yuda.me. The
  account needs edit access to the Sheet: share it from an account that
  has it, with no notification email.
- **Record it** as a `board` fact about the person in the client's
  project (`valor-record fact add SHEET_ID --about NAME --kind board --since
  TIME --source LINK`, TIME when answers start counting). The watch then passes each
  answer given on a card since then, once, to the product room's session
  as a `desk` report, writing nothing to the board. Act on it there; never
  give the Sheet a `desk` fact (its canvas tab is also named Desk).
