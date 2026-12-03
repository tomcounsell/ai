# Checks run the spec's commands, against the branch, as they are now

Bug fix (hard rule 9: a commit with a test). This file exists only because
the plan stage asks for one.

## Cause

`workspace._provision` (core/workspace.py ~963) copies the spec's `suite`,
`lint` and `setup` into the task's Brief (`project`) once. The test runner
(`checks.test_runner` → `base_and_head` → `suite`/`_lint`) and the fresh
review (core/fresh.py ~907-961) read only that copy, so a spec edited after
provisioning never reaches the task's checks. Observed 2026-12-03: a
project's repo renamed a directory on its main branch, its spec was updated
(12:32 UTC), and a task provisioned earlier failed its test check at 13:13
UTC on the old `cd <old dir> && uv sync`. The head had the new directory.

A second fault shows once the commands follow the spec: the base run. The
task's base is `refs/valor/base` (95f9d83, before the rename); with no
rebase asked, `git.fork_point` returns it, though the head has since taken
main up to and past the rename through merges. The base run would then
fail setup under the new spec, `compare()` would see no base tests, and
every test already red on main would be charged to the candidate.

## Fix

1. `workspace.commands_now(project) -> dict`: the Brief's copy with `suite`,
   `lint` and `setup` from `Spec.load(project["name"])` now; ports,
   services, env and harness stay as provisioned. `test_runner` and the
   fresh review replace the Brief with `dataclasses.replace(b,
   project=commands_now(b.project))` before anything reads it, so the
   digest, the reuse key, `suite()`, `_lint()` and the review's setup all
   see the same commands. The digest hashes `setup`, so a run under the old
   setup is never reused.
2. The test runner's base: `workspace.fetch_tip(spec, mirror)` (as
   `session.refresh` already does), then `git merge-base tip head`, the
   newest commit of the branch the candidate already holds. It replaces
   `fork_point`'s stored-base answer in the test runner only (`fork_point`
   stays for diffs). For a candidate that never merged the branch this is
   the stored base, as today. A fetch that fails is a `kernel` cause: the
   runner returns `failed` and the branch reruns, as for a service that
   will not start.
3. The `Spec` docstring (core/workspace.py:103-106) is rewritten to the
   rule now in force: setup, suite and lint are read from the spec at each
   check; the rest is copied at start.

**Trade-off, named.** The spec folder is not denied to a turn's sandbox, so
a task's own turn could now edit the command its test check runs. No guard
is added for it: there is no incident, and governance needs Tom's grant.

**Residual.** A candidate that never merged the branch past the rename
fails setup at base and head under the new spec; the head's `cause:
commit` fails the check, which is right: it must take main.

## Tests (tests/test_check_dirs.py, made-up project spec)

1. Brief provisioned with setup `cd old && ...`; the spec now says `cd new
   && ...`; the commit has `new/`: the test check's setup runs the spec's
   command and passes (red before the fix).
2. `suite` and `lint` follow the spec (`suite.ran`'s `command` is the
   spec's current one).
3. The digest differs between old and new setup.
4. Base: stored base has `old/`, the branch then renames to `new/`, the
   candidate merges the branch: the base run is at the merge base with the
   branch tip, and both base and head get past setup.
5. `compare()` with base setup failed (`cause: commit`, tests None) and
   head passing with a red test: states what it yields (the red test is
   charged to the head), the outcome fix 2 avoids.
6. The fresh review's setup runs the current spec's setup.

## Verification

Run the affected project's current setup on a fresh clone of its main tip,
past the renamed directory's `uv sync`. For the live task, show both the
base and head `suite.ran` rows of its next test check once this merges and
the Mac updates, or name them as open in the delivery.
