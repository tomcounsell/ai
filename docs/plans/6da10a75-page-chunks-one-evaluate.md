# The page-chunks test queues its three chunks in one evaluate (task 6da10a75)

**Red.** `tests/test_call.py::test_the_page_plays_chunks_back_to_back_and_a_stop_clears_them_saying_what_played`
at 1420a70cb: `ends[n+1] - ends[n]` was 0.83 s where 0.2 ± 0.03 was expected (observed, verify run, 2026-12-30).

**Cause.** The test sends each 0.2 s chunk in its own `page.evaluate`. Under `-n auto` a
Playwright round trip took about 0.6 s, longer than the queued 0.2 s, so the queue was
empty when the next chunk arrived. `valorStream` then rightly starts it at `currentTime`
(it cannot play audio before it has it). The gap is the test's round trip, not the page.
f97138c80 already moved the clock read into each evaluate. That removed the round trip
from the reading, but a round trip longer than a chunk still drains the queue.
`page.js` is correct. In a call, Gemini sends chunks faster than real time.

**Fix (test only).** One `page.evaluate` awaits `valorStream` three times in turn and
returns each chunk's end (`remaining + currentTime`). No round trip falls between the
chunks, so they can only be back to back if the page queues them that way. The asserts
stay the same. The stop and fresh-turn steps are unchanged.

**Out of scope.** `page.js`, the other page tests, and the `played <= 0.5` bound (not observed red).

**Tests.** The changed test passes alone, then 20 times under `-n 8` beside the suite's
other Chrome tests, and the full suite stays green. As a check that it still tests
something, I temporarily make `valorStream` ignore `next` (start at `currentTime`). The
test must then fail, and the change is reverted.

**Loops.** Critique 0, review 0: a one-test, reversible change. Hard rule 9: a bug fix is a commit.
