# Weekly restart of the four Macs, and the permissions check after it

**Job:** the Macs restart weekly and come back working without Tom; he hears
only when one needs a hand, with what to click (Tom, Slack DM 2026-12-01).
**Evidence:** audit b4f234ac029d (observed 2026-12-01): FileVault on, no
auto-login, nothing drains, nothing checks grants after login, Chrome not a
login item, the Cowboy up 42 days. **Appetite:** medium. **Grant:** none
needed. Nothing here blocks or refuses anything: the routine skips its own
night on a live call, and the health additions only report.
Claude Code's update is the nightly vault job's (task 7ea4d88e3894). Not here.

## What is built

1. **`core/restart.py` + `routines/restart/`** (daily 05:15, ceiling `act`).
   `NIGHTS`: Pirate Mon, Bald Tue, Captain Wed, Cowboy Thu (Bangkok). The
   runner does nothing (`nothing_due`) unless `VALOR_RESTART=on` is in its
   job's settings (`PLIST_ENV`) and today is this Mac's night. **It is off on
   every Mac.** The update installs every routine's job, so this setting is
   the off switch. On its night it skips if `call.in_progress`. Otherwise it
   writes `restart.requested` on stream `restart` and waits up to 30 min for
   `restart.drained`, then goes on either way: interrupted turns resume
   after start (audit). It reads the password with `credentials`' `op`
   (`op://Valor env/Mac login - <machine>/password`), never in argv, a row or
   a log. It installs the pending macOS updates of the running major release
   (`softwareupdate --install … --restart --user --stdinpass`). With none
   pending it runs `sudo -n fdesetup authrestart -inputplist`, plist on
   stdin. A failure writes `restart.ended failed`, which lifts the hold, and
   one notice naming the Mac and what to do. The kernel's next start ends
   the request `done` with its boot time.
2. **The kernel's hold** (`core/serve.py`). An open `restart.requested`
   holds `schedule` as `restart_due`/`python_moved` do (`_holding`). Once
   only background turns run, the kernel cancels them and writes
   `restart.drained`. A request open for more than 40 min lapses, so a dead
   routine never holds a Mac.
3. **Health** (`core/health.py` `report`, the one mechanism the peer's
   `watch` reads). It adds `logged_in` (console user is this user), `apps`
   (Tailscale, Yudame Tools, everyday Chrome: `/Applications/Google
   Chrome.app` without `--user-data-dir`), `grants` and `claude` (installed
   `~/.local/bin/claude --version` against npm's `latest`, how many releases
   behind). ssh cannot read TCC, so the kernel reads the grants. It does so
   at start and hourly, the way `Tailnet` keeps its clock: Valor.app's four
   (`permissions.granted`) plus Chrome's Microphone and Screen Recording. It
   writes a `machine.grants` row when they change, and health reads the
   latest row. These are a new `needs` list, each item with its click path.
   They are not in `healthy`, so they hold no upgrade and run no `--fix`.
4. **Watch** (`routines/watch`). `needs` changes get a `watch.needs` row.
   Each new item is reported once to the operator session, naming the Mac
   and what to click. Claude counts when it is more than 3 releases behind.
   A target unreachable during its own restart window (05:15–08:00 on its
   night) is reported after 1 h, not 24 h ("at the X: type the password").
5. **Chrome at login.** `permissions.ensure` writes `com.valor.chrome`
   (RunAtLoad, `open -g -a "Google Chrome"`) when it is missing, and loads
   it. That reaches all four at the update. It is not System Events, whose
   Automation prompt hung over ssh (2026-12-01).
6. **Cowboy, by hand over ssh.** First confirm which Ollama answers :11434,
   and that the Tailscale app holds the tailnet. Then `brew services stop
   ollama tailscale` (the user agents, which have failed since boot, codes
   1 and 78). `/Library/LaunchDaemons/sh.brew.tailscale.plist` needs sudo,
   so it goes in Tom's Cowboy steps.
7. **Missed timed jobs.** 05:15 is after every nightly job but `sentry`
   (06:00) and `memory-bench` (07:00 on the 1st). On a night with a macOS
   update, the Mac may be off at 06:00. The skipped sentry run loses
   nothing: the next night lists the same unresolved issues. No fix.
8. **Docs:** `docs/machine.md` (restart, health fields, Chrome job),
   `docs/rollout.md` (one-time steps per Mac, turning the switch on).

## Out of scope

Restarting any Mac, `VALOR_RESTART=on` anywhere, FileVault, sudoers,
login-password or Software Update settings, and installing any macOS update.
All of these wait for Tom at each Mac. Upgrading the Cowboy to macOS 27 is
one of his steps there, not the routine's. Also out: a check that blocks
anything, and `--fix` opening apps (the login items start them).

## Tests (made-up names; stub `op`, `sudo`, `softwareupdate`, npm, TCC db)

- Hold: with a running job, a request starts no new job. When the job ends,
  `restart.drained`, and the background turn is cancelled. `restart.ended`
  resumes scheduling. A 41-min-old request holds nothing.
- Routine: switch off, or not this Mac's night: `nothing_due`, no row. A
  live call: skipped, no hold. No drain in 30 min: it restarts anyway. A
  same-major update goes to softwareupdate and another major is ignored.
  None pending: authrestart. sudo refused: `failed`, hold lifted, one
  notice. The password appears in no row, log or argv.
- Health: logged out, an app not running, a denied or missing grant row,
  claude 4 behind: each a `needs` item; `healthy` unchanged. Unreadable npm:
  no item.
- Watch: each `needs` item reported once and again only when new. A
  `needs`-only Mac is not held. Unreachable in its window: reported at 1 h;
  outside it, 24 h as before.
- ensure: Chrome job written once, never rewritten. `python -m core
  routine restart --plist` carries `VALOR_RESTART` when set.
- Live: after the rollout, `core health` on all four shows the new fields,
  and each routine run logs `nothing_due`.
