# "No tests at head" when base ran none too (bug fix, task 968fd475)

A bug fix (hard rule 9): this file exists for the plan stage only and the
fix commit deletes it, so the merged diff is one commit with its test.

## The defect

`core/checks.py` `compare()` appends `NO_TESTS` ("the suite ran no tests at
head") to `failures` whenever head's junit report has no passed, failed or
skipped test, without looking at base. On a project whose suite already
stops at collection at base, every candidate is `red`, so nothing can land.

Observed 2026-12-08, task 1a5d25c12483 (a client repo's fix for an actively
exploited Starlette flaw): base junit 4 collection errors, 0 tests ran; head
junit 3 collection errors, a subset of base's, 0 tests ran. All three head
ids landed in `failing_at_base`, yet the verdict was `red` on `NO_TESTS`
alone (`~/valor-tasks/1a5d25c12483/checks/test-{head-528a02b2fa46,base-d02bdb75a3e3}.junit.xml`).

## The fix

In `compare()`'s per-test branch: when base has a junit report (`tests` not
`None`) that also has no passed, failed or skipped test, put a note
`NO_TESTS_BOTH` ("the suite ran no tests at base or at head") in
`failing_at_base` instead of `NO_TESTS` in `failures`. Every other path is
unchanged:

- base ran tests, head ran none: still `NO_TESTS`, `red`;
- base has no report (`tests: None`, e.g. setup failed at base), head ran
  none: still `NO_TESTS`, `red` (no evidence base ran nothing);
- head collection errors not in base's errored set still count as failures
  through the existing `head_fail - base_fail`, so a head that adds a new
  collection error is still `red`.

Update `compare()`'s docstring and `docs/sdlc-checks-test.md` (the
"A head whose report has no passed, failed or skipped test ... is `red`"
sentence) to say the exception. No new check: this narrows an existing one.

## Tests (`tests/test_check_dirs.py`, beside the existing `compare` test)

1. The observed case, made-up ids: base errored {a,b,c,d}, head errored
   {b,c,d}, nothing ran on either side: `failures == []`, `failing_at_base`
   holds b, c, d and `NO_TESTS_BOTH`.
2. Base ran tests (one passed), head ran none: `NO_TESTS` in `failures`.
3. Neither ran, but head errors on an id base did not: that id is in
   `failures`, `NO_TESTS` is not.
4. Base has no report (`tests: None`), head ran none: `NO_TESTS` in failures.

Fails on today's code for case 1, passes after. Full suite and lint before
commit.

## Out of scope

The check's missing OpenAI key in that client repo's environment, and
re-running that task's check (it re-checks after the merge and the rollout).

Stakes: kernel verdict logic, but a narrow, reversible change covered by
unit tests of each branch. Critique 0, review 0 (a bug fix, rule 9).
