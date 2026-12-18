# Rotate the hosted Cuttlefish database password; clear the leak and the old local databases

Task a7fbbc62517b, Tom 2026-11-17 14:28 UTC ("yes", to rotating the password and dropping the leaking database).
This is operations on the Macs and production. The only repo change is this plan.

## What inspection found (2026-11-17, observed)

- **The leak.** The Bald's and the Pirate's Postgres 15 (port 5432) each hold a 63-character database whose name is `test_cuttlefish` plus the start of the hosted database's direct URL, the password whole (16 characters). That password is the one live in every `.env.prod`.
- **Where the password lives** (grep by value; nothing printed):
  - Render: the `cuttlefish` env group (`DATABASE_URL`, `SUPABASE_DATABASE_PASSWORD`), linked to the web service, the worker and the four crons (one active). No service sets its own copy.
  - The Bald: `~/src/cuttlefish/.env.prod`, `.env.local`, `.env.local.bald-2026-05`, and the `.env.local` of three old worktrees.
  - The Captain and the Pirate: `~/src/cuttlefish/.env.prod` and `.env.local`.
  - One Claude transcript on the Pirate (`~/.claude/projects/-Users-valorengels-src-ai/…jsonl`), a pasted database listing.
  - Not found in: the Cowboy (both clones hold only `.env.example`), `~/.cache/yudame/cuttlefish` everywhere, `~/Desktop/Valor`, every Mac's `~/valor-tasks`, shell histories, GitHub secrets (none, repo or environment), and 1Password (three vaults; no item holds it). Step 1 widens this to each Mac's whole home directory.
- **No Cuttlefish process on any Mac.** `launchctl list`, `~/Library/LaunchAgents`, `crontab -l` and running processes on the Bald, the Captain and the Pirate show nothing Cuttlefish. Rewriting the env files restarts nothing.
- **The Bald's `.env.local` live `DATABASE_URL` is production** (the Supabase pooler). Locally, `settings/env.py` loads it with `override=True`, and on main migrations are allowed against a remote host. So `migrate` or a dev server on the Bald today runs against production. Its local line is a comment.
- **Render deploys.** The web service and the worker are live at `b7c3dda2` (09:57/09:59 UTC), `autoDeploy` on, with no pre-deploy command (`build.sh` migrates during the build).
- **Access.**
  - Render API key (in `.env.local` and 1Password): works; it reads the env group.
  - The Supabase access token in `.env.local`: 401, dead.
  - Valor's own Supabase account (valor@yuda.me) was invited to Tom's yudame organization in Aug 2025. Chrome is signed out, and the role there is unknown.
  - The Management API has `PATCH /v1/projects/{ref}/database/password`.
- **Cause (inferred, not observed).** Django's test runner names the test database `test_` + `NAME`. Here `NAME` was the path of a `DATABASE_URL` in which the local URL `…localhost:5432/cuttlefish` ran straight into the direct production URL. The database was created at 15:13 on Apr 22 2026, ten minutes before Valor's (old system's) Cuttlefish test-baseline commit. The Pirate's copy has the same creation second, so it came with a copied data directory.
  - No such value is in any env file today.
  - No code on Cuttlefish main composes one. `dj_database_url` parsed the bad value faithfully.
  - So this is not a Cuttlefish code defect, and there is no PR. A URL validator would be a guard, which is not ours to add.
- **Databases to clear.**
  - The Bald, Postgres 15: `test_cuttlefish`, `test_cuttlefish_gw0`–`gw9`, the leaking one, and the old `cuttlefish` dev database.
  - The Pirate: the leaking one and its 11 `test_cuttlefish*`.
  - The Captain, Postgres 15: 88 `test_cuttlefish*`/`cuttlefish_wt_*`.
  - The Bald's Postgres 18 (5433) has no `cuttlefish` yet.

## Build, in order

1. **Clean up first** (no dependency on rotation): drop the leaking database on the Bald and the Pirate.
   - Grep each Mac's whole home directory by value, skipping only `Library/Caches`, `node_modules`, `.venv`, `.git` objects, iCloud placeholders and media. This covers `~/.claude.json`, MCP configs, `~/.pgpass`, `~/.psql_history`, LaunchAgents plists, other `~/src` repos and old-system logs. Every hit joins the update list in step 4, or is redacted if it is a log or transcript.
   - Redact the password in the Pirate transcript in place, with Python reading the value from `.env.prod`. The name is replaced by `test_cuttlefish<redacted>`.
   - Grep each Mac's Postgres server logs (`/opt/homebrew/var/log/postgresql@*.log`) for the value or `cuttlefishpostg`, and redact any hit.
2. **Get Supabase access.**
   - Sign in to the dashboard in Valor's Chrome (BYOB, explicit tabId) as valor@yuda.me. If the stored login fails, use "Forgot password" to Valor's mail, read with gws.
   - Confirm the role can reset the database password.
   - Create a personal access token with the shortest expiry, then call `GET /v1/projects/{ref}` and `GET /v1/projects/{ref}/config/database/pooler` (non-mutating) to prove the token reaches the project. The endpoint `PATCH /v1/projects/{ref}/database/password` is in the published Management API spec (scope `database:write`).
   - Fallback, if the token cannot: the dashboard's Reset database password with its Generate button. The generated value is read by `browser_eval` straight into the 600 file, never typed and never returned to the transcript. Get it off the page without it entering the transcript: `browser_eval` writes it into a Blob download, and a script moves it to `~/.valor-rotate/` (mode 700/600). No secret is ever passed as a tool argument or printed.
   - **If any of this fails, stop:** do not rotate. Report exactly which access is missing (likely Tom raising Valor's role, or a token from him).
3. **Rotate.** One script on the Cowboy, run right after a heartbeat cron run (every 10 minutes):
   - Generate the new password (`secrets`, 24 alphanumeric characters) and write it to `~/.valor-rotate/new` (600) **before** the PATCH, so a crash after the PATCH never leaves production on an unknown password.
   - PATCH it to Supabase.
   - Within seconds, PUT the env group's `DATABASE_URL` (same URL, new password) and `SUPABASE_DATABASE_PASSWORD`.
   - Reload the web service and the worker without new code: `POST /services/{id}/restart`, which keeps the live build. If the deep health check (step 5) still fails after the retry period, deploy each service pinned to its live deploy's `commitId` (`b7c3dda2` now; re-read it just before). Never use an unpinned deploy, which would build the newest commit on main and run its migrations in the same window. The crons read the group on their next run.
   - The script prints only status codes and timings.
   - Rollback: if the Render write fails, retry it, then use the Render dashboard in Chrome. The new password stays in the 600 file until production is confirmed.
4. **Update the Macs.** Pipe the new password over ssh stdin to a Python edit that replaces the old value in place, keeping mode 600, in:
   - every file listed above (the three worktrees' `.env.local` and `.env.local.bald-2026-05` included);
   - any `.env*` under each checkout's `git worktree list`.
   - Then re-grep every location for the old value: zero hits.
5. **Health** (each with its time, after the restarts are live). The pooler can take minutes to accept a new password, so each check retries every 30 s for up to 10 minutes before it counts as failed:
   - `https://yudame.ai/health/` gives 200, and `/health/deep/` gives 200 with the database ok.
   - A database-backed public page gives 200 with content.
   - The worker's Render logs show `db_worker` polling with no authentication error.
   - The next `cuttlefish-heartbeat` run succeeds.
   - `sentry-cli` shows no new Cuttlefish issue since the rotation.
   - Also: from the Bald, a read-only `select 1` through `.env.prod`'s URL.
   - Then delete the access token in the dashboard and shred `~/.valor-rotate/`.
6. **The Bald's local database.**
   - Fast-forward `~/src/cuttlefish` to origin/main, after checking it is clean and on main.
   - On Postgres 18 (5433): `createdb cuttlefish`, then `create extension vector`.
   - Run `ENV_FILE=/nonexistent DATABASE_URL=postgres://valorengels@localhost:5433/cuttlefish DJANGO_SETTINGS_MODULE=settings uv run python manage.py migrate`, then `showmigrations` (nothing unapplied) and `check`.
   - In `.env.local`, make the live `DATABASE_URL` the local `postgres://valorengels@localhost:5433/cuttlefish`, and keep the production URL beside it as a comment. No process on the Bald reads it (above), and production stays reachable through `.env.prod`. This change goes in the delivery.
   - Load one local page against it: `manage.py check`, then `runserver` with `curl /health/deep/`.
   - Then drop the Postgres 15 `cuttlefish` and the Bald's `test_cuttlefish*`.
   - No production data is copied; Tom's answer on that comes as a steer.
7. **The Captain.** Drop its 88 `test_cuttlefish*`/`cuttlefish_wt_*` on Postgres 15. Its `cuttlefish` dev database and everything else stay.
   - Skip any database with a row in `pg_stat_activity`, and any `cuttlefish_wt_*` whose name matches a worktree in `git worktree list` that changed in the last 7 days. Each skip is named in the delivery. The same rule applies on the Bald and the Pirate.

## Out of scope (no-gos)

- Production data: no read beyond `select 1`, no write, no copy to a Mac.
- Anything of the paused client's (its databases stay); other projects' databases; the Pirate's and the Captain's `cuttlefish` dev databases.
- No Cuttlefish PR (see Cause), no new check or gate, no message to anyone.
- The dead Supabase token in `.env.local` is reported, not replaced.

## Tests that show it worked

- The old password matches zero files on all four Macs and zero values in the Render group; the new one matches every place listed.
- On each Mac, no database name matches `postgres(ql)?:|@` or the hosted project's ref, and none matches `test_cuttlefish%`/`cuttlefish_wt_%` on the Bald, the Captain or the Pirate.
- Every health line in step 5 passes. The outage, from the Supabase PATCH until the new deploy is live, is measured and reported.
- On the Bald's Postgres 18, `cuttlefish` has `vector` and every migration on main applied. `manage.py check` and one local page load against it pass.
- Edge cases: the worktrees' and the backup `.env` files are rotated too; a cron that is suspended still reads the group, so it is right if it is ever resumed; a skipped database (an active connection) is left and named.
- The old password is refused by the pooler: a connection with it fails authentication, retried over the same 10 minutes until it does.

## As built so far (2026-11-17, 15:20 UTC)

- **Done:** the two leaking databases (the Bald and the Pirate) are dropped. Every log, transcript and editor snapshot holding the value is redacted in place: both Postgres 15 logs, a Codeium snapshot on each of those Macs, a Claude transcript on the Pirate, and the previous task's transcript on the Cowboy. A whole-home sweep on all four Macs leaves the value only in the `.env` files that use it.
- **Dropped:** 111 leftover test databases (the Captain 88, the Bald 11, the Pirate 11), with none active. Also the Bald's Postgres 15 `cuttlefish`.
- **Tom's steer (14:59 UTC):** the local server runs against the hosted database, so no fresh local database is built and step 6's `.env.local` change is dropped. Checked: the Bald's local settings reach the pooler, and a read-only read works.
- **Not done, rotation stopped before it began.** There is no working Supabase access.
  - The `.env.local` token is dead.
  - The vault's saved dashboard session expired.
  - Valor's Chrome cannot be driven: BYOB fails to attach (`cdp_attach_failed`, recurring since May in `~/.byob/bridge.log`), and System Events is denied. So the GitHub → Supabase sign-in could not be completed.
  - The password is unchanged.
- **Closed 2026-12-19 without rotation** (nightly review's default, Tom silent): the password stays. A fresh task rotates it once a Supabase access token is saved in m-valor.
