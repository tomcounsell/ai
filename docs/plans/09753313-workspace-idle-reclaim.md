# Workspace reclaim: finished within hours, idle after 5 days, revived on contact

Task 09753313581d. Tom, #valor-dev, 2026-12-17: "a routine that clears
valor-tasks folders that are no longer needed. within hours if known for
sure. and if unknown and waiting, after 5 days of no activity, allowing
re-creation by the top agent if something is attempted to revive".

## What is there today (observed on the Captain, 2026-12-17 09:30 UTC)

The one cleanup is `Kernel.reclaim` (`core/serve.py`). Every
`RECLAIM_EVERY_S` (10 min) it calls `workspace.reclaim` on each task in
`RECLAIMABLE`, skipping a task with a job or services here. It removes only
a stopped, merged or ended task, and only `RECLAIM_AFTER_S` (24 h) after it
entered that state. It removes the whole folder, `checks/` and `pg/`
included (services are stopped first). It never removes:

- a chat session (state `clarify` for its whole life);
- a task waiting on an answer (`waiting`);
- an open task that went idle.

The 24 h pass kept up. No finished task older than a day had a folder. The
108 entries were:

- 37 tasks that finished within the last day (one heavy day of two client
  projects), about 38 GB by `du`;
- 65 chat sessions, 8.5 GB, the oldest quiet since 26 Oct;
- 2 waiting tasks (2.2 GB, one waiting since 8 Dec);
- 1 build;
- `cache`, `bin` and `specialists`.

Removing the 35 finished folders that were safe to remove (with
`python -m core workspace remove`) took the Captain from 3.1 GB to 21 GB
free. One other folder had already been reclaimed by the kernel, and the
task merged minutes earlier was left. `du` overstates a folder: its
virtualenv and node_modules share blocks with the uv and pnpm caches. No
orphan folders were found.

## What changes (in `Kernel.reclaim` and `workspace.reclaim`, no second mechanism)

1. **Finished: within hours.** `RECLAIM_AFTER_S` goes from 24 h to 2 h. A
   merged, ended or stopped task's folder goes within about 2 h 10 min.
2. **Idle: after 5 days.** A new `IDLE_RECLAIM_AFTER_S` = 5 days.
   `workspace.reclaim` with `idle_before` also removes an open task (any
   state, chat sessions included) when all three hold:
   - its latest non-`ledger.quiet` row is older than `idle_before`;
   - it has no retry or wake due (`router.retry_due`, `session.wake_due`);
   - the kernel runs no job or services for it (checked as today).

   This is all under the task lock, as today.
3. **Its branch is kept.** Before removing a task that has not merged,
   `workspace.reclaim` copies the task's refs into the shared cache
   (`cache/<repo>.git`, outside the folder), under
   `refs/valor/kept/<task>/{mirror,origin}/…` and `…/repo/<work branch>`.
   The cache already holds most of the objects, so the copy is small. The
   `workspace.removed` row records the kept head. A merged task keeps
   nothing: its work is on the target branch.
4. **Revival.** `Kernel._ready` provisions a task that has no workspace
   only when one of these holds:
   - it was never provisioned (as today);
   - a non-quiet row came after its latest `workspace.removed`: a steer
     (`valor-record act steer`), an answer, feedback, or a chat message
     to a chat session;
   - a retry or wake is due.

   A waiting or quiet task is therefore not re-made the moment it is
   cleared. When kept refs exist, provisioning uses the task's earlier
   `base_sha` (from its last `workspace.provisioned` row). It puts the
   kept refs back in `kernel.git` and `origin.git`, checks out the work
   branch at its kept head, and deletes the kept refs.
5. **Resume from the record.** `session.next_prompt`'s "Your workspace
   was rebuilt" says what was kept and what was lost:
   - **Kept:** the branch at `<sha>` (for an unmerged task), the ledger,
     memory, facts and chat history.
   - **Lost:** uncommitted changes, the conversation, the task's database,
     and check logs.

   A chat session revived gets the same note beside its instruction. It
   points to `valor-slack`/`valor-telegram read` and `valor-record` for
   what came before. Setup reruns at provisioning, as it does today.
6. **Docs.** `docs/workspace.md` (the reclaim paragraph) and the
   `serve.py` comment state both rules and revival.
   `docs/harnesses.md` and `docs/sdlc-state-machine.md` (feedback after
   reclaim) say that unmerged work now comes back. `docs/routines.md`'s
   stale "Workspace reclaim" routine line names the kernel pass.

`python -m core workspace remove` stays finished-only (Tom's manual
command). No new check, gate or guard: this widens what an existing
cleanup removes and adds a re-make path.

## Out of scope

- Caches (uv, Homebrew, pnpm), models, Postgres data, backups, apps and
  `~/src`.
- The Captain's other disk use beyond `~/valor-tasks`.
- Changing what `du` reports.

## Tests (in `tests/test_reclaim_reopen.py` and `tests/test_serve.py`)

- A merged task's entry 2 h 5 min ago is reclaimed by `Kernel.reclaim`;
  one 1 h 55 min ago is not.
- A waiting task whose last row is 5 days plus a minute old is reclaimed;
  4 days 23 h is not; one with a job running here is not; a quiet row
  (a reaction) does not count as activity.
- A chat session quiet for 5 days is reclaimed, and one with a wake due is
  not.
- After an idle reclaim, `_ready` does not provision it again: no job
  starts. A steer (`message.steered`), then `_ready`, provisions it. The
  repo is on its work branch at the kept head with its unmerged commit,
  the mirror holds its kept refs, the kept refs are gone from the cache,
  and the next prompt says "rebuilt", names the kept sha and carries the
  steer. A scripted turn then runs in the new workspace.
- A chat message to a reclaimed chat session revives it, and its prompt
  carries the message and the rebuilt note.
- The existing ENDED case of
  `test_feedback_after_reclaim_provisions_a_new_workspace_and_a_new_session`
  changes: an ended task's unmerged commit now comes back. The MERGED case
  is unchanged (target head, no kept refs).

## Rollout and report

Merge, then each Mac's update job (`launchctl kickstart
gui/$(id -u)/com.valor.routine.update`); the Captain holds until running
jobs end. After the first reclaim pass on each Mac, record its free space
and the folders it removed (kernel.log, "removed its finished workspace" or
"removed its idle workspace"). Report in plain lines for the #valor-dev
thread:

- free space before and after;
- the cause;
- what changed;
- what is kept and lost on revival.
