# The grader, first slice: a start read and a finish read, notes only

Proposal: task 582356c33b98's 2026-12-29 PDF (private: it names clients; the
client is `[client]` here). Its slice is section 10, "The first slice"; section 8
there is "Not a second orchestrator", also followed. The build confirms both
against the HTML copy before merge. Evidence: the 28 stories, task 48937c932e05.

## Grants

Tom, Tom's Desk, 2026-12-29, card "Decide the [client] slice's two read grants
and two last-page choices": "Approved: Grant both read grants for the [client]
slice; grade client messages after they go; cover [client] plus Valor's
deliveries to Tom." Two instances: **grader.start** (a check) and
**grader.finish** (a verification layer), seeded in `core/guards.py`: incident
"the 28 stories, task 48937c932e05: kinds 1, 2 and 5", mission items [1, 6],
granted 2026-12-29, expires 2027-03-29. A firing is a `grader.noted` row; the
expiry routine's firing query (`core/routines.py`) reads those too.

## What is built

1. **Who, per read**: spec field `graded = {"<chat key or *>": [start | finish | deliveries]}`.
   Set in the private specs after the replay: `[client]`'s chats get both;
   #valor-dev gets `["deliveries"]` only: a finish read only on a
   send from a chat turn whose prompt held a task's report (`child.reported` of
   a `notices.ACTED` kind): the grant names Valor's deliveries to Tom, not every
   reply. Absent elsewhere, so merging changes nothing.
2. **`core/grader.py`**: one read is headless `claude -p` (as
   `skills/valor/hooks/summary.py` runs it) on its own gateway grant under the task, tools Read/Glob/Grep (the live transcript
   read as `transcripts.collect` opens a turn's files),
   instructions `skills/sdlc/grader-{start,finish}.md`; inputs as data: the
   request, Tom's answers and corrections, the read's input. At most three
   lines or nothing. Each read writes `grader.read` {read, turn_id, model,
   usd_micros, note_id|null, acted, error}. Start on `claude-sonnet-5-5` (the
   Sonnet kept for `valor:web` on 2026-12-28; 5.6 is not adopted), finish on the
   `reviewer` seat.
3. **Start read** (graded, non-fresh, non-compaction turn holding a new ask):
   tails the live transcript; fires once, at the main agent's third tool call
   in a task turn and at its first in a chat turn (its reply text is its
   reading). A chat note that lands after the send it bore on opens the next
   turn. A turn that ends first gets none.
4. **Finish read**, one per delivery, in the background: only on a chat send's
   `effect.outcome` of kind `done`, since only a chat session sends and a task's
   delivery reaches its reader as the chat's retelling. A held, refused or failed
   send gets none. It reads the sent message and what it names (files, PDF,
   pages, the reporting task's result) as its reader will, and marks which start
   notes of that turn, and of the task whose report it relays, were acted on.
5. **Delivery**: a note is `grader.noted` {guard_id, read_id, text, quiet: true}
   on the session it is for (start: the turn's task or chat; finish: the chat that sent).
   Quiet, so it wakes nothing; `machine.fold` reads neither `grader.noted` nor
   `grader.taken`. `runs._heard` also wakes delivery on a `grader.noted` NOTIFY
   for the task; the turn's `advising` callable (`grader.owed`) runs
   beside `steering`, written as `<id>.advice.md`. `steer.py` lists both file
   kinds; advice goes to the main agent only, under "Valor grader: advice, the
   turn decides", never "Valor steering:"; a subagent writes no advice receipt.
   After the turn the runner splits receipts by what it wrote (`runs.Owed`:
   `written` vs `advised`): `message.delivered` for steers, `grader.taken` for notes.
   An untaken note is shown in the next prompt as "# Grader notes: advice, the
   turn decides", once. Caps: one start and one finish note per turn.
6. **Measure and replay**: `python -m core grader report` (reads, notes, taken,
   acted, cost per room); `python -m core grader replay` runs both reads on the
   stored turns behind the 28 stories (other Macs over ssh). A fresh headless
   session on the `reviewer` seat, given each note and Tom's words as data and
   not the grader's instructions, scores it yes / partly / no; the builder does
   not. Kinds: the 2–25 Dec baseline is task 48937c932e05's method (Tom's
   follow-ups and send-backs, classed into its kinds) rerun over the graded rooms
   only, during the build; the review task on 2027-01-15 reruns it over the same
   rooms for 2026-12-30 to 2027-01-14. Results and story texts go in the private
   folder; counts here. Then specs set, rollout (`docs/rollout.md`),
   first live notes checked. Review 2027-01-15.

## Not in scope

Memory recall (slice two); persona or prompt changes beyond the notes section;
subagent notes; holding any message; the grader starting, stopping or routing
anything. Hard rule 4: the intake judge and the reviewer/blind verifier are
untouched; the finish read never gets the diff or plan.

## Tests

steer.py: advice gets the grader heading only; a mixed inbox gives each its
heading; subagents get steers, not advice; a mixed inbox's receipts give one
`message.delivered` and one `grader.taken`, never crossed. Fold with grader rows
equals fold without; a heard message older than a taken note still shows in
`chat_prompt`; a note wakes no session. A note written mid-turn, with no steer,
reaches the inbox before the next tool call. `graded` absent, `*`, one key; a
#valor-dev task gets no start read and its delivery a finish read. An ordinary #valor-dev reply gets no read; a
relayed delivery gets one finish read and one note, and no read runs on the
task's own delivery. Start read at the third tool call (task) and first (chat), once; fresh, compaction and
"Continue." turns none. Finish read on a `done` send, not a refused one. Failed
read: a row, no note. Untaken note in the next prompt once. Expiry counts a
note as a firing; both guards seeded once.

## Results (2026-12-30)

Proposal check: the slice above matches the revised PDF's section 10 text as
read at build (the HTML copy was not on this Mac). Replay, 30 cases from the
record (28 stories; 2 and 10 read twice), verbatim, scored by a fresh session:
first instructions, 5 yes / 5 partly / 20 no (silent on 8); revised once, on the
same cases, 8 yes / 12 partly / 10 no, never silent. By story, kinds 1, 2 and 5
(22 stories): 8 yes, 10 partly, 4 no; kind 4 (memory, slice two): 0 yes, 1
partly, 4 no. On two deliveries Tom accepted, it still wrote a note each (both
about real gaps). Baseline, graded rooms, 2-25 Dec: 5 stories of kinds 1, 2, 5.
Cases, notes and baseline are in the private folder.

