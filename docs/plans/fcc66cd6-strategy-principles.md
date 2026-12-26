# Strategy principles in the PM system (task fcc66cd6)

Tom, #valor-product, 2026-12-26 06:44 UTC: codify the principles of Alex M H
Smith's "Deeply understand strategy in 45 mins" into the default PM system,
for ranking features, shaping initiatives, and messaging. The draft (task
9c645f66, commit 2c5d43e40) was shown in that thread at 06:57 UTC; no change
was asked for, so it goes in as drafted.

## What is built

1. **Repo text, from the draft.** Cherry-pick 2c5d43e40 (its base is main's
   tip, so it applies cleanly), minus `docs/drafts/9c645f66-model-template.md`:
   that note only described Sheet rows, which this task applies to the
   Sheet itself.
   - `skills/sdlc/roles/ops.md`: the unique value sits above the goal and
     the Now/Next/Later themes; second mover means "a difference they cannot
     copy, never just better".
   - `skills/valor/skills/product-sheet/SKILL.md`: the Strategy tab opens
     with the unique value and the read on the market. Three wording checks
     (opposites, ask how, no value words). If nothing is left, say so.
   - `skills/valor/skills/product-sheet/doc.md`: the Goal Strategy row holds
     the how; Queue value rates items that deliver the unique value above
     ones any competitor could copy.
   - `sheet.py`'s `MODEL_TEMPLATE` comment gains the four new Strategy rows,
     so the repo says what the template holds.
2. **The business-model template Sheet** (`MODEL_TEMPLATE`). Columns are
   Field | Value | What goes here. Insert four rows above Positioning on
   the Strategy tab: Unique value, Read on the market, Product delivers it
   by, Messaging delivers it by. Use the draft's wording in "What goes
   here" and leave Value blank. Reword Advantage's guidance, and the
   Persona tab's Messaging guidance, to the draft's text.
3. **Every existing business-model sheet** gets the same change. Rows are
   found by their Field label, never by position, since filled sheets may
   have extra rows. A sheet that already has a row is left alone (safe to
   re-run). Only the "What goes here" cell of Advantage and Messaging is
   rewritten; their Value cells stay untouched. The sheets:
   - The six marked `valor=business-model` in valor@yuda.me's Drive. It is
     one Drive, reachable from any Mac.
   - Any found by the same query under a project's own Google account (a
     project spec's `google =` line), run over ssh on the Mac that holds
     that account.
   - A sheet that can't be reached is named in the report.
   This is a one-off script in `$TMPDIR` (gws `batchUpdate` insertDimension
   plus `values update`), not a `sheet.py` subcommand: nothing in
   production would run it again (rule 8).
4. **Re-render each backlog's companion Doc**: `sheet.py doc SHEET` (no
   `--share`, so no sharing changes) for every backlog named in a project
   spec's rooms. A backlog owned by a project account is rendered on its
   Mac under that account. Run after merge, from main's skill text.
5. **Roll out as usual** (`docs/rollout.md`): each Mac updates to main.
   The skill text is read per turn, so nothing needs a restart.

## Out of scope

- Filling the new rows: each project's ops session does that.
- The persona (`persona/conduct.md` is at its word limit and the draft
  leaves it alone).
- Any check, gate, readiness step or test that enforces the wording.
  The three checks are guidance for whoever writes the strategy. **This
  diff adds no governance.**
- A pricing rule: the talk gives none beyond the commodity case.
- No client or person names in commits, plan or docs.

## Tests

- `tests/test_product_sheet.py` passes on the merged text. If a test pins
  the doc.md rows, update it to the new wording. Then run the full suite,
  keeping its pre-existing flaky call tests apart from any new failures.
- Template Sheet: read the Strategy and Persona tabs back. They should show
  the 11 Strategy rows in order and the two reworded guidance cells.
- Each existing sheet: read it back. The four rows should be present once,
  with blank Value; Advantage and Messaging Values should be the same as
  before. Run the script a second time to show it adds no duplicates.
  Check a sheet whose Strategy tab has rows the template doesn't (filled by
  an ops session), to show insertion by label keeps them.
- Each re-rendered backlog: the Columns tab's Goal-value and Queue-value
  rows carry the new sentences, and the Goal tab's Companion Doc link is
  unchanged.
- A fresh `sheet.py model` copy isn't made: copying the template
  inherits the rows. The template read-back is enough evidence.

## Report

Dev chat: what merged and rolled out, and which sheets got the rows. List
any that couldn't be reached, and every backlog whose Doc was re-rendered.
The product room hears the delivery from the chat session.
