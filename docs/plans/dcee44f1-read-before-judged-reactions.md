# A heard message judged meant for Valor after the session read it gets no reaction

Bug fix (task dcee44f1). Hard rule 9: a fix and a test; this file exists
because the pipeline's plan stage asks for one.

## Cause

In a mentions-only team chat, an untagged message is bound `heard` and
asked `intake.addressed` in a job of its own (`serve.react`). Meanwhile
the chat session reads it: a later mention's steer, taken mid-turn,
carries every heard message before it (`session.mid_turn`), and the next
prompt reads the rest (`chat_prompt`). When the judgement answers
`engaged` after that, `intake.address` (core/intake.py, the `_read(rows,
item["id"])` branch) returns the label and writes nothing: no steer (right,
it was read) but also no 👀 and no owed done. `reactions.owe` cannot cover
it either, since it only owes for `seen` rows, and none was written. So
the message stays `heard` with no reaction forever, while its content was
handled.

In a burst the judgements are slow and many run at once, so the session
reads the later messages before their answers land. That fits the report:
the burst's early messages carry a done and the later ten have nothing.
The live ledger of that chat is outside this task's reach, so the label
those ten got is inferred, not observed. The other way to end with
nothing, an answer of `none`, is by design.

## Fix

In `intake.address`, the already-read branch, for `engaged` only (the one
label that earns 👀 when steered; `mistake`/`offer` stay unmarked by
design): write the 👀 as a steer's binding does
(`reactions.on_bound(..., "steer")`) and owe its done at once
(`reactions.acknowledge`) with an outcome saying the session read it
before it was judged meant for Valor. The done is owed now because the
turn that read it either has been collected already or does not count a
`seen` row written after its prompt; a running turn's own `owe` then
skips it (already owed). Still no second steer. One new constant for the
outcome text beside `ACKNOWLEDGED`. No new check or gate: it writes the
rows the steered path already writes.

## Out of scope

- `mistake`/`offer` steers getting no 👀 (documented design).
- Judgements that fail `UNANSWERED_RUNS` times leaving a message heard.
- Backfilling reactions on the ten past messages.

## Tests (tests/test_addressed.py)

- Extend `test_a_message_the_session_already_read_is_not_steered_again`:
  both cases (read by a finished turn; taken mid-turn with a mention's
  steer) now have one 👀 `seen` row and a `done` owed with the new outcome,
  still no steer, and `reactions.pending` gives that message a `done`.
- The same with `Port("none")`, `Port("offer")` on an already-read message:
  no reaction rows (the reach stays at `engaged`).
- A running turn that read it is then collected (`reactions.owe`): no
  second done owed.
- Unchanged: `react` on a read message still owes only its done (no 👀).
- `tests/test_addressed.py` and `tests/test_reactions*.py`, then the full
  suite under `-n auto`.
