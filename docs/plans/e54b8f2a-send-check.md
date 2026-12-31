# The send check: quick feedback on a chat session's messages before they go

Task e54b8f2a5fbf. Old system read first: `docs/features/promise-gate.md` (tag `old-system`).

## Grant

Tom, #valor-dev, 2026-12-30 (relayed in message 1798627448.030989): "that hook on
message sends that essentially forces running of the content-editor skill and
additional checks is a critical element I want carefully restored. it should be a
separate SDLC from the rest of these. that hook is meant to give quick feedback if
necessary. a decision model (quick jev-style classifier) can be employed so that
short simple messages don't get slowed down by this bureaucracy". One instance,
**`send.check`**, in `core/guards.py`. Incident: 10 Nov, "I'll report back here when
it's through" with nothing behind it; stories 3, 5, 7, 8 of task 48937c932e05. Mission
items [1, 6]. Term **permanent**, Valor's pick: it protects the people who read a
false promise or claim. Switch-on, Tom's Desk, 2026-12-31: card recommending "Switch
on with the done field", Tom chose "Approve".

## As built

1. **Hook** `skills/valor/hooks/send_check.py`: Stop, over the turn's send effects
   (`bridge.FIELD_SENDS`); PreToolUse on `mcp__slack__post|send_attachment`. It runs only
   when `VALOR_SEND_CHECK` is `1`, which the kernel sets in a chat turn while
   `settings.send_check` is on (default on; `VALOR_SEND_CHECK=off` turns it off).
   It POSTs `record/sendcheck` and waits 12 s. On any error it prints nothing, and
   the message goes.
2. **`core/send_check.py`**, the gateway's verb, runs on the serve loop. It returns
   nothing while the check is off, and answers within `TOTAL_S` (10 s), shielded, so
   the row is still written. It reads only the session rows it uses. Per message:
   - one `send.sort` judgement (simple, promise);
   - not simple: it comes back unless the turn called `yudame:writing` (for an
     email, `yudame:email`);
   - a promise: it comes back unless a wake was written this turn, a task action
     was requested in the turn's effect files, or an open task was started,
     steered or answered this turn, or reported since the previous turn;
   - every send effect must set `claims_done_only_on_what_was_tried_since_the_last_change`
     true (`bridge.FIELDS`, named in each send's usage while the check is on).
     A Slack MCP post carries no field.
   One fixed line per problem, never a wording that passes. Two send-backs a turn,
   then `missed`. A failed sort, or one past 8 s, means `unjudged`, and the message
   goes. Each call writes a quiet `send.checked` row.
3. **Out of the prompt:** the editor-pass paragraph and "No promises about the
   future", from `persona/voice.md`, `skills/sdlc/converse.md` and
   `skills/sdlc/channel.md`.
4. `python -m core send-check report|replay`.

## Results (2026-12-30; private cases in the Valor folder)

170 recorded sends from the four Macs. Classifier: 5 of 5 empty promises caught, 13 of
47 good messages sent back. Its done judgement caught 6 of 7 untried claims but sent
back 11 of 13 good ones, so it was replaced by the field. With the chat model setting
the field: 3 of 7 untried caught, 2 of 13 good sent back; it caught stories 7, 8 and
the 10 Nov send. Delay on a simple message: p50 0.37 s, p95 0.68 s.

## Not in scope

Rewriting or holding text. Live call speech. Task turns, which never send. Posts made by
driving the browser. Codex and pi harnesses.

## Tests

`tests/test_send_check.py`, `tests/test_kernel.py` (the prompt lines are gone).
