# Pirate disk, for good; a client's call profile signed back in (task 9ce8c9c1)

## What fills the disk (measured 2026-12-30, 16:00-16:20 UTC)

- At 16:05 UTC the Pirate had 101 MiB free; Postgres's checkpointer was aborting
  on "No space left on device" and four tasks' steps had failed with ENOSPC
  (kernel.log). Stopgap in the plan turn: uv cache cleared (1.9 GB), and the
  `target/` of four open tasks with no build running in them removed (10.5 GB).
  Now 12-13 GiB free; Postgres recovered at 16:09 UTC.
- **What grows:** one client project's Rust tasks. Seven of its tasks were open
  at once today, each with its own `target/` (`CARGO_TARGET_DIR`, task 929ad33c):
  5.8, 3.4, 2.8, 2.7, 1.6 GB plus one building now. A task's `target/` goes only
  with its workspace: 2 h after it finishes, or after 5 days idle. An open task
  waiting between stages keeps several GB it is not using.
- **What does not grow** (and stays): ~/valor-tasks other folders (~5 GB),
  caches ~6 GB, backups 4.1 GB (keep 6), Postgres data 4.1 GB, apps 13 GB,
  ~/src 11 GB, app data (Claude 13 GB, macOS wallpapers 8.9 GB, Notion 4 GB),
  Homebrew 13 GB, system and the staged macOS update (the rest, ~60 GB).
- **Will it refill:** yes, as built. About 45 GB of headroom divided by 3-6 GB
  per open Rust task fills at 8-10 such tasks, sooner while one builds.

## What will be built

1. **Reclaim clears idle build output under low disk.** The kernel's reclaim
   pass (`serve.reclaim`, every 10 min) also, when the home volume has under
   `LOW_DISK_GB` (20) free, removes the `target/` of each open task that runs no
   job here, oldest `target/` first, stopping once above it. A removal is one
   ledger row on the task (`workspace.target_cleared`, bytes freed). The next
   build recompiles from scratch. One mechanism: the same pass, the same
   "no job here" rule the workspace removal uses. Docs: `docs/workspace.md`
   (Cargo).
2. **Clean the Pirate now, by the existing rules:** npm/pip/Homebrew caches,
   `/private/var/folders` temp older than a day, unused Playwright builds
   (keep the one `VALOR_BROWSER` names), leftover `checks/` folders whose
   removal failed with ENOSPC. Report free space before and after.
3. **Sign the client's call profile back in on the Mac whose spec places that
   project (the Captain)**: `python -m core meet-sign-in --account <client
   account>`, run at the Captain; `google-sign-in` for gcloud/gws if they have
   lapsed too. Done when `Account(<client account>).ready()` is True there and
   a canvas page opens in that profile as that account. If Google refuses the
   automated page (seen on the Captain 2026-12-05), it goes on the "At Valor's
   Macs" sheet, not repeated tries (no more than two, so the account is not flagged).

## Out of scope

- A shared or capped build directory per project (tried and reverted in task
  929ad33c: concurrent nextest runs overwrote each other's binaries).
- Changing a client's build profile (debuginfo) from Valor's side.
- Removing app data, apps, Postgres data, backups, the staged macOS update,
  models, `~/src`. The Cowboy (8.8 GiB free) gets a line in the report only.

## Stakes

The new removal deletes build output of open tasks; done wrong it removes a
running build's output and fails that build, or never fires and the Pirate's
kernel database crashes again.

## Tests (tests/test_reclaim_reopen.py)

- Below the threshold, an open task with no job has `target/` removed and a
  `workspace.target_cleared` row; its workspace otherwise intact.
- A task with a job running here keeps its `target/`, even below the threshold.
- Above the threshold, nothing is removed.
- Oldest first, and it stops once free space is back over the threshold
  (disk usage stubbed).
- A task with no `target/` (a Python project) is skipped without a row.
- A finished task still goes by the existing removal, unchanged.

Full suite run; stays under 5 minutes.

## Governance

None added: this removes regenerable files, it limits nothing.
