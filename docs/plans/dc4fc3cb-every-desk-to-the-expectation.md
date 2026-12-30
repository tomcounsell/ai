# Every desk to the expectation (task dc4fc3cb)

Tom, 2026-12-30 10:57 UTC, of a client person's desk as it now works: "that
is the expectation for all stakeholder, desks and canvases". Most of it is
already the standard (`docs/desk-standard.md`, `core/desk.py`); this writes
it down as one expectation and brings every live desk up to it.

## The expectation (written into the standard and the skill)

A stakeholder desk is on the desk standard: Items A to AC, keyed rows, the
watch writing A to R only; a Gemini canvas from `desk-standard-prompt.txt`,
checked against its Checklist, named Desk, first, old tabs hidden; every card
answered in place (type and Send; Other, Dismiss, Add a note, Not me), the
answer read back into the record and reported to the project's ops chat
naming the person; the person an editor, shared with no Drive email; the
card's answer route "Answer on this card", never reply by email or chat.
Lesson (2026-12-30, eight rows typed onto a desk wiped by the 30-minute
rewrite): never write rows onto a desk sheet by hand; add them to the record.

## Build

1. **Docs.** `docs/desk-standard.md`: an "Expectation for every desk" section
   at the top stating the list above with Tom's words and date, the lesson
   beside the existing "Rows come only from the record"; Making a desk step 3
   and Checklist line 1 say old tabs are hidden, not deleted. The toms-desk
   skill's "Someone else's desk" opens with the same expectation and lesson,
   and its "How they answer" says the default is "Answer on this card".
   `docs/machine.md`'s person's-desk line follows the new default.
2. **Code, two moves, each with a test of the documented behaviour:**
   - `core/desk.py` `REPLY` becomes "Answer on this card" (the default Answer
     here of a link-less row on a person's desk). The test at
     `tests/test_desk.py` asserting `desk.REPLY` keeps passing; one assert
     added that a desk opened with no `--answer` shows "Answer on this card".
   - `front` also hides the tab it keeps as `Desk (old)` (`hidden: true` in
     the same `updateSheetProperties`), and hides any other `(old)` tab
     still showing; never deletes. Extend the existing `front` test: the
     renamed tab is hidden, the canvas first, a second pass sends nothing.
   No new check, gate or validator; the watch already calls `front`.
3. **The desks, by hand through the Sheets and Drive APIs** (each as its
   client's project's Google account where it has one, else valor@yuda.me):
   - Inventory: on each of the four Macs, every live `desk` and `board` fact
     across its projects (`core.desk.desks` / `boards` over
     `workspace.Spec.here()`, over ssh), plus Tom's Desk. The list, with
     client names, goes in `~/Desktop/Valor/projects/valor/desk-standard/
     inventory-2026-12-30.md`, never the repo.
   - For each: read its tabs and permissions first (saved beside the
     inventory as before-state), then: canvas named Desk and index 0; every
     old tab (including a client board's old canvas tab
     and Tom's "Old desk") set hidden; the person a writer, added with
     `sendNotificationEmail: false` if missing; the `desk-answer` fact set to
     "Answer on this card" (`valor-record desk open NAME --answer ...` in
     that project, which shares nothing new without `--email`). A client
     board (not Valor-made) gets the tab and access fixes only; its own
     canvas wording is the client's and is reported, not rebuilt.
   - Verify by reading back: tab order and hidden flags, Items row count
     and S to Y unchanged against the before-state, permissions.
   - A desk with no Gemini canvas, or one failing the Checklist, is fixed
     with the fix-up prompt in that account's browser where it can be
     driven; where it cannot (no browser profile signed in), it is
     reported as still short, not faked.
4. **Rollout** after the kernel merges: each Mac updated in its kernel
   jobs' launchctl environment as tasks 6bd0fe4c and ccf4e86d did; heads
   confirmed equal to main over ssh.

## Out of scope

Sending anything to any desk's owner (Tom decides when the client exec
hears); rebuilding a canvas that already passes; new columns; anything
that deletes a tab or a row; Tom's Desk's answer route (his cards link
their threads by design).

## Tests

- `REPLY` default shown on a link-less row of a desk opened without
  `--answer`; a set `--answer` still wins (existing test).
- `front`: renamed grid tab hidden; an already-`(old)` visible tab hidden;
  canvas moved first; right sheet sends nothing; nothing deleted.
- Wording test on the skill and standard (`tests/test_kernel.py`) extended to the expectation and
  the lesson.
- Full suite under 5 minutes, before and after timed.

Critique 1, review 1: live client Sheets with people's answers on them, but
every change is a property flip or a fact, read back against a saved before-state.
