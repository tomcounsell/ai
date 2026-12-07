# The Pirate's disk, 2026-12-02: account for it, free what is safe, say what took it

Task 04e12032bb3c. Operations on Valor the Pirate over ssh, one bug fix
(below), and an update to `docs/local-models.md`.

## Found at plan time (observed 2026-12-01 ~17:40 UTC, over ssh)

- **Free:** 13 GiB of 228; Data volume 202.3 GB used. No local snapshots,
  no other users, no pending macOS update: nothing purgeable.
- **What took it:** 17:10-17:22 UTC, task 7f86cc51cdb0 (Yudame Tools,
  local models for meeting notes) pulled `qwen3.5:9b` 7.6 GB,
  `gemma4:12b-it-qat` 7.2 GB, `granite4.1:8b` 5.3 GB (Ollama log: three
  `/api/pull`; blob mtimes) and generated with them until 17:35. It is in
  `build`. Other growth since 11-28 is under 2 GB.
- **Backups (11.5 GiB):** 30 pairs, the newest 30 by design (`backup_keep`,
  `prune`), daily at 03:00 local. 02-30 Nov is 29 dates: 09 Nov holds two,
  the nightly one and `20261109T025911Z`, a hand run beside that day's
  memory import dumps. Working as designed.
- **Application Support (30.2 GiB):** Claude.app `vm_bundles` 11 (last
  written 10-26), aerial wallpapers 8.9, Notion 4.0, Zed 1.3, Google 1.1,
  Yudame Tools 0.7.
- **`~/valor-tasks`, 12 entries:** 7 tasks (5 chat sessions in `clarify`,
  1 `judge`, 7f86cc51cdb0 in `build`), `bin`, `cache`, `specialists`, and
  two `summaries`-only folders (16b556c777bb, 193192f87265): the defect.
- **Handy.app** is still installed (cask `handy` in `brew list --cask`,
  app dated 11-14), so the 11-22 uninstall never ran on the Pirate.
- **Unread:** `~/.Trash` and protected containers refuse reads over ssh,
  and through Valor.app (no Full Disk Access) too; no sudo.

## The bug fix

`routines/summary/runner.py` makes `work_dir/<run_id>/summaries` and never
removes it. The run is never provisioned, so reclaim never sees it: one
folder per run. It is the same leak `routines/hours/runner.py` fixed by
removing the run directory in an outer `finally`. Do the same. Test in
`tests/test_summary.py`: after a run, including one whose gateway call
raises, no `<run_id>` folder is left. Adds no check or gate.

## Build: operations on the Pirate

1. `df` before. No install running: no `uv`, `pip`, `npm`, `npx`, `bun`,
   `pnpm`, `brew`, `ollama pull` or `playwright` process. List processes
   running from `~/.cache/uv` or `~/.bun` (uvx/bunx MCP servers). With
   any, use `uv cache prune`, not `clean`, and skip `bun pm cache rm`.
2. **Accounting:** measure each area: `/Applications`, `/opt/homebrew`,
   `/Users/Shared`, our `/private/var/folders/<id>`, `~/Library/Mobile
   Documents`, Desktop and Documents, Containers and Group Containers (what
   ssh can list), swap (`sysctl vm.swapusage`), and every APFS volume
   (`diskutil apfs list`). Then name what is still unknown and why.
   Over ssh, protected folders follow Remote Login's "Allow full disk
   access for remote users", not Valor.app's grant. Test that the switch is
   what blocks the reads; the ask to Tom names the switch that unblocks them.
3. Caches: bun, pnpm, uv, npm, `brew cleanup -s --prune=all`,
   `~/.cache/puppeteer`, `~/Library/Caches/ollama` (the update zip),
   `Sparkle_generate_appcast`, `org.swift.swiftpm`. Keep Hugging Face,
   `kokoro-onnx`, `whisper`, `valor-browser`, `YudameTools-test-models`.
   `df` after each.
4. **Task folders:** re-list every entry's state. Remove each task merged,
   ended or stopped more than 24 h ago with `python -m core workspace
   remove`, and say which ones the kernel's reclaim already removed.
   Remove the `summaries`-only leftovers by path, since `workspace remove`
   refuses folders that are not workspaces.
5. **Ollama:** name every model (required `granite4.1:3b`, kept
   `nomic-embed-text`, two `:cloud` entries with no disk, the spike's
   three). Re-read 7f86cc51cdb0's state and diff. If it is still open,
   delete none of the three. The report says the ~20 GB waits on that
   task, with steady state given with and without it. If it has finished,
   delete each of the three its shipped code does not name, after
   `ollama ps` shows it unloaded. Whatever it ships goes under Required.
6. **Handy:** find how it survived (cask history, nightly brew job,
   Brewfile), then `brew uninstall --cask handy` and remove its data by
   path. Correct the page's row with what was found.
7. Voice: `say` → `POST 127.0.0.1:8714/transcribe` matches; Parakeet,
   Silero and Kokoro present.
8. `df` after; the accounting table; update `docs/local-models.md`.

Untouched: `~/src`, Postgres data, `~/valor-backups`, required and kept
models, Yudame Tools' models, every open task's folder. There is no Docker.

## For Tom (listed, not deleted)

Claude.app `vm_bundles` 11 GiB, aerial wallpapers 8.9, iOS 27.1 Simulator
runtime 7.3, Flutter 4.0, Notion 4.0, backup retention (14 instead of 30
saves ~7), the Remote Login switch, and the Trash. Each comes with a
recommendation.

## Report (text, for #valor-dev)

Free before and after; each removal and its size; what filled the disk
since 11-28; each model and its fate; the backups; the fix; the
steady-state range.
