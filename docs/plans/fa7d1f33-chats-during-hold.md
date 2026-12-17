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
   restart. Then the chat session answers Tom's messages, and the task
   resumes its session on its next step. Confirm with `python -m core
   health` (no `held`, healthy) and `git log -1` at main's head, a
   `turn.started` for the chat session, and each bridge's log since the
   restart.
2. **The fix (bug, a commit with a test).** In `core/serve.py` `schedule`,
   a due restart (`restart_due`, `python_moved`, an open restart request)
   no longer returns early for every task. It still starts no new task job,
   only a ready chat session's step (`b.chat`), still within `max_turns`
   and in queue order. `_ready` returns whether the task is a chat session
   so `schedule` can filter. A chat job counts as running, so the hold drains when it
   ends; chat turns are minutes long. Module docstring and
   `docs/architecture.md`'s hold paragraph say chats keep being answered.

No new check, gate, limit or timeout. The fix starts work the hold used to
block; it adds nothing that blocks.

## Out of scope

- Ending or bounding the long build turn (a turn time limit is a limit,
  so it is governance). A build turn has no way to sleep and be woken
  (`wake.md` is chat-only), so it polls in-turn. That gap goes in the
  delivery as a product note, for Tom.
- Changing `HOLD_STUCK_S` or the watch: they reported correctly.
- The client task's own work.

## Tests (tests/test_rollout.py, beside the hold tests)

- A merge due with a build turn running: a ready chat session starts, a
  ready build task and a ready routine (background) task do not.
- The same for `python_moved` and for an open restart request.
- A chat job started during the hold keeps the merge held while it runs.
  Once it and the build job have ended, the merge applies (`rollout.restarting`).
- Chat sessions started during a hold respect `max_turns`.
- Existing hold tests (one `rollout.held` row, health's `held`) pass unchanged.

Suite: `tests/test_rollout.py`, `tests/test_restart.py`, `tests/test_health.py`, then the full suite.

## Stakes and rounds

A bug fix (CLAUDE.md rule 9): critique 0, review 0. The ops step is a
service restart the brief allows, with no data touched.
