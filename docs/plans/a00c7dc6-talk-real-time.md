# The test call's `talk` keeps real time

A bug fix (hard rule 9 wants no plan file; this stage needs one, so it is one page).

**Red.** `tests/test_call.py::test_what_the_chat_failed_said_aloud_stops_for_anyone`, "the call never settled", at fd2797fd4 under `-n auto`.

**Cause (observed).** The `talk` helper sends 50 ms of audio, then sleeps 50 ms. Under load each sleep overruns, so the audio it has sent falls behind real time. The mixer takes audio at real time (`Call.mix`, every `MIX_S`), finds Tom's buffer empty on some tick, and `_speakers` treats that tick as Tom being quiet, resetting `barge`. Tom's 0.6 s never adds up to `BARGE_S` (0.4 s), the 30 s join line is never cut, and the call never settles. Sleeping 80 ms instead of 50 ms fails the test every time. Task b7dbd809 found the same mechanism behind `test_the_person_answered_going_on_while_the_reply_is_held_drops_it` and predicted it for the other `talk` users.

**Fix.** Only `talk` in `tests/test_call.py` changes. It sends audio paced by the loop clock: on each wake it tops the speaker's buffer up to 0.1 s ahead of the time elapsed (well under `BACKLOG_S`, 1 s), counting in samples so exactly `seconds` of audio is sent, and returns at `start + seconds`, as now. `core/call.py` is untouched. Real Meet audio arrives in real time, so this is the test's simulation being wrong, not the call. No incident shows Meet frames gapping enough to reset a barge in a real call.

**Out of scope.** Making `_speakers` tolerate empty ticks (a production change with no real-call case). The other reds at fd2797fd4 (the acknowledgement timing tests) have their own tasks.

**Tests.**
- The red test passes, and so does the sibling `test_the_person_answered_going_on_while_the_reply_is_held_drops_it`, with the top-up loop's sleep raised to 80 ms to stand in for a starved loop (prototyped: 2 of 2 passed; the old helper failed at 80 ms).
- With `BARGE_S` set to 5 s, the red test fails, so it still checks the cut.
- All of `tests/test_call.py` under `-n auto` (prototyped: 188 passed in 30 s), then the full suite.

**Stakes.** Test-only and reversible; zero critique and zero review rounds.
