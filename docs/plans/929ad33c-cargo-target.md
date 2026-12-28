# One cargo build directory per project, cleared when its last task goes (task 929ad33c)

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
2. **One build directory per project.** `harness_env` sets
   `CARGO_BUILD_BUILD_DIR` to `<work>/cargo/<project>` (cargo's
   intermediate output: `build/`, `deps/`, `incremental/`, the bulk) and
   `CARGO_TARGET_DIR` to the task's `<root>/target` (final artifacts and
   nextest's reports, small), both before the spec's `[env]` so a spec can
   override. Both directories are passed in, like `bin_dir`. Provisioning
   and `check_services` both pass the task's own pair. Every task and check
   of the project then builds into one directory: dependencies are built
   and stored once, and a workspace crate built for another branch
   overwrites the same artifact paths rather than adding a copy, so the
   directory stays about one build's size however many tasks run. Two
   builds at once wait on cargo's lock: slower, nothing fails.
3. **Reports stay per task.** nextest writes under `CARGO_TARGET_DIR`,
   which stays per task, so two tasks' checks never read each other's
   report. Within a task, base and head runs are sequential
   (`checks.py:874`).
4. **Bounded by reclaim.** The reclaim pass removes `<work>/cargo/<project>`
   (`workspace.rmtree`) when no task of that project still has a workspace
   (`RECLAIMABLE` holds none of it) and no job runs for it. A finished
   task's own `<root>/target` goes with its folder, as now.
5. **The project spec** (private folder, not committed): the suite's
   `cp target/nextest/valor/junit.xml` becomes
   `"${CARGO_TARGET_DIR:-target}/nextest/valor/junit.xml"`, edited first;
   it works before and after the code lands.
6. Docs: the reclaim comment in `core/serve.py`, `docs/workspace.md`.

## Out of scope

A size cap (the shared directory is already bounded to one build);
lowering `VALOR_MAX_TURNS` (a limit); `CARGO_INCREMENTAL=0` (would save the
6 GB incremental share but slows every rebuild; not needed once shared);
moving builds off the Mac. No check, gate or alert is added. Already
provisioned tasks keep their stored env, so the live task changes nothing.

## Tests and verification

- `harness_env` sets both variables from its arguments; a spec `[env]`
  value overrides either.
- `check_services` yields the task's pair, not the `checks/<name>-svc` one.
- Reclaim removes a project's build directory when its last workspace is
  gone; keeps it while any task of the project has one (open, idle not
  due, or finished inside 2 h) or a job runs; leaves other projects' alone;
  a project with no directory is fine.
- On that Mac, the build runs one crate's `cargo nextest` with both
  variables set in a scratch clone and confirms the bulk lands in the
  build dir and `junit.xml` under the per-task target.
- Full suite under 5 min.
