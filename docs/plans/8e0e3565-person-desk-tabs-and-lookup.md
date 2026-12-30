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

## Rebased onto the person-desk standard (task 1df4971b, main 9b019cb21)

Main moved person desks onto the desk standard before this merged: an
Items tab added first (`items_tab`), reconciled by Key, shared as a
writer, `write_desk` gone. So item 1 below is now `front(sheet, google)`,
called by `write_items` after `items_tab` on every pass: the canvas (the
non-grid tab titled Desk, else the only one not kept as "(old)") named
Desk and moved to index 0; a grid tab already called Desk (the old data)
renamed "Desk (old)" first, as 1df4971b's migration names it. No data tab
is renamed by this work. Item 3's role is writer: added when the address
holds none, raised from commenter or reader, kept as writer or owner.
Item 2 stands as written.

## What is built

1. **Tab names and order, on every write.** The data tab (the sheet's one
   `GRID` tab, found by type, not by id) is titled `ITEMS` ("Items", the
   existing constant, the standard's name for the data); the canvas (its
   non-grid tab) is titled `PERSON_TAB` ("Desk") and is first. `write_desk`
   reads the tabs' properties first on every pass (the one `get` it already
   makes, moved up) and, only when they differ, sends one `batchUpdate`:
   rename the data tab first, then the canvas, then move the canvas to index
   0 (no move when it is already there). Values and formatting then use
   `'Items'!` and the data tab's id. So a canvas Gemini names itself, or one
   Tom moves, is put right by the watch's next pass (30 min), as each desk's
   own account; existing sheets (the shared one included) are fixed the same
   way, with no hand rename and no one-off script. `open_desk` titles its new
   sheet's tab `Items`. Desk, not another name: the canvas's name on Tom's
   Desk and in the standard's prompt and checklist; nothing reads better.
2. **A name finds a person by any whole part of it, across the client.** One
   step, `_person(conn, group, name)`, replaces the per-project lookups in
   `asks`, `_live` and `open_desk`: from every project of the client, each
   exact name/alias match, else each `memory.people` hit whose name or an
   alias holds every word asked (`_words`, filler dropped); deduped by folded
   name. Exact anywhere wins. One person: their name and, per project, their
   dossier. Several: `LookupError` naming each ("'Jo' fits more than one
   person: Jo Lee, Jo Park; name one"). None, or a query of filler words only
   (no words, so it matches no one, never the roster): as today, the literal
   name. A word only in a claim never picks anyone. `record.desk_rows` (which
   catches nothing now) and `desk_open` return the `LookupError` as their 404.
3. **`--email` shares a live desk.** Observed 2026-12-30: the shared sheet
   has a writer, an owner and a commenter, so a second create could lower a
   writer. `open_desk` on any desk with an email lists the file's
   permissions (`emailAddress`) and creates the commenter one only when that
   email holds none; then returns the id. `--answer` works alongside.
4. **Wording.** The toms-desk skill's "Someone else's desk": two tabs (Desk,
   the canvas, first; Items, read-only), the watch keeps the names and order,
   a first name finds them, an ambiguous one lists the matches, `--email` on a
   live desk shares it; Tom's rule (no sheet to anyone before its canvas is
   checked) unchanged. The standard's Tabs and Making a desk step 3 (Desk
   first; on a person's desk the watch renames and moves it). `core/desk.py`'s
   module docstring ("no canvas").

## Out of scope

Moving person desks onto the full standard (29-column Items, a canvas that
writes answers); the commenter vs editor role; canvases for the three other
desks; sending any sheet to anyone; posting.

## The unknown, first in the build: does a canvas survive its data tab's rename?

On a copy, never the live sheet: Drive `files.copy` of the shared sheet as
valor@yuda.me (its owner), into Valor's own Drive, shared with no one. If the
copy carries the canvas: rename its data tab to Items and open the canvas in
the Cowboy's browser (valor@yuda.me). Still shows its cards: go on. Broken:
send the standard's fix-up prompt there ("reads the tab Items"), check it
against the Checklist, and the same prompt is used on the live sheet below.
If the copy has no canvas, the check happens live, below. Delete the copy after.

## Rollout order

Old code reads `'Desk'!A1:Z` and finds its tab by that title, so a renamed
sheet fails on a Mac still on old code (and `keep` stops there). No hand
rename: the new code renames each desk on its own Mac's pass. Merge, update
all four Macs; the client's desk is kept by its project's Mac (the Bald), so
its first new pass is the rename. Then at once: read each desk's tabs through
Drive (the shared one: canvas "Desk" first, data "Items"; the others: data
"Items") and open the shared canvas in the Cowboy's browser as valor@yuda.me.
Cards show: done. Broken: send the fix-up prompt there at once, from that
browser and account, and check it against the Checklist. Only if the prompt
fails: revert the merge, roll the revert out, rename the tabs back
("Desk" data, "Cards" canvas first), and report it.

## Tests (tests/test_desk.py, tests/test_kernel.py as they sit)

- Legacy sheet (data "Desk" GRID, canvas "Cards" at 1): one batchUpdate,
  data renamed before canvas, canvas moved to 0; values to `'Items'!`.
- The shared sheet's real state (canvas "Cards" at 0): rename only, no move.
- Data tab not sheetId 0: found by type. Already right: no layout batchUpdate.
  No canvas: data tab named, nothing moved. Unchanged rows still write nothing.
- `open_desk` new: tab titled Items; shared once with `--email`.
- Live desk + `--email` the file lacks: one create, same id; email already
  holding a role (writer): no create; live without email: no list, no
  create; live + `--answer` + `--email`: both.
- A first name, a surname, the full name and an alias part (made-up names)
  find the one person in `rows` and `open_desk`; two people of one first name
  in two projects of one client: the error names both; a word only in a
  claim, or filler words only, find no one; no dossier: literal name.
- The ambiguity 404 through `/record` for `desk rows` and for `desk open`.
- The skill wording test extended for the new lines.

Full suite under 5 minutes.

## Stakes

Live sheets, one already in a client's hands, change on every pass on four
Macs; a broken canvas shows to that client until fixed by Gemini.
Critique rounds: 1. Review rounds: 1. No governance added.
