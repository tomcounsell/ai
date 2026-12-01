# Weekly restart of the four Macs, and the permissions check after it

**Job:** the Macs restart weekly and come back working without Tom; he hears
only when one needs a hand, with what to click (Tom, Slack DM 2026-12-01).
**Evidence:** audit b4f234ac029d (observed 2026-12-01): FileVault on, no
auto-login, nothing drains, nothing checks grants after login, Chrome not a
login item, the Cowboy up 42 days. **Appetite:** medium. **Grant:** none
needed: nothing blocks or refuses; the routine skips its own night on a live
call, and the health additions only report. Claude Code's update is the
nightly vault job's (task 7ea4d88e3894), not here.

## What is built

1. **`core/restart.py` + `routines/restart/`** (daily 05:15, ceiling `act`).
   `NIGHTS`: Pirate Mon, Bald Tue, Captain Wed, Cowboy Thu (Bangkok).
   `nothing_due` unless `VALOR_RESTART=on` is in its job's settings
   (`PLIST_ENV`) and it is this Mac's night; **off on every Mac** (the
   update installs every routine's job, so the setting is the switch). On
   its night, in order:
   a. skip on `call.in_progress`;
   b. same-major macOS updates pending: `sudo -n softwareupdate --download`
      them first, so the hold covers only install and restart;
   c. write `restart.requested` (stream `restart`); wait for
      `restart.drained`, and for the vault's `brew-nightly-update.sh` to
      exit, up to 30 min, then go on (interrupted turns resume after start);
   d. check `call.in_progress` again: a call ends the request `skipped`;
   e. the password from `op` (`op://Valor env/Mac login - <machine>/password`,
      through `credentials`' `op` helper), passed only on stdin, never argv,
      environment, a row or a log; then `sudo -n softwareupdate --install
      <labels> --restart --user valorengels --stdinpass`, or with none
      pending `sudo -n fdesetup authrestart -inputplist`.
   Any failure (no item, sudo refused, install failed) writes
   `restart.ended failed`, which lifts the hold, and one notice naming the
   Mac and what to do.
2. **The kernel's hold** (`core/serve.py`): an open `restart.requested`
   holds `schedule` (`_holding`, as `restart_due` does). Running jobs of
   every kind are let finish; `restart.drained` is written when none runs.
   Background turns still running 25 min after the request are cancelled
   then. A kernel start ends the request `done` only when `sysctl
   kern.boottime` is later than the request row; a rollout or Python-move
   restart leaves it open and holding. A request open 90 min lapses
   (download excluded, so install prep fits), so a dead routine never holds
   a Mac.
3. **Health** (`core/health.py` `report`, the one mechanism the peer's
   `watch` reads) adds `logged_in` (console user is this user), `apps`
   (Tailscale, Yudame Tools, everyday Chrome: `/Applications/Google
   Chrome.app` without `--user-data-dir`), `grants` and `claude` (installed
   `~/.local/bin/claude --version` against npm's `latest`, releases behind)
   and `restart` (the switch and this Mac's night).
   ssh cannot read TCC (Captain, 2026-12-01: every grant read `None`), so
   the kernel, which has Full Disk Access, reads Valor.app's four
   (`permissions.granted`, given a `client` and service list, default
   Valor.app's `GRANTS`) and Chrome's (`com.google.Chrome`:
   `kTCCServiceMicrophone`, `kTCCServiceScreenCapture`) at start and hourly,
   writing `machine.grants` on change; health shows the latest row with its
   time. Logged out, no grant item is given as current. macOS's periodic
   "keep recording the screen?" approval is not in TCC.db's access table, so
   a row of 2 can hide it; docs/machine.md says the item cannot see it.
   These form a `needs` list with each item's click path, outside
   `healthy`: no upgrade held, no `--fix`.
4. **Watch:** a `needs` change gets a `watch.needs` row; each new item is
   reported once to the operator session, naming the Mac and the click.
   Claude counts at more than 3 releases behind. A Mac whose last read said
   `restart` on, unreachable in its window (05:15–08:00 on its night), is
   reported after 1 h, not 24 h: "the X restarted and did not come back:
   someone at it types the password". Switch off: 24 h as before.
5. **Chrome at login:** `permissions.ensure` writes `com.valor.chrome`
   (RunAtLoad, `open -g -a "Google Chrome"`) when missing and loads it,
   reaching all four at the update. It does not use System Events, whose
   Automation prompt hung over ssh (2026-12-01).
6. **Cowboy, by hand over ssh:** confirm which Ollama answers :11434 and
   that the Tailscale app holds the tailnet. The app is the standalone
   variant (`io.tailscale.ipn.macsys`, its network extension active,
   observed 2026-12-01). Whether the Homebrew system daemon is loaded and
   connected needs `sudo launchctl print system/<label>`, Tom's step at
   the Cowboy before he removes it. If nothing keeps the Cowboy on the
   tailnet before login, removing the daemon is still right (the Brief
   orders it), but a Cowboy at the login window is then unreachable, not
   visible; the delivery says so. Then `brew services stop ollama
   tailscale`; the user agents have failed since boot (exit codes 1 and
   78). `/Library/LaunchDaemons/sh.brew.tailscale.plist` needs sudo and
   goes in Tom's Cowboy steps.
7. **Missed timed jobs.** The vault jobs on all four (`com.valor.backup`
   03:00, `com.valor.brew-nightly` 04:00, `me.yuda.brew-status` 04:00) and
   every routine but two start before 05:15; a long brew run is waited
   for (1c). Still skippable on an update night: `sentry` (06:00), whose
   next run lists the same unresolved issues, and `memory-bench` (07:00 on
   the 1st, only if the 1st is that Mac's night). Neither loses work. No fix.
8. **Docs:** `docs/machine.md` (restart, health fields, Chrome job) and
   `docs/rollout.md` (Tom's steps per Mac, turning the switch on).

## Tom's steps at each Mac (in the delivery and docs/rollout.md)

**What the first watched restart decides.** The kernel, routines and
Tailscale.app all run only after login, so a Mac at the login window is off
the tailnet and the peer reads nothing. Its `logged_in=false` is visible only
to Tom at the screen. He notes three things. Where it landed: desktop, login
window, or FileVault screen. Whether a peer could `ssh` to it before anyone
typed. Once logged in, `core health`'s `logged_in`, `apps` and `needs`.
The outcome goes in the record. **Switch on only if it came back logged in
and on the tailnet unaided.** Otherwise that Mac's switch stays off, and Tom
gets the choice in plain terms: weekly restarts that need someone to type
the password, or FileVault off with automatic login. The second is a
one-way door and his to open.


There is no "Mac login" item in 1Password (checked 2026-12-01, titles only),
so he adds one per Mac. He adds a sudoers rule naming `/usr/bin/fdesetup
authrestart` and `/usr/sbin/softwareupdate`, and does the first watched
restart. The Cowboy also needs its daemon removed and its macOS 27 upgrade.
The Cowboy has a same-major update pending (26.7.3), so its first watched
restart uses the update path. If it does not, the report says that path was
never watched. Whether `softwareupdate --restart` comes back unlocked like
authrestart is **unverified** until then.

## Out of scope

Restarting any Mac, `VALOR_RESTART=on` anywhere, FileVault, sudoers,
login-password or Software Update settings, and installing a macOS update:
all wait for Tom at each Mac. Also out: anything that blocks, and `--fix`
opening apps.

## Tests (made-up names; stub `op`, `sudo`, `softwareupdate`, npm, TCC db)

- **Hold:**
  - A request starts no new job.
  - A running background turn is not cancelled before 25 min; at 25 min it
    is cancelled and `restart.drained` follows.
  - `ended` resumes scheduling.
  - A 91-min request holds nothing.
  - A start with a boot time before the request leaves it open and holding;
    a later boot ends it `done`.
- **Routine:**
  - Off, or not this Mac's night: `nothing_due`, no row.
  - A live call: skipped, no row.
  - A call that starts during the wait: `skipped`, hold lifted.
  - A pending update downloads before the request row; another major
    version is ignored.
  - No drain in 30 min: it goes on.
  - None pending: authrestart.
  - sudo refused, a softwareupdate failure, or a missing item: `failed`,
    hold lifted, one notice.
  - The password reaches only stdin: absent from every argv, environment,
    row and log.
- **Health:**
  - Logged out, an app down, a grant denied or missing, claude 4 behind:
    each is a `needs` item, and `healthy` is unchanged.
  - Logged out with a grants row from before boot: the item shows its time
    and is not current.
  - npm unreadable: no item.
- **Grants:** Chrome's own rows are read, and Valor.app's rows are not
  counted as Chrome's.
- **Watch:**
  - Each item is reported once.
  - A Mac with only `needs` is not held.
  - Last read with the switch on, unreachable in its window: reported at
    1 h. With the switch off, or outside the window: 24 h.
- **ensure and plist:** the Chrome job is written once and never rewritten,
  and `--plist` carries `VALOR_RESTART` when it is set.
- **Live:** `core health` on all four shows the new fields, and each Mac's
  routine logs `nothing_due`.
