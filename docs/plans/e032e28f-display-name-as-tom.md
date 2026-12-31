# A sender's display name never reads as Tom

Finding `security:tomcounsell/ai:code:display-name-as-tom:core/intake.py`.

## Problem

Intake records who wrote a message as `"tom"` for the verified operator
(`_from_operator`) and as the sender's display name for anyone else
(`core/intake.py` 853, 976; the answer pair's `"Tom"` at 1077). The two
share one namespace, and readers decide "this is Tom" by the string:

- `session._steering` prints "Tom wrote while you worked:" when every
  steer's `provenance.by` is `"tom"`, so a non-operator whose Slack or
  Telegram name is `tom` is shown to the session as Tom.
- `limit.py` sends the usage-limit notice in Tom's zone and internal
  wording when `provenance.by == "tom"`.
- `tools/chat_tasks._by` maps an answer pair's `by == "Tom"` to `"tom"`,
  so an answer relayed from a non-operator named `Tom` is recorded as Tom's
  answer (`task.answer`, `task.steer`).

## Fix (the cause: a name standing in for an identity)

One helper in `core/intake.py`, `_named(p)`, gives a non-operator's
recorded name: `sender_name or sender_id`, and when that name reads as Tom
(casefold `"tom"`) it carries the sender's channel id, `tom (slack:U9)`.
Every place intake writes a non-operator's name as `by` or as the pair's
`by` uses it (853, 976, 1077, and `_unread`'s "Tom's message" at 733), so
only `_from_operator` ever yields `"tom"`/`"Tom"`. Readers stay as they
are: the token now means what they assume. Nothing is refused or gated;
the message is still heard and steers as before, under an honest label.

An unverified email from Tom's own address is a non-operator by design
("an email names its sender, never Tom"); its label becomes
`Tom (email:<address>)`, and the two tests asserting `"Tom"` move.

## Out of scope

- History quoting (`intake.py` 1160, 1181, 1481) prints `sender_name: text`
  for everyone, operator included; it makes no Tom claim. Named in the
  delivery, not changed.
- Display names such as "Tom Counsell" from a non-operator: not the
  operator token, shown under "Written to you while you worked" with the
  name; no reader treats them as Tom.

## Tests

In `tests/test_kernel.py` / `tests/test_handon.py` style, made-up ids:

1. A non-operator Slack sender named `tom` steers a session: its
   `provenance.by` is `tom (slack:<id>)`, `_steering` heads "Written to you
   while you worked:", and the verified operator in the same room still
   records `"tom"`.
2. Case variants `Tom`, `TOM` are qualified the same way; a non-operator
   named `Kim` keeps `Kim` unchanged.
3. A non-operator named `Tom` answering a post: the pair's `by` is
   qualified and `chat_tasks._by` records it as that, not `"tom"`; the
   operator's pair still records `"tom"`.
4. `limit.py`: an unanswered message from a non-operator named `tom` gets
   the external notice in the task's zone.
5. The email tests asserting `"Tom"` for an unverified email move to the
   qualified label.

Suites: the touched test files, then the full suite (under 5 minutes).

## Governance

Adds no check, gate, refusal or approval step: it changes a recorded label.
