# Claude Code updated nightly (task 7ea4d88e)

**Defect.** Claude Code updates only in an interactive session or on
`claude update`. Every Valor turn is `claude -p`, which never runs the
updater (a `claude -p --debug` on the Pirate, 2026-12-01 05:54 UTC, logged
no updater step). The Macs moved only when someone ran `claude update` at a
terminal: the Cowboy, Captain and Bald at 12:40-12:41 Bangkok on
2026-12-01 (shell history, `~/.claude/remote-settings.json` mtimes); the
Pirate's last terminal logins were 2026-11-04, so it sits at 2.1.318. The
Pirate's settings, env, symlink, permissions and disk match the Bald.

**Build.**
1. Pirate now: confirm no `claude` process is running, then
   `~/.local/bin/claude update` over ssh; check the symlink and
   `claude --version` show the latest (2.1.333 or newer).
2. Vault (`~/Desktop/Valor/brew/brew-nightly-update.sh`, the one nightly
   software job; approved by the chat session, 2026-12-01): in the
   "Claude Code plugins" section, before the plugin updates, add
   `claude update || log "FAILED: claude update"`, skipped with
   `HELD: claude update skipped (watch hold)` when `$WATCH_HELD` is true,
   as the brew upgrade steps are (the existing hold at its stated reach,
   "no install, upgrade or cleanup tonight"; no new guard). Widen the
   comment there to say Claude Code itself is updated for the same reason. Each
   Mac's run refreshes its `~/.local/bin` copy from the vault.
3. Docs: `docs/rollout.md` (step 9's nightly Homebrew paragraph) and
   `skills/README.md` (the yudame plugins line) say the nightly job also
   runs `claude update`, since turns are headless.
4. The first nightly run (04:00 Bangkok, 2026-12-01 21:00 UTC; the
   Cowboy 05:00) comes after this task's turns end. This task proves the
   line by running the edited script's Claude Code section once by hand on
   the Pirate after step 1 (expect "up to date"). The 04:00 log on each
   Mac is named open in the delivery, for the reporting chat session to
   read (`grep -A3 "claude update\|Claude Code" ~/Library/Logs/brew-nightly.log`
   over ssh), not claimed as done.

**Out of scope.** No check or guard. No change to Valor's `update`
routine (one mechanism per concern). No Mac restart, nor FileVault, sudo
or login settings. Nothing else on the other Macs' installs beyond what the
nightly line does.

**Tests.** Docs and a vault script only; no repo code changes, so no new
test. `bash -n` on the edited script. Evidence instead: the Pirate's
version after step 1, and the 04:00 log on each Mac. Cases: a Mac already
current (logs "up to date", exit 0); a Mac under a watch hold (logs HELD, no update); a turn running at 04:00 (the Bald's
turn PID 76114 ran through today's update, so expected safe; record what
the log and the turn show); `claude update` failing (logged FAILED, the
rest of the job runs).

**Stakes.** Low and reversible: one script line and two doc sentences.
