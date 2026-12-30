# A person's desk: canvas first and named Desk; found by any part of a name; shared when it exists (task 8e0e3565)

Tom, #valor-dev, 2026-12-30 03:35-03:36 UTC: every person's desk sheet, when
it is set up and whenever it is adjusted, has its canvas as the first tab,
named better than "Cards". Two bugs from a client room's session (2026-12-29
20:32 UTC): `valor-record desk rows` with a first name found nothing for
that person (it needed the full name), and `desk open --email` on an existing desk did not share it.

## What is there now (observed 2026-12-30, Drive as valor@yuda.me)

- The code names a person's data tab "Desk" (`core/desk.py` `PERSON_TAB`), so
  when a client session built the first person's Gemini canvas the name was taken and it became
  "Cards". That sheet (already shared with its person): "Cards" (canvas, `OBJECT`, index 0, moved by Tom),
  "Desk" (data, sheetId 0). Three other person desks: only the data
  tab "Desk", no canvas yet. Tom's Desk: canvas "Desk" at index 0, data "Items".
- No prompt or doc in the repo or the Valor folder says "Cards"; the name came
  from the session. The skill's per-person section still says "one tab".
- `_dossier` takes only an exact name or alias; `open_desk` returns before
  sharing when the desk is live.

## What is built

1. **Tab names and order, on every write.** The data tab (sheetId 0, as
   `open_desk` makes it) is titled `Items`, the standard's name for the data;
   the canvas (the sheet's non-grid tab) is titled `Desk` and is first.
   `write_desk` reads the tabs' properties first on every pass (one `get`) and,
   only when they differ, sends one `batchUpdate`: rename the data tab first,
   then the canvas, then move the canvas to index 0. Then the values as today,
   range `'Items'!`. So a new canvas Gemini names itself, or one Tom moves, is
   put right by the watch's next pass (30 min), on every Mac, as each desk's
   own account; the existing sheets (the shared one included) are fixed the same way,
   with no one-off script. `open_desk` titles sheet 0 `Items`.
   Desk, not another name: it is the canvas's name on Tom's Desk and in the
   standard's prompt and checklist; nothing in the code or prompt reads better.
2. **A name finds a person by any whole part of it.** `_dossier` keeps the
   exact match; else, of `memory.people`'s hits, those whose name or an alias
   holds every word asked (a first name, a surname, the full name in any case). One person
   across the client's projects: them. Several: `LookupError` naming each
   ("'Jo' fits more than one person: Jo Park, Jo Lee; name one"),
   which `record.desk_rows` and `desk_open` return as their 404 text. None: as
   today (the literal name, "nothing waits on them" / "no dossier"). A word
   only in a claim never picks someone. `rows` and `open_desk` use the found
   name for `asks`.
3. **`--email` shares a live desk.** `open_desk` on a live desk with an email
   adds the commenter permission (Drive's create is a no-op for one already
   there), then returns its id; `--answer` keeps working with it.
4. **Wording.** The toms-desk skill's "Someone else's desk": two tabs (Desk,
   the canvas, first; Items, read-only), the watch keeps the names and order,
   a first name finds them, `--email` on a live desk shares it; Tom's rule
   (no sheet to anyone before its canvas is checked) unchanged. The standard's
   Tabs and Making a desk step 3: Desk is first; on a person's desk the watch
   renames and moves it. `core/desk.py`'s module docstring ("no canvas").

## Out of scope

Moving person desks onto the full standard (29-column Items, a canvas that
writes answers); the commenter vs editor role (the standard says editor for a
writing canvas; person desks are read-only, so commenter stays); building
canvases for the three other desks; sending any sheet to anyone; posting.

## The unknown, first in the build

Whether a Gemini canvas still reads its data after that tab is renamed. Try it
on the shared sheet before merging (rename "Desk" to "Items", open the canvas in
Valor's browser): if it still shows its cards, go on; if not, rename it
back at once and send the standard's fix-up prompt on that sheet ("reads the
tab Items"), then check it against the Checklist before the code lands.

## Tests (tests/test_desk.py, test_record or test_kernel as they sit)

- Legacy sheet (data "Desk" sheetId 0, canvas "Cards" index 1): one
  batchUpdate renames data to Items before canvas to Desk, moves it to 0;
  values go to `'Items'!`.
- Already right: no layout batchUpdate; no canvas: only the data tab is
  named, nothing moved; unchanged rows still write nothing.
- `open_desk` new: sheet 0 titled Items; shared once with `--email`.
- Live desk + `--email`: one commenter permission, same id; live without
  email: none; live + `--answer` + `--email`: both.
- A first name, a surname, the full name and an alias part (made-up names)
  find the one person, in `rows` and `open_desk`; two of one first name: the error names both, through
  `/record` as its 404; a word only in a claim finds no one; no dossier:
  the literal name as before.
- The skill wording test (test_kernel) extended for the new lines.

Full suite under 5 minutes. Merge; roll out to the four Macs; after one
watch pass on each, read every desk's tabs through Drive (the shared one:
canvas "Desk" first, data "Items"; the others: data "Items") and see its
canvas show its cards in the browser.

## Stakes

Live sheets, one already in a client's hands, change on every pass on four
Macs; a broken canvas shows to that client until fixed by Gemini.
Critique rounds: 1. Review rounds: 1. No governance added.
