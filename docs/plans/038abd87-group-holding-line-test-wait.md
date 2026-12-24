# Group holding-line test: release the mind once the holding line is asked for (task 038abd87)

A bug fix: one commit with its test; this file is removed in that commit.

## The red

`tests/test_call.py::test_in_a_group_a_late_unsure_or_failed_judgement_and_the_holding_line`
at feee5c1f4 under `-n auto`: `'Sent.'` came where `'Still on it.'` was expected.

## Cause (observed in the code)

`Call._ack_when_quiet` (`core/call.py`) starts the `HOLD_AFTER_S` wait at
`await t.ack.over`, which settles only after the acknowledgement's `meet.say`
effect has round-tripped the broker and played out. `ack_requests`' docstring
records that round trip at 1.5 s with the suite's workers on one Postgres.
The test's last step ("Valor, and the emails?") releases the mind at a fixed
`ACK_AFTER_S + 2 * HOLD_AFTER_S` = 1.6 s after the speaker's last sound: the
hold is due at 0.4 + round trip + 0.6, so any round trip over ~0.6 s lets the
answer commit first and the holding line is rightly skipped. The call's
behaviour is as documented; the test's fixed sleep is the defect.

## Fix

The test's last step stops using `heard_out`'s fixed wait: it sets the think
gate, says the line, waits (`until`) for the holding line's say to be
requested (`c.the.said_short["holds"]` reaching 1, or the hold reply's
`meet.say` request through the same wrapper `ack_requests` uses), then
releases the mind and settles. The order "Sure.", "Still on it.", "Sent." is
then fixed by the code (`_commit` waits for a playing short line), not by the
broker's speed. No production change; nothing else in the test moves.

## Out of scope

The other fixed waits in this test (their margins hold with no hold involved);
the broker's latency; `HOLD_AFTER_S`'s anchor.

## Tests

- The red test, run 30 times under `-n auto` alongside `tests/test_call.py`
  (`pytest -n auto tests/test_call.py --count` or a loop), green every time.
- The sibling holding-line tests (`test_an_answer_not_begun_well_after_...`,
  `test_no_holding_line_once_the_minds_round_has_failed`,
  `test_in_a_group_the_holding_line_follows_only_...`) still green.
- The full suite under `-n auto`, under 5 minutes.
