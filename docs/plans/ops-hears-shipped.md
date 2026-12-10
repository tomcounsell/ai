# The product room hears what shipped

Tom, #valor-dev, 2026-12-10 12:15 UTC: "Fix 2 yes". Case (task 4d917881cb75,
observed): a finished task reports only to the session that started it,
almost always the dev room's. Since 3 Dec, 35 of one client project's 37
merge reports and 37 of another's 45 reached dev rooms only; the backlog
Sheet kept showing shipped items as building or approved, and a DM session
answered a client from stale state on 10 Dec.

## What is built

One spec line and one extension of the existing report path. No new check,
gate or mechanism.

1. **Spec: `product_room`** (`core/workspace.py`). One chat, `"<channel>:<id>"`,
   normalised as `board` is: the room whose session keeps the project's
   Sheet. It may name another project's chat (a backend repo whose work is
   started from the main project's dev room names the main project's
   product room), so it is checked as a valid chat id, not as one of the
   spec's own chats. Absent: nothing changes for the project.
2. **`notices.request(..., shipped=True)`**, passed by `report()` (a merge
   that landed, a release's included) and by `owe()` for an end the working
   session decided with `Done:` (a delivery with nothing to merge). After
   the report is written as today, when it is not quiet, the reporter is no
   chat session, its project's spec names a `product_room`, and the session
   that heard it is not a session of that chat, the same text is requested
   again with `session=` that room's session (`intake.session_for` with no
   spec, so the spec listing the chat opens it) and `about_key`
   `ops:<key>`, so `events_one_report` and `_made` keep it once. The copy
   carries `child_id` (the ops session may then read and steer the task,
   which also fixes the "does not report to this chat" refusal from the
   case) and `ops: true`. A routine's task stays quiet there by the
   existing rule (its parent is not that session).
3. **`session._reporter`**: a row with `ops` reads "Task X, started in
   another room, shipped (report)" instead of "Your task X reports".
4. **Role text.** `skills/sdlc/roles/ops.md`: line "reports to its session,
   not to you" becomes "reports to its session, and its merge or delivery
   reaches you too"; a short **Shipped work** paragraph: on such a report,
   mark the Sheet row shipped with its review date (the `product-sheet`
   skill's review of what shipped), close the waits the delivery overtakes
   (`valor-record waits`, `act stop` on an overtaken question), and tell
   whoever asked, where they asked (here, or `act steer --in` their chat);
   post nothing in this room otherwise. `engineer.md`: one sentence that a
   merge or delivery here also reaches the product room, which keeps the
   Sheet. Docstrings of `Spec` and `core/notices.py` updated; any doc that
   lists spec fields.

## Out of scope

Failed or stopped ends (no delivery), questions, credentials: unchanged.
The nightly-summary cut (task 25cac1ba5672). The stale 25 Nov question on
the client project (its ops session closes it once it hears a release).
No new posting by the kernel; only the ops session's own turn speaks.

## Rollout

Merge; each Mac's own update job pulls it. Spec lines, after backing up
`~/Desktop/Valor/projects` (copy beside it, dated): `product_room` in each
spec with a product room keeping a Sheet (psyoptimal, mastery, mastery-be
naming mastery's room, cuttlefish, satsol, valor). Proof: the next real
merge on psyoptimal or mastery has a `child.reported` with `ops` on the
product room's session on the Captain, and that session's next turn read it.

## Tests (made-up names, a tmp projects dir)

- A task started under a dev-room session merges: one `report` on the dev
  session, one `ops` copy on the product room's session (opened if none),
  same text; a second `report()` call adds nothing.
- A task the product room's session started merges: one report, no copy.
- A project with no `product_room`: one report, as today.
- An end decided `Done:` reaches the product room; an end that stopped
  without merging does not.
- A routine's fix task under the dev room: its copy is quiet.
- `product_room` naming another project's chat loads; a malformed one is
  refused. `_reporter` renders the `ops` row.
