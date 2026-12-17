# Settled questions are superseded with their answer

A bug fix (hard rule 9): one commit with a test. This page exists only
because the plan stage asks for one.

## The defect

Observed by the P-055 review (task 6cafd75f, 2026-12-18): on one Mac, a
client project's lead still has 7 `question` facts from 12-03 to 12-05
live, though at least 3 were settled by 12-07. The dossier and the
private notes still list them as open, so a later turn could ask again.

**Cause (guidance, `skills/sdlc/roles/ops.md`).** "Fewer questions" says
to hold what is left as a `question` fact, but nothing says what happens
once it is answered. The end-of-day sweep covers "every promise and open
loop" (a next step or a date), which reads as `owed` and `ask` loops; the
persona's one closing rule is `owed` → `delivered`. No code builds the
sweep or the notes: a turn follows ops.md with `valor-record facts`, so
the fix is in ops.md.

## What will be built

1. `ops.md`, "Fewer questions": once a held question is answered (in a
   chat, a call, or by what was then done), supersede its `question` fact
   with a `decision` fact stating the answer, dated, its source citing the
   message or record where it was settled. `decision`, because the notes
   keep the decision log by job or item, and an answer is that.
2. `ops.md`, "End-of-day sweep": the same pass supersedes every held
   question the day's record shows answered, so none stays open.
   One mechanism (`fact supersede`), no new check, no code.
3. Test: `tests/test_kernel.py`'s P-055 ops-role test asserts both lines.
4. Data, on the Mac that holds that project: list its `question` facts,
   find each one's settling message or record (chat history, the notes
   Doc, decisions, tasks), and supersede only those with evidence, each
   citing it. Unresolved ones stay. No client name in the repo or commit.

## Out of scope

A code change to `facts` or the dossier (none is at fault); `ask` facts
(the brief's case is questions); persona/conduct.md (at its word limit,
and the role text carries the sweep).

## Tests

The ops-role test passes with both lines; the full suite stays green and
under 5 minutes. The data step is verified by `valor-record facts --kind
question` on that Mac listing only the unresolved ones afterwards.
