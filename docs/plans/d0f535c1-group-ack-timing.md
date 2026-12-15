# Call tests time an acknowledgement by its say's request (bug fix, task d0f535c1)

**Red.** `tests/test_call.py::test_in_a_group_bala_judged_to_him_is_acknowledged_once_quiet_and_the_lines_about_him_are_not`
at main 4a63ae5bd, `-n auto`: the "Ok." began 1.078 s after Logan's last sound against a bound of
`ACK_AFTER_S + 0.4` = 0.8 s.

**Cause.** The test times the acknowledgement by when the page's stream began (`Timed.began`). That
sound follows the broker's round trip for the `meet.say` effect (`Call._effect`, core/call.py:2882),
which under the parallel suite on one Postgres took up to 1.5 s (main fd2797fd4); the test's `Judge` is
in memory, so the broker is the only database wait in that span. The 1:1 test
(`test_with_one_person_every_turn_is_acknowledged_once_they_are_quiet_with_no_tool_called`) was already
fixed for this cause by wrapping `c.the._effect` and timing the request. The call's rule (request the
clip `ACK_AFTER_S` after the last sound) is not in question; the measurement is.

The same clock carries an upper bound in five more tests, each red-prone the same way. Every clip they
time is a `Reply` with `ack=True` (`Call._short`, core/call.py:2190: "Ok.", "Sure.", "Hmm…"):

| Test | Line | Bound kept |
|---|---|---|
| opening hellos each get a sound | 5293 | `<= due + 0.1 + 0.15` |
| a line said while the acknowledgement plays | 5316 | `<= ACK_AFTER_S + 0.3` |
| in a group, a late, unsure or failed judgement | 5540/5560 | `ACK_AFTER_S + 0.4 <= late <= ACK_AFTER_S + 0.9` |
| another person's question while Valor answers | 5789/5797 | `ACK_AFTER_S - 0.15 <= clipped <= ACK_AFTER_S + 0.5` |
| a question whose mind looks up first | 5914 | `ACK_AFTER_S - 0.1 <= ... <= ACK_AFTER_S + 0.5` |

**Fix (tests only).** One module-level helper, `ack_requests(c) -> list[float]`, holding the 1:1 test's
closure: it wraps `c.the._effect` and appends the loop time of each `meet.say` whose reply is `ack`.
The 1:1 test uses it in place of its own closure. The Bala test asserts exactly one request and
`ACK_AFTER_S - 0.1 <= asked[0] - stopped <= ACK_AFTER_S + 0.3`. The five tests above read the matching
request in place of `page.began` and keep their bounds as written (the request precedes the sound, so
they only gain margin). `Timed` stays where a test needs the page's clock for waiting or a lower bound
(the 1:1 test's wait at 5186, the pause test at 5246); the waits at 5788 and 5904 move to the request
list where the page is no longer read. No production code moves.

**Out of scope.** `ACK_AFTER_S`, the broker's latency.

**Tests.** `uv run pytest -q -n auto tests/test_call.py` three times, green each; the full suite once,
under 5 minutes. All other assertions in the touched tests are unchanged. Plan file removed in the
fix commit.
