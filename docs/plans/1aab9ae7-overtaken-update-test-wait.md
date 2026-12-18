# The overtaken-update test waits for the decision it asserts

**Defect (observed, verify run at d76d2ec94, 2026-12-19).** Under
`pytest -n auto`,
`tests/test_call.py::test_an_update_overtaken_by_a_settle_is_dropped_and_the_next_records_its_decision`
failed: `c.the.decided` held only Logan's settle, not "The email to the client
is not sent." It passes alone (6 of 6 here).

**Cause (test only).** After releasing the held update, the test calls
`settle(c.the, 8)` and then `finish(c)`. The `settle` helper waits for the
ears, posts, jobs and worker questions, but not for the state's update lane
(`Call.notes`, a lane, not a job). So it can return before the re-asked
`_update` has run or returned; `finish` then leaves the call, and `_update`
returns early on `self.left`, never recording the decision. Under load the
re-asked update is slower than `settle`'s ~70 ms of quiet. Production is
right: an update still running when the call ends is dropped by design.

Reproduced: a 0.3 s delay on the preparer's post-gate reply fails the test
with the same assertion; with the fix below it passes.

**Fix.** In the test, before `settle`, wait for the decision under test:
`assert await until(lambda: len(c.the.decided) == 2)`, as
`tests/test_call.py:4649` already does. No production change, no change to
the shared `settle` helper (no other test is failing on it), no governance.

**Tests.** The test itself passes alone, 20 times in a loop, and with an
injected 0.3 s preparer delay (not committed); `tests/test_call.py` under
`-n auto`; the full suite under `-n auto`; `ruff check` and
`ruff format --check`.

**Out of scope.** Making `settle` wait for the update lane, which would need
an observable "update running" flag in `Call`; not needed while one test needs
it. A decision said in the last seconds of a real call, whose update the
leave drops, is production behaviour, not this defect.

Critique 0, review 0: a one-line, test-only change, easy to revert.
