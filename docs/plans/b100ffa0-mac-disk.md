# A Mac's disk, 2026-12-25: clear caches, say what filled it

Task b100ffa08693. Operations on that Mac over ssh, the same steps as
89a67ebc (2026-11-24) and ffae3377 (2026-12-03). No code change: the plan stage
found no defect. Stakes: deleting only caches that re-download and finished
task folders. A mistake costs a re-download, unless it hits a live task's folder,
which this plan never touches.

## What the plan stage found (observed, 2026-12-25 07:15 UTC, over ssh)

- **Free:** 8.0 GiB of 228 GiB (`df -h /System/Volumes/Data`, 197 GiB used).
- **12-20 09:38 UTC, the full disk:** two of one client project's Rust tasks
  (635737828897, 7f18d889b7d0) were building natively at the same time, 09:02 to
  09:22 UTC. The kernel log shows `ENOSPC` from turns and `DiskFull` from
  Postgres. The 24-hour cleanup removed both folders 12-20 16:41 and 12-20 18:01 UTC.
- **Since 12-24 (15 GB free) to now (8 GB):** task ca511f31b4b4, the same
  project's PR fix, provisioned 06:41 UTC today and **running**. Its folder is
  8.1 GB, 7.9 GB of it the Rust `target/`. It is the same pattern as the 12-09 fill.
- **Task folders (8, plus `cache` 1.0 GB, `bin`, `specialists`), state from that
  Mac's own ledger (port 5433):**

  | Folder | Size | State |
  |---|---|---|
  | ca511f31b4b4 | 8.1 GB | Running (build of a Rust PR fix) |
  | b89c52f70749 | 115 MB | Ended 12-25 06:40 UTC, under 24 h |
  | dc9150c1b157, b16d1edd93b2, 52f96ca33d94, cd9f2edaee41, ae84e3989afb | 186 MB | Chat sessions: live by design |
  | 5d0c8cd97b74 | 6 MB | Dependencies-review child from 12-23, no end row and no `workspace.provisioned` row |

- **The 24-hour cleanup is running:** 42 `workspace.removed` rows since 12-18,
  each finished task removed about 24 h after it ended, and idle chat sessions
  after 5 days. No task finished more than 24 h ago still has a folder. So the
  folders are not what filled the disk.
- **Caches:** `~/.cache/uv` 4.4 GB, `~/.npm` 1.2 GB, Playwright 762 MB
  (chromium 1248, headless_shell 1208/1248, ffmpeg 1011/1013; `VALOR_BROWSER`
  is headless_shell-1208), pip 75 MB, Homebrew 44 MB. That is about 6.5 GB at most.

## Build: operations on that Mac

1. Record `df` before. Confirm no turn is mid-install: no `uv`, `pip`, `npm`,
   `npx`, `pnpm`, `playwright`, `cargo` or `brew` process (`ps -axo
   pid,etime,command`). If one is running, wait for it to end. Keep clear of
   that Mac's restart slot.
2. Caches, with `df` after each:
   - `uv cache clean`
   - `npm cache clean --force`
   - `pip cache purge`
   - `pnpm store prune`, if pnpm is there
   - `brew cleanup -s --prune=all`
   - Playwright: remove only builds that no `browsers.json` under `~/src`,
     `~/valor-tasks/*`, `~/.npm/_npx` or Valor's `.venv` names. Never remove one a
     process holds (`lsof +D`), and never headless_shell-1208.
3. Finished folders: list tasks merged, ended or stopped more than 24 h ago that
   still have a folder, and remove each with `python -m core workspace remove
   <id>` (`VALOR_PGPORT=5433`). Expected: none. b89c52f70749 frees itself
   after 06:40 UTC on 12-26.
4. 5d0c8cd97b74: read its fold. If it is open, waiting on a child or answer, it
   stays. If it finished and the cleanup cannot see it because it has no
   provisioned row, that is a defect. Fix it as a bug: a commit with a test that
   fails on the old code.
5. Voice: post a `say` sample to the voice service's `/transcribe`. It must come
   back as the sentence. Then `ls` the Parakeet, Silero and Kokoro files.
6. `df` after.

## Not touched

- Every model in docs/local-models.md, plus `~/.ollama`, `~/.cache/huggingface`,
  `~/.cache/kokoro-onnx`, `~/.cache/yudame` and Yudame Tools' models.
- `~/src`, Postgres data, `~/valor-backups`, apps, staged macOS updates,
  `~/valor-tasks/cache`, and every live, running or under-24 h folder (above all
  ca511f31b4b4).
- Listed for a decision with sizes, and not removed:
  - `~/Library/Application Support`: Claude 13 GB, wallpaper 8.9 GB, Notion 4.0 GB, Zed 1.3 GB
  - `~/.cache/codex-runtimes` 1.5 GB
  - Chrome caches 1.2 GB

## Out of scope

A shared or capped Rust `target/` for that project's tasks, any quota, or
changing the 24 h window. The report names the risk instead: one more such
build while ca511f31b4b4 runs can fill the disk again.

## Tests

No code change unless step 4 finds a defect, and then its test. Verification is
`df` before and after, the ledger showing no finished folder past 24 h, and the
transcription check.

## Report (text, to the chat session)

- Free space before and after.
- Each removal with its size.
- What filled the disk on 12-20 and since.
- Whether the 24-hour cleanup is running.
- The risk from the running Rust task.
