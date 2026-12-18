# One Mac login item; an unset restart needs no one (task 42aca09c)

Tom, DM 2026-12-18 08:50 UTC: "in m-valor vault, item id
li6s55dhyhih4b6ntvumk3cjfe has login to all 4 macs" (answering Sheet rows
hand:1-4, which asked for one "Mac login - <Mac>" item per Mac in "Valor env").
08:58 UTC: "the restart is a nice to have if Tom happens to be around to help,
never a requirement".

## Build

1. **One item, by id.** `core/restart.py` `PASSWORD_REF =
   "op://m-valor/li6s55dhyhih4b6ntvumk3cjfe/password"`, no `{machine}`; the
   runner reads it unformatted. One item serves all four Macs: the code needs
   only the password (the user is `restart.user()`, this Mac's own), so
   nothing is per-Mac. Read live on the Cowboy through the restart's own path
   (`credentials.op_read` on the service account): the password reads, and
   the item's username is the Cowboy's login user.
2. **An unset restart needs no one.** `core/health.py` `needs` drops the sudo
   line (`h["sudo"] is False`) and the "not set up" (password missing) items.
   `h["sudo"]` and `restart.last` stay in the health report as they are.
   A restart that ran and failed, or restarted without its update, stays a
   need (Tom: nothing else changes). The watch's `todo.reconcile` then
   closes no-longer-needed rows by itself; nothing changes there.
3. **Docs.** `docs/rollout.md` (step 1 is now "done once: the m-valor item";
   step 2 is optional, done when Tom is at the Macs, and no Sheet row carries
   it); the `core/restart.py` and `core/health.py` docstrings say the same.
   No persona text names per-Mac items (grep: only rollout.md and
   restart.py).

## Out of scope

No Mac restart, sudoers, FileVault or login-password change. No new check or
guard. The walk, retries and notices for unreachable or not-back Macs are
unchanged. No new `todo` flag: the note on closed rows is a one-off edit.

## After merge (build stage, not code)

- Roll out: `ssh <mac> 'launchctl kickstart gui/$(id -u)/com.valor.routine.update'`
  on Captain, Bald, Pirate; the Cowboy's own update job.
- Per Mac (Cowboy local; ssh valor-the-captain/-bald/-pirate): the
  restart's own read (`credentials.op_read(restart.PASSWORD_REF, settings.vault_env)`
  in `~/src/ai`) returns a value, and that value piped to
  `dscl . -authonly <restart.user()>` exits 0. The value is never printed,
  logged or committed: only exit codes and booleans are shown.
- Each Mac that passes: `python -m core todo done hand:<n>` (1 Pirate,
  2 Bald, 3 Captain, 4 Cowboy). A Mac that fails: its hand row is closed with
  "optional per Tom 2026-12-18" appended to its Why, and named in the report.
- The four `<Mac>:sudo asks for a password for the weekly restart...` rows:
  closed with the same note, by a one-off edit through `todo.read`/`todo.write`/
  `todo.publish` (before the watch's reconcile closes them bare).

## Tests

- `tests/test_restart.py`: the documented reference is the m-valor item by
  id, the same for every Mac (the runner's `secret` stand-in receives exactly
  `restart.PASSWORD_REF` on two different `settings.machine` values); the
  existing "not in 1Password as ..." expectations move to it.
- Health: a not-set-up restart (sudo False; `last` "not set up" for the sudo
  reason and for the password reason) yields no need; a failed restart and a
  done-without-update restart still yield theirs (existing tests, kept).
- Full suite and `ruff check`.
