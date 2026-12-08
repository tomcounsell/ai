# Judgement tests that load can't redden

Bug fix (CLAUDE.md rule 9): test-only, one commit; this file is removed in that commit.

**Cause.** `tests/test_judgement.py` asserts wall-clock times against the
port's own delays. Under load:

- `test_a_gemini_failure_never_fails_or_delays_a_judgement_jev_answered`
  asserts `took < 0.3` against a 0.3 s Gemini timeout (failed with 0.369 s,
  2026-12-08, stopping task ba373e6e4817). Its `reasons.get(hung...) ==
  "timeout"` also assumes Jev beats the 0.3 s: if Jev is slower, Gemini's
  timeout is in the judgement's own attempts, not a shadow row
  (`core/judgement.py:359-361`).
- `test_both_legs_are_asked_at_once...` (line ~150) asserts `took < 0.5`
  against a 0.6 s Gemini delay; a Jev slower than 0.6 s makes Gemini ready,
  so the attempt is `answered`, not `shadowed`, and the test fails.

**Fix (tests only, no production change).**

1. `tests/judgement_upstream.py`: a `hold=<name>` query makes the fake
   upstream wait until the test calls `shared().release(name)` (an
   `asyncio.Event` per name on the upstream's loop, set with
   `call_soon_threadsafe`). The shadow test holds Gemini, judges, asserts
   the returned Gemini attempt is `shadowed` and no shadow row exists yet,
   then releases and drains: Jev's answer was not held for Gemini, with no
   clock at all.
2. The failure test: hung = Jev `a`, Gemini `delay=3` with a 0.3 s timeout.
   Assert the time from the first judge to the end of both drains is under
   the delayed leg's 3 s (never waited for it), and Gemini's reason is
   `timeout` whether it lands in the judgement's attempts or its shadow row
   (as the 500 case already allows).
3. Sweep the file for other tight wall-clock asserts; none else found.

**Out of scope.** `core/judgement.py`; retry, skip or xfail.

**Tests.** The two tests 10 times alone and under CPU load (several
`yes > /dev/null`); `tests/test_judgement.py` whole; the full suite `-n auto`.
Check the held test fails if `judge` awaited the held leg (temporarily
`await second` always).
