# The Pirate's disk, 2026-12-02: account for it, free what is safe, say what took it

Task 04e12032bb3c. Operations on Valor the Pirate over ssh, plus an update
to `docs/local-models.md`. No code change is expected: no defect was found
(below). If the build finds one, it is a bug fix (a commit with a test).

## What the plan stage found (observed 2026-12-01 ~17:40 UTC, over ssh)

- **Free:** 13 GiB of 228 GiB (`df`); 202.3 GB used on the Data volume
  (`diskutil`). No local snapshots (`tmutil listlocalsnapshots`), no other
  users, no pending macOS update, so nothing is purgeable.
- **What took it:** at 17:10-17:22 UTC tonight a Yudame Tools task
  (7f86cc51cdb0, comparing local models for meeting notes) pulled
  `qwen3.5:9b` 7.6 GB, `gemma4:12b-it-qat` 7.2 GB and `granite4.1:8b`
  5.3 GB, about 20 GB (Ollama's log: three `/api/pull`; blob mtimes). It
  generated with them until 17:35 UTC and is now in its build stage. Other
  growth since 11-28 is small: Ollama.app's self-update (0.6 GB), one more
  Claude CLI version (0.4 GB), backups rotating at +~0.1 GB a day.
- **Backups (`~/valor-backups`, 11.5 GiB):** 30 dump+manifest pairs,
  02 Nov to 30 Nov, 250-446 MB each, the newest 30 by design
  (`backup_keep`, `core/backup.py` `prune`). Also three hand-made memory
  dumps (2 MB each), one pre-manifest dump from 10-13 (17 KB) and a patch
  folder (2 MB), which `prune` leaves alone by design. **Working as
  designed; no defect.**
- **Application Support (30.2 GiB):** Claude.app's `vm_bundles` 11 GiB
  (last written 10-26), macOS aerial wallpapers 8.9 GiB, Notion 4.0,
  Zed 1.3, Google 1.1, Yudame Tools 0.7 (its required models).
- **Task folders (2.5 GiB):** none finished. Five in `clarify`, one in
  `judge`, the Yudame Tools task in `build`. Reclaim has nothing to take.
- **Not readable:** about 34 GiB. Valor.app has no Full Disk Access on the
  Pirate (`core health` `needs`), and there is no sudo. Candidates: the
  Trash (45 entries, last 11-27), Spotlight's index, `.fseventsd`,
  root-only parts of `/private/var/db` and `/Library`, protected containers.

## Build: operations on the Pirate

1. `df` before. No turn mid-install: no `uv`, `pip`, `npm`, `npx`, `bun`,
   `pnpm`, `brew`, `ollama pull` or `playwright` process (`ps -axo
   pid,etime,command`). If one is, wait for it.
2. Caches (~4.5 GiB): `bun pm cache rm` (1.9), `pnpm store prune` (0.7),
   `uv cache clean` (0.6), `npm cache clean --force` (0.4),
   `brew cleanup -s --prune=all`, `~/.cache/puppeteer` (0.5),
   `~/Library/Caches/ollama` (the 0.2 update zip), `Sparkle_generate_appcast`
   and `org.swift.swiftpm`. Keep `~/.cache/huggingface`, `kokoro-onnx`,
   `whisper`, `~/.local/share/valor-browser`, `YudameTools-test-models`,
   and Chrome's cache. `df` after each.
3. Ollama, each model named in the report: `granite4.1:3b` (required),
   `nomic-embed-text` (kept), two `:cloud` entries (no disk), and the three
   above. Re-read task 7f86cc51cdb0 (`core status`, its plan and diff). If
   it has merged or ended and nothing it shipped names `gemma4:12b-it-qat`
   or `granite4.1:8b`, delete those two (12.5 GB; `ollama pull` restores
   them) and list them under Deleted. Otherwise keep them and report them.
   `qwen3.5:9b` stays while that task may ship it.
4. Handy.app is still in `/Applications` (Tom, 11-22: uninstall it on all
   Macs; `local-models.md` says it was done). `brew uninstall --cask handy`
   or remove the app by path; fix the table.
5. Voice: `say` a sentence to a file, `POST 127.0.0.1:8714/transcribe`,
   compare; `ls` Parakeet, Silero and Kokoro present.
6. `df` after, and the accounting table: every area above, with the
   unreadable remainder named as such.
7. `docs/local-models.md`: the Pirate's models as found, the spike models
   (kept or deleted, and why), Handy's row. One commit.

Untouched: `~/src`, Postgres data and its log, `~/valor-backups`, every
model the page lists as required or kept, Yudame Tools' models, Docker
(none present), every task folder.

## For Tom (listed, not deleted)

Claude.app `vm_bundles` 11 GiB; aerial wallpapers 8.9 GiB; iOS 27.1
Simulator runtime 7.3 GiB; Flutter 4.0 GiB in Homebrew; Notion 4.0 GiB;
backup retention (30 dumps, 12 GiB; 14 would save ~7 GiB); the Trash and
the ~34 GiB unreadable until Full Disk Access is turned on at the Mac.
Each with a recommendation.

## Out of scope

Any retention change; restarting Postgres (it runs the 18.6 binary with
18.7 installed: noted); Ollama.app and Homebrew's Ollama both running
(noted); any new check, schedule or quota.

## Tests

No code change, so no new test. If a defect is found and fixed, its test
covers the failing case and one past its boundary.

## Report (text, to the chat session, for #valor-dev)

Free before and after; each removal with its size; what filled it since
11-28; each model on the Pirate and its fate; the backups' state; the
steady-state free range; the list for Tom.
