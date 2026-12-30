# Two call tests that fail under load (task d6f89ada)

A bug fix (hard rule 9): one commit with the fix and its tests. This file is
deleted in the build commit.

## Causes (from the failing runs' logs, task 990a9c6b8cb8)

1. **`test_a_view_asked_for_..._one_to_one[after valor asked]`** (base
   489c61831 15:53 UTC, head 82aa75289 16:58 UTC). A reply Live has finished
   generating waits for its `meet.say` to be released by the broker (a
   database round trip) before it plays. While it waits, `out` and `reply`
   are both `None` and no `Valor (spoke)` line exists yet. `_quiet_moment`
   (`core/call.py:2049`) reads that as quiet; `_answer_when_quiet` then sees
   Valor's last line as "Let me think that through properly." (no `?`) and
   gives the view as its own turn, on top of Valor's held question. The
   log shows it: the "Meanwhile ...?" turn completes and the view is "given
   at a pause" in the same second. The test's own wait (`out is None and
   reply is None`) holds in the same window. Under load the release is
   slower, so the window is wider. A real-call defect too: a worker's answer
   arriving while a reply is held is spoken over the question.
2. **`test_a_lane_that_fails_ends_the_call_saying_why`** (head eed0873cb,
   10:43 UTC). `_tick` is patched to raise, so the call ends at once. The
   test uses `in_call`, whose last wait (Live told who is here,
   `tests/test_call.py:392`) races that end; under load the call is gone
   first and `in_call` asserts. The test needs none of `in_call`'s waits.

## Fix

- `core/call.py` `_quiet_moment`: not quiet while any reply's say is not
  settled (`any(r.over is not None and not r.over.done() for r in
  self.replies.values())`). It covers a held and a playing reply; a failed or
  dropped say sets `over`, so a dead reply never blocks a quiet moment.
- `tests/test_call.py` lane test: build the call with `a_call_of` and
  `await asyncio.wait_for(the.run(), 15)`; assert the same reason and log.
- New test: the view case with the say's release slowed (wrap `Call._say`
  with a 0.5 s sleep before it): set the gate as soon as "Meanwhile ...?"
  is in `gemini.spoken`; the view stays in `say_next` and no `NOW_VIEW`
  turn is asked. Shown failing at the base before the fix, passing after.
  Also: with the slowed release and a plain pause (no question), the view
  is still given once the reply has played (the rule does not block).

## Out of scope

No retry, skip, rerun, xfail, longer timeout or new check. No other flake.

## Verification

- New test red at base, green after.
- `tests/test_call.py` 5 runs with `-n auto` beside 12 CPU burners.
- Full `uv run pytest -q -n auto` 3 runs, all green; time noted.
