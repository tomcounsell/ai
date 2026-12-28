# Steering test race (bug fix; this file is deleted in the build commit)

**Defect.** `tests/test_steering.py::test_a_steer_lands_after_the_current_step_once_per_agent_and_is_never_shown_again`
sends its "mid-turn" steer after a fixed `asyncio.sleep(1.3)`, assuming the
stand-in harness has finished step 0 (0.5 s sleep, then the hook run as two
`python -I` subprocesses, main and sub1) by then. Under full-suite `-n auto`
load the turn's spawn and step 0 can pass 1.3 s, so "and make it bigger"
reaches step 0 with "use the blue one" and `main[0]` / `sub[0]` assertions
fail. Observed 2026-12-28 13:46 UTC, task bd6f7c51ee43 head 17d4968eb,
test.decided row 267162. Production code is not at fault: the test's clock is.

**Fix (test only).**
1. Replace `await asyncio.sleep(1.3)` with a wait on the event itself: poll
   the stepper's log (`steps.jsonl`, ~20 ms interval) until step 0 is logged
   for both `main` and `sub1`, then send the mid steer. The later steps (5 x
   0.5 s) leave delivery its margin; if measurement under load shows it
   short, raise `steps`, never a sleep.
2. Same pattern in `test_stop_kills_the_turn_at_once_while_steers_are_flowing`:
   `sleep(1.5)` then asserts a steer was delivered. Wait instead until the log
   shows a hook run that gave something, then stop.
3. `test_a_turn_owed_no_steering_gets_no_inbox` sleeps 0.5 s but its
   assertions hold at any timing; leave it.
A small `async def logged(log, until)` helper in the test file serves 1 and 2.

**Out of scope.** `core/runs.py`, the hook, other test files. No retry,
skip, rerun, xfail, and no new check or gate (no governance).

**Tests that show it.** The steering file passes alone 10x; the target test
passes with load injected (e.g. `-n 8 --count`-style: run the file under
`pytest -n auto` beside a CPU burner, or a temporary slowed STEPPER start
showing the old test fails and the new one passes); the full suite
`uv run pytest -q -n auto` passes 3 consecutive runs. Report runs and times
in the build commit.
