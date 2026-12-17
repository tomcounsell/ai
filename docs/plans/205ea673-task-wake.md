# A task's turn can wake itself later (task 205ea673)

**Defect, with its case.** On the Bald, 2026-12-17, the cuttlefish build task
d4d8b7e3c254 polled a render quota in-turn (a shell loop every ~8 min) from
13:20 UTC for over eight hours. The 15:03 update was held behind it the whole
time (and, before 95e2d775c, Tom's chats were held too, ~6.5 h). The turn had no
way to wait outside itself: a task turn that ends with no stage signal is
idle and is resumed with `Continue.` at once (`core/serve.py` `step`: `seen`
stays before the step's rows), and `.valor/wake.md` counts only in a chat
session (`core/session.py` `_stage_verdict`: "wake means nothing outside a chat
session").

**Stakes.** A mistake leaves a build asleep longer than meant or awake too
soon; both are visible in the ledger, nothing is stored or merged wrongly, and
the change reverts with one commit.

## What is built

One wake mechanism, extended to tasks. No second scheduler, no new check.

1. **`core/session.py` `_stage_verdict`, non-chat branch.** A `wake.md` from a
   finished turn whose verdict is `idle` (no stage signal) is read with the
   existing `_wake` and recorded as `extra["wake"]`, exactly as a chat's is.
   Beside a stage signal (question, plan, done, stop) or from an unfinished
   turn it is not set and the next prompt says why (the existing `errors`).
   The "compact/wake means nothing outside a chat session" error keeps only
   `compact`.
2. **`core/session.py` `asleep(rows, now)`.** A task is asleep while it has a
   pending wake (`wakes`) not yet due at `now` and nothing owed to it since the
   prompt of its last finished turn, by the rule `chat_waiting` uses for a
   chat: steering the fold still owes (`machine.Fold.steering`: id past
   `steer_since`, not taken mid-turn), or a `feedback.given` or
   `child.reported` row with id past `steer_since`. So a steer written while
   the turn was finishing, after its last tool step and before its
   `turn.collected`, still wakes it at once. Effect outcomes, heard messages
   and quiet rows do not wake it. (`question.answered` cannot arise while a
   task sleeps: a wake beside `question.md` is not set, and a waiting task
   already has no step.)
3. **`core/router.py` `has_step(rows, f, chat, now=None)`.** A task that is
   not a chat session has a step unless `asleep`; `now` is passed to
   `asleep`, `wake_due` and `retry_due`, as those already take it, so tests
   set the clock. `serve._ready` already returns before starting
   anything when `has_step` is false, so the kernel starts no job, holds no
   turn slot, and `_holding` sees nothing for the task: a held update rolls.
   `queue_line` counts it as not ahead. When the wake falls due, `has_step`
   is true and the existing `latest > seen` (or, after a kernel restart, an
   empty `seen`) starts its step on the next `serve_tick_s` wake.
4. **A task's next turn spends its wakes.** In `session.run`, a task turn's
   `woke` lists every pending wake (`spent_as`), due or not, so a task has at
   most the wake its latest turn set; a steered turn that wants to keep
   waiting sets a new one. Its prompt (`next_prompt`) adds `_wake_report`'s
   lines for the owed wakes (the delay, when, the note) without the chat's
   `WAITS` paragraph.
5. **Stage texts.** `skills/sdlc/build.md` and `patch.md`: a turn waiting on
   something outside (a quota, a render, CI, someone else's deploy) ends the
   turn with `.valor/wake.md` (a delay such as `30m`, then a note of what it
   waits on and how to check) instead of sleeping or polling in-turn; a
   steer, feedback or a child's report wakes it sooner; a wake beside `done.md` or a question
   is ignored. `skills/sdlc/channel.md`'s last line says a turn with no
   signal is resumed with `Continue.`, or after the wake it set.
6. **Docs.** The `wake.md` line in `core/signals.py`, the chat-session and
   idle paragraphs of `core/session.py` and `core/serve.py`, and the
   scheduling sentence in `core/README.md`.

## Out of scope

No limit on turn length (that would be a new limit needing Tom's grant). No
`valor-record`/health display of a sleeping task. `post:` and `name:` wakes
parse for a task as for a chat, but the stage texts teach only a delay.

## Tests (`tests/test_wake.py`, `tests/test_serve.py`)

- A build turn that finishes with only `wake.md` `30m` records the wake; with
  `done.md` or `question.md` beside it, or unfinished, it records none and
  says why. (Replaces `test_wake_md_counts_only_from_a_chat_turn_that_finished`'s
  task half.)
- `has_step(..., now=)` is false for that task at +29 min and true at
  +30 min; a chat session's behaviour is unchanged.
- A `message.steered`, `feedback.given` or `child.reported` after the wake
  makes `has_step` true at once; an `effect.outcome` or `message.heard` does
  not.
- A steer written during the turn that `mid_turn` never took (`turn.started`
  read_upto N, `message.steered` N+1, then `turn.collected` with wake 30m):
  `has_step` is true at once and the next prompt carries the steer.
- The woken turn's prompt carries `# Your wake-up` with the note; its
  collected row spends the wake, so the task is not asleep after it, and a
  steered early turn spends the not-yet-due wake too.
- Kernel (`Kernel.schedule` with a real ledger): a sleeping build task gets
  no job and no slot while another ready task starts; after the due time it
  starts. With `restart_due` set and only a sleeping task open, `_holding()`
  is false and the merge rolls.
- Full suite under 5 minutes.

## Loops and debt

Critique 0, review 0: a defect with a recorded case (hard rule 9), reversible,
in well-tested scheduling code. Debt: none added. Governance: none; the turn
asks to be stepped later, nothing is refused or limited.

Rollout: merge, then each Mac's own update job.
