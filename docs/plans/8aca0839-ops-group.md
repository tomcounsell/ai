# A Telegram ops group for an internal project, not mentions-only

Tom (#valor-dev, 2027-01-02 02:36 UTC): a new Telegram group is to be added
as an ops room in an internal project's spec. It follows
`470c09e2-team-group.md` in shape, with the ops role. Ids and room text stay
in the private spec, not here.

Observed on the Cowboy (2027-01-02): `valor-telegram chats` lists the group
(a basic group, last active 02:35 UTC); `valor-telegram members` shows only
Tom and Valor; its one message is Tom's greeting. So, by the task's own rule,
it is **not** in `mentions`: Valor answers every message there, as in the
project's Slack ops room, which is also Tom's working room.

## What is built

1. **Backup** the spec to `~/Desktop/Valor/projects/backups/` with a dated
   name before editing.
2. **Config only, in the private folder.** `telegram:-<id>` appended to
   `chats`; `chat_roles` = `"ops"`; a dated comment quoting Tom's words; a
   `rooms` line in the pattern of the Slack ops room: the Telegram ops room
   with Tom for running the project, pointing to the Slack ops room's full
   text for the method, database and limits (same rules apply), and to
   #valor-dev for anything built in Valor. Nothing else in the file changes;
   `diff` against the backup shows only additions.
3. **No code change.** Basic-group ids, the ops role and non-mentions
   Telegram chats already work (psyoptimal's product group, satsol's ops
   group).
4. **Taking effect, on the Mac the spec names (the Bald).** Confirm iCloud
   synced the file there; the spec is re-read on every lookup, so no restart
   is expected. If the Bald's Telegram bridge does not own the chat, restart
   the bridge, then the kernel.
5. **Proof, read-only, on the Bald.** `Spec` lookup and `intake.owns` there
   show the chat as a legacy chat with role `ops`; ledger rows if any.

## Out of scope

Posting in the group; messaging anyone; any other chat's lines; any code,
check or guard; client details in this repository.

## Tests

None added unless a defect turns up (then a fix with a test on a made-up id).
Boundary checks: `Spec.load` shows the id in `chats`, absent from `mentions`,
role `ops`, machine the Bald; no other spec claims the id; the Slack ops
room's entries are unchanged; ownership is shown on the Bald, and is false on
the Cowboy.
