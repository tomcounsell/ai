# The 1:1 acknowledgement test times the acknowledgement by its say, not by the round trip after it

**Defect.** `tests/test_call.py::test_with_one_person_every_turn_is_acknowledged_once_they_are_quiet_with_no_tool_called`
failed once under the parallel suite at main fd2797fd4: an acknowledgement's sound began 1.56 s after the
person's last sound, against a bound of `ACK_AFTER_S` (0.4) + 0.3. It passes alone.

**Cause (observed).** `_ack_when_quiet` (`core/call.py:1853`) fires on time. The sound starts only after the
acknowledgement's `meet.say` has gone through `_effect` (a new DB connection, `broker.request`, then
`broker.release`). Scratch instrumentation (not committed) logged two moments: when the acknowledgement fell
due, and when its say came back. Alone, the gap from the last sound to the acknowledgement falling due is
0.39–0.41 s, and the say adds 0.02–0.05 s. In a full `-n auto` suite, the same gap stays at 0.39–0.54 s. But
the say adds up to 1.49 s, because that run has every worker sharing one Postgres. The test puts the bound on
`Timed.began`, the first stream, so it is really bounding the broker's round trip under load, which is not
the rule being tested. The rule is "acknowledged `ACK_AFTER_S` after their last sound". In production, a
single call's say takes tens of milliseconds, so this is a test-timing defect.

**Fix (test only).** In that test, wrap `c.the._effect` after `in_call`, so it notes the loop's time whenever
a `meet.say` is asked for. Then put the existing bound (`ACK_AFTER_S - 0.1 <= t - heard <= ACK_AFTER_S + 0.3`)
on the acknowledgements' say requests: every other one, the first of each turn. `Timed.began` stays the
signal that the acknowledgement is playing before the gate opens. The test's `said_texts` order assertion
stays as it is. `core/call.py` is unchanged.

**Out of scope.**
- Requesting the say before the acknowledgement is due, or making `_effect` reuse a connection. Either one
  changes production for latency that only the loaded test suite shows.
- The other acknowledgement test, which failed once in the same reproduction run
  (`test_a_hello_said_while_the_acknowledgement_plays_drops_the_turn_and_the_next_is_acknowledged`). It has
  no recorded failure from main. If one comes, it is its own defect.

**Tests.**
1. Run the changed test alone 5 times; it passes every time.
2. With a scratch 1.2 s delay in `_effect` for `meet.say` (not committed), today's test fails as on main and
   the changed test passes.
3. With a scratch `ACK_AFTER_S` wait of 1.0 s inside `_ack_when_quiet` (not committed), the changed test
   fails, so the bound still catches a late acknowledgement.
4. Run `tests/test_call.py` whole, then the full suite with `-n auto`, and both are green.

No governance is added.
