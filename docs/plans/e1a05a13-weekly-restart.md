# Weekly restart of the four Macs, and the permissions check after it

**Job:** the Macs restart weekly and come back working; Tom hears only when
one needs a hand, with what to click (Slack DM 2026-12-01; audit
b4f234ac029d). **Appetite:** medium. **Grant:** none: nothing blocks or
refuses. Claude Code's update is the vault nightly's (task 7ea4d88e3894).

## What is built

1. **`core/restart.py`, `routines/restart/`** (05:15 daily, `act`): Pirate
   Mon, Bald Tue, Captain Wed, Cowboy Thu (Bangkok). `nothing_due` unless
   `VALOR_RESTART=on` (`PLIST_ENV`; **off on all four**) and it is this
   Mac's night. Then: skip on a live call; `sudo -n softwareupdate
   --download` same-major updates; write `restart.requested {update}`; wait
   up to 30 min for `restart.drained` and the vault's brew run; recheck the
   call (`skipped`); read `op://Valor env/Mac login - <machine>/password`
   (stdin only); `sudo -n softwareupdate --install … --restart --user
   valorengels --stdinpass`, else `sudo -n fdesetup authrestart
   -inputplist`. Any failure: `restart.ended failed`, hold lifted, one notice
   (quiet where no session hears it; health carries it, item 3).
   The sudoers line is a constant (`restart.SUDOERS`) matching the argv
   byte for byte, printed in docs/rollout.md.
2. **Hold** (`core/serve.py` `_holding`): an open request starts no job.
   Jobs finish; `restart.drained` when none runs. Background turns are
   cancelled only at 25 min. A start ends the request `done` only when
   `kern.boottime` is after it. The request lapses at 90 min.
3. **Health** (`core/health.py` `report`, the one mechanism `watch` reads)
   adds `logged_in`, `apps` (Yudame Tools, everyday Chrome; Tailscale is
   the existing `tailscale`), `claude` (releases behind npm `latest`; across
   a minor bump, the new minor's patches and its .0), `restart` (switch,
   night, open request with `update`, `last` ended night) and `grants`. ssh
   cannot read TCC, so the kernel reads Valor.app's grants and Chrome's
   (`com.google.Chrome`: Microphone, ScreenCapture) hourly, writing
   `health.grants` on change; health shows that row with its time. These
   feed a `needs` list with each item's click path: logged out, Tailscale
   waiting on a sign-in, an app not open, a grant refused (a row saying no,
   or Valor.app's Full Disk Access when the system TCC.db will not open),
   Claude more than 3 behind, a failed last night. A grant with no row is
   shown, not a need (`unknown` while a database will not open). Outside
   `healthy`: they hold nothing and fix nothing. The screen-recording
   re-ask is not in TCC.db, and docs say so.
4. **Watch:** each new `needs` item is reported once, only where the
   operator session hears it: the Cowboy, for itself (read in-process) and
   the three it reads; the Captain reports none. A peer reports a target as not back only when its last
   read had the switch on: 1 h after the first failed read after 05:15, or
   2 h when an update was pending. Otherwise it waits 24 h. A Cowboy that
   does not come back is seen only as the Captain's Sentry event.
5. **Chrome at login:** `permissions.ensure` installs `com.valor.chrome`
   (RunAtLoad, `open -g -a "Google Chrome"`) when it is missing.
6. **Cowboy, by hand:** confirm which Ollama serves :11434, then `brew
   services stop ollama tailscale`, both failing since boot. The
   Tailscale system daemon needs sudo, so it is Tom's step.
7. **Missed jobs:** every vault job (03:00, 04:00) and routine but `sentry`
   (06:00) and `memory-bench` (07:00 on the 1st) start before 05:15.
   Neither loses work when skipped, so there is no fix.
8. **Docs:** `docs/machine.md`. `docs/rollout.md` holds Tom's steps per
   Mac: the 1Password item, the sudoers line, the daemon, the first watched
   restart and what to note, and the rule: switch on only if the Mac came
   back logged in and on the tailnet unaided. If not, Tom chooses between
   typed passwords and FileVault off. The update path is unverified until
   the Cowboy's first watched restart.

**Out of scope until Tom is at each Mac:** any restart, the switch,
FileVault, sudoers, the login password, and any macOS install.

## Tests (made-up names; stubs for op, sudo, softwareupdate, npm, TCC)

- **Hold:**
  - A request starts no job.
  - A background turn runs on to 25 min.
  - A boot before the request leaves it open.
  - It lapses at 91 min.
- **Routine:**
  - Off or not its night: no row.
  - A live call before, or during the wait, skips the night.
  - The download comes before the request; another major is ignored.
  - authrestart runs when no update is pending.
  - Any failure lifts the hold, with one notice.
  - The password appears in stdin only.
  - The fdesetup argv equals the docs' sudoers line.
- **Health:**
  - Each `needs` case is reported, and `healthy` is unchanged.
  - A grants row from before boot is not shown as current.
  - Chrome's rows are its own.
- **Watch:**
  - A Mac's own item is reported once, with no ssh.
  - With the switch on: a peer is reported at 1 h, and not at 70 min
    on an update night.
  - With the switch off: 24 h.
- **ensure:** the Chrome job is written once.
- **Live:** `core health` on all four shows the fields; the routine logs
  `nothing_due`.
