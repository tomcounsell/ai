# Held-reply going-on test race (verify red at fd2797fd4)

`tests/test_call.py::test_the_person_answered_going_on_while_the_reply_is_held_drops_it`
failed under `-n auto`: "Monday." was said when it should have been dropped.

**Cause (test, not code).** The reply is held by `_quiet` until Tom has been
quiet `ACK_AFTER_S` (1.0 s here). Logan's going on must reach `BARGE_S`
(0.4 s) of *unbroken* sound before then, which drops the turn
(`_speakers`, core/call.py:1645). The test feeds Logan with `talk`: 50 ms
frames on a `sleep(0.05)` loop, while `quick` mixes every 20 ms. Each loop
wakes a little late, so the frames arrive slower than real time; under load a
mix tick finds Logan's buffer empty, he is not voiced in that tick, and
`self.barge` resets to 0. His 0.4 s never builds before Tom's 1 s quiet ends,
the turn commits and "Monday." plays. Reproduced: the same test with Logan's
frames sent every 70 ms instead of 50 fails 3 of 3; at head it passes 6 of 6
when unloaded. The reset on an unvoiced tick is the documented "unbroken
sound" rule (core/call.py:1310), so the code stays.

**Fix.** Feed Logan's going on as one 0.6 s chunk, already in his buffer,
as `test_a_reply_is_one_say_...` does: `c.the.hear(LOGAN, loud(0.6), 48_000)`,
then `await until(lambda: not len(c.the.buffers.get(LOGAN, ())))`. The mixer
takes it by the wall clock, so no tick finds it empty, and barge reaches 0.4 s
about 0.4 s after Tom stops, 0.6 s inside the hold. Only a loop stall over
0.6 s could still beat it. No change to `core/call.py` and no change to the
shared `talk` helper (other tests' timing rests on it). Adds no governance.

**Out of scope.** Treating "no audio arrived" as distinct from silence in
`_speakers` (no recorded live case); other tests' use of `talk`.

**Tests.** Red first: the jittered feed (frames every 70 ms) fails with the old
test; the chunked feed passes under the same added delay to the test's other
steps. Then `tests/test_call.py` alone, and the full suite with `-n auto`, the
test green in both.

Stakes: a test-only change, reversible. Critique rounds 0, review rounds 0.
