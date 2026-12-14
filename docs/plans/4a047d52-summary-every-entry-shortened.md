# Summary: every entry shortened, and a kernel-only night still summarised (task 4a047d52)

Tom, 14 Dec: the root fix for the stale release status the nightly summary
gave (analysis task 9cb02442), simplest, prevention, no band-aid.

## Where it stands

Commit 3c55e4db0 (task 25cac1ba, 10 Dec) already puts each day's
`task.delivered` summaries, merges (`outcomes.merges`, any target branch)
and `task.ended` reports into the material first and whole
(`routines/summary/runner.py`, `reports`). Two gaps remain against the
request:

1. **The tail is still cut, per day.** `material` gives each day a share and
   cuts the day's text at it, keeping the start (`text[: shares[d]]`). A
   one-day window like 9 Dec loses the end of the day's turns, so the
   evening's own words (the turn that says what shipped) are dropped.
2. **A merge with no turn that night starts no summary.** `run` only queues
   a project when `record.blocks` finds a turn in the window (`if found:`).
   When the kernel merges after the task's last turn and nothing else works
   on the project that day, there is no call, and the merge only reaches a
   summary if other work turns up within `DAYS`.

## What will be built

- `material`: replace the per-day shares and `CUT` with one length for
  every entry. Entries are each task's instruction line and each turn's
  `said` text; block headers and reports stay whole. The length is the
  largest `n <= SAID` for which the entries, each cut to `n`, fit what
  `MATERIAL` leaves after the head, the day headings, the block headers and
  the reports (water-filling over the entry lengths). When `n < SAID`, one
  line under the record heading says entries were shortened to `n`
  characters and that reports are whole. Every entry keeps its start, so
  every turn and the day's last entry survive.
- `run`: a project is due when its window has blocks **or** reports
  (`reports` is read first). `material` already handles a day with
  reports and no blocks.
- `routines/README.md` (the `summary` line) and the module docstring say
  "every entry shortened" in place of "cut days said so".

## Out of scope

- No "shipped since the summary" list in the Brief (Tom chose prevention).
- No change to `core/record.py` `_turns`/`blocks`, the prompt, `PREVIOUS`
  or the model. No new check, gate or guard. No governance is added.

## Tests (`tests/test_summary.py`, made-up names only; the repo is public)

- **A day over the cap keeps its last entry.** `material` over one day of
  ~240,000 characters in 170 entries, with a distinct last entry: the first
  and the last entry both appear (shortened), output <= `MATERIAL` plus the
  shortening line, and no entry is longer than the stated length.
- The busy-day end-to-end test (`test_a_busy_days_evening_...`) now also
  asserts the last turn's words ("Released to production") and
  "step 169" are in the prompt, instead of `[cut: `.
- **A kernel merge after the task's last turn shows as merged.** End to
  end: the task's last turn is on day 1 and says "ready to merge"; the
  kernel's merge outcome is on day 2 with no turn that day. The night after
  day 2 runs a call for the project, and its prompt carries "merged <sha> to
  main" on day 2.
- Boundaries: a small window stays whole with no shortening line; reports
  past `MATERIAL` stay whole and entries go to length 0 without error (the
  existing reports-past-material test, reworded); reports of another
  project or outside the window stay out (existing test, unchanged).

## Verification beyond the suite

Rebuild the 9 Dec material for the PsyOptimal project on Valor the Captain
read-only (`reach`, `blocks` and `reports` are reads; call `material` and
the model through a local script, write nothing to the ledger). Show only
the release line in the report. If the Captain cannot be reached read-only,
say so in the delivery.
