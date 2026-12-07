# Weekly restart of the four Macs, and the permissions check after it

**Job:** the Macs restart weekly and come back working; Tom hears only when
one needs a hand, with what to click (Slack DM 2026-12-01; audit
b4f234ac029d). **Appetite:** medium. **Grant:** none: nothing blocks or
refuses. Claude Code's update is the vault nightly's (task 7ea4d88e3894).

## What is built

1. **`core/restart.py`, `routines/weekly_restart/`** (every 5 min, `act`),
   revised for Tom's 2026-12-01 ask, "a calendar event that I accept to
   represent my agreement to be present": the restart runs only in the slot
   of event `g2ed21mular7bef4ld9qr6qmo4` (Thu 14:00-14:45 Bangkok) in a
   week Tom accepted it. The 05:15 nights and `VALOR_RESTART` are gone; the
   rename takes the 05:15 job off each Mac at its update. The main Mac (last,
   it reads the calendar and hears Tom) walks the other three, then itself:
   it gives a Mac its turn over ssh (`~/.config/valor/restart-go`, then
   kickstart), waits for it to be back (health: boot inside the slot,
   `restart.back`) or to end its turn otherwise, or reports it not back
   after 20 min (50 when it may update), whether unreachable or reachable and
   stuck, the occurrence still read 50 min past its end (no new turn
   then); one it cannot reach before its turn
   is reported once and skipped (tried again while the slot lasts); one
   whose turn command fails is reported once with its error and skipped
   that week; a turn counts only once its ssh succeeded. The turn goes to
   the first due Mac the time left fits. A Mac starts with 15 min left (the last, 7) and may update
   with 40 left: in a 45-min slot only the first; the main Mac's update and
   the first session with its setup need about 90. On its turn: skip on a live call; `not set up`
   when `sudo -n -l` refuses or no 1Password item (tried again once every Mac due has had a turn, at least 5 min after its own);
   download same-major updates; `restart.requested`; wait up to 5 min for
   `restart.drained`; recheck the call; `sudo -n softwareupdate --install …
   --stdinpass`, else `sudo -n fdesetup authrestart -inputplist`, password
   on stdin only. Failures and `not set up` reach Tom as health needs.
2. **Hold** (`core/serve.py` `_holding`): an open request starts no job.
   Jobs finish; `restart.drained` when none runs. Background turns are
   cancelled at 4 min. A start ends the request `done` only when
   `kern.boottime` is after it. The request lapses at 90 min.
3. **Health** (`core/health.py` `report`, the one mechanism `watch` reads)
   adds `logged_in`, `apps` (Yudame Tools, everyday Chrome; Tailscale is
   the existing `tailscale`), `claude` (releases behind npm `latest`; across
   a minor bump, the new minor's patches and its .0), `restart` (boot
   time, open request with `update`, `last` ended turn) and `grants`. ssh
   cannot read TCC, so the kernel reads Valor.app's grants and Chrome's
   (`com.google.Chrome`: Microphone, ScreenCapture) hourly, writing
   `health.grants` on change; health shows that row with its time. These
   feed a `needs` list with each item's click path: logged out, Tailscale
   waiting on a sign-in, an app not open, a grant refused (a row saying no,
   or Valor.app's Full Disk Access when the system TCC.db will not open),
   Claude more than 3 behind, a last turn failed or not set up. A grant with no row is
   shown, not a need (`unknown` while a database will not open). Outside
   `healthy`: they hold nothing and fix nothing. The screen-recording
   re-ask is not in TCC.db, and docs say so.
4. **Watch:** each new `needs` item is reported once, only where the
   operator session hears it: the main Mac, for itself (read in-process) and
   the three it reads; a Mac it does not read reports none. Not back is the restart
   routine's report (item 1).
5. **Chrome at login:** `permissions.ensure` installs `com.valor.chrome`
   (RunAtLoad, `open -g -a "Google Chrome"`) when it is missing.
6. **The main Mac, by hand:** confirm which Ollama serves :11434, then `brew
   services stop ollama tailscale`, both failing since boot. The
   Tailscale system daemon needs sudo, so it is Tom's step.
7. **Missed jobs:** none; the slot is in the afternoon.
8. **Docs:** `docs/machine.md`; `docs/rollout.md` and the event's
   description hold Tom's setup steps per Mac (1Password item, sudoers
   line, one Mac's Full Disk Access, the main Mac's old Tailscale job).

**Out of scope:** restarting a Mac by hand, FileVault, sudoers, the login
password, and installing a macOS update outside the routine.

## Tests (made-up names; stubs for op, sudo, softwareupdate, gws, ssh, TCC)

- **Hold:** no new job; a background turn cancelled at 4 min; open until a
  later boot; lapses at 90 min.
- **A Mac's turn:** none given or past the slot: nothing; a live call,
  before or during the wait, skips; sudoers or 1Password missing: `not set
  up`; download before the request; no update without time for one; the
  password on stdin only; failures lift the hold; argv equals the docs'
  sudoers line.
- **The main Mac's walk:** unaccepted, declined, tentative or no slot: no
  turn given; accepted: one Mac at a time, the main Mac last; not back
  reported once and the next goes on; a failed turn command reported
  once, the next fitting Mac takes the firing; not set up retried; no time left:
  waits.
- **Health and watch:** each need reported once; grants as before.
- **ensure:** the Chrome job is written once.
