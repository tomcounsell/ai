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

1. **Canvas named Desk and first, on every pass.** `front(sheet, google)`,
   called by `write_items` after `items_tab`: the canvas (the non-grid tab
   titled Desk, else the only one not kept as "(old)") named Desk and moved
   to index 0; a grid tab already called Desk renamed "Desk (old)" first;
   nothing sent when right, with no canvas, or with two new canvases.
   Desk, not another name: the canvas's name on Tom's Desk and in the
   standard's prompt and checklist.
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
   has a writer, an owner and a commenter. `_share`, on new and live desks,
   lists the file's permissions and, for that email (any case): none, a
   writer is created with no Drive email; commenter or reader, raised to
   writer (the canvas writes need edit access); writer or owner, kept.
4. **Wording.** The toms-desk skill's "Someone else's desk": two tabs (Desk,
   the canvas, first; Items, read-only), the watch keeps the names and order,
   a first name finds them, an ambiguous one lists the matches, `--email` on a
   live desk shares it; Tom's rule (no sheet to anyone before its canvas is
   checked) unchanged. The standard's Tabs and Making a desk step 3 (Desk
   first; on a person's desk the watch renames and moves it). `core/desk.py`'s
   module docstring ("no canvas").

## Out of scope

Moving person desks onto the full standard (main's task 1df4971b did it);
rebuilding any canvas, John's included (its heading reads "Cards" and it
shows only the rows it was built with: the standard's fix-up prompt, a
follow-up); canvases for the other desks; sending any sheet; posting.

## The unknown, first in the build: does a canvas survive its data tab's rename?

On a copy, never the live sheet: Drive `files.copy` of the shared sheet as
valor@yuda.me (its owner), into Valor's own Drive, shared with no one. If the
copy carries the canvas: rename its data tab to Items and open the canvas in
the Cowboy's browser (valor@yuda.me). Still shows its cards: go on. Broken:
send the standard's fix-up prompt there ("reads the tab Items"), check it
against the Checklist, and the same prompt is used on the live sheet below.
If the copy has no canvas, the check happens live, below. Delete the copy after.

## Rollout order

Main's `keep` and this one both read Items, so no Mac on either code fails on
a sheet the other changed. Merge, update all four Macs; each desk's first new
pass adds Items (main) and puts the canvas first as Desk (this). Then read each
desk's tabs through Drive (John's: Desk canvas first, Items, Desk (old)) and
open John's canvas in the Cowboy's browser as valor@yuda.me.

## Tests (tests/test_desk.py, tests/test_kernel.py as they sit)

- `front` via `write_items`: a pre-standard sheet (canvas "Cards", grid
  "Desk") ends Desk canvas, Items, Desk (old); a canvas behind Items moves
  first; a hand-migrated desk is left as it is; no canvas: nothing moved; a
  second pass sends nothing; two new canvases are left alone.
- Live desk + `--email`: none, one writer created once; commenter (any case)
  raised to writer; writer kept; owner never lowered; with `--answer` too.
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
