# A weekly pruner for the pages on people (task 48559061)

Tom, #valor-dev 2026-12-30 10:40 UTC (message 1798627239.026209): "a
scheduled pruner should compact those sheets so they can't grow
indefinitely". Case (reported, 2026-12-30 backups): most people have two or
three notes; one person on one Mac has about 150, roughly 7,000 tokens.
Built on the person page (task 345d1149, merged b0212ac38). No check, gate,
filter or refusal is added. A model's note is limited by what it can name
(its group's numbers), and a reused source by the existing `prepare` head
check; nothing new refuses.

## What is built

1. **A merge is a supersede of several facts** (`memory/facts.py`). A
   supersede write's `old` may be a list. Each one must be a live head in
   the project, which the existing `prepare` head check already enforces
   (an already-superseded source raises ValueError). That is one
   `fact.superseded` row: `old` is the first, so older readers still parse
   it, and `merges` lists them all. Popoto keeps one reverse link per
   record, and each `invalidate(..., superseded_by=new)` overwrites it. So
   `take` and `remake` apply sources in a fixed order: save the note closing
   the last source (`save_and_invalidate`), invalidate the middle ones, and
   close the first (`old`) last, so the note's reverse link names `old`.
   `Fact` gains `merges` (ListField, null) and `undoes` (String, null; item
   4). `_context` maps each merged source to the note, so each source's
   `history` and `entry` say "superseded by" it. A page's entries leave out why a fact was superseded (found in build: a shortened note's reason line made the page longer), so a note costs only its label and claim; its sources sit in `merges` and in history. Nothing is deleted.
2. **Compacting** (`core/memory.py` `compact`, `COMPACTING`, `LIMIT = 1000`).
   A page's size is `len(_plain(p)) / 4` tokens. `_plain` is what a turn
   reads when the written page is stale, labels included. Labels run about
   30 tokens per fact, so the size comes down by cutting the number of facts.
   For each person over `LIMIT`, one call on the light seat gets their live
   page facts this Mac's ledger wrote (critique: a rebuild takes only its own ledger, so a merge across ledgers could find its source missing) that no confirmation backs, grouped by kind, each numbered
   within its group. `team` is left out, and so are confirmed facts, which
   stay verbatim as the person's own answer: a merged note would otherwise
   come back as Valor's guess. The reply is JSON keyed by group, each a list
   of `{claim, from: [numbers]}`. A note's kind is its group's kind, and its
   numbers resolve only against that group's map. A note with nothing
   resolved has no sources and writes nothing. The prompt asks for at most
   `NOTES` notes in all, a count the code computes from `LIMIT`, the label
   size and the facts it leaves out. A note merges repeats, keeps the newer
   of two facts where the newer replaced the older, or shortens one fact.
   The substance of `role`, `style`, `rules` and `trust` is never dropped,
   only merged or shortened. Facts sharing an `undoes` are named as split by
   an undo and never to be put in one note again. They can still be
   shortened or merged with other facts.
   Each note is one `fact_write` supersede of its sources, dated now, `about`
   the person, sourced to the run's row. A write whose source another note
   already took raises in `prepare`; that note is reported and the rest
   go on. After the writes, the code measures the person's `_plain` again.
   While it is still over `LIMIT` and the last pass shrank it, the person
   gets another call, up to `PASSES = 3`. A failed call leaves their facts as
   they were. Anyone still over at the end is reported, with the reason.
3. **The routine** (`routines/pages/`, runner `pages`). It runs weekly,
   Sunday 03:00 (`weekday = 0, hour = 3`), ceiling `act`, and calls
   `compact` for each `Spec.here()` project. The light-seat calls use the
   watch's `_Words`, lifted to `core/routines.py` as `Words` (instruction a
   parameter) and used by both routines. `Ran` reports, per project, the
   people compacted with tokens before and after and the notes, plus anyone
   still over and why. The watch rewrites changed pages on its next run, as
   it does now.
4. **Undo** (`core/memory.py` `unmerge`, `valor-record fact unmerge FACT`).
   On a live merged note, undo supersedes it with its first source's kind,
   claim, `about` and source. It adds each other source back as a fact the
   same way. Every restored fact carries `undoes: <note>`, a payload field
   kept on `Fact`, and is dated now, so the history keeps every step. A fact
   with no `merges`, or one no longer live, raises ValueError.
5. **Text.** `docs/memory.md` People (weekly compaction, limit, the merge
   write, confirmed facts kept, undo), `routines/README.md`,
   `docs/routines.md`, `docs/data.md` (`merges`, `undoes` on the fact rows),
   and the `valor-record` description of `fact unmerge`.

## Out of scope

Facts that are not about a person. Decisions, held questions and deliveries
are never merged. There is no page-size limit at write time: the weekly run
is the only pruner. No backfill or migration: the first scheduled run (or a
kickstart at rollout) compacts what is there.

## Tests (made-up names)

- `tests/test_facts.py`, the merge write: a supersede of three live facts
  closes all three and leaves the note live with `merges`. Each source's
  `history` ends at the note. The note's `history` walks back through
  `old`, the first. A source already superseded, or one from another
  project, raises. A store rebuilt from its rows (`remake`) gives the same
  chains.
- Compacting, with a stub word: a person with 40 repeat facts ends with a
  `_plain` under `LIMIT` and smaller than before. A 20-source note's page
  entry is shorter than the 20 entries it replaced. `team`, confirmed,
  `question` and `decision` facts are untouched and never sent. A number
  outside its group resolves to nothing. A note reusing a taken source is
  reported while the others are written. A first stub reply leaving the
  person over is followed by a second pass that ends under. A person under
  `LIMIT` gets no call. A failed call changes nothing and is reported.
  Another project's people are untouched.
- **Undo once** (Tom's bar): merge, then `unmerge`. The original claims are
  live on the page text again, each with `undoes`, the note is closed, and
  every row is still in the ledger. A restored fact's `history` runs back
  through the note to its original. The next `compact`'s prompt names them
  as split by an undo. `unmerge` on a plain fact raises.
- The routine: `routine.toml` loads (existing routine tests). The runner
  compacts each project here and closes its words run. The watch's tests
  pass on the shared `Words`.

## Rollout and done (Tom's bars, unchanged)

Merge, then each Mac's update job. On each of the four Macs, kickstart
`com.valor.routine.pages` and read its result: after the run, no page on
any Mac is over `LIMIT`. If a page stays over (for example, its confirmed
facts alone pass the limit), that is reported plainly as the bar not met,
not rewritten. Take the largest page found before the run, with
its before and after text, and return it to the #valor-dev session with the
person's name and the Mac, for Tom's DM (not posted here or in the repo).
Undoing a merge is the undo test above. The report is two plain lines.
