# One build output per task, cleared when the task finishes (task 929ad33c)

## Why

The Mac that serves a client's Rust project hit low disk a third time
(Sentry VALOR-Q1): filled 12-20, low 12-25, 6.7 GiB free of 228 GiB on
2026-12-28 01:12 UTC (observed, `df`). Task b100ffa08693 traced it to that
project's builds: each writes 8-13 GB of cargo output. Observed today:

- One task folder is 14 GB, 13 GB of it `target/` at the folder's root,
  shared by two git worktrees its build turn made. The task is in `build`
  (`core status`), so it is live and is not touched.
- No other `target/` exists in task folders or `~/src` (searched by
  cargo's `CACHEDIR.TAG`, depth 6).
- A test or review check runs the suite in a fresh checkout
  (`workspace.fresh`, `checks.py:769`) with no `CARGO_TARGET_DIR`, so it
  builds a second full `target/` (another ~8 GB) beside the task's own
  while the check runs (assumed from the code; not measured on a run).
- A finished task's folder goes 2 h after it finishes (`RECLAIM_AFTER_S`);
  its build output sits for those 2 h while the next task can start one.

Baseline free space with no Rust build on disk is about 20 GB, so one task
building plus its check, or two tasks at once, fills it.

## What will be built

1. **Free space now (build stage, on that Mac).** No Rust output can go: the
   only `target/` is the live task's, and `~/.cargo/registry` (1.6 GB) is in
   use by it. Clear what re-downloads, after checking no `uv`, `npm` or
   `brew` process runs: uv cache (399 MB), npm cache (187 MB), Homebrew
   (44 MB), ollama update zips (231 MB), swiftpm (112 MB). Measure `df`
   before and after. Untouched: required models (docs/local-models.md),
   `~/src`, Postgres data, backups, apps, staged macOS updates, the
   Codex runtimes and YudameTools test-model caches (not known to
   re-download).
2. **One build output per task.** `harness_env` takes a `target_dir`
   (passed like `bin_dir`, never derived from the layout it is given) and
   sets `CARGO_TARGET_DIR` to it, before the spec's `[env]` so a spec can
   still override. Provisioning passes `lay.root / "target"`;
   `check_services` passes the task's `lay.root / "target"`, not the check
   layout's. Every turn, worktree, and test or review check of a task then
   shares one target directory; deps are built once. It sits outside the
   repo, so it is never committed or kept (`workspace.keep`).
3. **Cleared when the task finishes.** In `workspace.reclaim`, a stopped,
   merged or ended task not yet due for removal has `<root>/target`
   removed (`workspace.rmtree`, under the task's lock) on the reclaim
   pass, within 10 min of finishing; the rest of the folder still waits
   2 h. Feedback in that window rebuilds. Open and idle tasks are not
   touched.
4. **The project spec** (private folder, not committed): the suite's
   `cp target/nextest/valor/junit.xml` becomes
   `"${CARGO_TARGET_DIR:-target}/nextest/..."`, which works before and
   after the code lands, so it is edited first.
5. Docs: the reclaim comment in `core/serve.py`, `docs/workspace.md`.

## Out of scope

A cross-task shared or size-capped cargo directory (outlives tasks, needs a
cap mechanism, and concurrent tasks would block on cargo's lock); lowering
`VALOR_MAX_TURNS` (a limit); moving builds off the Mac; the app data listed
for a decision on 12-25. No check, gate or alert is added.

**Residual risk:** two of that project's tasks building at once can still
reach ~20 GB. The report names it.

## Tests

- `harness_env` sets `CARGO_TARGET_DIR` to the given dir; a spec `[env]`
  value overrides it; a non-Rust spec gets it too (harmless).
- `check_services` yields the task root's `target`, not the
  `checks/<name>-svc` one.
- `reclaim`: a finished task inside the 2 h window loses `target/` only,
  keeps `repo/`, writes no `workspace.removed`; past the window the whole
  folder goes as before; an open task and an idle-not-due task keep
  `target/`; a folder with no `target/` is fine.
- Full suite under 5 min.
