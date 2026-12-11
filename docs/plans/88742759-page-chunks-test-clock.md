# Page chunk test: measure the schedule, not the round trip (task 88742759)

**Red.** `tests/test_call.py::test_the_page_plays_chunks_back_to_back_and_a_stop_clears_them_saying_what_played`
at b5f3072d2: `aheads[1] - aheads[0]` was 0.168, expected 0.2 ± 0.03, under `-n auto`.

**Cause (observed in code).** `valorStream` in `bridges/meet/page.js` resolves with
`next - ctx.currentTime`, the seconds still queued. The test takes three of these
from three separate `page.evaluate` round trips and expects each to grow by the
chunk's 0.2 s. Between two round trips the audio clock runs on; under a loaded
parallel suite that was 32 ms, past the 30 ms tolerance. The page scheduled the
chunks back to back (each `at = max(currentTime, next)`); the test measured
wall-clock latency as if it were a gap.

**Fix.** Test only. Each streamed chunk is read with the clock in the same
evaluate: `valorStream(...).then(a => a + ctx.currentTime)`, which is the end of
the schedule (`next`). Consecutive ends then differ by exactly the chunk's
duration when the chunks are back to back, and by more only if the page left a
real gap, which is what the test is named for. Tolerance kept at 0.03.
No production change, no guard, no new check.

**Out of scope.** `page.js` behaviour; the other assertions (`played`, `fresh`),
which did not fail and read their values in one evaluate each.

**Tests that show it.** The fixed test passes alone and under
`uv run pytest -q -n auto -p no:cacheprovider` (full suite, under 5 minutes).
Breaking `page.js` so a chunk starts at `currentTime` instead of `next` (chunks
overlap) makes the fixed test fail, then is reverted; this shows the test still
catches what it claims.

Stakes: a test-only change, reversible, no live behaviour touched. Rule 9 bug fix:
no critique, no review.
