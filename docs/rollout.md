# Rolling Valor out to a Mac

How a Mac gets the kernel: a fresh one, or one still running the old
system, whose retirement is part of the same rollout. Each Mac serves one
client's projects ([machine.md](machine.md)). The main Mac went first
(2026-10-14); its cutover left the old system's files and jobs in place,
which the 2026-10-16 sweep retired with step 8 below.

Another Mac went second: its handover (step 7) ran 2026-10-19 with the
kernel in `~/src/ai-kernel-staging`; the swap, retirement and jobs (steps
3, 8, 9) ran 2026-10-20 as one script, and step 10 passed (Tom's chat and
voice checks aside). The notes in steps 3, 9 and 10 are what that run
found.

**Then the other two Macs,** which serve customers and teams, once
the new system was shown a valid replacement. The bar, Tom's words
(2026-10-16): "a successful teamwork session in a group telegram chat,
where Valor acts properly according to his persona and accomplishes tasks
with Tom and the team. The Eng: Fabrikam group is a great example of how
well Valor has been working with the team for several months. The rebuild
has to be as good if not better than that." Tom recorded it met on
2026-10-22 ([plans/team-chat.md](plans/team-chat.md), Done), and both had
switched over by 2026-10-25 (Tom: "the other macs switched over
already"). On 2026-10-25 each ran `com.valor.kernel` and
`com.valor.kernel.telegram` from `~/src/ai`, and each ledger held messages
from its projects' groups.

Run from the Mac (or over SSH as `valorengels`), in `bash`:

```
export PATH=/opt/homebrew/bin:/opt/homebrew/opt/postgresql@18/bin:$HOME/.local/bin:$PATH
export PGPASSFILE=~/.config/valor-kernel/pgpass VALOR_MACHINE="<this Mac's name>"   # this Mac's name
export VALOR_PGPORT=5433   # only when Postgres 18 is not on 5432
D=gui/$(id -u); LA=~/Library/LaunchAgents; PY=.venv/bin/python
OLDPY=~/src/ai/.venv/bin/python   # the old system's interpreter, before step 3
CUT=~/valor-retired/cutover-$(date +%F); mkdir -p $CUT
```

## Before the day

- **The Mac's projects have specs** in `~/Desktop/Valor/projects/` (the
  private, synced folder; [projects/README.md](../projects/README.md)), each
  with `machine` set to this Mac's name and `chats` taken from the old
  system's routing (`~/Desktop/Valor/projects.json`; over SSH its copy
  `~/src/ai/data/projects.last_known_good.json`). A chat the old system read
  and no spec names is a chat nobody reads after step 7.
- **The folder has synced** to this Mac, and Valor.app holds Full Disk
  Access (step 9) before the bridges start: without both, the kernel and
  bridges read none of its specs.
- **Valor can push** to each repo: `gh api repos/OWNER/REPO --jq .permissions.push`.

## Steps

1. **Stop the old updater** first: it pulls `main` every 30 minutes, and
   `main` is now the kernel.
   `launchctl disable $D/com.valor.update; launchctl bootout $D/com.valor.update`
2. **Prerequisites.** Apple's Command Line Tools (the kernel runs the
   root-owned `/Library/Developer/CommandLineTools/usr/bin/git`); Homebrew
   `postgresql@18` as a service (on 5432, or on another port named by
   `VALOR_PGPORT` in every job and the shell profile when 5432 is taken);
   `uv`, `node`, `gh` (Homebrew's, linked: a hand-placed copy at
   `/opt/homebrew/bin/gh` stops every nightly `brew` linking it, and
   `gh auth setup-git` writes the path it ran from into the git credential
   helper; a Mac, 2026-11-21), `redis` (tasks start their own servers), `dovecot`
   and `openssl` (the email tests only); `claude`, `codex`, and
   `npm install -g @earendil-works/pi-coding-agent@1.0.0` (the pin in
   `harnesses/pi.py`); `sentry-cli`, `officecli`, `gws`; byob for the
   browser (an MCP server in `~/.claude.json`, not a command); `ffmpeg` (the voice process decodes and encodes audio with it).
   The headless browser `look` runs (`VALOR_BROWSER`, [browser.md](browser.md)):
   `uv venv ~/.local/share/valor-browser && uv pip install --python ~/.local/share/valor-browser/bin/python playwright==1.58.0 && PLAYWRIGHT_SKIP_BROWSER_GC=1 ~/.local/share/valor-browser/bin/playwright install chromium-headless-shell`.
   That Playwright pins build 1208, the one `settings.browser` names; the
   kernel's own Playwright installs a newer build. Any Playwright install
   deletes every build no installed Playwright names (its links in
   `ms-playwright/.links`). The variable stops this install deleting other
   projects' builds; the venv, which no cache clean removes, keeps naming
   1208 so later installs leave it. A `uv tool run` install named it from
   uv's cache, and once that was cleaned the next install elsewhere deleted
   1208 (two Macs, 2026-11-24). It is done when
   `~/Library/Caches/ms-playwright/chromium_headless_shell-1208/INSTALLATION_COMPLETE` exists.
3. **The checkout.** The kernel runs from `~/src/ai`. On a Mac with the old
   system there: `git -C ~/src/ai branch retired/old-main`, then
   `cd ~/src/ai && git fetch origin && git checkout -B main origin/main && uv sync --frozen`.
   While the old system still serves, the kernel can instead be readied in
   a clone beside it, `~/src/ai-kernel-staging`, and steps 4 to 6 and 10's
   suite run from there; after step 7 it is swapped in: record
   `cp -p $LA/com.valor.*.plist $CUT/` (its jobs name the staging path),
   boot each `com.valor.*` job out, then
   `mv ~/src/ai ~/src/ai-old && mv ~/src/ai-kernel-staging ~/src/ai && cd ~/src/ai && git pull --ff-only && git worktree repair && uv sync --frozen`
   (the repair re-links worktrees made from staging), step 8 is given
   `~/src/ai-old`, and step 9 regenerates every job.
   Never commit in it afterwards, and leave it clean (`git status` shows
   nothing): a rollout or an update fast-forwards it, and an edit there runs
   unchecked. Work in a worktree instead.
4. **The kernel database.** `$PY -m core migrate` makes the roles, the
   database and the schema, and runs `secure-login` (`pgpass`, the
   `pg_hba.conf` rules). Add `export PGPASSFILE=~/.config/valor-kernel/pgpass`
   to the shell profile. Where another Postgres (two Macs'
   `postgresql@15`) also starts at login, the two race for 5432: put
   `port = 5433` in `postgresql@18`'s `postgresql.conf`, add
   `export VALOR_PGPORT=5433` to the profile, and set `VALOR_PGPORT` when
   step 9 generates the jobs.
5. **Keys**, copied from the main Mac without printing them:
   `for K in claude-token github-keys judgement-keys openai-key google-key mail-keys sentry-dsn telegram-keys; do ssh valorengels@valor-the-cowboy cat .config/valor-kernel/$K > ~/.config/valor-kernel/$K; chmod 600 ~/.config/valor-kernel/$K; done`.
   Never `slack-keys`: it holds the main Mac's own Slack app, whose Socket
   Mode token must not run on two bridges. Each Mac has its own (step 9).
   `mail-keys` comes only this way: the mailbox's app password is in no
   vault a turn reads (2026-11-01), so `python -m bridges.email keys`
   reports it `kept` when `mail-keys` holds it.
   **The routes to the other Macs** (a hand-on, the `watch` routine and the
   dashboard's Delegation page,
   `core/remote.py`: `ssh -o BatchMode=yes valor-the-<name>`, the user's
   `~/.ssh/known_hosts` and `id_ed25519`, no prompt). Every peer's host key
   goes into this Mac's `known_hosts` under its Tailscale name
   (`valor-the-<name> ssh-ed25519 <key>`): the peer's
   `/etc/ssh/ssh_host_ed25519_key.pub`, read on the peer over a route that
   already works and matching `ssh-keyscan -t ed25519 <peer>` from here.
   This Mac's `~/.ssh/id_ed25519.pub`
   goes into every peer's `~/.ssh/authorized_keys`, and every peer's into
   this Mac's. Then from each of the four Macs to each other,
   `ssh -o BatchMode=yes <peer> true` exits 0: all 12 pairs. A pair that
   fails says "no route from <this Mac> to <that Mac>" on a hand-on
   (2026-12-04: a Mac had none of its peers' host keys).
   Calibrate the judge from a copy of the main Mac's whole `~/src/valor-demo/items/`
   (the judgement file names case files beside it):
   `$PY -m core calibrate <items>/judgement/intake.underspecified.json`
   (its `task_sha256` equals `JUDGE.calibrated` in `core/judgement_tasks.py`).
6. **Valor's accounts for turns** (rule 1): `~/.config/gh/hosts.yml` from
   `github-keys` and `gh auth setup-git`; `~/.sentryclirc` with `org=yudame`;
   `claude plugin marketplace add yudame/skills`, then
   `claude plugin install yudame@yudame` and `yudame-dev@yudame`. Not
   `install.sh`: turns take the skills from the plugins, and a second copy
   would load each one twice.
   Valor's Google sign-in for `gws` ([machine.md](machine.md)), copied
   from the main Mac over any old sign-in on this Mac, since an old
   encrypted credential is loaded ahead of the copy (checked 2026-10-17)
   and is dead: `gws auth logout`
   (it keeps `client_secret.json`), then
   `ssh valorengels@valor-the-cowboy cat .config/gws/credentials.json > ~/.config/gws/credentials.json; chmod 600 ~/.config/gws/credentials.json`
   and the OAuth client from 1Password,
   `op read --out-file ~/.config/gws/client_secret.json 'op://Yudame Secrets/Google Oauth Client Valor Desktop Client/client_secret_json'`
   (mode 600; anyone at yuda.me signs in their own account through it),
   and the spare copy made from that same client,
   `install -m 600 ~/.config/gws/client_secret.json ~/.config/valor-gws-client.json`;
   `gws gmail users getProfile --params '{"userId":"me"}'` names valor@yuda.me.
   To sign in afresh (on the main Mac, or after a revocation), Valor needs
   no one at the screen. When the old sign-in could send mail, first
   revoke it at Google, which ends every Mac's copy of it: POST its
   `refresh_token` (from `credentials.json`, never printed) to
   `https://oauth2.googleapis.com/revoke`; a refresh with it then returns
   `invalid_grant`. Then, in the Mac's own session (a turn, or a
   `launchctl bootstrap gui/$(id -u)` job: its Chrome profiles and the
   vault `.env` are not readable over plain ssh),
   `cd ~/src/ai && .venv/bin/python -m core google-sign-in --what gws`
   (core/signin.py, [machine.md](machine.md), Signing in again). Its scopes
   are `signin.GWS_SCOPES`: never `--full` or gws's default scopes, which
   carry Cloud scopes that Yudame's Cloud session control then asks to
   sign in again. Gmail
   is `gmail.readonly`, never `gmail.modify`, `gmail.send`, `gmail.compose`
   or `https://mail.google.com/`: a turn reads Valor's mail, and mail
   under Valor's name leaves only as a chat session's `email.send`
   (Tom, 2026-11-01, [plans/one-voice-mail.md](plans/one-voice-mail.md)).
   `tests/test_live_mail.py` checks this list, and with `VALOR_LIVE=1
   VALOR_MAIL_LIVE=1` the live sign-in.
   **gcloud and application-default credentials**, as valor@yuda.me:
   `.venv/bin/python -m core google-sign-in --what gcloud` and `--what adc`,
   in the Mac's own session as above, which sign in through the same
   trusted client as gws, so they do not lapse after 16 hours (machine.md).
   **A client's own account** (a spec's `google`,
   [plans/9f4967d9-google-per-project.md](plans/9f4967d9-google-per-project.md)),
   on the Mac its projects are placed on, before the spec names it:
   1. its login in `m-valor` as `Google <address>` (password and one-time
      password), then `$PY -m core meet-sign-in --account <address>`;
   2. `gws auth status` first, then, with `GOOGLE_WORKSPACE_CLI_KEYRING_BACKEND=file`
      and `GOOGLE_WORKSPACE_CLI_CONFIG_DIR=~/.config/gws-<address>`: as the
      account in byob Chrome, a Google Cloud project in the client's
      organisation with an Internal consent screen and a Desktop OAuth
      client, the Calendar, Sheets, Drive, Docs, Gmail and Meet APIs on, its
      JSON in that folder as `client_secret.json` and in `m-valor`; `gws
      auth login --scopes` with only `calendar`, `spreadsheets`, `drive`,
      `documents`, `gmail.readonly`, `meetings.space.created`,
      `meetings.space.readonly`, `openid` and `userinfo.email`
      (`signin.CLIENT_GWS_SCOPES`); after the first sign-in, `google-sign-in
      --what gws --account <address>` signs it in again; exported
      there as a plain `credentials.json` as above; then a calendar read as
      own, which must still work. Blocked by the client's settings: stop and
      write the admin's clicks;
   3. its mailbox: an app password made on the account, typed into
      `mail-keys` with the other `<NAME>.<address>` keys and
      `EMAIL_SINCE.<address>` as today's date (`python -m bridges.email
      keys` names them); no restart: the bridge reads its mailboxes at each
      use and watches a new one from its next tick;
   4. its calendar's unanswered Meet invites and its inbox's mail, by sender
      and subject, reported before the spec names it, since the `invites`
      routine then accepts them, emailing their organizers.
7. **The handover**, when the old system is there:
   - The old memory, exported while its Redis is up:
     `$OLDPY -I scripts/cutover_export_memory.py $CUT/memory.jsonl` (`PYTHONDONTWRITEBYTECODE=1`).
     It comes across with another Mac's (docs/plans/memory-import.md):
     prep runs over this Mac's export and the other's together, so
     duplicates across the two collapse,
     `PYTHONPATH=. $PY scripts/memory_import_prep.py $CUT/memory.jsonl OTHER_EXPORT.jsonl $CUT/memory-import/`;
     Valor reviews `report.md` itself, and only then
     `$PY -m core memory import $CUT/memory-import/import.jsonl` imports this Mac's projects.
   - Its bridges and worker stopped:
     `for L in com.valor.bridge-watchdog com.valor.worker-watchdog com.valor.bridge com.valor.email-bridge com.valor.worker com.valor.reflection-worker; do launchctl disable $D/$L; launchctl bootout $D/$L; done`.
   - The newest message it handled per chat, as the new bridge's start
     (`~/.config/valor-kernel/telegram-seen.json`, mode 600, keeping the
     larger mark): `$OLDPY -I scripts/cutover_seed_seen.py CHAT_ID...`.
   - Valor's Telegram account signed into the new bridge's own session
     (a copied session breaks the account's key): **Tom** runs
     `$PY -m bridges.telegram login` and types the code and password.
8. **Retire the old system:** `scripts/retire_old.sh [OLD_CLONE...]`. It
   stops and removes the old jobs, the old Redis, the old Claude Code
   hooks, skills, agents, commands and memory MCP server, the old
   command-line tools and caches, and the old data in the checkout. An old
   clone kept aside is moved whole, and the container runtime's images
   are removed. Data goes to
   `~/valor-retired/<date>`, never deleted. It leaves the caffeinate,
   nightly Homebrew (`com.valor.brew-nightly`) and vault-sync jobs, `~/.zshenv`'s loader for
   `~/Desktop/Valor/zshenv.sh`, and other Postgres versions, which are the
   machine's, not the old system's.
9. **The jobs.** First the voice models, once per Mac (about 1 GB:
   Parakeet and Silero VAD into `~/.cache/huggingface`, Kokoro, which the
   present skill's `tts.py` speaks with when a turn has no Gemini key, into `~/.cache/kokoro-onnx`):
   `$PY -m tools.voice fetch`.
   Yudame Tools downloads its own models (granite4.1:3b in Ollama, its
   speech and speaker models) on its Setup page. Every model a Mac needs,
   and which ones a cleanup may delete, is [local-models.md](local-models.md).
   Then, at the Mac itself, `$PY -m core permissions`: it builds
   `~/Applications/Valor.app`, which every job below runs its command
   through, and asks in one sitting for the privacy grants the jobs and
   their turns need (Full Disk Access, App Management, Screen Recording,
   Automation of Messages), attached to the app so they outlast Homebrew's
   Python upgrades. It prints each grant and exits 0 when all are allowed.
   Then for each of `core serve`, `bridges.telegram`, `bridges.email`
   (with `VALOR_EMAIL_SINCE` the rollout date), `tools.voice` (`com.valor.voice`, which transcribes every
   bridge's audio; about 1.7 GB resident once used), `core backup` (into `~/valor-backups`, made first, or `VALOR_BACKUP_DIR` on an external disk),
   `ui` (`com.valor.ui`, the dashboard; stop a hand-started one on port
   8790 first, `lsof -ti tcp:8790 | xargs kill`, or the job crash-loops):
   `$PY -m ... --plist > $LA/<label>.plist`
   with `VALOR_MACHINE` set, then `launchctl enable $D/<label>; launchctl bootstrap $D $LA/<label>.plist`.
   No routine's job (`core routine NAME`) is written by hand: the kernel's
   first update installs one for every routine, printed in the kernel's
   process with its settings, and loads it (`core.permissions.install`).
   Each is installed on every Mac: a `task` routine starts work only on the Mac its project is placed on, `hours` writes only the calendars and `summary` only the summaries of the projects placed on its Mac, and `invites` handles only the invites of those projects.
   An installed job carries only the `PLIST_ENV` settings the kernel's own
   job sets, and the kernel's sets no `VALOR_WATCH`, so an installed `watch`
   watches nothing (`nothing_due`). On a Mac that watches others (the main Mac
   the other three, one other Mac the main Mac), print `watch`'s job by hand with
   `VALOR_WATCH` set (`VALOR_WATCH=<hosts> $PY -m core routine watch --plist >
   $LA/com.valor.routine.watch.plist`, keeping the job's other settings), then
   bootout and bootstrap; an update leaves a plist in place as written. On
   the main Mac the `weekly_restart` job is printed the same way with
   `VALOR_RESTART_ORDER` set (comma-separated machine names, the main Mac
   last: `VALOR_RESTART_ORDER=<names> $PY -m core routine weekly_restart
   --plist > $LA/com.valor.routine.weekly_restart.plist`); without it a Mac
   walks nothing. The
   update routine's `VALOR_SNAPSHOT_DIR` on the main Mac is the same (below).
   `core serve`'s also needs `VALOR_OPERATOR_CHANNEL=slack` and
   `VALOR_OPERATOR_CHAT=<team>/<Tom's id>` (Tom's Slack DM, as the private
   `valor.toml` in `~/Desktop/Valor/projects/` lists it) on every
   Mac, or its update-failure reports reach no session (the other three
   Macs ran without them until 2026-10-27); only the Mac whose spec
   lists the DM opens a session there. The bridges' jobs do not take them.
   A plist takes only `PLIST_ENV` from the shell, so when regenerating a
   job that ran before, export its recorded plist's variables except
   `PATH` and `HOME` first (`plutil -extract EnvironmentVariables json -o - $CUT/<label>.plist`)
   and compare the two after.
   Every job's `PATH` includes `/opt/homebrew/bin`: the `core serve` and
   `core routine` plists print it (`routines.launchd_path`: the system
   directories, then those of `claude`, `git`, Postgres and `uv`, and
   rustup's `$CARGO_HOME/bin` when it holds `cargo`), and the
   `tools.voice` plist adds ffmpeg's; add it by hand to the others. A
   rollout restarts the bridges, and `com.valor.voice` when its diff
   reaches `tools/voice.py` or the `core/` it imports. A plist edited on disk takes effect only after
   `launchctl bootout $D/<label>` and a fresh `bootstrap`. A Mac whose
   projects list a Slack chat has its own Slack app in the Yudame
   workspace, "Valor <name>" (its Mac's name without "the"), made at
   api.slack.com as Valor from `python -m bridges.slack manifest`, Socket
   Mode on, installed to Valor's account, with an app-level token with
   `connections:write`; its tokens go in the vault `.env` as
   `SLACK_APP_TOKEN_<MACHINE>` and `SLACK_USER_TOKEN_<MACHINE>`
   (`VALOR_THE_ALPHA` for "Valor the Alpha"). The `com.valor.kernel.slack` job is not made by
   hand: every update copies the keys and installs and loads it
   ([bridges/slack.md](bridges/slack.md), One app per Mac per workspace).
   A Mac serving a further workspace has an app there too, made the same
   way, its tokens `SLACK_APP_TOKEN_<MACHINE>__<LABEL>` and
   `SLACK_USER_TOKEN_<MACHINE>__<LABEL>`. When the
   manifest gains a scope, update each app's (`apps.manifest.update`, or
   the app's OAuth page), and for a new user event its Event
   Subscriptions page, then reinstall it to Valor's account; the user
   token stays the same. The four apps were brought to the manifest
   (`reactions:read`, `canvases:write`, `reaction_added`) on 2026-10-27.
   The `com.valor.kernel.imessage` job is not made by hand either: every
   update installs and loads it on a Mac whose specs list an `imessage:`
   chat, once `imsg` is unzipped into `~/.local/lib/imsg` there
   (bridges/imessage.md, The account and the mechanism) and `core
   serve`'s job carries `VALOR_OPERATOR_IMESSAGE` (Tom's handles)
   ([bridges/imessage.md](bridges/imessage.md)).
   The `com.valor.kernel.whatsapp` job is installed the same way on a Mac
   whose specs list a `whatsapp:` chat, after `npm ci` in
   `bridges/whatsapp/child` on `VALOR_NODE`'s node; `core serve`'s job
   carries `VALOR_OPERATOR_WHATSAPP` (Tom's numbers). The device is linked
   once there with `python -m bridges.whatsapp pair --phone +<Valor's
   number>` ([bridges/whatsapp.md](bridges/whatsapp.md), The account and
   pairing).
   The nightly Homebrew update is the vault's job, `com.valor.brew-nightly`
   (04:00, `~/Desktop/Valor/brew/SETUP.md`), run through Valor.app, which
   holds App Management; its install line is run once per Mac, and each
   run keeps its own copy and plist current with the vault. Over ssh the
   vault is not readable, so a remote Mac is installed by copying the
   script to `~/.local/bin` and the plist, with its home, to
   `~/Library/LaunchAgents` and bootstrapping it; a plist put in place
   from a turn, whose sandbox cannot bootstrap, is loaded by the next
   update (`permissions.ensure`). It also runs `claude update` (skipped
   under a watch hold, like the upgrades) and updates the yudame plugins:
   Claude Code updates itself only in an interactive session,
   and every turn is `claude -p`, so a Mac nobody opens a terminal on
   otherwise stays on one version (a Mac, 2.1.318 from 2026-11-04 to
   2026-12-01). It is the one Homebrew job: Yudame
   Tools' Homebrew Updates is switched off on each Mac (`defaults write
   me.yuda.tools disabledTools -array <entries already there> homebrew`,
   from 0.2.0, yudame-tools#8), and the app's own 04:00 job
   (`me.yuda.brew-status`, set up with `~/.local/bin/brew-status setup
   --launcher ~/Applications/Valor.app/Contents/MacOS/valor-run`) then runs
   only Disk Cleanup. Once that Mac's `~/Desktop/Valor/yudame-tools/status`
   file shows a build with Web Pages (yudame-tools 08acf60 on), its `web`
   server is added for every turn, as the app's Settings > Web Pages Add does:
   `claude mcp add --scope user web -- ~/.local/bin/yudame-tools web mcp`;
   `valor:web` calls its `read_page` on pages WebFetch cannot read. Brew Status (`yudame/brew-status`) ran Homebrew from
   2026-10-28 morning and was removed from all four Macs that day (Tom,
   Telegram 11762). Tailscale is reopened by the kernel, not by
   this job (docs/machine.md, Tailscale, reopened).
   On the main Mac only, the update routine's job is printed with
   `VALOR_SNAPSHOT_DIR=$HOME/work-vault/_valor-desktop_` (`cd ~/src/ai &&
   VALOR_SNAPSHOT_DIR=... .venv/bin/python -m core routine update --plist >
   ~/Library/LaunchAgents/com.valor.routine.update.plist`, keeping the
   job's other settings, then bootout and bootstrap), beside the work
   vault's clone at `~/work-vault`; what it leaves out is the secret name
   patterns in `core/snapshot.py`'s `SECRETS` and
   `~/Desktop/Valor/snapshot-exclude.txt`, edited in the folder. Without
   that list nothing is copied.
   Meet calls (docs/plans/meet.md), and Zoom meetings as a guest with no
   sign-in (docs/bridges/zoom.md), join from their own Chrome profile,
   `~/Library/Application Support/Valor/meet-chrome`, which Valor signs in
   itself, on its first call or at `cd ~/src/ai && .venv/bin/python -m
   core meet-sign-in`, once its Google login is in 1Password (the item
   "Google valor@yuda.me" in `m-valor`: password and authenticator
   one-time password, docs/bridges/meet.md). Without the item Tom signs it
   in at the Mac, in Terminal, with that command: valor@yuda.me with the
   passkey in the Chrome window it opens, or Next and verify when Google
   wants "Verify it's you", then ⌘Q once Meet shows; it then prints "signed
   in as valor@yuda.me" (Ctrl-C gives up; on a Mac whose call Chrome
   reaches Meet signed in it says so and opens nothing). A call that meets
   Google's sign-in ends naming the Mac and this command. The window may be
   left open, however it was opened: a call quits a plain Chrome on the
   profile before starting its own. On 2026-11-13 two Macs were
   signed in; a third's sign-in of 2026-11-05 never
   finished and the fourth has no call profile. Without the item, a call asked for on a Mac not signed in fails, naming this step, and each night's update
   tells Tom once a week. A call refuses only when another call's Chrome holds the
   profile, and says so.
   The call profile's cookies are sealed with Chrome's own key, not the
   login keychain, so a Chrome on it started over plain ssh no longer signs
   it out (a Mac's, 2026-11-03 and 2026-12-02); a profile signed in
   before 2026-12-02 is renewed once under that key. `meet-sign-in` renews
   from 1Password only in the Mac's own session (the kernel's, Terminal at
   the Mac, or a `launchctl bootstrap gui/$(id -u)` job): over plain ssh
   the vault `.env` cannot be read, and it says so. Copying Google's cookies in from another profile does not
   sign it in: Google signed the copy out within a minute. A call hears,
   thinks and speaks through Gemini (docs/bridges/meet.md): it needs `google-key`
   (step 5, or `$PY -m core google-key`, which reads the paid "Gemini API
   Key Yudame Tools" from 1Password's `Yudame Secrets` with `op read`), the
   dependencies (`uv sync`, for `google-genai`), and `gws` signed in as
   Valor for a new Meet. Its recording, transcript and notes go into Yudame
   Tools' meetings (`~/Library/Application Support/YudameTools/Meetings`),
   which the app backs up to Drive: Yudame Tools installed and, in its
   Meetings settings, signed in to Google as valor@yuda.me.
   A kernel crash-looping after a rollout or an update: take the checkout
   back to the commit it rolled from (`from` on its `rollout.restarting`
   row), `git -C ~/src/ai reset --keep <from>`, then
   `launchctl kickstart -k $D/com.valor.kernel`.
10. **Check.** In a separate worktree, `VALOR_TEST_DB=<name> uv run pytest -q -n auto -p no:cacheprovider`
    passes; `$PY -m core settings` names the machine and the backup folder;
    `launchctl kickstart $D/com.valor.backup` writes a dump there;
    `$PY -m core routines` lists the routines, and
    `launchctl kickstart $D/com.valor.routine.verify` ends with a
    `suite.ran` event of exit 0; a message in each chat the
    specs name gets 👀; a voice note sent to Valor reaches its session with
    a `transcript:` line and is answered with one that plays; `launchctl list | grep com.valor` lists only the
    jobs of step 9, caffeinate and `com.valor.brew-nightly` (Chrome is the `chrome` routine's).

A Mac with no Telegram session or mailbox can run with only the local
chat bridge ([bridges/local.md](bridges/local.md)).

## The weekly security and dependency reviews

On each Mac that holds projects: `brew install trufflehog osv-scanner`.
`uv audit`, `pnpm audit`, `npm audit` and `cargo audit` come with each
stack (`cargo install cargo-audit` where a Rust project is placed, and
cargo-nextest, which a Rust project's suite runs:
`curl -LsSf https://get.nexte.st/latest/mac | tar zxf - -C ~/.cargo/bin`).
A check finds rustup's `~/.cargo/bin` without a shell profile. The
routines install themselves at the next update. Code before the
12-10 call fixes refuses a spec with a key it does not know, so a Mac on it
needs the update before any spec sets `audit_day`; later code ignores the
key and logs it. The default, Wednesday, needs no spec change.

## The weekly restart: once at each Mac

The Macs restart with Tom in the room, in the slot of the weekly event
"Weekly restart of Valor's Macs (Tom in the room)" on Valor's calendar
(Thursdays 14:00-14:45 Bangkok), only in a week he has accepted
(`routines/weekly_restart`, [machine.md](machine.md#launchd)). One Mac at
a time, in `VALOR_RESTART_ORDER`, the main Mac last. A Mac whose setup is not
done is skipped and tried again once every other Mac has had its turn
(at least five minutes later). The restart is optional (Tom, 2026-12-18:
"a nice to have if Tom happens to be around to help, never a
requirement"): a Mac not set up raises no need and no row on the "At
Valor's Macs" tab of Tom's Desk, and these steps are done when Tom is at the Macs.

1. **Its password in 1Password: done once for all four.** Tom's Login item
   `Mac login - Valor` in the `m-valor` vault (id
   `li6s55dhyhih4b6ntvumk3cjfe`, 2026-12-18) holds the one login that
   every Mac takes. The routine reads it by id (`restart.PASSWORD_REF`),
   so a rename does not break it.
2. **Let the routine restart without a password.** At each Mac, in Terminal, run `sudo visudo -f
   /etc/sudoers.d/valor-restart` and paste this one line, exactly:

       valorengels ALL=(root) NOPASSWD: /usr/bin/fdesetup authrestart -inputplist, /usr/sbin/softwareupdate

   Save and quit (`:wq`). `sudo -k; sudo -n -l` should then list both commands.

   How the routine knows a Mac is set up: before its turn it runs `sudo -n
   -l /usr/bin/fdesetup authrestart -inputplist`, which exits 0 only when
   this exact command may run without a password, and skips the Mac as
   `not set up` otherwise. On a Mac without the line it exits 1 ("a password
   is required"; seen on a Mac, 1 Dec). It has not yet been run on a
   Mac with the line in place. A false pass would be the line present but
   the restart still failing, for example a wrong password in 1Password:
   that turn ends `failed`, with the command's own error, reported as a need,
   and the Mac keeps running.
3. **A Mac whose health `grants` shows Valor's Full Disk Access off.**
   System Settings > Privacy & Security > Full Disk Access: turn on Valor.
4. **The main Mac only.** Check the old Tailscale system job: `sudo launchctl
   print system/sh.brew.tailscale | grep -E "state|last exit"`, and note
   what it says. Then remove it: `sudo launchctl bootout
   system/sh.brew.tailscale; sudo rm /Library/LaunchDaemons/sh.brew.tailscale.plist`.
   The Tailscale app keeps the main Mac on the tailnet.

When a Mac restarts, note where it lands (the desktop, the login window,
or the disk-password screen) and type the password if it asks. Each Mac
waits up to five minutes for running work first. A Mac with a pending
update of its macOS release installs it only with 40 minutes of the slot
left, which in a 45-minute slot only the first Mac has. The main Mac, last,
has macOS 26.7.3 pending: it installs it only in a slot of about 90
minutes, which the first session, with the setup at each Mac, also needs:
the 3 December occurrence alone runs 14:00-15:30.
An update that cannot download or install (for example, too little free
disk) does not stop the restart: the Mac restarts without it, and health
names the update not done.
Four Macs without updates fit in 45 minutes. Upgrading the main Mac to macOS 27 is not the routine's
job: it installs only updates of the release a Mac already runs.

## Phones, for mobile work (planned)

Mobile dev will use [phone-harness](https://github.com/phone-harness/phone-harness),
expected around late January 2027 (Tom, 2026-11-20: "We expect to do more
mobile dev in a couple months"; 2026-11-21: put it in the docs "so we don't
forget when the time comes"). Set it up about two weeks before that work
starts, both Macs in one sitting, and try it on a real app flow. It is not
set up before then: on 2026-11-21 it was three months old, at release 0.3.3,
and changed weekly.

It is a Python CLI and Claude Code skill that lets a turn open apps, tap,
type, scroll and read a real phone's screen. The iPhone on one Mac is
reached through the Mac's iPhone Mirroring window: macOS 15+, an iOS 18+
iPhone paired for Mirroring, and Screen Recording and Accessibility
permission for the app that runs Python, which someone at the Mac must
click. The Android on the main Mac is reached through adb, over USB (or
Wi-Fi) with USB debugging on.

As found 2026-11-21: on the main Mac no Android was reachable (nothing
phone-like on USB, only a USB-C hub; adb not installed; no wireless
debugging advertised). The iPhone's Mac was not checked.

Setup, on each Mac:

1. `uv tool install --python 3.12 --upgrade --force phone-harness`
2. Register the skill: `phone-harness skill` prints its body.
3. The main Mac: `brew install android-platform-tools`, phone plugged in, USB
   debugging on. The iPhone's Mac: pair iPhone Mirroring and grant the two
   permissions. Connecting the phone is the person's job at the Mac.
4. `phone-harness config set platform android` (the main Mac) or `ios` (the iPhone's Mac),
   then `phone-harness doctor`, which names the missing step.

Known limits: it reads text by OCR, not icons; no multi-touch, camera or
Face ID flows; unlocking the iPhone pauses Mirroring, and a PIN-locked
Android needs a person; DRM video renders black.

Sources: the tool's README and install.md, read 2026-11-21; the main Mac's
check of 2026-11-21.

## Moving a project to another Mac

A project's chats belong to the Mac its spec's `machine` names, read live
from each Mac's synced copy on every message (`core/intake.py`), so the
handover happens when the edit syncs, not on a restart. First get the new
Mac ready for the project: Python, Postgres and its extensions, the
checkout and its `.env` files. Then move it in this order, which drops no
message and answers none twice (first done 2026-11-17):

1. Let the project's tasks and waits on the old Mac finish, or name what
   carries over. A running task keeps its Brief and finishes where it
   started.
2. On the new Mac, `launchctl bootout` `com.valor.kernel.telegram` and
   `com.valor.kernel.slack`.
3. Edit the spec's `machine`.
4. Through Valor.app on each Mac (over ssh, a one-off `gui/` launchd job
   running `valor-run`), check that `intake.owned('telegram')` and
   `intake.owned('slack')` list the chats on the new Mac and not on the
   old one.
5. Set each chat's entry in the new Mac's `telegram-seen.json` and
   `slack-seen.json` to the later of two values: the old Mac's entry, and
   the newest `message.received` id or ts in the old Mac's ledger for
   that chat. Seen moves only at the end of a gap-fill pass, so messages
   taken live lie past it.
6. Bootstrap the two bridges again.

An iMessage chat takes none of these bridge steps. Its bridge's cursor is
one rowid in each Mac's own `chat.db`, which nothing from the old Mac can
set, and the bridge on every Mac reads every chat and records one only
while its Mac owns it. So leave the new Mac's iMessage bridge running
through the move: it starts recording the chat when the edit syncs. Booting
it out would replay, after the edit, rows the old Mac already answered. A
Mac whose projects list no iMessage chat has no such bridge until the edit
makes the update install it, and that bridge starts at the newest message,
so a message in the chat before then is not received.

A WhatsApp chat takes none of these bridge steps either: it has no cursor.
But the device is linked to one Mac, so before editing the spec's
`machine`, run `python -m bridges.whatsapp install` and `pair` on the new
Mac ([bridges/whatsapp.md](bridges/whatsapp.md), The account and pairing).
A message sent before the new device was linked is not received there.

Slack's gap fill reads replies only in threads the Mac's own ledger knows,
so after the move read, without posting, the threads that had replies
during the pause. The board finds its canvas by its tab but rebuilds it
from the new Mac's ledger. Chat sessions do not move; the shared memory
already does. Homebrew's `pgvector` no longer builds for `postgresql@15`,
so a 15 database using `vector` cannot be dumped. Copy local databases
from a `postgresql@18` cluster.
