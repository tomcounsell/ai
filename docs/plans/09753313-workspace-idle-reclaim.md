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
   state, chat sessions included) when all of these hold, under the task
   lock:
   - its latest non-`ledger.quiet` row is older than `idle_before`;
   - it has no retry or wake due (`router.retry_due`, `session.wake_due`);
   - it has no unresolved effect of its own (an `effect.intent` or
     `effect.held` with no `effect.outcome` or `effect.refused`, read as
     `tasks.status` folds effects). The performers read `b.mirror` and
     `b.workspace`, and a declared send's file sits in the workspace;
   - no other task's unresolved effect names a path under its folder (a
     session's held send of a reporting task's PDF). This is one query over
     open effect rows.
3. **Settle before an idle reclaim.** `self.services` is released only
   when a task settles (`router.SETTLED` or merge), so a chat session
   (always `clarify`) and an idle harness-state task keep their
   `services:<task>` claim and Postgres/Redis up. `Kernel.reclaim` skips
   only a task with a running job (`self.jobs`). For an idle-eligible
   task it calls `self.settle(task_id)` first (services down, claim
   released), then `workspace.reclaim`. A finished task keeps today's skip
   of `self.services`; it is settled already.
4. **Unmerged work is kept, commits and uncommitted alike.** Before
   removing a task that has not merged, `workspace.reclaim` does the
   following:
   - **Snapshot.** It snapshots the worktree, untracked files included,
     as a commit parented on `HEAD`. It uses a temporary index
     (`GIT_INDEX_FILE`, `git add -A`, `write-tree`, `commit-tree`), so
     the real index and the worktree are not touched. It is skipped when
     the tree equals `HEAD`'s.
   - **Copy.** It copies the refs into the shared cache
     (`cache/<repo>.git`, outside the folder) with `git fetch` from each
     of `repo`, `kernel.git` and `origin.git`, since their own objects are
     not in the cache. The refs land under `refs/valor/kept/<task>/`:
     `repo/<work branch>`, `wip`, and `mirror/*` and `origin/*`.
   - **Record.** The `workspace.removed` row records the kept heads.

   A merged task keeps nothing: its work is on the target branch.
5. **Kept refs' retention.**
   - **Deleted:** kept refs go on revival, and when the task is later
     reclaimed as merged (its work is on the target).
   - **Kept:** they stay for a stopped or ended task and for an idle task
     never revived. The cost is the objects of that task's own unmerged
     commits, typically KB to a few MB, against folders of 0.7 to 2 GB.
   - **Accepted, not pruned:** a ref is cheap, and the work can't be
     recovered once it is pruned. `docs/workspace.md` says so.
6. **Revival only when the task has something to do.** `Kernel._ready`
   provisions a task that has no workspace when it was never provisioned
   (as today), or when both of these hold:
   - `router.has_step(rows, f, b.chat)` is true;
   - either a retry or wake is due, or a row after its latest
     `workspace.removed` is not `ledger.quiet` and not `message.heard`.
     That row is a steer (`valor-record act steer`), an answer, feedback,
     a child's report, or an addressed chat message (which becomes a
     `message.steered`).

   Group-chat chatter that is not meant for Valor does not re-make a
   chat session; a waiting task is not re-made until it is answered. A
   failed revival writes `workspace.failed` and keeps `_provision_due`'s
   backoff and its `PROVISION_TRIES` end, as today.
7. **Restore.** When kept refs exist, provisioning does the following:
   - uses the task's earlier `base_sha` (from its last
     `workspace.provisioned` row);
   - fetches the kept refs back into `kernel.git`, `origin.git` and the
     repo;
   - checks out the work branch at its kept head;
   - applies `wip`'s tree unstaged (`git read-tree` of the snapshot, then
     `checkout-index`, then `reset` of the index);
   - deletes the kept refs.
8. **Resume from the record.** `session.next_prompt`'s "Your workspace
   was rebuilt" says what was kept and what was lost:
   - **Kept:** the branch at `<sha>`, uncommitted changes (restored
     unstaged), the ledger, memory, facts and chat history.
   - **Lost:** the conversation (the session transcript), the task's
     database, and check logs.

   A chat session revived gets the same note beside its instruction. It
   points to `valor-slack`/`valor-telegram read` and `valor-record` for
   what came before. Setup reruns at provisioning, as today.
9. **Routine runs.** `routines.open_node` treats a child whose workspace
   was removed as closed, which an idle reclaim would make wrong: the
   next firing would start a duplicate while the first is open and
   revivable. It judges closure by state instead: a `routine.ran`
   finished or failed, the task stopped, or the task merged or ended
   (`tasks.TERMINAL`). It does not use `workspace.removed`.
10. **Docs.**
    - `docs/workspace.md` (the reclaim paragraph) and the `serve.py`
      comment state both rules, revival, and the retention of kept refs.
    - `docs/harnesses.md` and `docs/sdlc-state-machine.md` (feedback
      after reclaim) say that unmerged and uncommitted work now come back.
    - `docs/routines.md`'s stale "Workspace reclaim" routine line names
      the kernel pass.

`python -m core workspace remove` stays finished-only (Tom's manual
command). No new check, gate or guard: this widens what an existing
cleanup removes and adds a re-make path.

## Built differently from the above (build stage)

- **Routine runs** (item 9): `open_node` is unchanged. Routine runs and
  older nodes are not driven by the state machine (`fold` is `legacy`),
  so `_ready` could never revive one; `idle` excludes them instead, which
  leaves `open_node`'s reading right.
- **Kept refs** (item 5): they are not deleted on revival. They stay until
  the task's next reclaim replaces them, so a revival whose provisioning
  dies can be made again. The cache never prunes, so deleting refs frees
  nothing.
- **The idle clock** ignores `message.heard`, as revival does.
- **`idle`** lives in `serve.py`: `workspace` importing `router` would put
  the kernel in the bridges' import closure.

## Out of scope

- Caches (uv, Homebrew, pnpm), models, Postgres data, backups, apps and
  `~/src`.
- The Captain's other disk use beyond `~/valor-tasks`.

## Tests (in `tests/test_reclaim_reopen.py`, `tests/test_serve.py`, `tests/test_routines.py`)

- **Finished.** A merged task whose entry was 2 h 5 min ago is reclaimed
  by `Kernel.reclaim`; one at 1 h 55 min is not.
- **Waiting at 5 days.** A waiting task whose last row is 5 days plus a
  minute old is reclaimed; one at 4 days 23 h is not. One with a job
  running here is not. A quiet row (a reaction) does not count as
  activity.
- **Chat at 5 days.** A chat session quiet for 5 days with an open
  `kernel.services` entry (claimed by a step) is settled and reclaimed:
  the claim is released and the folder is gone. One with a wake due is
  not reclaimed.
- **Held effects.** A task with a merge `effect.held` for 5 days plus a
  minute is not reclaimed. Neither is a reporting task whose session
  holds an unresolved send naming a file in its folder.
- **Steer revives.**
  - After an idle reclaim, `_ready` starts no provisioning.
  - A steer (`message.steered`) after it makes `_ready` provision.
  - The repo is on its work branch at the kept head with its unmerged
    commit, an uncommitted file is back unstaged, and an untracked file
    is back.
  - The mirror holds its kept refs, and the kept refs are gone from the
    cache.
  - The next prompt says "rebuilt", names the kept sha and carries the
    steer, and a scripted turn runs in the new workspace.
- **Chat message revives.** An addressed chat message
  (`message.steered`) to a reclaimed chat session revives it, and its
  prompt carries the message and the rebuilt note. A `message.heard`
  alone does not re-provision.
- **Merged drops kept refs.** A task idle-reclaimed and then merged and
  reclaimed has its kept refs deleted from the cache.
- **Routine child.** An idle-reclaimed open routine child is still
  `open_node`.
- **Existing test changes.** The ENDED case of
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
