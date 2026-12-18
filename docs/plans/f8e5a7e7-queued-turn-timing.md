# Fresh-turn queue test: measure the schedule, not the wall clock

A bug fix (rule 9 says no plan file; this stage needs one, so it is one paragraph).

**Cause.** `tests/test_call.py::test_a_fresh_turn_keeps_what_is_still_queued_so_a_stop_reaches_it`
asserts that the fresh turn's chunk, streamed after 1.5 s of the first turn, returns
`ahead == 2.0 ± 0.1`. `valorStream` in `bridges/meet/page.js` returns `next - ctx.currentTime`,
so `ahead` is 2.0 minus whatever audio time passed across the four `page.evaluate` round trips.
Under `pytest -n auto` that was 112 ms, giving 1.888. The page behaved correctly: had the fresh
turn dropped the queue, `ahead` would be ~0.5. The fault is the test's dependence on wall time.

**Fix (test only, no production change).** Each stream call returns `[ahead, ctx.currentTime]`
read in the same callback chain, so the test computes where each chunk ends on the audio clock.
Assert the fresh turn's chunk ends 2.0 s (abs 0.02) after the first turn's first chunk starts,
i.e. it is queued after all 1.5 s, independent of how long the round trips took. The `stopped == 4`
and `played == 0.0` assertions stay.

**Tests.** The rewritten test passes alone and in the full suite under `-n auto`; a loop of 20
runs of it alone passes. Out of scope: any change to `page.js` or the Zoom page.
