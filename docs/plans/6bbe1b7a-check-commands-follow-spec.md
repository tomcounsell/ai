# Checks run the spec's commands as they are now

Bug fix (hard rule 9: a commit with a test). This file exists only because
the plan stage asks for one.

## Cause

`workspace._provision` (core/workspace.py ~963) copies the spec's `suite`,
`lint` and `setup` into the task's Brief (`project`) once, at provisioning.
The test runner (`checks.test_runner` → `base_and_head` → `suite`,
core/checks.py ~891-925, 730-790) and the fresh review (core/fresh.py ~907-961)
read only that copy. A spec edited after a task was provisioned never
reaches that task's checks. Observed 2026-12-03: a project's repo renamed a
directory, its spec was updated (file mtime 12:32 UTC), and a task
provisioned earlier failed its test check at 13:13 UTC on the old
`cd <old dir> && uv sync` setup. The mirror is not involved: the head
checked out had the renamed directory.

## Fix

One function, `workspace.commands_now(project) -> dict`: the Brief's copy
with `suite`, `lint` and `setup` taken from `Spec.load(project["name"])` as
it is now. Ports, services, env and the provisioned harness stay as
provisioned (they were allocated then). Call it where each check loads its
Brief: `checks.test_runner` (so `base_and_head`, the environment digest, the
reuse key `command`, and `suite` all see the same commands) and the fresh
review's runner in `core/fresh.py`. Since the digest hashes `setup`, a
changed setup is never served a reused run from the old one.

No fallback for a spec that will not load: the check fails with `Refused`,
as `limit.py` and `notices.py` already do for the same Brief.

## Out of scope

- `tasks.brief()` itself stays as is (read by status pages and every step;
  a spec typo there would break far more than checks).
- A base commit from before the rename, run with the new setup, fails setup
  at base. The fork point follows the kernel's rebase tip, so a rebased
  task's base has the new layout; no change here.
- No new check, gate or guard.

## Tests

In `tests/test_check_dirs.py` (or beside it), with a made-up project spec
under `settings.projects_dir`:

1. A Brief provisioned with setup `cd old && ...`; the spec on disk now says
   `cd new && ...`; the commit has `new/`. The test check's setup runs the
   spec's command and passes (red before the fix: `cd: old: No such file`).
2. `suite` and `lint` follow the spec in the same way (the `suite.ran`
   payload's `command` is the spec's current one).
3. The environment digest differs between the old and new setup, so an
   earlier run under the old setup is not reused.
4. The fresh review's setup runs the current spec's setup.

## Verification beyond the suite

Run the affected project's current spec setup at its repo's main tip in a fresh
clone and show it gets past the renamed directory's `uv sync`. The live
task's next test check gets past setup once this merges and the Mac updates;
report it from the next `suite.ran` row if available in the build turn.
