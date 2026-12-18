---
name: toms-desk
description: Put an item on Tom's Desk, Tom's decision and action board (a Google Sheet with a card canvas), say what a good card holds, read the decision he writes on a card, and regenerate the canvas. Use when Tom says "put it on my desk", when something waits on Tom's decision or action, or when a report "From Tom's Desk" arrives.
---

# Tom's Desk

Tom's Desk is one Google Sheet, owned by valor@yuda.me and shared with Tom
as an editor (`SHEET` in `core/desk.py`). Tom opens it at his laptop. It has
three tabs:

- **Desk**, the canvas: one card at a time, top priority first. Tom filters
  it by project and by where he is (laptop, or at Valor's Macs), and writes
  his decision on the card.
- **At Tom's laptop**: everything waiting on his decision, approval or
  reply, from every project on every Mac. The watch routine rebuilds it
  every 30 minutes from each session's waits. Nobody types rows here.
- **At Valor's Macs**: steps that need Tom at one of the Macs (a sudo line,
  a privacy grant, a login).

## Putting an item on the desk

When Tom says "put it on my desk", or something waits on him:

1. **Post the ask to Tom in the thread.** It has to stand alone. Say what
   he must decide or do, why now, what happens if he does nothing, and your
   recommendation. If the thread already holds that post, use it.
2. **Set a wake on that post in `wake.md`.** Its note is his card:
   - First line: what Tom must decide or do and what it holds up, starting
     with a verb, in plain words, with no ids.
   - Then the context Tom needs to decide without opening the thread, in
     one to three lines.
   - `Recommend: <your recommendation>`. Always give one.
   - `Command: <the exact command>`, when his part is running one.
   - `Priority: 1` (blocks work now, or is due within a day), `2` (soon) or
     `3` (whenever).
   - The note names Tom. A post wait in a team room shows on the desk only
     when its note does.
3. **Say it is on his desk**, in one line in the thread.

A step that needs Tom physically at a Mac goes on the Macs tab instead:
`cd ~/src/ai && .venv/bin/python -m core desk add --mac MAC --step STEP
--why WHY --link URL`. Mark it with `desk done KEY` once it is done.

## What a good card holds

Tom decides from the card alone. A good card has:

- The decision or action, in one line.
- The case for it: what it is, why now, what doing nothing costs.
- Your recommendation, so "go with the recommendation" is a complete
  answer.
- The command, ready to copy, when there is one.
- The link to the thread, for anything more.

Never put a bare task id, turn id or timestamp on the card.

## Keeping it there until it is answered

A card stays while its wake is pending: until Tom answers, on the card or
in the thread, or the nightly review closes it as settled or hands it on.
Keep the wake set while the item is open, and drop it once it is settled.

## Reading his answer

- **A decision on a card** reaches you as a report "From Tom's Desk: On
  "<the card>", Tom decided: <text>". Treat it as his reply in the thread:
  act on it, say in the thread what you did, and set that wake no more.
  - If the report says the ask was already gone, the item was settled or
    dropped before his decision arrived. Act on it if it still applies,
    else tell Tom where it went.
- **A task's question** answered on a card is recorded as Tom's answer
  "via Tom's Desk". The task carries on like any other answer.
- **Timing.** On the main Mac, a card's decision is delivered on the next
  watch run, about 30 minutes. On another Mac it takes up to about an hour,
  while the decisions file syncs. The canvas hides a decided card at once.

## The canvas

Google calls it a Sheets canvas (Insert > Create a canvas, or "Create
canvas" in the Ask Gemini side panel). It is a tab of the Sheet that reads
and writes the data tabs: a card's edit writes its row's cell.

- It works at a computer only, not in the mobile Sheets app.
- Editing needs edit access.
- There is no API: make it or change it in Valor's own browser
  (valor@yuda.me), in the Gemini side panel.

**To regenerate it:**
1. Open the Sheet.
2. Open Ask Gemini, with both data tabs as sources.
3. Send `canvas-prompt.txt` (beside this file) as it is.

The prompt binds the Decision field to the row by its Key, and the
reconcile never moves a live row or writes the Decision column. A
Decision counts only on a row that still holds the Key the last refresh
left there; one found under another Key is cleared, and its card shows
open again.
