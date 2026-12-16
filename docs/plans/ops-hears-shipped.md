# The product room hears what shipped

Tom, #valor-dev, 2026-12-10 12:15 UTC: "Fix 2 yes". Case (task 4d917881cb75,
observed): a finished task reports only to the session that started it,
almost always the dev room's. Since 3 Dec, 35 of one client project's 37
merge reports and 37 of another's 45 reached dev rooms only; the backlog
Sheet kept showing shipped items as building or approved, and a DM session
answered a client from stale state on 10 Dec.

## What is built

One spec line and one extension of the existing report path (`notices.owe`).
No new check, gate or mechanism.

1. **Spec `product_room`** (`core/workspace.py`): one of the spec's own
   chats, normalised and refused like `board`: the room whose session keeps
   the Sheet. A project is covered by its own spec's `product_room`, else by
   the first spec listing it in `projects` that names one: the same lookup
   as `board.board_spec`, made generic over the field, so a sub-project's
   merges reach its parent's room with no line in the sub-project's spec. Absent:
   nothing changes.
2. **The copy, in `notices.owe`, outside the merge's transaction.**
   `report()` and `broker._outcome` stay as they are. `owe` today returns
   at once for a MERGED task; instead, for a MERGED task (each `report:`
   row it made) and an ENDED task whose end the working session decided
   with `Done:` (its `ended:` row), it requests the same text again with
   `session=` the product room's session and `about_key` `ops:<key>`, so
   `events_one_report` and `_made` keep it once. Skipped when the row was
   quiet, the reporter is a chat session, no `product_room` covers the
   project, or the session that heard the report is a session **of the
   product room's chat** (compared by chat, so a task an earlier, now
   ended session of that room started is not told twice). The copy carries
   `child_id` (so the task is in that session's `tasks.reporting`: it may
   read, steer and stop it) and `ops: true`; a routine's task stays quiet
   by the existing rule.
   **Locks.** `owe` runs from `serve`'s wake on its autocommit connection,
   one task at a time with its failure caught and retried next wake, as
   the chat session's `ended` report already does when it calls
   `intake.session_for` (which takes `chat:<id>` and may start a session).
   The merge's transaction never takes a chat lock, so the 12-10 lock cycle
   (ad5acbbd4) has no new edge, and a failed copy cannot roll back a merge.
   **Window.** Only a merge or end in the last day (its row's `at`, read
   from rows `owe` already has) is considered: it bounds the per-wake
   query to recent work and keeps the rollout from replaying every past
   merge into the rooms; the day before rollout is caught up.
3. **`session._reporter`**: an `ops` row reads "Task X, started in another
   room, shipped (report)", not "Your task X reports".
4. **Role text.** `ops.md`: "reports to its session, not to you" becomes
   "reports to its session; its merge or delivery reaches you too"; a short
   **Shipped work** paragraph: mark the Sheet row shipped with its review
   date (`product-sheet`'s review of what shipped), close the waits it
   overtakes (`valor-record waits`; `act stop` an overtaken question), and
   tell whoever asked where they asked (here, or `act steer --in` their
   chat); post nothing here otherwise. `engineer.md`: one sentence that a
   merge or delivery also reaches the product room. Docstrings and the
   spec-field docs updated.

**Releases.** There is no release effect: a deploy is heard when its task
merges (a release PR it lands) or ends decided `Done:`. One that is
stopped, or ends without a decision, is not, as no failed end is.

## Out of scope

Questions, credentials, failed ends; the summary cut (task 25cac1ba5672);
the stale 25 Nov question (its ops session closes it once it hears).

## Rollout

Merge; each Mac's update job pulls it. Back up `~/Desktop/Valor/projects`
(dated copy beside it), then set `product_room` in each client project's
private spec to the room whose session keeps its Sheet (one room per project;
a sub-project's items share its parent's Sheet, and an asker in another room
is told by `steer --in`).
**Valor left out on purpose:** it merges many times a day, each a
#valor-product turn, and Tom's question was the client Sheets; one line adds
it later. No post anywhere as a test; one client's room is in the client's own Slack.
Proof from the Captain's ledger only: the next client merge
has its `ops:` row on the product room's session, and a later turn of that
session collected it.

## Tests (made-up names, a tmp projects dir)

- Through the real `broker._outcome` then `notices.owe`: a dev-room task's
  merge gives one report on the dev session and one copy on the product
  room's, same text, with the room's session already open and with none
  open (one is opened); owe again adds nothing; the task is then in the
  room session's `tasks.reporting`.
- A task the room's session started: no copy; one an earlier, ended
  session of the room started: no copy.
- No `product_room`: as today. A sub-project listed in `projects` is
  covered. A `product_room` not among the chats is refused.
- `Done:` end copied; a stopped or failed end not; a merge older than the
  window not; a routine's task copied quiet. `_reporter` renders `ops`.
