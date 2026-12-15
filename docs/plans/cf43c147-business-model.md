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
   - copies `MODEL_TEMPLATE` (the template's id) as "<Project> - <Product>",
     marked `appProperties` `valor=business-model`, into the backlog
     Sheet's folder (or My Drive when no `--backlog`, as the existing one
     sits);
   - shares the copy itself with each `--share` as writer (Tom asked for
     editor on the sheet, not the folder);
   - with `--backlog`, writes a Goal-tab row `Business model: <Product>`
     → the sheet's URL, replacing that row in place when present, as `doc`
     does for "Companion Doc";
   - idempotent: a marked sheet of that name already in the folder is
     reused, not copied again. Prints JSON (sheet URL, shared, goal row).
4. **Listing, in the report only**: each active project in the private
   specs and whether it has a business-model sheet (Drive search by the
   marker and by the "<Project> - " name). None is filled in this task.

## Out of scope

Filling any sheet; making backlog Sheets for projects that lack one; a
check, gate, reminder or wake that enforces the rule (none is added);
changing the template; sharing with anyone but Tom.

## Tests (`tests/test_product_sheet.py`, the fake `Drive`)

- `model` with `--backlog`: copies the template into the backlog's folder
  under "<Project> - <Product>" with the marker, shares the copy (not the
  folder) as writer, appends the Goal row with the URL.
- A Goal tab already holding that product's row: rewritten in place, no
  second row; another product's row is left alone (two products, two rows).
- A sheet already made: no second copy; share and Goal row still done.
- No `--backlog`: copied with no parent given, no Sheets call made.
- The rule's words are in `conduct.md` and the skill names `model`
  (one assertion beside the existing ops-text test in `test_kernel.py`).
Full suite run; rollout is the ordinary update on each Mac (text and a
script, no restart).

## Governance

Adds none: guidance text and a script subcommand. No grant needed.
