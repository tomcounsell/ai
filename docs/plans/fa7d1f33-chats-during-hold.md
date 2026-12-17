# The Bald held for hours: chats are answered while a rollout waits

## What happened (observed 2026-12-17 21:36–21:50 UTC, ssh valor-the-bald)

- Merge 1557f0c3 (with f7995de3e, which changes `core/call.py`) is a restart
  class merge. At 15:03:02 UTC the kernel started holding new jobs
  (`rollout.held`, ledger id 41624), waiting for every foreground job to end.
- One foreground job was running: a client build task's turn (d4d8b7e3c254),
  started 13:20 UTC. It has polled an external render quota in-turn for over
  eight hours (a shell loop, one model call every ~8 minutes at ~467k tokens
  of context). Turns have no time limit, so the hold has no end.
- While held, `Kernel.schedule` returns before starting anything. Since
  15:03 UTC no turn has started on the Bald: four Slack messages from Tom
  in a team chat (15:05–15:08 UTC) were bound to a new chat session that
  never ran, so they have had no answer for 6.5 h; a summary routine, a verify
  routine and the 03:00 update request also wait. After 6 h
  (`health.HOLD_STUCK_S`) health reads `held … stuck` and the watch holds the
  nightly updates. `--fix` cannot end a running turn, so it could not fix it.
- The services' last exit status 1 / -15 is the previous processes killed by
  the 11:28 UTC rollout restart (`rollout.ended` 37872 lists every bridge
  connected). All are running now. Build checks each bridge's log for errors since then.

The hold works as designed. The defect is that it holds chat sessions too:
one long build turn silences every chat the Mac serves.

## Build

1. **Bring the Bald back (ops, first).** `launchctl kickstart -k
   gui/$UID/com.valor.kernel` on the Bald. The new kernel's `recover` ends
   the long turn `interrupted` and reaps its processes. No job runs, so the
   held merge and the open 03:00 update request roll to main's head with a
   restart. Confirmed by: on the Bald's ledger, a `rollout.restarting` row
   whose `covers` or `effect_id` names effect 501790958f75 (sha 1557f0c3) and
   a `rollout.ended` for update request d3cc6b8ad74e. The ledger must not
   show a later `rollout.held`. `git -C ~/src/ai rev-parse HEAD` must equal
   `git ls-remote origin main`, and `python -m core health` must show no
   `held` and be healthy. A `turn.started` for the team chat's session
   (task 03947e7eb388) must follow, and each bridge's log since the restart
   must be clean.
2. **The client task afterwards.** Its next step resumes its session with
   `Continue.`; if it polls in-turn again, it holds the next restart-class
   merge for as long. Build watches its first turn after the restart (its
   transcript's tool calls). If it is polling again, the delivery says so
   as an open risk and recommends the session it reports to steer it to
   end the turn and pick the work up later. The risk is reported either way,
   since the next long poll recreates the hold for build tasks.
3. **The fix (bug, a commit with a test).** In `core/serve.py` `schedule`,
   while a merge waits (`restart_due`) or the interpreter moved
   (`python_moved`), the scheduler no longer stops looking at tasks. It
   calls `_ready(conn, task_id, chat_only=True)`, which returns `None` for a
   non-chat task before it starts anything: before `_recollect`,
   `_provision` or an AT_ONCE step (judge, clarify, merge). It reads the
   Brief first for that, and `_ready` starts all three of those jobs itself.
   A chat session's ready step starts as before, within `max_turns` and in
   queue order. An open restart request (`self.restarting`) still returns
   early as today. It is bounded by `restart.CANCEL_AFTER` and the
   routine's wait, and after `restart.drained` the Mac restarts, killing
   any chat turn started then. A chat job counts as running, so the hold
   drains when it ends. `roll` runs before `schedule` in each tick, so once
   the last job ends the merge applies before any new chat starts. Module
   docstring and `docs/architecture.md`'s hold paragraph say chats keep
   being answered during a merge hold.

No new check, gate, limit or timeout. The fix starts work the hold used to
block; it adds nothing that blocks.

## Out of scope

- Ending or bounding the long build turn (a turn time limit is a limit,
  so it is governance). A build turn has no way to sleep and be woken
  (`wake.md` is chat-only), so it polls in-turn; named for Tom in the
  delivery.
- Changing `HOLD_STUCK_S` or the watch: they reported correctly.
- Chats during a restart request (above).

## Tests (tests/test_rollout.py, beside the hold tests)

- A merge due with a build turn running: a ready chat session starts; a
  ready build task, a ready routine task, a task in JUDGE and in MERGE
  state, an uncollected task and an unprovisioned non-chat task start
  nothing (no job, no row).
- The same for `python_moved`.
- An open, undrained restart request: no chat session starts (unchanged).
- A chat job started during the hold keeps the merge held while it runs.
- Same tick: the build job has ended and a chat is ready, so the tick
  writes `rollout.restarting` and starts no chat (roll before schedule).
- Chat sessions started during a hold respect `max_turns`.
- Existing hold tests (one `rollout.held` row, health's `held`) pass unchanged.

Suite: `tests/test_rollout.py`, `tests/test_restart.py`, `tests/test_health.py`, then the full suite.

## Stakes and rounds

A bug fix (CLAUDE.md rule 9): critique 0, review 0. The ops step is a
service restart the brief allows, with no data touched.
