# The Captain's disk, 2026-12-03: clear caches, account for the task folders

Task ffae3377404d. Operations on Valor the Captain over ssh, the same steps as
89a67ebcf09b (2026-11-24). No code change: the plan stage found no new defect.
The backup keep is left to task 6a2072e8cdde, which sets the Captain's to 2.

## What the plan stage found (observed, 2026-12-03 02:43 UTC, over ssh)

- **Free:** 11 GiB of 228 GiB (`df -h /System/Volumes/Data`).
- **Task folders:** 76 task folders plus `bin`, `cache`, `specialists`. Each
  one's state comes from its ledger fold in the Captain's own database (port 5433):

  | Folders | Size | State |
  |---|---|---|
  | 26 | 27.3 GB | Merged (12) or ended (14) between 11:24 UTC on 12-02 and 02:42 UTC on 12-03, all under 24 h. Mostly one client project's day of work. |
  | 39 | 5.0 GB | Chat and email sessions (`clarify`): live by design. |
  | 3 | 4.0 GB | Waiting on an answer: 57505bc4e88b (2.6 GB, since 11-25), c15366ad8218 (0.7 GB, since 11-20), 246554c0bbda (0.7 GB). |
  | 2 | 3.7 GB | Running: one task in build and one in critique. |
  | 2 | 0.3 GB | Stopped Meet call sessions from 12-02 (under 24 h). |
  | 4 | 3 MB | Routine leftovers, never provisioned: hours 11-25 and summary 11-30, 12-01, 12-02. |

- **The 24-hour cleanup is working.** No task that finished more than 24 h ago
  still has a folder. The kernel log has 376 removals. The hours and summary leaks are
  fixed (93c12aa0f, 58eaef657, both on the Captain's checkout). Every
  leftover predates its fix, and 12-03's summary run left no folder. So there is
  no defect to fix. The ~27 GB of finished folders frees itself from 11:24 UTC
  today through about 02:45 UTC on 12-04.
- **Models:** `ollama list` shows qwen3.5:9b (7.6 GB, pulled about 6 h earlier
  by Yudame Tools' nightly, Required), granite4.1:3b (Required),
  nomic-embed-text (Kept) and gemma4:31b-cloud (no disk). The Hugging Face hub holds only
  Parakeet and Silero (Required). `~/.cache/whisper` holds base and small (Kept).
  No model is unused, so none is removed.
- **Caches:** `~/.cache/uv` 6.5 GB, `~/Library/pnpm` store 1.2 GB, Playwright
  1.8 GB (chromium 1248/1254, headless_shell 1208/1248/1254/1255, webkit
  2388, ffmpeg 1011/1013; `VALOR_BROWSER` is headless_shell-1208, now
  installed), npm 26 MB, Homebrew 43 MB.

## Build: operations on the Captain

1. Record `df` before. Confirm no turn is mid-install: no `uv`, `pip`,
   `npm`, `npx`, `pnpm`, `playwright` or `brew` process (`ps -axo
   pid,etime,command`). If one is running, wait for it to end. Stay clear of the 07:00 UTC restart
   slot: finish before 06:45 UTC or wait until the Captain's turn has passed.
2. Caches, with `df` after each:
   - `uv cache clean`. Task venvs may share blocks with the cache, so `df`
     shows the real gain.
   - `pnpm store prune`.
   - `pip cache purge`, if pip has a cache.
   - `npm cache clean --force`.
   - `brew cleanup -s --prune=all`.
   - Playwright: map each build to the installs that name it (`browsers.json`
     of every `playwright`/`playwright-core` under `~/src`, `~/valor-tasks/*`,
     `~/.npm/_npx`, Valor's `.venv`). Remove only builds nothing names. Never
     remove one a process holds (`lsof +D`), and never 1208.
3. Finished task folders: list tasks merged, ended or stopped more than 24 h ago
   that still have a folder. Remove each with `python -m core workspace
   remove <id>`, run on the Captain against its own database. Expected: none, as above. Say so.
4. The 4 routine leftovers: confirm no process is under each, then remove
   them by path. They are not workspaces, so `workspace remove` refuses them.
5. Voice: a `say` sample posted to `127.0.0.1:8714/transcribe` must come
   back as the sentence. Then `ls` the Parakeet, Silero and Kokoro files.
6. `df` after.

## Not touched

- `~/src`, Postgres, `~/valor-backups` (the keep belongs to 6a2072e8cdde),
  `~/.ollama`, Yudame Tools' models, every model in docs/local-models.md,
  `~/.cache/yudame`.
- Every live, waiting and running task's folder, and finished ones under 24 h.
- For a decision, listed with sizes and not removed:
  - app caches outside the five named (Chrome 1.7 GB, two app updaters 1.2 GB);
  - Valor's Meet Chrome profiles (0.6 GB);
  - the waiting tasks' folders;
  - the largest apps and `~/src` projects, sized in the build stage.

## Out of scope

Shortening the 24 h window, clearing idle chat sessions' folders, and any new
check or quota. Updating docs/local-models.md only if a model's status changes.

## Tests

No code changes, so no tests. Verification is `df` before and after, the
ledger fold showing no finished folder past 24 h, and the voice transcription
check.

## Report (text, to the chat session)

Free space before and after; each removal with its size; what keeps the task
folders (the table above, refreshed at build time) and when the cleanup frees them.
