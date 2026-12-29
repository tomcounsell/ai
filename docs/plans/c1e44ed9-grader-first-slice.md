# The grader, first slice: a start read and a finish read, notes only

Proposal (task 582356c33b98, 2026-12-29 revision, section 10 / "The first
slice"; kept outside the repo since it names clients). Evidence: the 28
stories of task 48937c932e05. Client names are kept out of this repo, so the
first client is written `[client]` here; the verbatim card text is in the
private project folder beside its spec.

## Grants

Tom, Tom's Desk, 2026-12-29, card "Decide the [client] slice's two read grants
and two last-page choices": "Approved: Grant both read grants for the [client]
slice; grade client messages after they go; cover [client] plus Valor's
deliveries to Tom." Two instances, one grant each: **grader.start** (the start
read, a check) and **grader.finish** (the finish read, a verification layer).
Each is ledgered in `core/guards.py` SEEDED: incident "the 28 stories, task
48937c932e05: kinds 1 (called done, and it wasn't), 2 (one reading, no
check) and 5 (a rule missed under load)", mission items [1, 6], granted
2026-12-29, expires 2027-03-29; a firing is a note given (`grader.read` with
a note). Nothing else here holds, blocks, routes or posts.

## What is built

1. **Who is graded** (`workspace.Spec`): a spec field `graded_chats`, a list of
   chat keys (`*` for all the spec's chats). A chat session in one, and any
   task reporting to that session, is graded. Set only in the private specs,
   after the replay: all chats of `[client]`'s spec (runs on its own Mac), and
   the engineering room in Valor's. Absent everywhere else, so merging changes
   nothing.
2. **One read runner** (`core/grader.py`, new; nothing existing follows a
   running turn from outside). A read is headless `claude -p` (reused as
   `skills/valor/hooks/summary.py` runs it), on its own gateway grant under
   the task (`gateway.issue(task, read_id)`, retired and drained after, cost
   from `spending.turn_spent`), cwd the task's workspace, tools Read, Glob,
   Grep, WebFetch only. Instructions: `skills/valor/grader/start.md` and
   `finish.md`. Inputs as data: the request and Tom's answers verbatim, Tom's
   corrections (the rubric), and the read's own input. Output: at most three
   lines, or nothing. Every read writes one `grader.read` row {read, turn_id,
   model, usd_micros, note|null, acted, error}. Seats: start `claude-sonnet-5-5`
   (5.6 is not adopted), finish `reviewer` (Opus 5.5).
3. **Start read**: `runs._run_turn` takes an optional `grading` beside
   `steering`; for a graded, non-fresh, non-compaction turn whose prompt holds
   a person's new ask (a task's first working turn; a chat turn woken by a
   heard or steered message), it tails the live transcript and, at the main
   agent's third tool call, starts the read on the transcript so far. Once per
   turn. A turn that ends first gets no start read.
4. **Finish read**: on a graded task turn that leaves a delivery, stop or
   question for a person (from `signals.collect`), and on each message a graded
   chat session sends to a person, after it goes (no hold). It reads the result
   as its reader will (opens the file, PDF or page; checks claims like "live"
   against what it can see) and says which earlier notes the turn acted on
   (`acted`). Runs in the background: nothing waits on it.
5. **Delivery through steering**: a note is a row on the session it is for (the
   task's own for a start note; the reporting chat's for a finish note).
   `session.mid_turn` renders it into the running turn's inbox as
   `<id>.advice.md`; `skills/valor/hooks/steer.py` gives it to the main agent
   only, under its own heading, "Valor grader: advice, the turn decides …",
   never under "Valor steering:"; the receipt and `message.delivered` are
   reused. A note the turn did not take opens its next turn (and wakes a chat
   session, as a report does). Caps: one start and one finish note per turn.
6. **Measure**: `python -m core grader report [--since]` from the ledger: reads,
   notes, taken, acted, cost, per room. The baseline (kinds 1, 2, 5 in the
   graded rooms, 2–25 Dec) goes in the private folder; the review is 2027-01-15.

**Replay before go-live**: `python -m core grader replay` runs both reads on
the stored transcripts of the turns behind the 28 stories (other Macs over ssh);
per story: would the note have said what Tom said (yes / partly / no), with
the note. Results and the story texts in the private folder; a count here.
Then the private specs are set, merged code rolled out to the four Macs
(`docs/rollout.md`), and live notes checked on the first real turns.

## Not in scope

Memory recall (slice two); any change to the persona or prompt beyond the
note's own section; subagent notes; holding any message; the grader starting,
stopping or routing anything; the state machine reading grader rows.

## Hard rule 4 (the three code checks)

The start read reads the reading the turn took (its transcript); the intake
judge (`intake.underspecified`) reads only the request before any turn and is
untouched. The finish read reads the delivered result and is never given the
diff or the plan; the reviewer and blind verifier are untouched and grader rows
are not verdict rows.

## Tests (documented behaviour)

steer.py: an advice file gets the grader heading and no "Valor steering:" text;
a mixed inbox gives each its own heading; subagents get Tom's messages but not
advice; receipts as before. `machine.fold` is unchanged by grader rows. Spec:
`graded_chats` absent, `*`, one key; an ungraded room, a fresh, compaction or
"Continue." turn gets no read. Start read fires once at the third tool call,
never after the turn ends. Finish read fires on a delivery and on a sent chat
message, never before the send, and its note lands on the reporting chat. An
empty or failed read writes a row and no note. `mid_turn` renders an untaken
note into the next turn; report counts taken and acted. Guards seed both
entries once.
