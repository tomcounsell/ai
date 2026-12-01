# Wake test: step the clock instead of racing it

Task 97db0f21a630. A test-only bug fix for the red at main 711b79d12:
`tests/test_serve.py::test_a_listening_chat_session_is_started_when_its_wake_falls_due_and_not_before`
got `(2, 2, clarify)`, expected `(1, 2, clarify)`.

## Cause (observed 2026-12-02)

The test's first turn sets a 2 s wake (`after_s: 2`), then runs two ticks
and counts calls as `before`. Under `-n auto` the two ticks (DB connects,
the turn, `settled`) took more than 2 s after the turn was collected, so
`session.wake_due` was already true on tick 2 and the wake turn ran
before the count: `before == 2`. Run alone it passes (3/3, 2.7-4.8 s).
The kernel is right; the test races the wall clock.

## Fix

In that test only, own the clock `session.wake_due` and `session.owed`
read, as `tests/test_restart.py:79-85` does for `serve`:

- `monkeypatch.setattr(session, "datetime", Clock)`, a `datetime`
  subclass whose `now` returns real time plus an offset held in the test.
- The wake becomes `after_s: 60`; the turn's own `woke` uses the same
  `Clock.now(UTC)`.
- Replace `asyncio.sleep(2.1)` with advancing the offset by 61 s.

`router.has_step` and `serve._ready` both reach the clock through
`session.wake_due(rows)` with no `now`, so both see the shifted time.
No production code changes; no guard added. The test drops ~2 s.

## Tests

- The changed test passes alone and under the routine's command
  `uv run pytest -q -n auto -p no:cacheprovider` (full suite).
- Before the offset moves, nothing due: `before == 1` however slow the
  ticks (60 s of headroom, not 2 s).
- After it moves: exactly one more turn, which spends the wake (`woke`),
  so the third tick steps nothing: `after == 2`, state `clarify`.

## Out of scope

Other wall-clock sleeps in `tests/test_serve.py`; none is red.

Rounds: critique 0, review 0 (test-only, reversible). Rule 9 says a bug
fix needs no plan file; this one exists because the task pipeline's plan
stage asks for it, and the build may drop it.
