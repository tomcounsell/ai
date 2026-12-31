# A call from a project's DM

Tom, #valor-dev, 2026-12-31 02:41/02:43 UTC (thread 1798684913.155359):
"In a dm, valor couldn't start a call. But I told clients like Bryan and Eric
that they can ask valor to have a call." / "To the extent a DM chat is tied
to a project, users should be able to have a call same as if it was
requested in the respective projects Ops group channel."

## The real case (observed)

Tom's own Slack DM, listed by the valor spec, 2026-12-31 02:11 UTC (record
#301952, message 1798683089.498399): "Can you call me and we can talk through
all the items on my desk?" The chat session (task 1dc98b3987d1, turn
7bc439ad5ec6) declined: "My instructions say calls start only from a group
chat, never from a DM". Two things stopped it, both from Tom's 2026-10-27
scope ("anyone within the scope of a chat group (not DMs)"), which his
2026-12-31 words now replace:

1. `skills/sdlc/converse.md:342`: "A DM gets no call: say calls start from a
   group chat." and "In a group chat," opening **Calls** (:274).
2. `tools/meet.py:178`: `performers` offers `meet.join` only when
   `group_chat(brief.chat)`; a DM session is never offered it, so even a
   session ignoring the text could not request it.

Nothing in `core/call.py` refuses a DM: the call opens under the asking
chat's project, account and ceiling, posts its link to `asked_by` +
`reply_to` (a DM's thread on Slack, the asking message on Telegram), and
its `notes` report goes to the asking session as for any chat.

## Build

- `tools/meet.py`: offer `meet.join` to a chat session whose chat is a
  group chat (as today) or a DM that a project spec on this Mac takes, by
  its id or by a Slack `/*` catch: the existing rule `core.intake._taking`
  (with the Brief's `chat_kind`), not a new one. Email threads are not
  chats for this (they never had calls). Rename `group_chat` to what it now
  means; docstrings and module text say "a project's chat, group or DM".
- `skills/sdlc/converse.md` **Calls**: "In a group chat, when someone asks"
  becomes "In a project's chat, a group or a DM, when someone asks"; delete
  "A DM gets no call: say calls start from a group chat." Everything after
  (the line, `meet.join`, prep, link from the call, notes Doc) applies as is.
- Same-meaning text where the old scope is stated: `docs/bridges/meet.md`
  (table row :27, "a group chat session's" :34, intro :4),
  `docs/plans/meet.md:18`, `tools/README.md:17`, `core/call.py:4`.
- A DM no project lists: unchanged (it has no session, or, as the operator
  chat's fallback, is not taken by a spec, so `meet.join` stays unoffered).

Access: the call keeps the asking chat's role and ceiling (Tom, 2026-10-27:
"the comms channel route determines the access level"), so a client's DM
caught as teammate gives a teammate-scoped call, not the ops room's. Named
as a decision in the delivery.

## Out of scope

Invited calls (`routines/invites`, unchanged); email-thread calls; any new
check, gate or refusal (this removes a limit Tom asked to remove; no
governance added). No client names in the repo: tests use made-up teams and
ids.

## Tests

Rewrite `tests/test_meet.py::test_meet_join_is_offered_to_a_group_chats_session_and_never_a_dm`
as the new documented behaviour, with temp specs:
- a Slack DM a spec lists by id is offered `meet.join` (the real case's shape);
- a Slack DM taken by a spec's `<team>/*` catch (kind "dm") is offered it;
- a Telegram DM a spec lists is offered it;
- a DM no spec takes (another team, no catch) is not; nor an email thread,
  a session with no workspace, or a task that is no chat;
- group chats still are.
A join from a listed DM opens the call under that DM's project, account and
`asked_by` (the DM and its thread), so the link and notes reports reach the
DM's session (extend the existing `asking_session`/`join` helpers with a DM
chat). `test_call.py`'s converse-text test asserts the Calls section names
a DM and the "A DM gets no call" line is gone.

Full suite; merge; roll out via each Mac's update job (Captain after the
PsyOPTIMAL room test). Proof: a call asked in a listed DM on the Cowboy
(Tom's own DM, the real case), messaging no client as a test.
