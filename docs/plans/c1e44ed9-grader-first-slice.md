# The grader, first slice: a start read and a finish read, notes only

Proposal (task 582356c33b98, 2026-12-29 revision; kept outside the repo since it
names clients). The request cites "section 8"; in the revised PDF the slice is
section 10, "The first slice" (section 8 there is "Not a second orchestrator",
which this plan also follows). Every bullet of the request matches section 10's
text: two reads, note-only, the client's rooms plus Valor's deliveries to Tom,
prompt unchanged, memory in slice two, replay first. The build re-reads both
sections against the HTML copy before merge. Evidence: the 28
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
2026-12-29, expires 2027-03-29. A firing is a note given: the expiry routine's
firing query (`core/routines.py`, today only `machine.VERDICT_ROWS` with a
`guard_id`) also reads `grader.noted` rows, whose payload carries the guard id. Nothing else here holds, blocks, routes or posts.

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
   chat session sends to a person, after it goes (no hold): the trigger is the
   send's `effect.outcome` row of kind `done` (`core/broker.py`, a `*.send_message`
   or `email.send`). A held, refused or failed send gets no read. It reads the result
   as its reader will (opens the file, PDF or page; checks claims like "live"
   against what it can see) and says which earlier notes the turn acted on
   (`acted`). Runs in the background: nothing waits on it.
5. **Delivery through steering, its own rows.** A note is a `grader.noted` row
   {guard_id, read_id, for_turn, text, quiet: true} on the session it is for
   (the task's own for a start note; the reporting chat's for a finish note).
   Quiet (`ledger.quiet`, as a routine's result in `core/notices.py`): it wakes
   no session, so a note on a chat's own send cannot start a turn. Never a
   `message.steered` and never a `message.delivered`: `machine.fold` reads
   neither new type, so `steering`, `taken`, `spent` and `chat_prompt`'s
   heard-message cut are untouched. The runner's `_deliver` writes untaken notes
   (`session.grader_owed`, beside `mid_turn`) into the inbox as `<id>.advice.md`;
   `skills/valor/hooks/steer.py` gives them to the main agent only, under
   "Valor grader: advice, the turn decides …", never under "Valor steering:".
   After the turn, receipts for advice ids become `grader.taken` rows
   {note_id, turn_id}; `runs._run_turn` writes `message.delivered` only for
   steered ids. A note no turn took is rendered at the next turn's prompt
   (`session.next_prompt`, task and chat alike) as its own section, "# Grader
   notes: advice, the turn decides", then counted taken when that turn ends.
   Caps: one start and one finish note per turn.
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
advice; receipts as before. A chat turn takes a note, and a heard message older
than the note still shows in the next `chat_prompt`; `machine.fold` over rows
with `grader.noted` and `grader.taken` equals the fold without them. A note
wakes no session (task or chat). An untaken note shows in the next prompt
under the grader heading, once. Spec: `graded_chats` absent, `*`, one key; an
ungraded room, a fresh, compaction or "Continue." turn gets no read. Start read
fires once at the third tool call, never after the turn ends. Finish read fires
on a `done` send outcome and on a delivery, not on a held or refused send, and
its note lands on the reporting chat. An empty or failed read writes a
`grader.read` row and no note. The expiry routine counts a `grader.noted` row
as its guard's firing. Guards seed both entries once; report counts taken and
acted.
