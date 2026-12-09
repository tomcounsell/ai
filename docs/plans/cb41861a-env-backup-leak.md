# Leaked env backup in the work vault: stop it, remove it, rotate (task cb41861a)

**Incident (observed, 2026-12-09 review d216b96b).** The nightly snapshot
(`core/snapshot.py`) committed a backup of Valor's vault `.env`, named
`backups/env.before-…`, to the work vault (6fd0ceb8, 2026-12-08 03:00 +0700).
The private exclude list's `.env`, `.env.*`, `*.env` don't match that name.
All its values equal the live `.env` today (checked by name-only compare at
planning, 130 names, 0 differ). Its source is still in `~/Desktop/Valor/backups/`.

**Stakes.** Every live credential Valor runs on is in git history on Tom's
Macs; a slip in rotation can take a production service or the kernel down,
and a history rewrite cannot be undone.

## Build, in this order

1. **Delete the source.** Re-run the name-only value compare; if still 0
   differ, delete `~/Desktop/Valor/backups/env.before-…`. This alone stops a
   recurrence, merge or no merge.
2. **The fix.** One mechanism stays: rsync's exclude filter. Its generic
   secret patterns move from the private file into `snapshot.py` as a
   `SECRETS` tuple passed as `--exclude` ahead of `--exclude-from` (they name
   nothing private, and a test can hold them); the private file keeps only
   what names folders or clients, and its secret block is deleted so each
   pattern lives once. New env patterns: `*.env*`, `*-env*`, `*env.*`,
   `*env-*` (any `env` with a dot or dash on either side). Before committing,
   an rsync `--dry-run` of the real folder lists what the change newly drops;
   anything that is not a secret is named in the delivery.
3. **Vault tip.** On the Cowboy, holding the vault sync's lock as `_lock`
   does, `git rm` the file, commit ("Remove leaked env backup from the
   snapshot"), push to `main`. No history rewrite, no force-push.
4. **Sweep.** A script reads the live `.env` values in memory and searches
   the vault's tip and full history for each, printing file, commit and key
   **name** only. Any hit beyond the known three files is reported (and its
   key added to the rotation).
5. **Purge, prepared not run.** Install `git-filter-repo`; write the exact
   commands (fresh mirror clone, `--invert-paths --path
   '_valor-desktop_/backups/env.before-research-names-2026-12-07' --path
   'Valor Engels/secrets/'`, verify, `push --force --mirror`, re-clone on each
   Mac, GitHub support for cached views). Note: it also removes the secrets
   folder from the tip, so its contents go to 1Password first.
6. **Rotation list** in `~/Desktop/Valor/security/2026-12-09-rotation.md`
   (private; names client workspaces): every secret by name, never value;
   non-secret config (ports, hosts, flags, ids) listed apart. Per key: owner
   account (found by a whoami call with the key, not guessed), where it is
   read (`.env`, iCloud-synced to all four Macs; `m-valor`/`Valor env`;
   Render env; kernel key directory), group (a) Valor's or (b) Tom's with the
   exact console page, ordered money, production data, identity, then rest.
   Anything copied into a kernel key directory is (b)-for-the-kernel: a turn
   cannot write there.
7. **Rotate (a)**, one key at a time: create new, update every place, prove
   the service works (an authenticated call, or the kernel/bridge healthy),
   then revoke old. First failure: restore the old value if not yet revoked,
   stop, report.
8. **Secrets folder.** Say which of its 6 live keys and 2 passwords step 7
   covered. The files stay.

## Out of scope

Rewriting or force-pushing the vault; moving or deleting `Valor Engels/secrets/`;
rotating anything in Tom's accounts; a nightly secret scan or any new check.
No governance is added: the exclude fix repairs an existing filter.

## Tests (`tests/test_snapshot.py`, real rsync on a temp tree)

- Excluded: `backups/env.before-research-names-2026-12-07`, `.env.bak`,
  `.env`, `prod.env`, `app.env.local`, `env.sh`, `my-env.txt`, `env-copy`,
  and a nested `a/b/.env.old`.
- Kept: `environment.md`, `envelope.txt`, `seven.md`, `notes/dev.md`.
- With an empty private list, the built-in secret patterns still apply;
  with no private list, nothing is copied (unchanged).
- Existing snapshot tests still pass; full suite before handoff.
