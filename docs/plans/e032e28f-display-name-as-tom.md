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
Every place that writes a non-operator's name as `by` or as the pair's
`by` uses it: `core/intake.py` 853, 976, 1077, `_unread`'s "Tom's message"
at 733, and the hand-on's `by` in `tools/chat_tasks.py` 334 (which becomes
`handed_on.by`, then `provenance.by` at intake 972). So only
`_from_operator` ever yields `"tom"`/`"Tom"`. Readers stay as they
are: the token now means what they assume. Nothing is refused or gated;
the message is still heard and steers as before, under an honest label.

`limit._internal` looks the sender up by display name in
`memory.people`, which marks the operator internal by name, so a
non-operator calling themselves "Tom Counsell" gets the internal notice.
Whether a sender is Tom is already decided by the verified `provenance.by`
(limit.py 112); `_internal` stops counting the operator's own dossier
(name or alias), and still counts the rest of Tom's team as before.

An unverified email from Tom's own address is a non-operator by design
("an email names its sender, never Tom"); its label becomes
`Tom (email:<address>)`, and the two tests asserting `"Tom"` move.

## Out of scope

- History quoting (`intake.py` 1160, 1181, 1481) prints `sender_name: text`
  for everyone, operator included; it makes no Tom claim. Named in the
  delivery, not changed.
- Display names such as "Tom Counsell" from a non-operator: shown under
  "Written to you while you worked" with the name; after the `_internal`
  change no reader treats them as Tom.
- Other team members are still recognised by display name in `_internal`
  (a stranger named like a teammate gets the internal wording of the
  limit notice). Same shape, lower stakes (wording only); named in the
  delivery for its own finding, not changed here.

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
4. Hand-on: a non-operator named `tom` handed on to another chat gives
   `handed_on.by` qualified, `provenance.by` qualified, and the "Written to
   you while you worked:" heading (`tests/test_handon.py`).
5. `limit.py`, with the real `memory.people` lookup (memory on, the test
   database's facts, as `tests/test_facts.py` sets up people; not the
   monkeypatched `people` in `tests/test_usage_limit.py`): an unanswered message from a non-operator named `tom`, and
   one named as the operator's persona name, get the external notice in the
   task's zone; a teammate marked internal still gets the internal one.
6. The email tests asserting `"Tom"` for an unverified email move to the
   qualified label.

Suites: the touched test files, then the full suite (under 5 minutes).

## Landing

A bug fix (CLAUDE.md rule 9), as past fixes landed (e.g. cad610055): the
build lands one commit, the fix with its tests, and removes this plan
file in that commit; the kernel merges it to `main`.

## Governance

Adds no check, gate, refusal or approval step: it changes a recorded label.
