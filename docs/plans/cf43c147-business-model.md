# Business-model sheet per product, in every project

Tom, #valor-product, 2026-12-15 08:17 UTC: "The valor ops role should be
expected to do this business model mapping for all the projects he works
in", linking his 2026-11-16 instruction for one project: each product gets
its own sheet copied from the business-model template (tabs Business Model,
Strategy, Persona, Metrics Log, Decisions), shared with Tom as editor, read
before answering strategy questions, updated when something changes rather
than left in chat, and no product borrows another's persona. One exists
today, made by hand, named "<Project> - <Product>".

## What is built

1. **The rule, once** (Tom, 2026-12-15), in `persona/conduct.md` "Run the
   project", since it reaches every room of every project and not only
   ops rooms: in every project Valor works in, the ops lead keeps one
   business-model sheet per product from the template, beside the
   project's backlog Sheet. The backlog stays the build queue; its Goal tab
   draws on the business model. Read it before answering a strategy
   question; change it when something changes, with a dated Decisions row,
   never only in chat. No product borrows another's persona. For a
   client's project it maps the client's product as Valor can see it, is
   Valor's own working, and is never sent to the client unasked.
2. **The procedure**, in the `product-sheet` skill: a "Business model"
   section saying when a sheet is made (a product with none, as the ops
   session first meets it), the command, and that it is kept to the same
   habits as the backlog. `ops.md`'s "Product goal first" bullet gains one
   clause: the goal is drafted from the product's business model. No other
   text repeats the rule.
3. **`sheet.py model PROJECT PRODUCT [--backlog SHEET] --share EMAIL`**:
   - keeps every model sheet in Valor's own private folder "Valor business
     models" (found by `appProperties` `valor=models-folder`, made on first
     use), never the backlog's folder: that folder is what the skill's
     Sharing gives people, and a client given the backlog must not get the
     map. Same pattern as `notes` and its "Valor working notes" folder;
   - reuse first: a spreadsheet Valor owns (`'me' in owners`, spreadsheet
     mimeType) named "<Project> - <Product>", marked or not, so the
     hand-made one is found; a same-named sheet someone else owns is left
     untouched and a fresh copy made. A found sheet gets the marker
     `valor=business-model`; it is moved into the private folder only when
     its parent is Valor's My Drive root (checked by `fileId` `root`, as
     `doc` does), where nothing is shared so the move changes no access;
     anywhere else it is linked in place and the JSON says where it sits.
     With none found, `MODEL_TEMPLATE` is copied into the private folder
     under that name with the marker. The template is owned by
     valor@yuda.me (checked 2026-12-15), so the copy is Valor's own. Names
     go into Drive queries with `'` and `\` escaped;
   - shares the sheet file alone with each `--share` as writer (Tom asked
     for editor on the sheet); never the folder;
   - with `--backlog`, writes a Goal-tab row `Business model: <Product>`
     → the sheet's URL, rewritten in place when present, as `doc` does
     for "Companion Doc". The link grants no access by itself, but anyone
     given the backlog sees it; the skill says a request for access to a
     business-model sheet is declined unless Tom says otherwise;
   - prints JSON (sheet URL, made or reused, shared, goal row).
4. **Listing, in the report only**: each active project in the private
   specs and whether it has a business-model sheet (Drive search by the
   marker and by the "<Project> - " name). None is filled in this task.

## Out of scope

Filling any sheet; making backlog Sheets for projects that lack one; a
check, gate, reminder or wake that enforces the rule (none is added);
changing the template; sharing with anyone but Tom.

## Tests (`tests/test_product_sheet.py`, the fake `Drive`)

- `model` with `--backlog`: copies the template into the private models
  folder (its parent is never the backlog's folder) under
  "<Project> - <Product>" with the marker, shares the copy (not any
  folder) as writer, appends the Goal row with the URL.
- The private folder is made once and reused on the next run.
- A Goal tab already holding that product's row: rewritten in place, no
  second row; another product's row is left alone (two products, two rows).
- A sheet already made, marked: no second copy; share and Goal row done.
- A hand-made sheet of that name, Valor's, unmarked, at My Drive's root:
  no copy; it gets the marker, is moved into the private folder, linked.
- The same, but in another folder: marked and linked in place, not moved;
  the JSON names its folder.
- A same-named sheet owned by someone else: the query asks only for
  Valor's own, so it is untouched and a fresh copy is made.
- A product name with an apostrophe: the query escapes it.
- No `--backlog`: still copied into the private folder, no Sheets call made.
- The rule's words are in `conduct.md` and the skill names `model`
  (one assertion beside the existing ops-text test in `test_kernel.py`).
Full suite run. One real run before rollout is called done: `model` for
the one project with a hand-made sheet, against its backlog Sheet, which
must link the existing sheet with no new copy; the report gives the result.
Also a real copy check of the template, made in the private folder and
trashed after. Rollout is the ordinary update on each Mac (text and a
script, no restart).

## Governance

Adds none: guidance text and a script subcommand. No grant needed.
