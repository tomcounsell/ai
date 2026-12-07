# The main Mac's disk at 11 GB free, and the nightly backup that has not run since 2026-11-09

Task a176f4526df2, from the kernel's low-disk notice (2026-12-02 21:15 UTC).

## What the plan stage found (observed 2026-12-03 04:20-04:40 Bangkok)

- **Free:** 11 GiB (`df`); purgeable only 0.4 GB (the volume's important-usage figure is 12.2 GB).
- **Container:** Data 186.6 GB, System 20.3, Preboot 18.6, VM 3.2, Recovery 2.8.
- **Readable to a turn:** 124 GiB of the Data volume's 174 GiB.
  - Home: 78 GiB (`~/valor-tasks` 25, `~/Library` 18, `~/.ollama` 10, `~/src` 10).
  - Other: `/Applications` 20, `/opt/homebrew` 9.7, `/private/var` 6.5, Apple assets 5.7, `/Library` 3.4.
  - `/private/var` reached 18 GiB while a suite ran, from Chrome's code-sign clones. The kernel's reclaim clears those.
- **The ~50 GiB a turn cannot read:**
  - Denied by the turn sandbox: the kernel's Postgres data (`/opt/homebrew/var/postgresql@18`), `~/valor-backups` and `~/.config/valor-kernel`.
  - Root-only: the Spotlight index, Apple Intelligence models, `.fseventsd` and parts of `/private/var/db`.
  - Not measured. Port 5432 is denied too.
- **Fall at 04:00-04:11:** the Homebrew nightly installed Yudame Tools build 202612022334. That build names `qwen3.5:9b`, and with `approveDownloads` on it pulled the model (7.6 GB). It belongs to Yudame Tools and stays.
- **Task folders:** none finished more than 24 h ago, so the kernel's reclaim is working. Six folders have no record (about 181 MB, all but one under 1 MB).
- **macOS:** the restart installs only the same major (`core/restart.py` `pending`), which is Tahoe 26.7.3, a 3.1 GB download. Apple has also pre-staged 27.2.1 (11.2 GB, since 2026-11-12): 6.3 GB of cryptex in Preboot plus a 1.8 GB asset. Removing it needs an admin.
- **Defect (critical, not the disk filler):** `~/Library/Logs/valor/backup.log` shows 24 failed nightly backups. The last dump was 2026-11-08. Each run fails with `ProgramLimitExceeded: string buffer exceeds maximum allowed length`. `core/backup.py` `DIGESTS` hashes each table through a server-side `string_agg`, and `events` is now past Postgres's 1 GB text limit. The kernel database has had no backup for 24 days.

## Build

1. **Backup fix (bug: commit and test).** `digests()` streams each table's rows in order through a named (server-side) cursor, in the caller's transaction and snapshot. It builds the same per-row text in SQL and hashes it in Python, joined with `\n`. The digest is byte-identical to the current SQL formula, so existing manifests still verify at restore. One query string per table stays in `DIGESTS`. The test goes in `tests/test_backup.py` on a scratch cluster (its `pg_scratch` a short `/tmp` dir, `pg_data_dir` its data, `LC_ALL=C`), read in batches of `DIGEST_BATCH` rows, with made-up rows, including multi-byte text and an empty table. It asserts that `digests()` equals the old `string_agg` formula's result, and that `dump` then `restore` on a scratch cluster matches. A turn cannot reach the kernel's database or `~/valor-backups`, so the fix is verified by the 03:00 launchd run's line in `~/Library/Logs/valor/backup.log` after the merge. Every dump before the failures went to an external disk (`/Volumes/PINK`), which is no longer set, so dumps now land on the boot disk: about 0.6 GB each at the last success, ×7 kept, roughly 4-5 GB, growing.
2. **Cleanup on the main Mac, before the suite runs** (with `df` read around the suite) (operational, recorded in the delivery with before and after sizes):
   - **Checks first:** no `brew`, `uv sync`, `pip`, `npm`, `pnpm` or `playwright install` process is running (`/bin/ps`), and it is outside the main Mac's 05:00 Homebrew upgrade window.
   - **Clear:** Homebrew's download cache only, never kegs (a running node runs from an old keg), and not during the 05:00 nightly; `uv cache clean`, `pip cache purge`, `npm cache clean --force` and `pnpm store prune`.
   - **Playwright:** remove `chromium-1254` and `chromium_headless_shell-1254`, which no installed package names. Keep `VALOR_BROWSER` (`headless_shell-1208`) and every build a package's `browsers.json` names.
   - **Task folders:** remove the record-less folders with `python -m core workspace remove ID`. Finished folders are left to the kernel's 24 h reclaim.
3. **`docs/local-models.md`:** add `qwen3.5:9b` as Yudame Tools' model on the main Mac (build 202612022334, auto-pulled 2026-12-03 04:00) and say whether `granite4.1:3b` is still its default, from the yudame-tools source. Remove no model; `tev1:0.8b` stays.
4. **Voice check:** one transcription and one spoken reply through the voice service after the cleanup.
5. **Report:**
   - free space before and after, and what was removed with sizes;
   - the unreadable ~50 GiB with its candidates, and the two `du` commands an unsandboxed shell at the main Mac needs (`/opt/homebrew/var/postgresql@18`, `~/valor-backups`);
   - whether 26.7.3 fits. Apple's catalog for 25G83 → 26.7.3 gives a 3.18 GB download and an `InstallationSize` of 11.34 GB, the threshold the report uses.

## Out of scope

- Anything under `~/src`, the Postgres data, backups, Yudame Tools' models, Apple's staged 27.2.1 and the Spotlight settings. These go in the report as decisions.
- The Postgres log's recurring errors (oversized jsonb aggregates, plpgsql load failures) are named in the report and not fixed here.
- No restart.

## Tests

- `tests/test_backup.py`: the digest equals the old SQL formula's on ASCII, multi-byte and empty tables, for both `events` and `documents`.
- A dump and restore round trip on a scratch cluster matches its manifest.
- The full suite is run, with pre-existing failures separated from new ones.
