# One cargo target per task, shared by its turns and checks, incremental off (task 929ad33c)

## Why

The Mac that serves a client's Rust project hit low disk a third time
(Sentry VALOR-Q1): filled 12-20, low 12-25, 6.7 GiB free of 228 GiB on
2026-12-28 01:12 UTC (observed, `df`). The 12-20 fill was two of that
project's tasks building at once, 09:02-09:22 UTC, with ENOSPC in turns and
Postgres DiskFull (observed, task b100ffa08693's record and the kernel
log). Two harness jobs at once is the default (`VALOR_MAX_TURNS=2`).
Observed today:

- One live task (state `build`) holds 14 GB, 13 GB of it `target/`: 6.9 GB
  `debug/build`, 6.0 GB `debug/incremental`. It is not touched.
- No other `target/` in task folders or `~/src` (searched by cargo's
  `CACHEDIR.TAG`).
- Every task and every test or review check (`workspace.fresh`, a new
  checkout) builds its own full output, since nothing sets where cargo
  builds. A check's second ~8 GB is read from the code (`checks.py:769`),
  not measured; the build measures it or the report keeps the label.
- Baseline free with no Rust output is about 20 GB, so two builds fill it.
- Cargo on that Mac is 1.100.1 (observed), so `build.build-dir`
  (`CARGO_BUILD_BUILD_DIR`, stable since 1.91) is available.

## What will be built

1. **Free space now (build stage, on that Mac).** No Rust output can go:
   the only `target/` is the live task's, and `~/.cargo/registry` (1.6 GB)
   is in use by it. After checking no `uv`, `npm` or `brew` process runs,
   clear what re-downloads: uv (399 MB), ollama update zips (231 MB), npm
   (187 MB), swiftpm (112 MB), Homebrew (44 MB); `df` before and after.
   Untouched: required models, `~/src`, Postgres data, backups, apps,
   staged macOS updates, the Codex runtimes and test-model caches.
2. **One target per task** (revised after review). `harness_env` sets
   `CARGO_TARGET_DIR` to the task's `<root>/target` and
   `CARGO_INCREMENTAL=0`, before the spec's `[env]`. Provisioning and
   `check_services` both pass the task's target, so a check's fresh
   checkout reuses the task's build instead of making a second. A task runs
   one job at a time (`serve.py`), so its builds never overlap. A
   per-project directory was dropped: test binaries stay in cargo's build
   directory under a path-relative name, so a concurrent task's build could
   overwrite them between nextest's build and run, and one task's check
   would report another's code.
3. **Smaller builds.** Incremental output is 6.0 of the live task's 13 GB
   (observed); off, a task's target is about 7 GB and two tasks about
   14 GB, inside the ~20 GB baseline. Rebuilds after an edit are slower; a
   spec can turn it back on.
4. **Removed with the task's folder** by the existing reclaim, 2 h after
   it finishes; no new removal.
5. **The project spec is unchanged:** nextest's store is relative to the
   workspace root (`target/nextest/`), observed on that Mac, so the suite's
   existing `cp target/nextest/valor/junit.xml` is right.
6. Docs: the reclaim comment in `core/serve.py`, `docs/workspace.md`.

## Out of scope

A shared per-project directory (races, above); a size cap;
lowering `VALOR_MAX_TURNS` (a limit);
moving builds off the Mac. No check, gate or alert is added. Already
provisioned tasks keep their stored env, so the live task changes nothing.

## Tests and verification

- `harness_env` sets the task's target and incremental off; a spec `[env]`
  value overrides.
- `check_services` yields the task's target, not the `checks/<name>-svc` one.
- On that Mac, nextest with a proc-macro and a dylib crate under a moved
  target (done in build: passed; reports stay at the workspace root).
- Full suite under 5 min.
