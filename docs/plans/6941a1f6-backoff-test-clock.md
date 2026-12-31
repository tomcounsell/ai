# The chat backoff tests hold their backoff past any stall

Verify red at 019b2d48c35a, task 6941a1f6:
`tests/test_serve.py::test_a_chat_session_whose_turn_fails_waits_for_its_backoff`,
the runner called twice (`assert (2 == 1)`).

## Cause

Observed, 2027-01-01: that verify's suite took 703 s (1838 tests; 150 s on
the Cowboy today), and the same run's `test_kill_mid_turn` timed out on a
60 s wait, so its Mac stalled past a minute. The test asserts that six
ticks after a failed step do not step the task again, but the backoff it
waits out is `router.STEP_BACKOFF_S`, 60 s of wall clock. Once the ticks span
it, `router.retry_due` is true and the kernel steps again, which is correct.
Reproduced: with `STEP_BACKOFF_S` at 0.5 s and a 0.6 s pause after the first
tick, the same test fails with exactly `assert 2 == 1`. Single faults
injected at every `db.connect`, `ledger.read`, `ledger.append`,
`tasks.brief`, `tasks.status`, `tasks.is_stopped` and `ledger.lock` call
during the ticks never gave a second call, so the kernel code is not at fault.

## Fix (tests only)

In `tests/test_serve.py`, a fixture that sets `router.STEP_BACKOFF_S` to a
day, used by the three tests that assert no retry inside the backoff: the
red test and both cases of
`test_a_failed_chat_step_whose_read_after_fails_still_waits_for_its_backoff`.
They then test the kernel's seen and park logic, not the speed of the Mac.
No production code changes.

## Tests

- The three tests pass, under `-n auto`, with the fixture.
- Without the fixture, a 0.5 s backoff and a pause past it give `2 == 1`
  (the reproduction above, not committed: `retry_due`'s timing is
  already tested with explicit `now` in `test_serve.py` and
  `test_usage_limit.py`).
- `tests/test_serve.py` in full, then the full suite under `-n auto`.

## Out of scope

- Why the verify Mac was that slow. The report names it as a product note.
- Any change to `STEP_BACKOFF_S` or `retry_due`.

The fix commit removes this plan file, since a bug fix is a commit with its test.
