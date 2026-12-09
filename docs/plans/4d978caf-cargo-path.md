# The check's PATH finds cargo (task 4d978caf)

A bug fix (hard rule 9). The plan stage requires a file, so this one is
short.

## The defect (observed 2026-12-09)

Task 4cf8265e804b's suite run, base and head, ended at once with
`/bin/bash: cargo: command not found` (its `checks/*.suite.out` on the
Pirate). Cargo 1.100.1 is at `~/.cargo/bin/cargo`. A check's step gets
`workspace.turn_environment`, whose PATH is the kernel's own, and the
kernel's PATH is `routines.launchd_path()` as printed into its plist:
system directories plus those of `claude`, `git`, Postgres and `uv`. The
Rust toolchain's directory was never in that list, so neither a check nor
a turn finds cargo. A developer has it: rustup puts `$CARGO_HOME/bin`
(default `~/.cargo/bin`) on their PATH.

## The fix

1. `core/routines.py` `launchd_path()`: after the existing directories,
   rustup's `$CARGO_HOME/bin` (else `~/.cargo/bin`) when it holds `cargo`.
   Same mechanism that already adds `uv`'s and Postgres's directories; no
   new setting.
2. `core/workspace.py` `environment()`: the PATH is the task's, then the
   kernel's inherited one, then `launchd_path()`'s directories not already
   on it. A kernel whose plist was printed before this change gets cargo at
   its next restart, with no hand reprint of the plist. Kernel git calls
   keep `git.PATH` and are untouched.
3. On the Pirate, outside the repo: `cargo install cargo-nextest --locked`.
   The Rust project's suite runs `cargo nextest`, which is not installed
   (`cargo nextest --version`: "no such command"), so with cargo found it
   would still fail. `docs/rollout.md`'s line on Rust projects names
   cargo-nextest beside cargo-audit.

Out of scope: the project spec's suite command, the kernel's git PATH, the
shell profiles on the Mac, any other toolchain (none has a recorded case).

## Tests

- `launchd_path()` holds `$CARGO_HOME/bin` after the system directories
  when it holds `cargo`, and holds no cargo directory when it does not;
  with `CARGO_HOME` unset, `~/.cargo/bin` under a temporary HOME.
- The existing kernel/routine PATH test still holds (same PATH in both).
- `turn_environment` with an inherited PATH lacking the cargo directory
  (the recorded case: a plist printed before the fix) has it; the task's
  own PATH still comes first; no directory appears twice.
- A suite step through the real `bash -c` with that environment runs a
  stub `cargo` found on the PATH.
- Full suite under 5 minutes.

After merge: the kernel on the Pirate restarts (the update routine), then
4cf8265e804b's suite is run again; that run is the evidence its fix can
land.

Governance: none added; this widens a PATH, it adds no check or gate.
