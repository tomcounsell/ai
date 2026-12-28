# Mission and success metric: Tom's edits, and marking jobs used

Tom, #valor-product, 2026-12-28, thread 1798464597.212289 (messages
1798464597.212289, 1798467933.907759, 1798467942.137319): "The old metric
counts where merged work lands. It can't see ops work, and it doesn't show
how much you needed me or whether anyone used the result. Please make these
edits as written." The Sheets (items 13-15, 17) and the routines pass (18)
are other tasks; this one is the repository and item 16.

## What is built

1. **Doc edits, word for word from the thread.** Copy each quoted string
   out of the Slack message itself, not from a retyping:
   - `docs/mission.md` and `README.md`: Mission opening (1), item 1's last
     sentence (2), new item 7 (3), the acceptance question (4; README's
     one-line form too).
   - `docs/mission.md` only: "less of their attention" and "took more of
     that person's attention than doing it themselves" (5); the two new
     Evidence items at the top, "Finished without Tom" and "Nothing dropped
     by accident" (6); "six kinds of evidence" and "It is hard to perform
     against" (his second "5", i.e. 7). `docs/architecture.md`, The
     attention log: the quote becomes "hard to perform against".
   - `docs/business.md` "seven items" (8); `docs/sdlc-state-machine.md`
     opening sentence (9); `skills/sdlc/roles/ops.md`: the "Slips and cuts"
     bullet under "Your private notes, fewer questions, learned trust" (10),
     End-of-day sweep wording (11); `docs/routines.md` Expiry (12).
   - Tom's steer, 2026-12-28 15:04 UTC (1798470288.108969): the same
     bullet gains that a nudge or ask for help is short and simple, says
     what is in it for them and gives the reason with "because".
   - Tom's steer, 2026-12-28 15:47 UTC (1798472852.574949): beside the
     urgent-and-important rule in `persona/voice.md`, a notice that needs
     no response starts with "FYI:", and little FYIs wait for the weekly update.
2. **Rule 7.** `CLAUDE.md` rule 7's text becomes exactly `Dropped (Tom,
   2026-12-27)`, as he wrote it, with no full stop (`7. Dropped (Tom, 2026-12-27)`).
   Nothing else in the file changes. `persona/governance.md`: take out
   "; real work outnumbers work on Valor itself". The persona renders from
   these files, so no other rendered copy exists. Nothing else in force
   states rule 7 or the over-half share. The grep turned up: the plans
   `docs/plans/strip.md` and `docs/plans/site-revamp.md`, which are
   historical records, and `site/old/rules.html` and `site/old/alignment.html`,
   the archived old site at /old/. All four stay as they are and are listed in
   the report. No test, product-sheet skill text or routine text states either.
   Item 2's old sentence is also paraphrased in two docs that cite it as in
   force. Both become "neither Tom nor a client's lead coordinates the gaps":
   `docs/architecture.md` (recovery, "Mission item 1: Tom never coordinates
   the gaps between steps") and `docs/bridges/telegram.md`'s mechanism table
   ("Tom ... never coordinates the gaps"). `docs/mission.md`'s "No delivery
   was used" sits under "Limits on what the first numbers show". It describes
   the 2026-10 demonstration and baseline runs, so it is historical, stays,
   and is listed in the report.
3. **Marking jobs used (item 16).** Reuse the existing record:
   `delivery.used` (`core/outcomes.py` `mark_used`), which `status` and
   mission.md's "Working results in real use" already read. A fact on the
   person would be a second mechanism for the same thing (hard rule 4). The
   gap is that a chat session can't write the row (only `python -m core
   used` can). The smallest change is one more `valor-record act` verb:
   `valor-record act used TASK --pointer WHERE --by WHO [--via HOW]`.
   - `core/gateway.py` `ACTS` gains `used`. `tools/valor_record.py` gains
     the parser, the `act_request` names, and its docstring line.
     `tools/chat_tasks.py` gains `TaskUsed`, which calls `mark_used(note=pointer,
     by, via)`, and its `lookup` finds an earlier identical mark by the same
     `by` and note. `TaskUsed` is added to `performers()`. `core/serve.py`
     `recover()`'s `kernel_types` gains `task.used`, so a `task.used` intent
     left dangling by a kernel kill is settled like the other four.
   - `TaskUsed` overrides `refuse` and `_child`, so it takes any task on the
     Mac's ledger, not only those reporting to the session. Unknown tasks and
     tasks with no delivery fail as `mark_used` already makes them fail. It adds
     no refusal of its own.
   - Guidance: the `skills/sdlc/converse.md` act list gets the command, and
     `ops.md` gets a line saying when to use it, in Tom's item 6 words: a job
     is "one request that someone outside Valor has used", marked with a
     pointer to what shows it (their message, the artifact in use). A merge or
     a thanks alone is not use. A mark cannot be taken back, so when unsure, do
     not mark.
   - The text saying use is "written only by `python -m core used`" is
     updated in `core/outcomes.py`, `docs/data.md` and `docs/mission.md`.
     Mission.md's "No delivery is marked used yet" is updated to match what
     the backfill leaves.
4. **The backfill.** For tasks delivered from 2026-12-21 on, on all four Macs
   (Cowboy locally; Pirate, Captain and Bald over ssh as `valorengels`), read
   the ledgers and chats. A job is marked only when the record shows it is
   "one request that someone outside Valor has used" (Tom's item 6): a message saying so, feedback acting on
   it in real work, or the artifact found in use. The mark is `python -m core
   used TASK --by <who> --via "backfill from the record" --note <pointer>` on
   the Mac that holds the task. The report lists each mark with its pointer,
   the near-misses left unmarked and why, and any Mac that couldn't be read.
   Client names go only in the ledger rows and the report, never in the repo.

## Out of scope

The Sheets, the five-week back-reading, the backlog item and the routines
pass (other tasks). Any check, gate or score, since Tom said "None of this is
a check or a gate". Editing other docs that quote the old acceptance
question in their own terms (`docs/business.md`'s business form) beyond
items 1-12.

## Governance

Adds none. `TaskUsed` writes a record that nothing reads to decide anything
(`core/outcomes.py`: "Nothing reads it to decide anything"), and it inherits
no reporting refusal.

## Tests

`tests/test_act.py`:
- A `task.used` intent left dangling is settled by `recover()` from its
  `delivery.used` row.
- A session's `act used` on a delivered task writes one `delivery.used` row
  carrying the pointer as `note`, with `by` and `via`. The same act twice
  writes one row.
- It works on a task that doesn't report to that session.
- A task with no delivery, and an unknown task, each fail with the reason
  printed. The parse test covers `act used`.

The touched files' tests and the full suite pass under 5 minutes. A grep
confirms each of Tom's quoted strings appears verbatim and the old strings
are gone.

## Report

The commits; each place rule 7 was found and what happened to it; the marks
with their pointers; and what in Tom's wording looks off:
- The duplicated "5" (it should be 7).
- In item 11, "that person" reads as the person the slip lands on, while item
  10 nudges the person who slipped.
- The acceptance question now names a client's lead, but its "reflects good
  judgement" clause is still read only from Tom's feedback ledgers.
- He dates the decision 2026-12-27 though the thread is 2026-12-28 UTC.
- The two new Evidence kinds have no entry under "How each kind of evidence
  is read". His wording adds none, so none is written.
- Rule 5 stays as written, as he said: a task is done when Tom used it. Only
  the new metric counts a client's use. The report says so, so the two aren't
  read as being in conflict.
