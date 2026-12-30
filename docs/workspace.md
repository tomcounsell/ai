# The workspace

A task's workspace is the clone a turn works in, the bare origin it pushes to, the kernel's mirror, and
the services its tests use. The harness side (the signal channel, reaping) is in
[harnesses.md](harnesses.md).

Serves Mission item 1 (delivering within authority) and the constraint
**bounded authority**: a turn works on a real clone and every push is an
`act` effect the kernel performs at request, inside the task's ceiling.

`core/workspace.py` provisions a task's workspace from a project spec
(`settings.projects_dir`, by default the private `~/Desktop/Valor/projects/`;
[projects/README.md](../projects/README.md)) under `work_dir/<task id>/` before the task starts, cloning from
a bare cache per repository URL (keyed by the URL's digest). The workspace's git repositories
borrow that cache's objects, so they hold only the task's own; the cache keeps every object
(`gc.pruneExpire never`), since a force-pushed upstream would otherwise let gc delete history a
workspace still reads. Package caches are the Mac's own (`~/.cache/uv`, uv's Python directory,
`~/.npm`), shared by every turn, setup and suite run as a developer's are; a workspace sets none.

**Cargo.** A Rust build is 8 to 13 GB, and on 2026-12-20 two tasks of one project, each building
its own, filled a Mac's disk; a check's fresh checkout built yet another. So every turn and check of
a task has cargo build into the task's one `target/` (`CARGO_TARGET_DIR`), with incremental builds
off (`CARGO_INCREMENTAL=0`; 6 GB of a 13 GB target). A task runs one job at a time, so its builds
never overlap, and no task runs another's binaries. nextest keeps its reports in each checkout's own
`target/nextest/`. A spec's `[env]` can set either. The directory goes with the task's folder. When the
home volume has under 20 GB free (`serve.LOW_DISK_GB`), each reclaim pass also removes the
`target/` of every task with a workspace and no job or services on the Mac, least recently active
first (by its latest non-quiet row), until it is back over, writing `workspace.target_cleared` (a
quiet row) with the bytes freed; that task's next build compiles from scratch. A build that is
running is never cleared, so several at once can still fill a disk between passes (2026-12-30:
seven open tasks of one Rust project held 3 to 6 GB each between stages and filled the Pirate).

| Part | What it is |
|---|---|
| `repo/` | the repository at the base commit with no later history, tags, or remotes besides `origin`, its objects borrowed from the kernel's `cache/<name>.git` (`--reference`); reflog expired and garbage collected; on a work branch; `.valor/` excluded from git |
| `origin.git/` | a local bare repository borrowing the cache's objects (`objects/info/alternates`), the clone's only remote, the target branch at the base, every ref update logged, non-fast-forward pushes refused. Only the broker's `push_branch` and `merge` write it, from the kernel's process, when the push is requested inside the task's ceiling. After a merge the kernel also puts the merged head on the target branch from its mirror, and the clone's work branch is fast-forwarded to it before each `patch` turn (`workspace.bring_merged`) |
| `kernel.git/` | the kernel mirror, borrowing the cache's objects as `origin.git/` does: seeded with the base, and fed each plan commit, candidate, and docs head (a docs session's kept head under `refs/valor/docs/`); the merge predicate and the merge read it |
| `home/` | `pgpass` and the profiles: `turn.sb` and `service.sb` |
| `tmp/` | the working session's `TMPDIR`: emptied before each turn starts and removed once it ends (`core/runs.py`), so a turn's scratch never outlives it; a fresh session's is its `checks/<name>/tmp/` |
| `state/work/`, `checks/` | the working session's Claude Code config; each fresh session's checkout and `claude/`; each suite run's checkout. A check's `checks/<name>/` lasts as long as its run (`workspace.fresh`); its `checks/<name>.<step>.out` logs, and a suite run's JUnit report moved out to `checks/<name>.junit.xml`, stay until the workspace goes |
| `target/` | cargo's `CARGO_TARGET_DIR`, shared by the task's turns and checks (**Cargo**, above) |
| `pg/`, `redis/`, `ports.json` | the task's services, below, and their ports, recorded when chosen |
| `setup/`, `turns/` | each setup command's whole output, and each turn's whole stdout and stderr |

**The sandbox.** Every turn, setup command, and fresh session runs under one sandbox-exec profile
(`turn.sb`), and the services under the same profile marked for them (`service.sb`). It allows
everything by default and denies four things: the kernel key directory, the machine cluster's data
directory (`pg_data_dir`), the backup disk (`backup_dir`), and the machine cluster on loopback (port
5432 and its socket). The one incident behind them is the demonstration's Postgres trust hole: the
machine cluster trusted loopback, so a turn could have written ledger rows as `valor_kernel`
(rebuild-demonstration.md, Incidents 1). Each path is denied as written and with symlinks resolved,
and no directory above one can be renamed. The profile also denies the mach name
`valor.turn.<VALOR_TURN>` (or `valor.service.<task>`), which is how `core.runs` finds and reaps
every process a turn or a task's services started, also after the kernel died.

The setup commands run once in `repo/` under `turn.sb`, with no time limit. A command's stdout and
stderr are one pipe the kernel copies into its log; a step ends when its own process ends, and a
child it leaves behind is reaped by the command's mark before the copy waits for EOF. A failure is
recorded on the Brief (`project.setup_result`) and the task still starts. A command's whole
output goes to `setup/<n>.log`, and its result is `{command, exit, output}`, `output` naming that
file. Provisioning's git calls have no time limit either, and git's output, like a service
program's, goes to a file the kernel holds in `output/` under `settings.performing_dir`, not a
pipe, so a call ends when git exits. An interrupt of `start` (Ctrl-C, or SIGTERM or SIGHUP of the
kernel) ends them: the process groups get TERM, then KILL after `reap_grace_s`, the clone's
temporary ref is removed, and provisioning is refused as interrupted. A second signal during that
cleanup does not end it: provisioning waits until the cleanup is done, so `provision:<task>` is
held until then. The resident kernel provisions the same way: closing it interrupts a provisioning
it runs and waits for that cleanup before the lock is released.

**A provisioning that died.** Provisioning's git calls carry the mark `VALOR_TURN=provision-<task>`
in their environment, which every program git starts inherits. A kernel killed mid-provision
(SIGKILL, SIGTERM, a crash) leaves the task's directory, and its git, a setup command, or the
task's Postgres may run on, each in a session of its own. Recovery does not touch it; provisioning
redoes it. The kernel schedules provisioning for a task with a project and no workspace, and
under `provision:<task>` reads again whether the task still needs one: not stopped or merged, no
`workspace.provisioned` row, and no `workspace.failed` without a later steer. If it does and the
directory is there, the kernel removes it and makes it again, and the ports its `ports.json` held
are free to choose again. Removing a task directory (`workspace.remove`) stops the task's
services, reaps the mark `provision-<task>` and the mark `setup-<task>-<n>` of each
`setup/<n>.log`, and then clears the tree without following any link and clearing each entry's
flags and ACL first. Only a provisioning holding `provision:<task>` starts `provision-<task>` git;
the redo and the removal of an unfinished provisioning or an orphan reap only while holding that
lock, and the kernel lock keeps a second kernel from running, so what the reap finds is a dead
holder's. Removing a provisioned task's workspace takes no such lock: once its
`workspace.provisioned` row exists no provisioning runs for that task. A task carrying a
`workspace.failed` is provisioned again on Tom's next steer.

**The mirror's fetch** brings one commit from the builder's clone into `kernel.git`: the sending
side runs inside the turn's profile under the turn's mark, the receiving git with fsck.

## Per-task services

A project declares the services its tests need (`postgres`, `redis`, or none).
Each runs under `service.sb`, marked `valor.service.<task id>`. A port is the lowest free one that
no unremoved task and no task directory's `ports.json` names, chosen under the
`workspace:ports` lock. `python -m core workspace remove TASK` (stopped,
merged, or ended only) stops the services, deletes the directory, and frees the ports.
The resident kernel does the same itself, every ten minutes (`Kernel.reclaim`), for
two kinds of task, once it runs no job for them (Tom, 2026-12-17: "within hours if
known for sure ... after 5 days of no activity"):

- **Finished.** Two hours after a task stopped, merged, or ended
  (`serve.RECLAIM_AFTER_S`). Until then feedback on a merge and a restart of ended
  work use the same folder.
- **Idle.** Five days after the last row that is not quiet (`ledger.quiet`) and not
  a chat message put to no one (`message.heard`) (`serve.IDLE_RECLAIM_AFTER_S`,
  `serve.idle`). This covers a task waiting on an answer, a delivered task gone
  quiet, and a chat session. It does not cover a task with a retry or wake due, an
  effect of its own unresolved (a held merge, a send in flight: its performer reads
  the workspace), or a path in its folder named by another task's unresolved effect
  (a session's pending send of a task's PDF). Routine runs and older nodes are
  never reclaimed for idleness: only their runner steps them. An idle task holding
  its services is settled first (services down, `services:<task>` released).

Before removing a task that did not merge, `workspace.keep` keeps what only its
folder holds in the shared cache (`cache/<repo>.git`), under
`refs/valor/kept/<task>/`:

- the clone's HEAD and branch;
- a snapshot commit on HEAD of its uncommitted and untracked files, made with an
  index of its own under the turn's profile. Untracked files over 10 MB
  (`KEEP_MAX_BYTES`) are left out and named;
- the kernel mirror's refs and the bare origin's branches.

The `workspace.removed` row names what was kept. The refs stay after a revival, so a
provisioning that dies can be made again; the task's next unmerged reclaim replaces
them, and a merged reclaim leaves them. The cache never prunes, so their objects stay for good:
the task's own commits and changed files, kilobytes to a few megabytes, against a
folder of 0.7 to 2 GB.

A reclaimed task gets a workspace again (`serve._wanted`) once something gives it a
step (`router.has_step`): a steer (`valor-record act steer`), an answer, feedback, a
child's report, a message put to a chat session, or a retry or wake falling due.
Chatter in a group chat that is not put to Valor does not count, and a waiting task
waits for its answer. A failed provisioning keeps `_provision_due`'s backoff.

- **Kept work.** The workspace is provisioned on the task's earlier base, with the
  kept refs put back (`workspace.restore`): the branch at its kept head and the
  snapshot's changes unstaged in the working tree.
- **Merged task.** It kept nothing, so it gets the target branch's head, with work
  that merged in it.
- **The new session.** Its first prompt says what was kept and what went: the
  conversation (the transcript was in the folder), the task's database, the checks'
  logs, and any untracked file left out. The session carries on from the record and
  the branch.

A task's latest workspace row decides: a `workspace.provisioned` after a
`workspace.removed` is a live workspace again.
It also takes the directory a provisioning that died left for a task with no
workspace, once the task is stopped or merged and its provisioning is not
live (otherwise "being provisioned now"), and records `workspace.removed`.
For such a stopped task it is what stops whatever that provisioning left
running (its Postgres or Redis, a setup command, its git) and frees its
ports: the sweep never sees them, since the task has a row and no record
names its services.

The same pass then removes the copies of Chrome.app that Chrome leaves under
`X/com.google.Chrome.code_sign_clone` beside the user's temp dir
(`workspace.chrome_clones`). Chrome copies its bundle at each launch and deletes
the copy only on a clean exit, so every Chrome stopped by a signal (a reaped
turn's, a call's) leaves one of about 730 MB. A
copy is removed once it is ten minutes old and no process holds it open, by
`lsof`; a failure is logged to Sentry and tried again on the next pass.

A service program (`initdb`, `pg_ctl`, `redis-server`) runs to its own end,
with no time limit of Valor's; `pg_ctl` waits up to 600 seconds
(`PG_WAIT_S`) for a start or a fast stop, so a shutdown checkpoint is not
reaped part-way and a start after a crash waits out recovery (VALOR-PH: 82 s
on a suite-sized cluster). A run starts the services before its first runner (the resident kernel
keeps them up between a task's steps and stops them when the task needs Tom,
is done, or is stopped, and a sweep leaves alone the services a live kernel
holds under `services:<task>`), and a stop of
the task (or a cancel of the run) interrupts the start the way an interrupt
of `start` ends provisioning; whatever had started is stopped when the run
returns. A program's output goes to a file in that same `output/` directory.

- **Postgres.** A cluster of the task's own on `127.0.0.1` only (no unix
  socket), port 5440 to 5599, scram-sha-256 on every login; the superuser
  password is random, the task's own, and removed once the roles exist.
  The kernel runs `initdb` once per process and Postgres install, keeps
  the result as a template in its effect lock directory, and makes each
  later cluster as an APFS clone of it (`cp -c`),
  with the task's port appended to its config and the template's superuser
  password replaced by the task's own as the server's first statement; a
  volume that cannot clone gets `initdb` per cluster. Clones share
  `initdb`'s system identifier. `app` owns database
  `app` and may create databases (and manage only the spec's extra roles); the
  spec's `extensions` (such as `vector`, which `app` could not create, not
  being a superuser) are made by the superuser in `template1`, so database
  `app` and the databases `app` creates hold them; the
  passwords are in `home/pgpass`, and `PG*`, `DATABASE_URL`, and `TEST_DB_*`
  point the app at it. Separate clusters answer the same trust-hole incident
  as the sandbox's loopback deny (`docs/data.md`).
- **Redis.** One redis-server when the project asks, port 6400 to 6499, on
  127.0.0.1, no persistence, no unix socket, and the protected configs (`dir`,
  `dbfilename`), `DEBUG`, and `MODULE` closed; `REDIS_URL` points the app at
  it. A dependency of the repository under test, not the kernel.

**A check's services.** Each suite run of the test runner gets fresh
instances on the task's own ports (`workspace.check_services`): the task's
own are stopped first, the check's cluster gets the project's roles with new
passwords, its Redis starts empty, and on exit the check's instances are
stopped and removed and the task's own started again, even when the stop or
the removal fails. No run sees what another run, or the working session, wrote.

**A reviewer's setup.** Review sets up its checkout from the same check
services, then runs the project's setup commands there under the turn profile.
