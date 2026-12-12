# The opening-hellos test's scale leaves room for a loaded suite (task 82ac2667)

A bug fix in a test: one commit with its evidence. No production code changes.

## Cause

`tests/test_call.py::test_the_opening_hellos_each_get_a_sound_within_the_quiet_rule_and_the_last_is_answered`
replays call e83c4ef76ce2's gaps (`OPENING_GAPS`) at `SCALE = 0.25`. The second gap, 2.45 s, sits only
0.45 s past `ACK_AFTER_S` (2.0 s). Scaled, that is 0.11 s. `_ack_when_quiet` (core/call.py:2138) has
to wake and say its clip in that window, before Tom's next line sets `last_voice`. In a loaded
`-n auto` run the loop is late by more than that, so `_short` sees him speaking and says nothing.
"Sure." goes missing and the count is 5, not 6. The test already grants 0.15 s for load on timing:
it skips the timing check for this gap (`gap * SCALE > due + 0.15` is false). But it still counts
the gap's clip.

Observed 2026-12-13, at fd9b84955 on this Mac:
- Alone: 4 passes in 4.
- Under 10 `yes` CPU hogs: 2 failures in 5, with exactly the failure from the verify run.
- With `SCALE = 0.5` under the same load: 8 passes in 8 (margin 0.225 s).

The code is right: each gap longer than `ACK_AFTER_S` is acknowledged. The test's scale squeezed the
recorded margin below what a loaded loop guarantees.

## Change

- `SCALE = 0.25` becomes `SCALE = 0.5` (used only by this test). A comment on it says that the
  smallest recorded margin (0.45 s) times the scale must stay above the suite's 0.15 s load allowance.
- No other edits. The timing check still exempts the 1.48 s gap, and that gap still gets no clip.

Out of scope: production code in `core/call.py`, other call tests' timings.

Cost: this test goes from about 10 s to about 19 s on one xdist worker. The suite stays well under
5 minutes.

## Tests

- The test itself, 8 runs in a row under 10 CPU hogs: all pass.
- The test alone: passes.
- The full suite with `uv run pytest -q -n auto -p no:cacheprovider`: green apart from failures shown
  to be pre-existing on fd9b84955.

The plan file is removed once the fix lands, as with task 88742759.
