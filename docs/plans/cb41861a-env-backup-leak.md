# Leaked env backup in the work vault: stop it, remove it, rotate (task cb41861a)

**Incident (observed, 2026-12-09 review d216b96b).** The nightly snapshot
(`core/snapshot.py`) committed a backup of Valor's vault `.env`, named
`backups/env.before-…`, to the work vault (6fd0ceb8, 2026-12-08 03:00 +0700).
The private exclude list's `.env`, `.env.*`, `*.env` don't match that name.
All its values equal the live `.env` today (name-only compare at planning:
130 names, 0 differ). Its source is still in `~/Desktop/Valor/backups/`.

**Stakes.** Every live credential Valor runs on is in git history on Tom's
Macs; a slip in rotation can take a production service or the kernel down,
and a history rewrite cannot be undone.

**Tom's answer (Slack DM, 2026-12-09 13:31 UTC).** Rewrite the vault's
history for the leaked file only (done during build, force-pushed with a lease
while every Valor Mac's vault sync was paused by its own lock); `Valor
Engels/secrets/` stays as it is; no rotation. Steps 5 and 7 below stopped there.

## Build, in this order

1. **Delete the source.** Re-run the name-only value compare; if still 0
   differ, delete `~/Desktop/Valor/backups/env.before-…`. This alone stops a
   recurrence tonight, merge or no merge.
2. **The fix.** One filter stays: rsync's excludes. `snapshot.py` gets a
   `SECRETS` tuple passed as `--exclude` ahead of `--exclude-from`, holding
   the live file's whole secret block, which names nothing private: `.env`,
   `.env.*`, `*.env`, `*token*`, `*key*`, `*credential*`, `*secret*`,
   `*oauth*`, `*password*`, `*.session`, `*.pem`, `*.p12`, `*.pfx`, `*.kdbx`,
   `*_ssh*`, `id_*`, `zshenv.sh`, `.calendar_hook_*`; plus the new env
   patterns `*.env*`, `*-env*`, `*env.*`, `*env-*` (any `env` with a dot or
   dash on either side). **The private file is not edited in this change**:
   it syncs at once and old code would run with a stripped list. Removing
   its now-duplicate secret block is deferred until the merged `snapshot.py`
   is confirmed live on the Cowboy; the delivery names it as open. An rsync
   `--dry-run` of the real folder lists what the new patterns newly drop;
   the delivery lists it.
3. **Vault tip.** On the Cowboy, holding the vault sync's lock as `_lock`
   does, `git rm` the file, commit, push to `main`. No rewrite, no force-push.
4. **Sweep.** Python reads the live `.env` in memory, keeps only secret
   values (the step 6 classification; ports, booleans, hosts, paths, ids
   skipped), and feeds them to `git grep -F -l -f -` on stdin over the tip
   and over `git rev-list --all`, then maps hits back to names in memory.
   No value on a command line; output is path, commit and key name only.
   Any hit beyond the three known files joins the rotation.
5. **Purge, prepared not run** (`~/Desktop/Valor/security/2026-12-09-purge.md`).
   Install `git-filter-repo`. The runnable steps: (i) on each of the four
   Macs, let any pending vault sync finish and push, then `launchctl bootout`
   the vault-sync job and the update routine (which runs the snapshot);
   (ii) fresh `git clone --mirror`; `git filter-repo --invert-paths --path
   '_valor-desktop_/backups/env.before-research-names-2026-12-07' --path
   'Valor Engels/secrets/'`; verify with `git log --all -- <paths>` empty;
   (iii) `git push --force --mirror`; (iv) on each Mac move the old vault
   aside and re-clone (never pull or rebase); (v) re-bootstrap both jobs;
   (vi) delete the moved-aside clones; ask GitHub support to drop cached
   views of 6fd0ceb8 and 857d3aff. It also removes `secrets/` from the tip,
   so its contents go to 1Password first (Tom's call).
6. **Rotation list** (`~/Desktop/Valor/security/2026-12-09-rotation.md`,
   private; names client workspaces). All 130 names, reconciled with the
   review's 79: secrets versus config, with both counts. Per secret: owner
   account (found by a whoami call, not guessed), every place it is read
   (`.env`, iCloud-synced to all four Macs; `m-valor`/`Valor env`; Render
   env; kernel key directory), group (a) Valor's or (b) Tom's with the exact
   console page, ordered money, production data, identity, then rest. A key
   copied into a kernel key directory goes to (b): a turn cannot write there.
7. **Rotate (a)**, one at a time: create new, update every place, prove the
   service works (an authenticated call, or the bridge healthy), then
   revoke the old. First failure: restore the old value if not yet revoked,
   stop, report.
8. **Secrets folder.** Say which of its 6 live keys and 2 passwords step 7
   covered. The files stay.

## Out of scope

Rewriting or force-pushing the vault; moving or deleting `Valor Engels/secrets/`;
rotating anything in Tom's accounts; editing the private exclude file; a
nightly secret scan or any new check. No governance is added: the exclude
fix repairs an existing filter.

## Tests (`tests/test_snapshot.py`, real rsync on a temp tree)

- Excluded: `backups/env.before-research-names-2026-12-07`, `.env.bak`,
  `.env`, `prod.env`, `app.env.local`, `env.sh`, `my-env.txt`, `env-copy`,
  nested `a/b/.env.old`, and `dev-environment.md` (accepted breadth of
  "a dash before").
- Kept: `environment.md`, `envelope.txt`, `seven-days.md`, `notes/dev.md`.
- With a private list holding only non-secret lines (made-up folders),
  `google_token.json` and `gemini-key-undo.env` are still excluded.
- No private list: nothing copied (unchanged). Existing tests and the full
  suite pass before handoff.
