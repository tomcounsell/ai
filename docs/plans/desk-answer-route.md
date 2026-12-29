# Someone's desk: answer route per desk, and a readable sheet (task 4831c69a)

A bug fix: one commit with its test. This page exists only because the
plan stage needs one.

## The defect

- `core/desk.py:609` `REPLY = "Reply to Valor in our chat"` fills every
  "Answer here" cell that has no link (lines 497 and 601). Some people have
  no chat with Valor. Observed 2026-12-29: a client's person answers their
  desk by email to valor@yuda.me with Tom in Cc, as Tom decided that day.
  Valor set the cells by hand. The watch's next rewrite (`keep` →
  `write_desk`) puts the chat text back.
- `open_desk` and `write_desk` leave the tab unformatted: narrow columns,
  no wrap, a plain header. Text is clipped. Tom asked whether it renders.

## The fix

1. **Route stored with the desk.** A `desk` fact's claim is the Sheet id on
   its first line, optionally followed by an `Answer: <text>` line (read
   with the existing `_labelled`). `desks()` returns the route too: that
   line, else `REPLY`. `keep` passes it on as
   `asks(..., reply=route)`, which uses it where it used `REPLY`.
   `open_desk(..., answer=None)` and the CLI `desk open --answer TEXT`
   write it into the new fact's claim. A desk opened before this change
   keeps `REPLY` until its fact is superseded by one with an `Answer:` line
   (`valor-record fact add`, the usual supersede). The `toms-desk` skill
   gets that recipe, plus the `--answer` flag on "Open it".
2. **Formatting by the writer.** `write_desk`, whenever it writes, sends
   one `spreadsheets.batchUpdate` to the tab (sheetId 0, which `open_desk`
   creates). It sets column widths A 260, B 420, C 300, D–E 95, F 220
   px; wrap and top-align on A:F; a bold header row on a grey background,
   frozen; and auto-fit row heights, sent after the values so the heights
   fit the new text. `open_desk` gets all of this through its own
   `write_desk` call. Older desks get it on their next rewrite. The values
   write is `RAW`, so it never clears the format.

The route is stored rather than derived from "is this person in a chat",
because nothing in a dossier reliably says which chats someone reads. The
person who opens the desk knows the route.

## Out of scope

Touching the client's sheet or contacting anyone at that client (the
next rewrite gives it the same format Valor set by hand). Tom's own laptop
tab. Any check, guard or validator. None is added.

## Tests (`tests/test_desk.py`)

- A desk fact with `Answer: Reply by email…`: `keep` writes that text in
  Answer here for a post wait with no link and for a held question with no
  http source. A row with a link still shows the link.
- A desk fact without the line still shows `REPLY` (the existing assertion
  at line 1341 stands).
- `open_desk(..., answer=X)` records the claim `<id>\nAnswer: X`, and
  `desks()` returns sheet `<id>` (not the two-line claim) with route X.
- `write_desk`, when it writes, sends the format batchUpdate (widths per
  column, wrap/top, bold frozen header, autoResize after the values).
  When nothing changed it sends neither the values nor the format. The
  existing fake `Sheets` records batchUpdate bodies.
- The CLI parser accepts `desk open --answer`.

Suite: `uv run pytest -q -n auto` under 5 minutes, as before.
