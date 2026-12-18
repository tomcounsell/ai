# Each Mac reviews its open work nightly; Tom's Desk holds every wait on Tom

Task f5683c8d. Tom, via the operator at the Cowboy, 2026-12-18: every open
question on Tom's Desk; a nightly routine, each Mac reviewing its own active
threads, Valor deciding what stays open; others reminded in their DMs; a
question's default acted on at its deadline, never "keep holding" (c0261b6b,
22 h). Rule 2, mission item 6. No check, gate or approval is added.

**Premise (observed 2026-12-18).** Ended sessions keep wakes that never fire,
and `record.waits` still lists them: #valor-dev's bcfdda8e1251 ended
2026-11-20 holding four asks on Tom. That is why `todo.asks` cuts post waits
at `board.STALE_DAYS`, which also hides live asks. `wake.md` cannot clear a
wake. `notices.hears` sends reports to ended sessions, which nobody reads.
`intake.operator_chat()` is None on the Captain, Bald and Pirate (read over
ssh), so a report with no chat-session hearer there is written quiet.

## Build

1. **`routines/review`**, 02:00 on every Mac, runner `review`, `ceiling =
   "act"` (it opens sessions and stops relayed tasks). Over `Spec.all()`
   (this Mac's ledger holds other Macs' projects too): open non-chat tasks
   (`tasks.open_ids`, no call or routine run) waiting on a question or with
   a last row a day old; live chat sessions with post wakes, or of a project
   placed elsewhere; ended sessions with post wakes (`record.waits`). Hearers
   are resolved and sessions opened first; then each Mac writes its `review`
   reports (`review:<Bangkok date>`; `wakes:<session>` once ever for an ended
   session) in one transaction. Each item gives its state, its hours and Tom's
   working hours waited, its deadline (stated, else 9 of Tom's working hours,
   24 h for anyone else), and its project's Mac.
2. **Placement.** No session of a chat whose project is placed elsewhere is
   ever opened here. `hears`, for every kind (`ended` included), goes past
   an ended session to its chat's live session found by `intake.chat_session`
   and never opens one. `request` and the runner open one only for a project
   placed here. Otherwise the hearer is the operator session, and where there
   is none (three Macs) the runner relays the item over ssh to the project's
   Mac. There, `python -m core review --relayed` writes it on the project's
   first chat's session, which re-asks Tom there and sets the wake; the task
   here is stopped (`by="valor"`, why "handed to <Mac>").
3. **`record.waits`** omits an ended session's wakes once its `wakes:` report
   exists. **Desk**: `asks` drops the `STALE_DAYS` cut.
4. **`wake.md` `drop post: <id>` / `drop name: <word>`** removes that wake.
5. **The 7-day stale flow goes**: `STALE` in `notices.owe`, the stale lines in
   `board.text` and `snapshot`, and the converse sentences. The board keeps its
   `covers` stop.
6. **`converse.md`**, one paragraph on a `review` report. Per item:
   - settled: stop it, or drop its wake;
   - another Mac's project: hand on with `act steer --in --from <the asking
     message>`, `--text` the question, default and deadline; then stop it;
   - waiting on Tom: the wake note is his Desk row, re-set a day on;
   - waiting on anyone else: a DM reminder in their daytime;
   - past its deadline: answer with the stated default (`--by valor --via
     "nightly review"`) and say so where it was asked; a one-way door keeps
     waiting, on the Desk;
   - a wrong-Mac session drops its wakes and ends.
   Nothing is posted at night unless an item needs it; "keep waiting" is never
   a default.

`routine.toml` need: Tom 2026-12-18; c0261b6b; bcfdda8e1251's orphaned wakes.
Out of scope: TaskStart on the project's Mac (a separate bug fix), Desk tabs
(6aaf3f4b). Build on whatever main holds; Done waits on 6aaf3f4b live.
Accepted: a default acts up to a day late. In the delivery for Tom: the
7-day follow-up (his 2026-11-06 ask) is removed.

## Tests

- Runner: one report per waiting task with `child_id`; none for a fresh task, a call or a routine run.
- Runner: a live session with post wakes reports from itself; one of another Mac's project reports without wakes.
- Runner: a second run on the same date writes nothing; sessions are opened before the transaction.
- Text: Tom's item gives hours, working hours and 9 h; anyone else's 24 h; both say a one-way door waits.
- Ended session here: its `wakes:` goes to the chat's live or newly opened session, once; `waits` stops listing it.
- Elsewhere: an ended session or an `ended` report of another Mac's project opens no session here.
- No operator session: the item is relayed over ssh (faked), and the task here is stopped.
- `hears` on a task under an ended session gives the live session; `waits`/`asks` open none.
- `drop post:` and `drop name:` remove only that wake.
- Desk: an 8-day post wait in a live session stays.
- `owe` makes no `stale:`; the board text has no stale line.
- `test_kernel`: converse names the review paragraph and `drop`.

## Rollout and done

Merge, `/update` the four Macs, run `python -m core routine review` by hand
on each, and read the Desk back before Tom is asked to look. Done when a
nightly run on each Mac closed or kept every item and Tom found every wait
on him on Tom's Desk, dated (rule 5). Stakes: sessions stop tasks and answer
Tom's questions with defaults; a stop or answer is not undone by a revert.
