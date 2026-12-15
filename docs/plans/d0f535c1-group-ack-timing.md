# Group acknowledgement test: time the "Ok." by its say's request (bug fix, task d0f535c1)

**Red.** `tests/test_call.py::test_in_a_group_bala_judged_to_him_is_acknowledged_once_quiet_and_the_lines_about_him_are_not`
at main 4a63ae5bd, `-n auto`: the "Ok." began 1.078 s after Logan's last sound against a bound of
`ACK_AFTER_S + 0.4` = 0.8 s.

**Cause.** The test times the acknowledgement by when the page's stream began (`Timed.began`). That
sound follows the broker's round trip for the `meet.say` effect, which under the parallel suite on one
Postgres took up to 1.5 s (main fd2797fd4). The 1:1 test,
`test_with_one_person_every_turn_is_acknowledged_once_they_are_quiet_with_no_tool_called`, was fixed
for the same cause by timing the say's request instead, by wrapping `c.the._effect`. The group test,
added later (0fed699c9), kept the old clock. The call's own rule (request the acknowledgement
`ACK_AFTER_S` after the last sound) is not in question; the measurement is.

**Fix.** In the group test, wrap `c.the._effect` as the 1:1 test does: note the loop time when a
`meet.say` for a reply marked `ack` is requested, and assert
`ACK_AFTER_S - 0.1 <= asked[0] - stopped <= ACK_AFTER_S + 0.3`, the 1:1 test's bound. Assert exactly
one acknowledgement was requested (the lines about him get none). Drop the `Timed` page if nothing
else uses `began` there. Test-only change; no production code moves.

**Out of scope.** `ACK_AFTER_S`, the broker's latency, other call tests.

**Tests.** The fixed test passes alone and under `uv run pytest -q -n auto tests/test_call.py`, run
three times; the full suite once under 5 minutes. Its other assertions (said texts, the judge's
lines and site, what came before) are unchanged. Plan file removed in the fix commit.
