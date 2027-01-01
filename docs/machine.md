# The machine

One Valor install runs on one Mac, and the design is for one machine. Valor
has four Macs, one per client (Tom, 2026-10-11). Every project of a client,
or every internal Yudame project, runs on that client's Mac, and Valor is
logged into the same accounts for all of them. Each Mac keeps its own
kernel Postgres, ledger, and bridges. Exactly five things cross machines:
the code that runs Valor, the memory store on a shared Postgres (see
The shared memory store), a message one chat's session hands to a chat
another Mac owns (`valor-record act steer --in`, Tom, 2026-11-24), recorded
in that Mac's ledger over ssh by its `python -m core receive`
(`core/remote.py`'s `hand_in`, the route the `watch` routine reads health by),
a Mac's open `owed` and `ask` facts handed on by the same `hand_in` to their
project's chat on the Mac that serves it, and read back by
`python -m core people closed` over the same route (docs/memory.md, People),
and the dashboard's Delegation page's live read of each other Mac's delegation
metadata (`python -m core delegation` over the same route,
`core/delegation.py`; counts and times, no content, no task id, nothing
kept). There is
no cross-machine ledger, no hub, and no replication. A hand-on uses the ssh
routes the Macs set up for each other ([rollout.md](rollout.md), step 5):
every Mac reaches every other (all 12 pairs, checked 2026-12-05 with
`ssh -o BatchMode=yes`), and a pair with no route fails with
"no route from <this Mac> to <that Mac>" and ssh's reason. The hard boundary between clients is the Mac and the accounts
on it (docs/business.md, constraint "Generic across businesses").
The main Mac is the one whose kernel hears Tom's operator session: its
`watch` job's `VALOR_WATCH` lists the other Macs, it is last in
`VALOR_RESTART_ORDER` and walks the weekly restart, its update job has
`VALOR_SNAPSHOT_DIR`, and it holds the `mail-keys` the others copy. Each
Mac's real name, tailnet host and the projects it runs are in the private
spec folder (`~/Desktop/Valor/projects`, each spec's `machine`), and its
name is its launchd jobs' `VALOR_MACHINE`, its computer name (`scutil --get ComputerName`), which a process started without it (an ssh shell) takes too, never the network hostname, which macOS changes; the repository names a Mac only where a step must target it.
Production runs on Valor's Macs, never on Tom's (Tom, 2026-10-01). The
design target for one install is a MacBook Air M4 with 16 GB of RAM, Mac
native. This doc says what runs on it all the time, what runs only while work is in flight,
how much memory each part may take, how many turns run at once, where
secrets live, and how launchd starts things. It enforces the plan
constraint "16 GB of RAM": Postgres, up to `max_turns` (default 2) `claude -p`
turns at a time, and the bridges coexist, and no model runs resident.
The model files a Mac keeps on disk, and which are required, are
[local-models.md](local-models.md).

Which data lives in Postgres is [data.md](data.md). How a turn is built is
[harnesses.md](harnesses.md). What a routine is allowed to do is
[routines.md](routines.md). This doc places those parts on the machine and
gives each one its memory.

## How the numbers are labelled

Every memory figure here is one of two kinds.

- **Measured** means measured on 2026-10-01 on a 64 GB M1 Max MacBook Pro
  (macOS 27.0.1, Postgres 18.6 from Homebrew, Python 3.14.7, Claude Code
  2.1.286), with nothing spent. The Air was not available. Per-process
  memory on Apple silicon does not depend on how much RAM the machine has,
  so these carry over; the totals at the end are what changes.
- **Estimate** means not measured anywhere. Each estimate says what it
  rests on, and each is a gap until the Air measures it.

Two measures appear. *Footprint* is macOS's physical footprint
(`footprint -p PID`): the memory the process costs, compressed pages
included. *RSS* is `ps -o rss`: resident pages, which counts shared
libraries and shared memory in every process that maps them. Footprint is
the one the RAM plan uses. For Postgres both overcount, because each process
that touched a shared buffer counts it; the true cluster cost is bounded by
`shared_buffers` plus each process's private memory.

## What runs resident

Resident means started by launchd at login and kept alive. Four things, and
nothing else.

| Component | What it is | Serves | Measured | Planned |
|---|---|---|---|---|
| Postgres, the machine cluster | Postgres 18 holding the kernel's state: tasks, the ledger, metered spending, steering, corrections | Constraint "a ledger the system cannot edit"; Mission item 6 (the attention log lives in the ledger) | Fresh idle cluster: 36 MB footprint summed over 9 processes (58 MB RSS). The kernel's own cluster after 32 hours of light use: 90 MB. One idle client connection: 6 MB (10 MB RSS) | 256 MB, with `shared_buffers` at its default 128 MB |
| The kernel process | The control loop, the model gateway, and the broker in one Python process | Constraint "bounded authority, metered spending": every model call passes the gateway, every effect the broker | Python with `core` imported, the gateway listening, one kernel connection open: 41 MB (56 MB RSS). Bare Python 3.14: 16 MB RSS | 150 MB (estimate; streaming calls and the broker's effects in flight add to the idle figure) |
| Telegram bridge | One Telethon client: receive, normalize, hand to `core/`; deliver what the broker releases | Mission item 1 (Tom talks to one place); constraint "one identity" (every message leaves as Valor) | Telethon imported and a client built, not connected: 80 MB (223 MB RSS) | 250 MB (estimate; a connected client caches entities and grows) |
| Email bridge | IMAP receive, SMTP deliver, same port | Mission item 1; constraint "one identity" | Python with psycopg, imaplib, smtplib, and ssl imported: 31 MB (45 MB RSS) | 100 MB (estimate) |
| Slack bridge | One Socket Mode connection and Web API client: receive, normalize, hand to `core/`; deliver what the broker releases | Mission item 1; constraint "one identity" | Not measured | 100 MB (estimate; measured after a day connected in the live window) |

Resident total: about 760 MB above macOS. macOS itself, with its system
services and no user apps, is estimated at 3.5 GB on a 16 GB Air.

**What exists today.** The machine cluster runs under launchd as a
Homebrew service. The kernel process is `python -m core serve`, kept alive
by its LaunchAgent (`python -m core serve --plist` prints it); the gateway
lives in it and outlives any one task. The email bridge is in
`bridges/email/`, kept alive by its own LaunchAgent
(`python -m bridges.email --plist` prints it); the Telegram bridge is in
`bridges/telegram/`, kept alive the same way (`python -m bridges.telegram
--plist`); the Slack bridge is in `bridges/slack/`, kept alive the same
way (`python -m bridges.slack --plist`); the iMessage bridge is in
`bridges/imessage/`, kept alive the same way (`python -m bridges.imessage
--plist`), on a Mac whose projects list an iMessage chat, where every update
installs it ([bridges/imessage.md](bridges/imessage.md)); the WhatsApp bridge is in
`bridges/whatsapp/`, the same way on a Mac whose projects list a WhatsApp chat
([bridges/whatsapp.md](bridges/whatsapp.md)).

## What runs on demand

On demand means started for one run of one task and gone when it ends.
The kernel starts and stops these; launchd never does.

| Component | When | Serves | Measured | Planned |
|---|---|---|---|---|
| One `claude -p` turn | Each turn of a task: build, clarify, feedback, and the verifier's turn | Mission item 1 (the frontier tier does the hard work) | A `claude -p` with no model reply yet: 116 MB (235 MB RSS). Two long interactive Claude Code sessions on the same Mac: 150 MB and 233 MB (430 MB and 535 MB RSS) | 1,000 MB (estimate, covering subagents a turn starts and a long session's growth) |
| One Pi turn | A turn of a task whose Brief names the `pi` harness, in place of a `claude -p` turn | Mission item 5 (a second harness behind the same port) | A Pi 0.73.1 turn on a scripted one-reply provider, under the turn's sandbox profile: 116 MB (156 MB RSS) | Takes the `claude -p` row's allowance, since it runs in that turn's place |
| The turn's work | Commands the turn runs: test suites, dev servers, package installs, builds | Mission item 1 ("testing actual use") | Not measured | 3,000 MB (estimate; a Django test run with its own Postgres database is the reference load) |
| The workspace cluster | A Postgres cluster of the workspace's own, separate from the machine cluster, for the app's tests | Constraint "a ledger the system cannot edit": a turn's tests never share a cluster with the kernel's ledger (rebuild-demonstration.md, Kernel findings 1) | Fresh: 36 MB, as above. The replay series' workspace cluster after every run's test suites: 352 MB summed (383 MB RSS), of which the checkpointer and background writer each count the touched shared buffers | 400 MB |
| A Redis per run | Only when the project under work needs Redis for its tests | Mission item 1 | An idle `redis-server`: 2 MB RSS | 50 MB |
| A headless browser | When a turn opens the app it built to look at it | Mission item 1 ("testing actual use"); rebuild-demonstration.md, Recommendations; rebuild-baseline.md, Browser use | One page of a Django app's admin login, rendered by `look` (a screenshot run and a page-dump run), five times: peak resident memory of the browser's process tree 372, 343, 344, 330, and 343 MB, summed per process by `ps` so shared pages count more than once | 372 MB |
| The dashboard (`ui/`) | When Tom opens it | Mission item 6 (the attention log is readable without asking) | Not measured | 100 MB (estimate) |
| A routine's run | When launchd fires its schedule | As the routine's objective names | Same as a turn, since a routine is a task | Counted in the turn's line: a routine's turn takes a turn slot like any other |
| Judgement calls | Every classification, routing, and cheap check | The three-tier constraint: judgement is hosted | HTTP from the kernel process; no local model | Included in the kernel process |

A turn's processes do not outlive it. The kernel names each turn's
processes by its id and reaps them when the turn ends: SIGTERM, then
SIGKILL two seconds later, with a `turn.reaped` ledger row listing them.
Daemons a test suite leaves behind (a daemonized `redis-server`, a dev
server) are in that list. This is what keeps on-demand memory on demand,
and it serves the constraint "reliable stop, recovery, and correction".

Each task the kernel provisions has a workspace cluster of its own (and a
Redis when its project asks). They start when a run of the task first
needs them. A `python -m core run` stops them when it returns; the resident
kernel keeps a task's services up between its steps and stops them when the
task needs Tom, is done, or is stopped. Every run first stops the services a
killed kernel left up, for other tasks and for provisionings that died,
unless their own run, their services' lock `services:<task>`, or their
provisioning is live, so on the 16 GB machine only the working tasks'
services are up. Idle, a workspace cluster
costs 36 MB; after a test suite has filled its buffers it costs ten times
that, which is why it is stopped rather than left up.

## The RAM plan

| Line | MB |
|---|---|
| macOS and system services (estimate) | 3,500 |
| Postgres, machine cluster | 256 |
| Kernel process | 150 |
| Telegram bridge | 250 |
| Email bridge | 100 |
| Slack bridge (estimate; measured after a day connected in the live window) | 100 |
| **Resident subtotal** | **4,356** |
| One turn: `claude -p` 1,000, its work 3,000, workspace cluster 400, Redis 50 | 4,450 |
| Two turns (`max_turns`) | 8,900 |
| Headless browser (one turn at a time opens it) | 372 |
| Dashboard | 100 |
| **Peak with two turns running** | **13,728** |
| **Left of 16,384** | **about 2,650** |

The 2.6 GB left is file cache and memory compression. The machine is Valor's, so no desktop apps of
Tom's share it. A third turn adds another 4,450 MB and leaves about -1,800 MB, which is swap, and a
turn swapped to disk is slower than two turns run back to back. It is not room for a local model
either (see Judgement).

## Concurrency

**Two turns at a time.** The kernel runs at most `settings.max_turns` harness turns or checks at
once on a machine (`VALOR_MAX_TURNS`, default 2, set from the RAM plan above), whatever task they
belong to; a build turn, the verifier's turn, and a routine's turn take the same slots. A task whose
turn is ready while every slot is held waits in Postgres, in order, foreground work first (a routine's
fix for a `now` finding, and any routine step an hour after its task's last row, count as
foreground: [routines.md](routines.md), "Background work"). This is a
scheduling rule, not a check on the agent: it fits the 16 GB constraint, and it serves Mission item
1, since a turn swapped to disk or killed by memory pressure is a lost turn Tom has to notice.

**The checks after a candidate.** Test, review, and docs run in parallel
in the design ([sdlc-state-machine.md](sdlc-state-machine.md)), and on the Air they take the slots
that are free: the review and docs turns are turns, and the test branch's suite run is turn-sized
work (the 3,000 MB line above). With two slots, two of them run at once and the third waits, with
the same verdicts and the same join. A suite run stops the task's own Postgres and Redis and starts
fresh ones on the same ports for itself, so a check adds no service to the memory budget; it uses
the Mac's package caches, as the builder does.

A turn slot is one of the session advisory locks `turn-slot:<machine>:<i>`, `i` below `max_turns`
(`core/slot.py`): every harness turn holds one, so a second kernel or a `python -m core run` beside
`serve` waits for a free one. It is reentrant within the task that holds it. The test, review, and
docs checks hold one for their whole run, and the turn a review or docs check runs takes it again as
a no-op.

**What runs beside the turns.** Bridges keep receiving and delivering released messages while turns
run; an incoming request becomes a task in one queue across projects: foreground work first, then
the order the tasks became ready (oldest latest row first), moved by the writers' placements (`python -m core shape TASK --before T`), which picks
the next ready task for a free slot and never refuses one. Judgement calls are hosted HTTP and run concurrently
with a turn at no memory cost, so a request can be classified (and sent to clarify or build, per
[judgement-layer.md](judgement-layer.md)) while other tasks' turns hold the slots.

**What the baseline says about concurrency.** The baseline series
(rebuild-baseline.md) ran its 13 replay runs on a 64 GB machine, up to
three at once, each run with one
Valor turn at a time metered through the kernel's gateway beside its
stand-in and judge calls, and met no rate limit. That bounds the API side: at this
account's limits, the Air will not be throttled by running two turns at a
time. It says nothing about the Air's memory, which is the
binding limit.

**Time on the slot.** A turn that waits on a question or on feedback has
ended; its slot is free until the answer arrives and the next turn starts.
Resume re-sends the whole session (rebuild-demonstration.md, Money: about
30,000 input tokens on the first call, 109,000 on the last), which costs
money and wall time, not local memory.

## Judgement: hosted, with a fallback that is never resident

Judgement goes to a hosted Jev-class API (TypeSafe's Jev). Nothing in the
judgement tier runs a model on the Air. Google's Decisions API behind the
same port is the fallback, asked beside Jev on every judgement and taken
where Jev fails or abstains, and it is not resident on the Air.

Why: a Jev-class open-weight model in the 7 to 8 billion parameter range,
quantized to 4 bits, needs about 5 GB for its weights and cache (estimate;
not measured). Resident, it takes more than the 4 GB headroom with every
turn. Loaded beside a turn, it pushes the machine into swap.

The fallback is hosted too: Google's `gemini-decision-1`. Tom asked on
2026-10-01 for an open-weight model on a second host; on 2026-11-16 he asked
to move non-local, non-Claude work to Google models, so Google is the
independent second vendor. It costs the
Air no memory and stays available while a turn holds the slot. A call
neither leg answers with confidence takes its abstain route, per
[judgement-layer.md](judgement-layer.md).

## Sandbox

**sandbox-exec** wraps the turn's process tree in a profile. It costs no memory of its own. The
kernel runs every workspace turn under one; the profile denies the kernel key directory, the machine
cluster's data directory, the backup disk, and the machine cluster on loopback (port 5432 and its
socket), and allows everything else ([workspace.md](workspace.md)). Denies come before allows.

## launchd

launchd starts everything that starts on its own. There is no other
scheduler, supervisor, or watchdog on the machine.

- **LaunchAgents with `KeepAlive`**: the machine cluster, the kernel
  process, and each bridge. launchd restarts one that exits. The other
  restarts are the kernel's: of the machine cluster when it fails what a
  restart cures, and of every service after a Python move (both in the
  next item), and of a bridge a merge left on old code:
  each bridge holds its lock on a connection named
  `valor-<channel>@<commit>`, the commit it started at (`@none` when it
  could not read it). When a kernel start ends one of its own rollouts
  (after the migrate and the update's setup check, `permissions.ensure`,
  whose `npm ci` must finish before a WhatsApp child loads its modules;
  before `rollout.ended`), it reads the connection
  holding each bridge's lock in the kernel database, and restarts with
  `launchctl kickstart -k gui/<uid>/<label>`, one at a time, waiting at
  most 10 s each, every bridge whose diff from that commit to the running
  one reaches its code: `bridges/<name>/`, any `core/` or `bridges/` file
  it imports (`core/bridge.py`, `core/intake.py` and `core/channels.py`
  for every bridge; not `core/serve.py`, `core/rollout.py` or
  `core/router.py`), `uv.lock` or `pyproject.toml`. A bridge with no
  commit in its name (started before the stamp) is restarted; one at
  `@none` is not. The voice job (`com.valor.voice`) holds no lock: it is
  restarted when the diff from the commit the rollout rolled from reaches
  `tools/voice.py` or a `core/` or `bridges/` file it imports
  (`rollout.voice_stale`). The `rollout.ended` row names the bridges restarted and
  any that failed, and a failed one is tried again only at the next start
  that ends a rollout. A merge of only `docs/`, `tests/`, `persona/`,
  `skills/` or top-level `*.md` restarts nothing. Every update's
  `rollout.ended` row also names each installed bridge `connected since`
  the second its own connection came up, or `not connected`, waiting up
  to 60 s for one it just restarted or installed
  ([telegram.md](bridges/telegram.md#the-outbox), Connected). The kick restarts
  launchd's instance of the label, so a bridge started by hand that holds
  the lock keeps running its old code until it is stopped. A bridge
  reconciles its outbox on start, so a send the kill cut off is looked up
  before it is tried again. Nothing kills a process on a heuristic such
  as age or memory; stop and recovery are the kernel's (constraint
  "reliable stop, recovery, and correction").
- **The machine cluster's own restart** (`core/health.py`,
  docs/plans/a4601299-db-self-recovery.md): its LaunchAgent restarts it
  only on a crash, and on 2026-11-13 an upgrade under the running server
  failed every new backend for hours without one. The kernel opens a new
  connection at start and each wake, runs a plpgsql block and reads one
  row of `events` within 20 s (a ledger that does not answer is broken and
  never restarted: on 2026-12-10 a migrate queued behind the nightly
  backup froze two Macs' ledgers while the block passed); one that
  fails with what a restart cures (a library that will not load, a
  refused or lost connection; never "starting up", nor a server that
  answers with a refusal, such as an unknown database or password) for 60 s gets
  `pg_ctl -m fast stop` (immediate when that fails) and `launchctl
  kickstart` of the cluster's job, spaced ten minutes by a stamp beside the
  data directory under `flock`, which `python -m core health --fix` shares.
  The kernel never leaves `serve` for a database that is down: it waits,
  reconnects, takes the run and services locks of its live jobs again (a
  running turn's stop listener listens again on a new session and catches
  up a stop written meanwhile, so the turn runs on), and
  settles what the outage ended without killing anything (`recover` with
  `live`). The bridges exit on their lost connection and launchd starts
  them; their catch-up retakes what failed to record. When Homebrew moves
  the kernel's Python, the kernel holds new jobs but chat sessions'
  steps, waits for the running ones, restarts, and its next start restarts every other service
  (`kernel.kicked`). The `watch` routine (every 30 minutes, the Macs in
  `VALOR_WATCH`) reads each peer's `python -m core health` over ssh,
  writes `~/.config/brew-nightly/hold-<host>` on both while it is broken
  (which includes a frozen ledger, a rollout holding new jobs for 6 h, and a
  health that did not finish in its own 120 s limit),
  runs `health --fix` at the second broken watch, and reports what stays
  broken and, once a day each, a Mac it read or itself with under 15 GB
  free; a read target whose update is failing (`health`'s `update`) is
  not reported but repaired by a `valor` task, one at a time and at most one a day while it fails (never the
  watch's own Mac: its peer's watch reads it), which runs
  `python -m core realign` on a diverged checkout, and each branch realign
  kept (`health`'s `kept`) gets a task to land or drop it.
- **Tailscale, reopened** (`core/health.py`, `Tailnet`): it is Valor's
  only route to the other Macs, and on 2026-10-28 a Mac fell off the
  tailnet with nobody at it. At most every 30 s on its wake, the kernel reads
  Tailscale.app's state (`pgrep`, then the app's own CLI's
  `status --json`); quit, unreadable or not connected for 60 s, it is
  reopened (`open -a Tailscale`), and `Stopped` is brought up (the app's
  `up`). Each action is spaced ten minutes by its own stamp in the log
  directory, which `health --fix` shares; a Mac waiting for a sign-in is
  left to a person, and one with no Tailscale.app is not touched. A quit
  app is back in about 90 s. It replaced the 04:00 reopen step in the
  vault's Homebrew script.
- **The weekly restart** (`core/restart.py`, `routines/weekly_restart`,
  docs/plans/e1a05a13-weekly-restart.md), with Tom in the room: in the
  slot of the weekly event "Weekly restart of Valor's Macs (Tom in the
  room)" on Valor's calendar (Thursdays 14:00-14:45 Bangkok), only in a
  week whose occurrence Tom has accepted (Tom, 2026-12-01). No answer,
  declined or tentative: nothing restarts. The routine fires every five
  minutes on every Mac. The main Mac reads the occurrence with `gws` and
  walks the Macs one at a time in `VALOR_RESTART_ORDER`, itself last,
  since it reads the calendar and hears Tom. It gives the next Mac its turn
  over ssh (`~/.config/valor/restart-go`, holding the slot's end and
  whether it may install an update, then `launchctl kickstart` of its
  routine). It waits until that Mac is back (its health over ssh shows a
  boot inside the slot, recorded with its needs as `restart.back`), or
  ended its turn otherwise (`restart.last`). A Mac neither back nor ended
  20 minutes (50 when it may install an update) after its turn, whether
  unreachable or reachable and stuck, is reported as not back, once, and
  the next goes on. The occurrence is still read for 50 minutes after the
  slot ends, so a Mac given its turn near the end is still found back or
  reported; no new turn is given then. The main Mac's own restart, last, is
  reported by nothing: its routine is what would report it, and Tom is in
  the room. A Mac it cannot reach before its turn
  is reported once as unreachable and skipped (tried again while the slot
  lasts); one whose turn command fails, the health read working, is
  reported once with the command's error and skipped for that week, and the
  next Mac that fits takes the firing. A turn counts as given only once its
  ssh succeeded. A Mac starts only with 15 minutes of the slot
  left (the main Mac, last, with 7: it needs only its drain and the command
  inside the slot), and may install an update only with 40 left; the rest
  waits for the next accepted week. The next turn goes to the first due Mac
  the time left fits, so with under 15 minutes left the main Mac still takes
  its turn while an earlier Mac waits. A Mac not yet given a turn in the
  slot goes before any retry, and retries go oldest turn first, so every
  Mac has one turn before any has a second: the main Mac is last of the
  first round, and a retry may follow its restart. A Mac not set up is
  due again 5 minutes after the firing that gave it its turn. A turn
  command whose kickstart fails takes back `restart-go`, so that Mac does
  not restart on its own while the next one has the turn.

  **Does 45 minutes fit?** Four Macs without updates, yes, just: each
  takes about 10 minutes (up to 5 to drain, the restart, and the next
  firing seeing it back), so the main Mac's turn comes around 14:30-14:35
  with 10-15 minutes left, over its 7. An install takes 30-40 minutes, so
  in a 45-minute slot only the first Mac can take one; the main Mac, last,
  installs its pending update only in a slot of about 90 minutes. The
  first session, which includes the setup at each Mac, needs about 90.

  On its turn a Mac skips while a call is live. It skips as `not set up`
  when `sudo -n -l` says the restart's sudoers line is missing or its
  login password does not read from 1Password (Tom's one Login item for
  all four Macs, `restart.PASSWORD_REF`, by id); a Mac not set up is given its turn
  again in the same slot once every other due Mac has had one, and no
  sooner than five minutes after its last.
  Otherwise it downloads the pending macOS updates of the running release
  when it may install, and writes `restart.requested`. The kernel then
  starts no job, lets running ones end, cancels background turns four
  minutes in, and writes `restart.drained`. The routine waits for that, at
  most five minutes. It checks for a call
  again, then gives the password only on stdin to `sudo -n softwareupdate
  --install ... --restart --stdinpass`, or with no update to `sudo -n
  fdesetup authrestart -inputplist`. FileVault stays on: authrestart
  unlocks the disk once for the next boot. The restart is the ask and the
  update rides along: an update that does not download leaves the turn
  going on with none, and an install that exits non-zero is followed, in
  the same request, by `fdesetup authrestart`. Either way
  `restart.restarting` carries `not_updated` (the labels, the step, and
  softwareupdate's output), and the request ends `done` with it after the
  boot. A restart that still fails ends the request `failed`, its reason
  naming each failure, and lifts the hold; health reports a failure as a need
  (below), the one path on all four Macs. The kernel ends the
  request `done` only after a boot later than it, and one open 90 minutes
  holds nothing. The slot is in the afternoon, so no nightly job is
  missed.
- **The permissions check after a start** (`core/health.py`, `needs`):
  `python -m core health` also gives `logged_in`, `apps` (Yudame Tools and
  everyday Chrome, the Chrome with no `--user-data-dir`), `claude` (the
  installed Claude Code against npm's latest), `restart` (when the Mac
  booted, an open request, the last ended turn as `last`), `grants`,
  `cards` (when this Mac's Tom's Desk cards last had Slack, null where none show),
  `held` (a merge holding new jobs: `sha`, `since`, `stuck` past 6 h) and,
  when it ran past its own 120 s limit, `timed_out`. ssh cannot read the privacy
  databases, so the kernel, which has Full Disk Access through Valor.app,
  reads Valor.app's four grants and Chrome's Microphone and Screen
  Recording at start and hourly. It writes `health.grants` when they change
  or none was written since the boot. Health shows that row with its time,
  as current only when written since the boot. macOS's periodic "keep
  recording the screen?" approval is not in those databases, so a grant
  that reads allowed can still be waiting on it. A grant is a need only
  when refused: a row that says no, or Valor.app's Full Disk Access when
  the system database will not open. A grant with no row is shown, not
  reported, and reads `unknown` while a database will not open (one Mac
  has no per-user one). A last turn that failed
  (`restart.last`, with its reason) is a need too, and so is one `done`
  without its macOS update (the labels and the step that did not happen,
  softwareupdate's output left on the ledger): the routine sends no
  notice of its own, so the watch is how it reaches Tom from any Mac. Claude Code counts across a minor release as the new
  minor's patches and its .0, so a fresh 2.2.0 is one behind. Each thing
  that needs a person is a `needs` item, written `<why>: <step>`. `sudo`
  says whether `sudo -n -l` lets the restart's `fdesetup` run with no
  password. The restart's setup (the sudoers line, a `not set up` turn) is
  shown and is no need: the restart is optional, done when Tom is at the
  Macs (Tom, 2026-12-18: "a nice to have if Tom happens to be around to
  help, never a requirement"). A failed restart, or one done without
  its update, needs no one once the Mac has booted since. None is part of
  `healthy`: none holds an upgrade, and `--fix` does nothing about them.
  The main Mac's watch, for itself and the three it reads, keeps them on
  the "At Valor's Macs" tab of Tom's Desk (`core/desk.py`, below), never in chat.
- **Tom's Desk** (`core/desk.py`, Tom, 2026-12-14 and 2026-12-18): Tom's
  decision and action board, a Sheet owned by Valor's Google account and
  shared with Tom. Its first tab, "Desk", is a Sheets canvas made with
  Gemini from `docs/desk-standard-prompt.txt` (`skills/valor/skills/toms-desk`):
  one card at a time, one project at a time (the project whose own first
  card ranks highest first; within it Do now, Delegate, Schedule, Drop),
  filtered by project and label, answered with one tap on the card. On
  Tom's Desk it opens on the "At your computer" tab, shown read-only above
  the filters, and puts the Copy cards first, so a project may show twice
  (the prompt's "TOM'S DESK ONLY" section). Its
  "At Valor's Macs" tab is what needs someone at one of the Macs. Its
  "At your computer" tab (Tom, 2026-12-30) lists what waits on Tom at a
  computer, for Yudame Tools' menu bar to read: each open card with a
  Copy (`desk.at_computer`; such a card never goes to his Slack DM) and
  each open Macs row, rewritten by the main Mac's watch after the Items
  reconcile, only when it differs (`desk_answer.publish_computer`,
  layout in [desk-standard.md](desk-standard.md)).
  Columns: Mac, Step, Command (to copy), Why, Status (`to do`, `done`),
  Added, Done, Context (a thread's permalink), Key. The watch's rows (key
  `<Mac>:<need>`) are added
  and marked done by each run; a chat session adds its own with `python -m
  core desk add` (key `hand:<n>`) and closes it with `desk done`. Done
  rows stay, with their day. Each change rewrites the open list, grouped by
  Mac, under its heading in the weekly restart event's description, the text
  above it kept, with no notification. Its Items tab, in the desk
  standard's layout ([desk-standard.md](desk-standard.md)), is every
  wait on Tom that `valor-record waits` shows in any project on any Mac (a
  task's question; a post awaiting his reply in his DM, or whose wake note
  names him, while its wake is pending (the nightly review,
  `routines/review`, closes a settled one), the posts in one thread
  one row, the latest): what is needed, context, recommendation, command,
  project, since, and a link to where he answers (a board post, the post
  relaying it, else the first post its session sent after it was asked; a
  Slack post known only by its file, its chat). A row is
  worded once by the light seat (`desk.WORDING`, from the note, what the
  session posted to Tom there (its first post and latest five) and in that
  thread since, and what Tom has said since in that chat, in the thread
  or, for a top-level post, at the top level; a changed prompt or new
  words word the ask again; with when and where it was raised): what is
  needed, a context of two or three short sentences that stands alone, with
  no bare id he cannot open, and a recommendation, empty when the ask gave
  none (the card then has no such line); it is left out when
  that says it asks Tom nothing or he has already answered it, except a
  task's question in Tom's own chat, which is worded as his ask (the task
  is stopped until he answers) and stays until it is answered, its own
  first sentence the line where the wording gives none, and a wake note a
  session wrote as his row (a `Recommend:` line, an `Alternative:` line
  and lines of context),
  which is used as it is when the wording fails. Every row is worded, a
  note's own recommendation too (Approve passes it on), its `Command:`
  kept as written; a held question is worded and stays whatever the
  wording says. Each Mac's watch saves its own to
  `~/Desktop/Valor/asks/<Mac>.json`; the main Mac's puts them on the tab
  as cards (`desk.card`): rated Urgent and Important (a note's `Urgent:` and
  `Important:` lines, else its old `Priority:` line, else the wording's,
  urgent too once the wording's due date is within a working day, worked
  out each run), which set the label and what the card proposes (an
  Approve card's recommended action is its own button, then its writer's
  stated alternative (the note's `Alternative:` line, else the wording's),
  else "Not yet"; a Drop card
  proposes Dismiss); a note's `Hold:` line makes it an FYI line, no card,
  and its `Again: <the gap> | <link>` line starts the Context with "Asked
  again: <the gap> (earlier: <link>)" (`desk.again`).
  The reconcile writes only A to R, by Key, and only where a cell other
  than Updated differs; it never blanks, moves or reuses a row. A new ask
  takes the first blank row; a gone ask's unanswered row is closed (R); an
  answered row is the record and never rewritten, and a later wait on it
  is a new row, Key `<key>#2`, then `#3`; an ask's latest row is its highest `#n`, wherever the tab is sorted. Tom answers on the canvas (S to Y) or with
  a tap in Slack, written there as the canvas would, before or after a
  reconcile, never during one (`desk_answer.TAB`); both read the same
  words off the row (`desk.answer_words`). The main Mac saves the answers
  (each answered card row not closed whose ask is live or was answered in
  the last three days, by its ask's key) to
  `~/Desktop/Valor/asks/desk/decisions.json`, and each Mac's watch delivers
  its own first in its next run, as the pair (the words the card or
  canvas showed and the button or words given, `ledger.heard`; a person's
  desk's held question is closed by a decision fact holding that pair): a
  question's is its answer (by Tom, via Tom's Desk); a post's is a "From
  Tom's Desk" report, naming its record as `report:<key>` for `--from`, to every session
  waiting in that thread whose wait was set by the card's Asked since
  and no decision took yet, once per wait (keyed by the card's line, that
  time and the words: the same words for a later wait are a new decision;
  the same file read again is not, and one already delivered on the row
  since that time is never reported as gone), and the thread's waits set
  before it are no longer asks. The decisions file keeps an answer while
  its row is an ask, so a Mac that has not read it yet still delivers it.
  One whose ask is gone goes as that report to its chat's session, else
  the operator chat's. Tom's held questions
  (live `question` facts about him in each project) are rows too, keyed
  `fact:<project>:<fact>`, until superseded; a wait whose note has
  `Fact: <fact name>` stands for one. An answer on one goes to the
  project's product room session, else the operator chat's. With memory off
  or unreachable there are none, and the waits' rows stand.
- **A person's desk** (`core/desk.py`, Tom, 2026-12-26): the same rows for
  anyone else Valor works with, one Sheet per person per client (a `desk`
  fact about them holds its id, in each of the client's projects), owned by
  the project's Google account and shared with them as a writer. Only a
  post wait whose note has a `Desk: <name>` line, or a held question whose
  claim does, is on it, an Input card unless a `Type:` line says. It is on
  the desk standard (`docs/desk-standard.md`): an Items tab with a canvas
  over it, which each Mac's watch reconciles by Key for its own clients'
  desks, writing only A to R, as Tom's Desk is (a desk that fails is
  logged and the pass keeps the rest); each pass names the canvas
  Desk, puts it first and hides each `(old)` tab (Tom, 2026-12-30). Links is a row's link, else
  how they answer (a `desk-answer` fact about them, set by `desk open
  --answer`; "Answer on this card" without one). Each answer on a row
  the pass wrote for them is delivered naming them, and one on any other
  row (typed onto the tab, whatever its Key) is delivered nowhere; a choice, their words or Dismiss on a held
  question supersedes it with a `decision` fact citing the row, and Not
  yet or Hand to leaves it live.
  `valor-record desk rows` prints one (any whole part of a name finds the
  person across the client, someone's own name before another's alias,
  an alias before a part; an ambiguous one names the matches), `desk
  open` makes or finds it, sharing it with `--email` as a writer when that
  address is not one yet
  (the `toms-desk` skill), through the kernel's record, since a turn
  cannot reach Postgres.
- **A client's board** (`core/desk.py` `pass_on`, Tom, 2026-12-30): a
  desk-standard Sheet a client's person answers on its own canvas, its id
  a `board` fact about them, its since when answers start counting. Each
  Mac's watch reads its own clients' boards' Items (unformatted values)
  as the client's project's Google account, never Valor's own, and writes
  nothing to them. Each answered card row not closed whose Answered at is
  on or after since (an ISO time, or a serial day in the Sheet's time
  zone; one that is neither is passed on, a blank one is not) goes once
  as a `desk` report to the product room session of the client's first
  project naming one, else the operator chat's, keyed by the row and its
  words and time, so a changed answer is a new report. Task rows are not
  passed on. A board is never given a `desk` fact.
- **Everyday Chrome** (`routines/chrome`, `core/chrome.py`; Tom,
  2026-12-18: a Chrome restarted to its profile picker leaves browser
  control down until someone is at the Mac). The routine is the only thing
  that quits or opens everyday Chrome. It runs at load and every 5 minutes.
  - **Bring back:** Chrome down (after a boot, a crash, a quit) opens every
    profile open at its last quit (`Local State`'s
    `last_active_profiles`) and every needed one. A needed profile is one
    signed in as Valor's own Google account or one this Mac's projects
    name, with byob's extension. Each is opened by name: `open -na
    "/Applications/Google Chrome.app" --args --profile-directory=<p>
    --restore-last-session`. That never shows the picker, and restores that
    profile's windows and tabs whatever its startup setting. Chrome running
    with a needed profile unbridged (the picker case) opens just that one,
    without `--restore-last-session`, so its open windows never double.
    One still unbridged after 30 s is not opened again while Chrome's
    process is the same, and one notice says so.
  - **The picker:** before opening a downed Chrome, the routine turns off
    the picker's own "Show on startup" box in `Local State`, for launches it
    does not make (a login's reopen, Chrome's own relaunch). The
    `RestoreOnStartup` key the vault's Homebrew script writes with
    `defaults` is ignored: `chrome://policy` shows it "Recommended, Error,
    Ignored" on these unmanaged Macs (the main Mac, 2026-12-18).
  - **Updates:** Google's updater (`GoogleUpdater`) downloads and stages a
    new version, and does not restart Chrome. Between 06:00 and 07:00 local,
    with no call live and no restart request open, the routine applies a
    staged version (`Last Version` older than the app's):
    1. It keeps each bridged profile's tabs in
       `~/.config/valor/chrome-tabs.json`.
    2. It quits Chrome with SIGTERM (Chrome's clean quit; on 2026-12-17
       AppleScript's quit hung the main Mac's Homebrew run) and waits 60 s.
       Chrome still running is left as it is and said once.
    3. It brings Chrome back as above, then reopens through byob any tab
       not restored, and records `chrome.opened`.
  - **Weekly restart:** the restart keeps the same tab file just before
    `authrestart`. The routine's first firing after the boot checks it the
    same way, then deletes it.
  - **Homebrew:** `permissions.ensure` adds `google-chrome` to
    `~/.config/brew-status/frozen.txt`, Yudame Tools' Don't-update list,
    which both Homebrew nightlies read. It also removes the old login job
    `com.valor.chrome`. Chrome stays in the vault Brewfile, so a new Mac
    still installs it.
- **The Valor folder's history** (`core/snapshot.py`): the `update`
  routine on the Mac whose job sets `VALOR_SNAPSHOT_DIR` (the main Mac:
  `~/work-vault/_valor-desktop_`) copies `~/Desktop/Valor` into that
  folder of Tom's work vault each night, leaving out the secret name
  patterns in `snapshot.SECRETS` (env files and every copy of one, tokens,
  keys, credentials), what `~/Desktop/Valor/snapshot-exclude.txt` names
  (dumps and exports, media) and files of 50 MB or more, commits that folder alone
  with each changed path, and pushes. It holds the vault sync job's lock
  while it copies and skips a vault off `main` or mid-rebase, as that job
  does; a refused push is left to that job. iCloud stays the live copy;
  nothing reads the vault's. A night that commits nothing for a reason
  tells Tom once.
- **LaunchAgents with `StartCalendarInterval`**: routines. Each firing
  runs `python -m core routine NAME`, which starts or continues a run that
  is a child of the routine's objective, so a routine's turn takes the turn
  slot and its spend is metered like any other. `routine NAME --plist`
  prints the plist for this Mac; see [routines.md](routines.md). Every
  update boots out and deletes the job of a routine the checkout no
  longer holds, and installs and loads the job of a routine that has no
  plist on the Mac.
- **Every job runs through Valor.app.** A plist's first argument is
  `settings.launcher`, `~/Applications/Valor.app`'s `valor-run`, which runs
  the rest as its child and exits as it did. macOS attaches a privacy grant
  to that app instead of to the Homebrew Python's path, which changes with
  every upgrade and was asked for each grant again. `python -m core
  permissions` (`core/permissions.py`) builds the app once and never
  rebuilds it, since a rebuild drops its grants, and asks for the grants at
  the Mac ([rollout.md](rollout.md), step 9). Every update checks this
  (`permissions.ensure`): it boots out and deletes the job of a routine
  the checkout no longer holds, builds a missing app, puts the launcher first
  in any `com.valor.*` job still running a bare Python, and reloads it,
  and loads any `com.valor.*` job whose plist is in place but not loaded
  (a turn's sandbox cannot bootstrap a job), and last writes and loads the
  job of each routine the checkout holds that has no plist here, printed in
  the kernel's process with its settings (a plist in place is left as it is).
  The nightly Homebrew job (`com.valor.brew-nightly`, the vault's) runs
  through it too, and so does Yudame Tools' 04:00 job, which only cleans
  the disk there, its Homebrew Updates switched off ([rollout.md](rollout.md),
  step 9). It never uses sudo (`HOMEBREW_NO_SUDO`): a Mac with Touch ID for
  sudo otherwise waits on a fingerprint nobody gives. A cask that needs sudo
  is skipped and named on the `needs a person:` line of that Mac's status
  file in the vault, and the apps a run quit are reopened however it ends.
- **Stop is not `launchctl`.** Stopping a task is `python -m core stop`,
  which fences it in the database, revokes its gateway token, and kills the
  turn's process group. Unloading a LaunchAgent stops a service; it is not
  how work is stopped.

**Sleep.** A MacBook Air sleeps when its lid closes. launchd runs a
calendar job missed during sleep once on wake. A turn in flight when the
Air sleeps is suspended with it, and its stream to the API may not survive
the gap. Holding a power assertion (`caffeinate -i`) for the life of a
turn is the design, so a turn finishes or is stopped by the kernel, never
by the lid (Mission item 1). Whether the Air stays on mains power with
sleep disabled is Valor's operational call for each Mac, not yet made.

## Keychain

Kernel-held secrets live in the kernel key directory, the directory of
the `pg_passfile` setting (`~/.config/valor-kernel/`, mode 700), which the
sandbox profile denies. They are not in the Keychain, because a turn
can read the login keychain (below). A secret is read by name when the
process that needs it starts; a missing name fails the start with the name
in the error. No kernel secret is in the repository or in a turn's environment.
This serves the constraint "bounded authority, metered spending": the
kernel's credentials (its databases, its model and judgement keys) are
authority a turn never holds.

The businesses' own credentials are another matter. Yudame shares them
through its shared 1Password vaults: `Yudame Secrets` for company services,
`m-valor` and `Valor env` for the Valor accounts a turn signs in to and for
tokens Tom makes for Valor. A turn reads one at use time with `op read`,
holds it in memory only, and never writes it to a file, a commit, a log or
a message. `op` signs in with the 1Password service account,
`OP_SERVICE_ACCOUNT_TOKEN`, which a turn's environment carries (checked
2026-10-21) and which the vault `.env` holds for a process that lacks it
(`scripts/deploy-site.sh`). A client with a service account of its own has
it as `op-token.<client>` in the Mac's kernel key directory (row below), and
its projects' turns carry it as `OP_SERVICE_ACCOUNT_TOKEN_<CLIENT>` beside
Valor's, so they reach both: `OP_SERVICE_ACCOUNT_TOKEN="$OP_SERVICE_ACCOUNT_TOKEN_<CLIENT>" op run --env-file=.env.tpl -- ...`
for the client's vaults, plain `op` for Valor's. A credential Valor makes for
itself goes into `m-valor`. Valor's own logins (Instagram, its personal
Gmail) are in its employee vault. The service account can't see that vault:
on 2026-10-26, `op vault list` showed only `m-valor`, `Valor env` and
`Yudame Secrets`. Valor's 1Password user sign-in, `valor@yuda.me` on
`yudame.1password.com`, likely holds the employee vault (unconfirmed), but `op` under it waits
for the 1Password app to unlock, which a turn can't do. So a turn uses the
sessions Tom signs in, and a login it must read goes into `m-valor`.

The project specs are private too, though not secret: they name the
clients, their chats and their people, and the repository is public. They
live in `~/Desktop/Valor/projects/`, synced to every Mac by iCloud, and
the processes Valor.app starts read them under its Full Disk Access; an ssh
session cannot ([projects/README.md](../projects/README.md)).

| Secret | Read by | Today |
|---|---|---|
| The Anthropic credential for frontier turns | The gateway, which sets it on every call; a turn carries only a placeholder, since it runs with its own Claude Code config directory | `claude-token` in the kernel key directory (a long-lived token from `claude setup-token`) when present; otherwise Claude Code's own login, read from the Keychain through `/usr/bin/security`, which lasts about eight hours and is refreshed only by Claude Code sessions on the default config directory |
| Jev's key, `TYPESAFE_API_KEY` | The kernel process, when `run`, `calibrate`, or `serve` builds the judgement port, and only for Jev pointed at its default endpoint | `judgement-keys` in the kernel key directory (mode 600, `NAME=value` lines), written only by `python -m core judgement-keys`, which copies it from the vault `.env` and prints each name with `written`, `kept`, or `missing`, never a value. Held in Jev's adapter object, never in `os.environ`, a ledger row, an exception, or a log line |
| The OpenRouter key, `OPENROUTER_API_KEY` | `python -m core memory chats`, when it extracts chat facts with muse-ember (docs/memory.md, Chat facts) | The same `judgement-keys` file, read by the same `python -m core judgement-keys` from 1Password (`openrouter_key_ref`, Valor env's `OPENROUTER_API_KEY` item; the vault `.env`'s ran out of credit, 2026-12-31); missing, the run is skipped naming it. Passed to the request header only, never into `os.environ`, a ledger row or a log line |
| The Gemini key, `GOOGLE_API_KEY` | A call's process, Meet or Zoom (`core/call.py`), which hears, thinks and speaks through Gemini and has its recording summarised with it; the kernel process, when it builds the judgement port, for the fallback leg at its default endpoint; never a turn's | `google-key` in the kernel key directory (mode 600), written only by `python -m core google-key [--ref OP_REF]`, which reads it with `op read` from `settings.google_key_ref` (the paid "Gemini API Key Yudame Tools" in 1Password's `Yudame Secrets`, Tom, 2026-11-05) and prints `written`, `kept`, or `missing`, never a value |
| A client's own 1Password service account, `OP_SERVICE_ACCOUNT_TOKEN_<CLIENT>` (Tom, 2026-11-11) | Each turn of a project whose spec's `client` has the file, chat sessions and tasks alike (`core/__main__.py` `_client_env`, `core/tasks.py` `client_op`), beside Valor's own `OP_SERVICE_ACCOUNT_TOKEN`, which stays; no other project's turn, and no setup, suite or check step. The turn's Brief says to run `op` with `OP_SERVICE_ACCOUNT_TOKEN="$OP_SERVICE_ACCOUNT_TOKEN_<CLIENT>"` for the client's vaults; plain `op` signs in to Valor's | `op-token.<client>` in the kernel key directory (mode 600, beside `claude-token`), placed by hand on the one Mac that runs the client, never in the iCloud folder; read each turn and never recorded. The vault `.env` that the Macs' `~/.zshenv` exports in every shell holds no such name, so a turn's shells keep it |
| An accessory tool's credential (tools/README.md, Accessory tools): CompanyCam's Personal Access Token; PLAUD's OAuth tokens | CompanyCam's: `tools/companycam/headers.py`, which Claude Code runs as the server's `headersHelper` in a turn of a project whose spec names the tool, with the client's `OP_SERVICE_ACCOUNT_TOKEN_<CLIENT>`. PLAUD's: the `plaud-mcp` server those turns start | CompanyCam's: in the client's own 1Password vault, at the reference the spec's `tools.companycam.token` names, read at each connection and printed to Claude Code alone. PLAUD's: `~/.plaud/tokens-mcp-identity.json` (mode 600), written by the vendor's package through `tools/plaud/login.mjs` and refreshed by it; any turn on that Mac can read the file |
| The OpenAI key, `OPENAI_API_KEY` | The gateway, which sets it on every call of the OpenAI route and drops any key, organization, project, or `proxy-authorization` the turn sent; a gateway with no key forwards the turn's own `authorization`, and a 401 is answered with a body naming which key was refused | `openai-key` in the kernel key directory (mode 600), written only by `python -m core openai-key [--name NAME]`, which copies the vault's key (default `OPENAI_API_KEY`) over the one held and prints `written`, `kept`, or `missing`, never a value |
| Telegram API id, hash, and session | The Telegram bridge, at start | `telegram-keys` (`TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, mode 600) in the kernel key directory, written only by `python -m bridges.telegram keys`, which copies them from the vault `.env` and prints each name with `written`, `kept`, or `missing`; the session is `telegram.session` beside it, mode 600, written by `python -m bridges.telegram login`, which Tom runs and types the code and password into. No output holds any part of the hash |
| Slack app and user tokens | The Slack bridge, at start | `slack-keys` (`<team>_SLACK_APP_TOKEN`, `<team>_SLACK_USER_TOKEN`, mode 600) in the kernel key directory, written only by `python -m bridges.slack keys`, which copies this Mac's own pair in each workspace from the vault `.env` (`SLACK_APP_TOKEN_<MACHINE>`, `SLACK_USER_TOKEN_<MACHINE>`, and `..._<MACHINE>__<LABEL>` for a further workspace; each Mac has its own Slack app in each) under the team id `auth.test` names and prints each name with `written`, `kept`, or `missing`. No output holds any part of a token |
| Mail credentials, `IMAP_USER`, `IMAP_PASSWORD`, `SMTP_USER`, `SMTP_PASSWORD` (a Gmail app password) | The email bridge, at start | `mail-keys` in the kernel key directory (mode 600), copied from the main Mac's (rollout step 5). `python -m bridges.email keys` copies the users from the vault `.env` and prints each name with `written`, `kept`, or `missing`, never a value; the two passwords are in no vault `.env` or 1Password vault a turn reads (2026-11-01, [plans/one-voice-mail.md](plans/one-voice-mail.md)), so it reports them `kept` when `mail-keys` holds them, and otherwise `missing` with the copy from the main Mac to run; the bridge's start names the same copy. Held in the bridge's `Config` only, never in `os.environ`, a ledger row, or a log line |
| The research service's names, `VALOR_RESEARCH_REPO` (its GitHub repository, `owner/name`) and `VALOR_RESEARCH_SERVICE` (its Render env group and web service), and per Mac `VALOR_RESEARCH_DIR` | The deep-research skill's runner (`skills/valor/skills/deep-research/run.py`), in the turn's shell | The two names in the vault `.env`, which every Mac's `~/.zshenv` exports; `VALOR_RESEARCH_DIR`, a checkout to use as it is, only in one Mac's own `~/.zshenv`, never in the synced `.env`. Without it the runner clones the repository to `~/.cache/$VALOR_RESEARCH_REPO`. A missing name fails the run, naming it. Not secrets |
| The GitHub push token, `GITHUB_PUSH_TOKEN` | The merge performer of a task the kernel provisioned, for a merge to a remote, and the `conditions` routine, for fetching a business repository; never the turn and never `push_branch` | `github-keys` in the kernel key directory (mode 600), written only by `python -m core github-key`, which copies it from the vault `.env` and prints `written`, `kept`, or `missing`. For each git call against the remote the kernel writes a config file of its own, mode 600, in the same directory, holding one header (`Authorization: Basic`, user `x-access-token`) scoped to that exact URL, with `http.followRedirects=false` so the header never follows a redirect, gives git its path as `GIT_CONFIG_GLOBAL`, and removes it when git exits; the call also pins no redirect and no proxy on its command line, which outranks the repository's config; the file is named by the PID of the process writing it, and a file a crash left is removed by the next merge once that process no longer exists. GitHub's refusal of the token fails the merge saying to rotate it, or, when it refused a change to `.github/workflows` for want of the `workflow` scope, saying Tom can add that scope |

**Where a merge lands.** A merge lands on the URL and target branch the
kernel recorded in the task's Brief at start: the project spec's
`merge_url`, else its `repo` (never the task's own bare origin, which
only `push_branch` writes), and the spec's
`target_branch` or `branch`, else the branch the source's HEAD names. No
turn changes either, and the broker refuses a merge naming any other. Any
branch may be the target, the remote's default branch included. The URL
the header is written for is plain `https://host/path`, with no user,
port, query, or quoting. A merge to a local origin needs no token; a
`--workspace` task merges with no token.

A project whose spec sets `merge = "pr"` lands its merges through the
task's GitHub pull request instead (`tools/push_branch.PullRequestMerge`),
read from the spec each time the merge is tried, so a running task follows
it. The kernel never pushes the target branch. The merge is done with
nothing to do when the target already holds the head, or when a pull request
at the head or the candidate was merged into it (a task that merged its own;
docs commits above that candidate are named in the result as `left`).
Otherwise it takes the task's open pull request (from the same repository,
its head a commit the task added) and pushes the head to its branch when
that is a fast-forward, or pushes to `valor/<task id>` under an explicit
lease and closes the superseded one naming the new one; it opens a pull
request when there is none and marks a draft ready. Its title, and its
squash commit's, is the `Title:` line of the delivery's report (`done.md`
below `---`, read by `verdicts.merge_action` as `pr_title`), and a reused
pull request is retitled to it; a delivery without one falls back to the
candidate's last commit subject for a new pull request. It merges only once the
pull request's own checks have passed: a failed check (a red CI) sends the
work to `patch` (`checks.failed`, naming the pull request and the checks,
spending no round), whose next candidate fast-forwards the same pull
request, so its CI runs again; a conflict takes the moved target's path, and
checks still running, none registered yet on a new pull request, or a
state GitHub has not settled (`BLOCKED`, `UNKNOWN`) leave the merge
`waiting`, tried every minute without spending a try, and ended two hours
after the candidate first waited. The kernel waits on the checks itself
because the repository's own rules may not hold Valor: Valor's account is an
admin that bypasses a ruleset's required checks. It then squashes with `gh
pr merge --squash --delete-branch --match-head-commit <head> --subject
<title>`, and records
the squash commit (`squash_sha`), which the merge's revert reading and the
next round's work branch build on. gh runs with the same token as
`GH_TOKEN`; a token GitHub refuses or one without pull-request rights takes
the credential path.

What a merge can reach beyond its Brief is bounded by the token alone.
`GITHUB_PUSH_TOKEN` belongs to Valor's own GitHub account, `valorengels`,
and that account is a collaborator only on the repositories Valor builds,
so the token writes nothing else; a repository Valor must not write is one
the account is not a collaborator on. Adding the account as a collaborator
is each repository owner's grant; replacing the token with a fine-grained
one limited to those repositories is Valor's, since the account is its own.

**Reading what a turn wrote.** A file or directory under a turn's own
state is the turn's to change, so the kernel opens it component by
component from a directory it owns, following no link at any step
(`workspace.open_turn_dir`). `open_turn_file` keeps a file only when it is
regular, has one link (a hard link could name a file in the kernel key
directory), and is not sparse, and otherwise returns why. The transcript copy
([harnesses.md](harnesses.md)) is read this way.

`serve` builds the judgement port once, when it starts, and holds the
keys for its life, so a key rotated with `judgement-keys` or `google-key` reaches the
resident kernel only when it starts again (`launchctl kickstart -k
gui/$(id -u)/com.valor.kernel`).
With a judgement key (`judgement-keys` or `google-key`) missing, `serve` exits with `serve refused:` and the
key's name; launchd's `KeepAlive` starts it again, at most once every ten
seconds (launchd's default throttle), and each start writes the same line
to `kernel.log` until the key is installed.

The kernel also exits with status 1 to run its own merged code
(`rollout.restarting`, [architecture.md](architecture.md)); `KeepAlive`
starts it again, so a rollout restart needs no `kickstart`, and it loads
the judgement keys again too. The new kernel's start then kicks each
bridge the merge reached (the launchd section above).

A turn's environment is the operator's, less the kernel's secrets (the `ANTHROPIC_`, `CLAUDE`, and
`AI_AGENT` variables, the OpenAI, TypeSafe, OpenRouter, and GitHub push keys, and the `PG*` password
variables). Over it goes the repository's own `.env` from this Mac's checkout, `~/src/<repo>/.env`
(`workspace.repo_env`), as a developer working there has it. The kernel reads it at each step and
never records it. Setup, suite and lint get all of it; the turn's agent gets it less the kernel's
own names, so a project key never pays for a turn. The task's own variables go over both: a task
with its own database sets every libpq name and gets no `PGPASSWORD`, from the `.env` or anywhere,
so each role its password file covers logs in with its own line. It carries Valor's own
`gh` login, git credential helper, and SSH agent.

It also carries Valor's Google sign-in, valor@yuda.me, which `gws` uses
for Gmail, Calendar, Drive, Docs, Sheets, Slides, Tasks, Contacts, Chat,
Forms, and Meet. Its Gmail is `gmail.readonly`: a turn reads Valor's mail
and cannot send it, and mail under Valor's name leaves only as a chat
session's `email.send` (Tom, 2026-11-01,
[plans/one-voice-mail.md](plans/one-voice-mail.md)). It signs in through the OAuth client "Valor Desktop
Client" in the Google Cloud project Yudame General
(`quickstart-1586433403044`, owned by tom@yuda.me), whose consent screen,
"Yudame Workspace", is Internal: only yuda.me accounts can sign in, with
no Google review and no user cap (Tom, 2026-10-26). Tom set that client
(`224102219743-…`) to Trusted in the admin console and ticked Exempt
trusted apps under Google Cloud session control (2026-11-16, Slack DM
1794832143.904609). `~/.config/valor-gws-client.json` is a spare copy of
it, made by rollout step 6. The refresh
token is `~/.config/gws/credentials.json`, mode 600: gws's plaintext
store, so it does not depend on a keychain key and copies to any Mac.
`token_cache.json` beside it holds the short-lived access token,
encrypted with the keychain's `gws-cli` key. That cache is disposable:
gws skips one it cannot decrypt and writes it again. The token holds only
Workspace scopes, never `cloud-platform` or `pubsub`. Yudame's Google
Cloud session control makes tokens with Cloud scopes sign in again, which
is the likely reason the June token, signed in with gws's default
scopes, failed with `invalid_rapt` on 2026-10-17. It ends
only when it is revoked, the account's password changes, or its
2-Step Verification changes. The Gmail app password in `mail-keys` ends
the same way. Signing in again: rollout step 6.

A client may give Valor an account in its own domain, which that client's
project specs name in `google`
([plans/9f4967d9-google-per-project.md](plans/9f4967d9-google-per-project.md)).
Its gws sign-in is its own folder, `~/.config/gws-<address>`, through an
OAuth client made in the client's own Google Cloud (Internal there, as
Yudame's is here), its refresh token a plain `credentials.json` there; its
client JSON is kept in `m-valor` as "Google OAuth client <address>". A turn
of those projects has `GOOGLE_WORKSPACE_CLI_CONFIG_DIR` set to that folder,
so its `gws` is that account, and its Brief names the variable to reach
Valor's own. Every other project's turn, and the `hours` routine, work as
valor@yuda.me as before.

**Signing in again** (`core/signin.py`, `python -m core google-sign-in --what
gcloud|adc|gws [--account EMAIL] [--configuration NAME]`,
[plans/df389551-self-sign-in.md](plans/df389551-self-sign-in.md)). A lapsed
sign-in of `gcloud`, of application-default credentials or of `gws` is
renewed by Valor itself, with no one at the Mac (Tom, 2026-12-09: "Valor
needs to have complete control of his computer so he can login"). It runs
the tool's own login with a `BROWSER` that opens nothing, takes the Google
page the tool prints, and answers it in Valor's real Chrome, in the profile
signed in as the account (`signin.device`, the same lookup a turn's
`BYOB_DEVICE_ID` uses; a closed profile is opened, never another
account's), through byob's MCP server, which it starts as a turn does
(`~/.claude.json`'s `byob`). That Chrome is signed in to Google, so Google
asks only for the account and its consent; signed out, it asks for the
password and authenticator code from `m-valor`, reached by "Try another
way" past a passkey, so 1Password's own unlock (Touch ID) is never needed.
Google refuses a headless or automated Chrome (`/v3/signin/rejected`, and a
500 page on the code, 2026-12-09), so the call profile's headless Chrome is
not used. Each page is answered by `google.step`, the rules the call's own
sign-in uses, and acted on by `bridges/meet/google_page.js`: a field filled
only once it is the one shown (on 2026-12-09 a password typed into a page
not yet drawn landed in its email field), any other page left alone and
named. gcloud and adc sign in through the account's own Workspace's
client, the one gws uses (`client_secret.json` in its gws folder): for
valor@yuda.me that is "Valor Desktop Client", Trusted and exempt from
Yudame's Cloud session control, so these no longer lapse after about 16
hours, as they did on all four Macs through gcloud's own client
(`32555940559…`, checked 2026-12-09). A client account's client is trusted
only if that client's admin trusts it; until then its gcloud lapses after
the client's Cloud session length and is renewed the same way. ADC is one
per Mac, valor@yuda.me's. Run in the Mac's own session (a turn, or a
`launchctl bootstrap gui/$(id -u)` job): over plain ssh its Chrome profiles
and the vault `.env` cannot be read. gcloud takes about 40 s there before it
prints its page (a reverse lookup of localhost).

A turn runs as the machine's one macOS user, so it can read that user's
login keychain on purpose through the `security` tool, the machine's Claude
login included (rebuild-demonstration.md, Setup: Isolation). Tom decided on
2026-10-01 not to add a separate macOS user for turns: a turn that used the
login to call the provider around the gateway is an accepted risk, because
the gateway is for visibility and honest metering, not a hard wall.

**The kernel key directory.** The passwords for `valor_kernel`,
`valor_memory`, and the owner role on the kernel databases live in a libpq
password file,
`~/.config/valor-kernel/pgpass` (the `pg_passfile` setting; mode 600), and
Jev's key and the OpenRouter key in `judgement-keys`, the mail credentials in `mail-keys`, the Slack tokens in `slack-keys`, the OpenAI key in `openai-key`, the Gemini key (Meet and the judgement fallback) in `google-key`, and the optional long-lived Claude
token in `claude-token` beside it, paths derived from the password file's
so the sandbox deny, derived from the same setting, cannot drift from
them. A Keychain item is readable by a turn through `security`,
and the vault `.env` syncs to iCloud and is loaded into the environment of
the old system's unsandboxed sessions; this directory is neither, and the
sandbox profile denies it. libpq reads the password file for every kernel
connection, so no kernel process holds the password in a string or its
environment. `python -m core secure-login` makes it, adds `valor_memory`'s
lines when it lacks them (written to a file beside it and renamed over it),
and is the only code that writes it. An update runs `db.migrate` alone, never
`secure-login`, so a Mac whose password file predates `valor_memory` runs it
by hand once; until then memory's logins fail with `fe_sendauth: no password
supplied`. Tom's own `psql` reaches the kernel databases by
`export PGPASSFILE=~/.config/valor-kernel/pgpass` in his shell, which no
turn inherits: `workspace_turn` drops the `PG*` password variables.

## Postgres on the machine

Two kinds of cluster run on each machine, and neither is shared with
another Mac or with a turn.

- **The machine cluster**, resident, on the default port and a Unix
  socket. The kernel connects as `valor_kernel`, which can read and append
  and never update or delete the ledger; memory connects as `valor_memory`,
  which owns the schema `memory` and reaches nothing else. Roles and grants are
  [data.md](data.md). The schema `memory` is here until the `memory_dsn`
  setting names the shared memory store (below).
- **A workspace cluster** per task the kernel provisions, on demand, on
  its own port (5440 to 5599; its Redis, 6400 to 6499) with password
  authentication, owned by the workspace, holding only the app's test
  databases. The turn's sandbox reaches it and is denied the machine
  cluster.

The separation exists because a machine cluster that trusted loopback let
a turn reach the ledger as the kernel's role (rebuild-demonstration.md,
Kernel findings 1). It costs one more Postgres, 36 MB idle.

On the machine cluster, every role needs its password on the kernel
databases (`valor_rebuild`, `valor_rebuild_test`): `python -m core
secure-login` puts three `scram-sha-256` rules (socket, `127.0.0.1`, `::1`)
in a marked block ahead of every other rule in `pg_hba.conf`, written to a
temporary file and renamed into place, and puts the original back without
reloading if the server would not parse the result. Other databases on the
cluster keep their `trust` rules. The workspace sandbox profile denies the
cluster's data directory (the `pg_data_dir` setting), so a turn cannot
edit `pg_hba.conf` or the heap files.

**After a Homebrew major upgrade of Postgres.** The upgrade runs `initdb`
for a new data directory, whose `pg_hba.conf` trusts every local login
again. Update the `pg_data_dir` setting to the new directory (the nightly
dump fails, naming both paths, until it matches), then run `python -m core
secure-login` and check that a login without the password file is
refused.

## The shared memory store

The memory library's store ([memory.md](memory.md)) goes on one Postgres that all four
Macs reach, so a standard of working Valor learned for one client is
recalled on another client's Mac (docs/business.md, constraint "Generic
across businesses"). Every record carries its client, its project, and its
ledger. Each Mac's kernel ingests its own ledger's rows into it and recalls
from it; no ledger row, task, or grant crosses with them. The store holds
only what memory ingests from the four ledgers, and it grants nothing
([memory.md](memory.md), Memory grants nothing).

The code is built: the setting `memory_dsn` (`VALOR_MEMORY_DSN`) names the
store, apart from the kernel's DSN. Until the host is chosen it is unset,
and each Mac's memory is the schema `memory` in its own machine cluster.

**Chosen when a second Mac is installed.** At cutover the store stays
where the main Mac's kernel has it: `memory_dsn` unset, the schema `memory`
in the main Mac's own machine cluster. Where the shared Postgres runs, how
each Mac reaches it (address, transport, and the role each Mac's kernel
logs in as, which `memory_dsn` then names), and, if it runs on one of the
four Macs, its line in that Mac's RAM plan are Valor's operational call,
made with the first second Mac's install, and recorded here
then. Until then the RAM plan above has no line for it.

**When a Mac cannot reach the store.** Its server not accepting a
connection within two seconds, the turn runs without memory recall and
does not wait for the store, and its Brief records `Memory: recall
skipped: the store could not be reached (<reason>)`. The ingest after the
turn is skipped the same way; the next one that reaches the store takes
the rows.

## Backups

**Purpose:** a Mac's ledger survives a bad migration or a damaged
database, from last night's dump. **Review:** 2027-03-29 (the routines
pass, Tom 2026-12-28; `com.valor.backup`, 03:00, every Mac).

`python -m core backup` dumps the kernel database to the `backup_dir`
setting, by default `~/valor-backups` on the Mac's own disk, which covers a
bad migration or a damaged database but not the disk itself.
`VALOR_BACKUP_DIR` moves it, carried in the backup job and in the kernel's
job, whose rollout backs up before a schema change. Every Mac keeps its
dumps on its own disk, so `VALOR_BACKUP_KEEP`, in both jobs, holds them
near 3 GB (set 2026-12-03, from each Mac's dump size then): 3 on a Mac
with about 1 GB a dump, 2 with about 2.2 GB, 6 with about 0.5 GB, and
the default 30 with about 80 MB. The prune keeps the newest
dumps by name, verified or not: with a keep of N, a dump that passed its
restore is kept for N-1 later dumps. Each dump is a
`pg_dump` custom-format file with a manifest beside it (counts and SHA-256
digests of the events and documents, read from the dump's own snapshot,
and the dump's own SHA-256). The newest `backup_keep` (default 30) are kept; the ledger itself is
kept forever. The dump refuses a missing directory (an unmounted disk) and a
`pg_data_dir` setting that is
not the cluster's real data directory (read from the server), since every
sandbox profile denies that setting's path. One dump runs at a time per
directory, under an exclusive lock on `.valor_rebuild.lock` there: an external
disk may be exFAT, which has neither hard links nor an exclusive rename, so the lock
is what keeps two dumps from taking one name. A dump and a `migrate` take turns on the
`schema` advisory lock (`db.SCHEMA_LOCK`), which the dump holds from
before its snapshot to the end of `pg_dump`: a rollout landing on the
03:00 backup waits for the dump to finish, and a backup landing on a
migrate dumps the schema after it commits. The directory is synced to
disk after each dump's renames. `python -m core restore DUMP`
restores a dump into a scratch cluster under the kernel key directory (the
`pg_scratch` setting, `~/.config/valor-kernel/run`, which no sandbox profile
can read or write), compares it with its manifest, and removes the cluster.
The digests cover `events` and `documents`, not the schema `memory`, whose
records are rebuilt by ingesting the ledger again. Once memory is on the
shared store, a rebuild ingests all four Macs' ledgers, each from its own
kernel database; what is taken is kept per ledger. A restore is made with
`--no-owner`, so after restoring a dump for use, run `python -m core
migrate` against it: it gives the schema `memory` and its tables back to
`valor_memory`.

**Rehearsed on 2026-10-01** from the command line: `backup` wrote
`valor_rebuild-20261001T151206Z.dump` (1,416 events, max id 1,416, 22
documents, 160,622 bytes) in 4.7 seconds, and `restore` of it matched its
manifest in 1.2 seconds, leaving no cluster behind.

**Installing the nightly job** (03:00; launchd runs a job missed during
sleep once on wake):

```bash
mkdir -p ~/Library/Logs/valor
.venv/bin/python -m core backup --plist > ~/Library/LaunchAgents/com.valor.backup.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.valor.backup.plist
launchctl kickstart gui/$(id -u)/com.valor.backup   # one dump now, by launchd
tail ~/Library/Logs/valor/backup.log
```

Run the first two lines from the kernel checkout: the plist names that
checkout and its interpreter. A launchd job needs macOS's permission to
read and write removable volumes, which Terminal already has; if the
kicked dump fails with "Operation not permitted", grant it to that
interpreter in System Settings, Privacy and Security, then kick it again.
The grant follows the interpreter's binary, so an upgrade of
`python@3.14` voids it and the job then hangs opening the backup
directory. `brew pin python@3.14` keeps the nightly brew job from
upgrading it; after a deliberate upgrade, grant and kick again.
`launchctl bootout gui/$(id -u)/com.valor.backup` removes the job.

## Gaps

Each estimate above is a gap until measured on the Air:

- macOS's own resident memory on a 16 GB Air.
- A connected Telegram bridge after a week of traffic.
- A connected Slack bridge after a day in the live window.
- A working `claude -p` turn's peak, subagents included, and the peak of
  the work it runs (a Django test suite is the first case to measure).
- A Django suite's peak with every test reaching its database (a project's `extensions` make it in the task's Postgres).
