# The reply-written-first test, given room under load

**Red.** `tests/test_call.py::test_with_one_person_a_reply_written_before_the_acknowledgement_is_due_gets_none`
failed at fd2797fd4 in the parallel suite: "Ok." was said before "Yes.". Alone it passes (3 of 3).

**Cause.** `_ack_when_quiet` (`core/call.py`) says the acknowledgement `ACK_AFTER_S` after the
person's last sound unless the reply's first sentence is written by then (`_short` checks
`t.reply.text`). The `acks` fixture sets `ACK_AFTER_S` to 0.4 s. In that 0.4 s the test's turn must
end (`says` waits for the mixer to drain, then pushes the transcript end), the turn must open its
model call (`_open`, a database write) and the fake mind must write "Yes.". Under `-n auto` with
every worker on Postgres, that path ran past 0.4 s, so the call was right to say "Ok.": the reply
was not yet written. The code behaves as documented; the test's margin is too tight.

**Fix.** The test sets `ACK_AFTER_S` to 1.5 s (`monkeypatch`), as the group test's "answered before
it is due" step already does (`tests/test_call.py`, `ACK_AFTER_S`, 1.5). Its wait stays
`call.ACK_AFTER_S + 0.3`, read after the patch, so the voice is still released past when the
acknowledgement was due and the case still shows that a written reply gets none. Cost: about 2.2 s
more test time.

**Not in scope.** No change to `core/call.py`, the acknowledgement timing in calls, or other tests.
No guard or check is added.

**Tests.**
- The fixed test passes alone and in the full suite with the routine's command
  (`uv run pytest -q -n auto -p no:cacheprovider`).
- It still catches the defect it names: with `_short`'s `t.reply.text` condition removed locally,
  the test fails with "Ok." first (checked, then reverted).
- The other acknowledgement tests (`-k "acknowledg or ack"` in `tests/test_call.py`) pass.
