# Zoom voice test: the fresh-turn stop count stops depending on wall time

**Cause.** The test's second half queues three 0.2 s chunks (fresh, more, fresh) in three
separate `page.evaluate` round trips, then expects `stop()` to stop all three. On the third
(fresh) call, `stream` in `bridges/zoom/page.js` drops sources that have already finished on the
audio clock, which is correct: a finished chunk needs no stop. After the earlier `stop()`,
`next` is 0, so the first chunk ends 0.2 s after it was queued. Under `-n auto` the two round
trips took longer than that, the first chunk had ended and been dropped, and `stopped` read
2, not 3. The page is right; the test measured how fast the browser answered.

**Fix (test only).** Queue the three chunks in one `page.evaluate`, awaiting each `stream` in
turn, so no browser round trip falls between them and all three are still queued when the third
call runs. `assert stopped == 3` stays. The regression it guards (call 5acb588089e0: a fresh
turn forgetting what is still queued) still fails it: a fresh turn that cleared `sources` would
stop 1.

**Out of scope.** `bridges/zoom/page.js` and the Meet page are unchanged. The Meet queue
test's `stopped == 4` (debt named by task f8e5a7e7) uses 0.5 s chunks and is not red; untouched.

**Tests.** The target test 8 times alone and 3 times under `-n auto` with the full suite.
A mutation check: with `sources = []` on a fresh turn in a scratch copy of the page, the test
fails (stopped 1). The full suite with the failing command stays green.

**Stakes.** A test-only change to one flaky assertion; nothing ships to a call.
Critique 0, review 0. No governance. As a bug fix keeps no plan file (rule 9), this file is
deleted in the fix commit.
