# A weekly pruner for the pages on people (task 48559061)

Tom, #valor-dev 2026-12-30 10:40 UTC (message 1798627239.026209): "a
scheduled pruner should compact those sheets so they can't grow
indefinitely". Case (reported, 2026-12-30 backups): most people have two or
three notes; one person on one Mac has about 150, roughly 7,000 tokens.
Built on the person page (task 345d1149, merged b0212ac38). No check, gate,
filter or refusal is added.

## What is built

1. **A merge is a supersede of several facts** (`memory/facts.py`). Today a
   supersede write names one `old`. It may name a list: every one must be a
   live head in the project, as one `old` is now, or the write raises
   ValueError. That is one `fact.superseded` row: `old` is the first (as
   today, so older readers still parse it) and `merges` lists them all.
   `take` and `remake` close the first through `save_and_invalidate`, as
   now, and each other one with `SupersessionProtocol.invalidate(...,
   superseded_by=new)`. `Fact` gains `merges` (ListField, null), which popoto
   adds as a column. `_context` maps each merged fact to its successor, so
   `history` and `entry` show each source "superseded by" the merged note,
   and the merged note's entry names its sources. Nothing is deleted: the
   originals stay in the ledger and the store as closed facts.
2. **Compacting** (`core/memory.py` `compact`, `COMPACTING`, `LIMIT = 1000`).
   For each of a project's people (`_people_pages`), a page's size is
   `len(_plain(p)) / 4` tokens. `_plain` is what a turn reads when the
   written page is stale, so it is the text that grows. Over `LIMIT`, one
   call on the light seat is given the person's live page facts with their
   names (not `team`, which marks them internal; never `decision`,
   `question` or `delivered`, which are not page kinds). The call replies
   with JSON notes `{kind, claim, from: [fact names]}`. A note merges
   repeats, keeps the newer of facts where a newer one replaced an older,
   or shortens one fact's wording. The prompt says the substance of
   `role`, `style`, `rules` and `trust` is never dropped, only merged or
   shortened; it targets about half of `LIMIT`. Each note is written through
   `fact_write` as a supersede of its `from` (one name is a plain supersede).
   It is dated now, `about` the person, sourced to the routine's run row,
   with `reason` naming its sources. A note naming a fact that is not one of
   this person's facts given, or not of the note's kind, or one another note
   already used, is not written; the rest are. Facts no note names stay as
   they are. A failed call leaves the person's facts as they were, and the
   run's result reports them. A fact restored by an undo (item 4) is not
   given to a later compaction, so an undone merge stays undone.
3. **The routine** (`routines/pages/`, runner `pages`). It runs weekly,
   Sunday 03:00 local (`weekday = 0, hour = 3`), ceiling `act`. For each
   `Spec.here()` project it calls `compact`. The light-seat calls go through
   the watch's `_Words`, lifted to `core/routines.py` (`Words`, with the
   instruction as a parameter) and used by both. Its `Ran` result gives,
   per project, the people compacted with their notes and tokens before and
   after, and anyone still over `LIMIT` with the reason. The watch rewrites
   each changed page on its next run, as it does now.
4. **Undo** (`core/memory.py` `unmerge`, `valor-record fact unmerge FACT`).
   On a live merged note, undo supersedes it with its first source's kind,
   claim, `about` and source, and adds each other source back as a fact the
   same way. Each restored fact's `evidence` names the source and the undone
   merge. It is dated now, so the history keeps all three steps. A fact with
   no `merges` and no `supersedes`, or one no longer live, raises
   ValueError.
5. **Text.** `docs/memory.md` People (the weekly compaction, the limit, the
   merge write, undo), `routines/README.md` and `docs/routines.md` (the new
   routine), `docs/data.md` (the `merges` field on `fact.superseded`), and
   the `valor-record` tool description for `fact unmerge`.

## Out of scope

Facts that are not about a person. Decisions, held questions and deliveries
are never merged. There is no page-size limit at write time: the weekly run
is the only pruner. No second compaction pass in a run: anyone still over
is reported. No backfill or migration: the first scheduled run (or a
kickstart at rollout) compacts what is there.

## Tests (made-up names)

- `tests/test_facts.py`, the merge write: a supersede of three live facts
  closes all three, leaves the merged note live with `merges` naming them,
  and `history` of each source ends at it. A source that is already
  superseded, or from another project, raises. A store rebuilt from its rows
  (`ingest` rebuild / `remake`) keeps all three closed.
- Compacting, with a stub word: a person over `LIMIT` with repeats ends
  under it. The facts the notes did not name, a `team` fact, a `question`
  and a `decision` are untouched and were never given. A note naming another
  person's fact, a fact of another kind, or a fact already used is skipped
  while the rest are written. A person under `LIMIT` gets no call. A failed
  call changes nothing and is reported. A person the notes leave over is
  reported as still over. Another project's people are not touched.
- **Undo once** (Tom's bar): merge, then `unmerge` → the original claims are
  live again on the person's page text, the merged note is closed, and every
  row is still in the ledger. A second `compact` does not merge the restored
  facts again. `unmerge` on a plain fact raises.
- The routine: `routine.toml` loads (the existing routine tests). The runner
  compacts each project here and closes its words run. The watch's existing
  tests pass on the shared `Words`.

## Rollout and done (Tom's bars, unchanged)

Merge, then each Mac's update job. On each of the four Macs, kickstart
`com.valor.routine.pages` once and read its result: after the run, no page
on any Mac is over `LIMIT`. Take the largest page found before the run, with
its before and after text, and return it to the #valor-dev session with the
person's name and the Mac, for Tom's DM (not posted here or in the repo).
Undoing a merge is the undo test above. The report is two plain lines.
