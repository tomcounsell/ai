# Ops is the default role for DMs and chat groups

Tom, #valor-dev, 2026-12-03 16:06 UTC: "This ops role should be considered
the default for all DMs and chat groups. The teammate role is now very rare
(Agent Builders Chat group is the only one that comes to mind)". 16:07 UTC:
"we can expect anyone to create a new Slack channel and add Valor and
immediately get to work on a new project or initiative in the company".
16:10 UTC: "Waiting to be mentioned is now fully a judgement call. When not
mentioned, lean towards not getting involved unless your preventing
mistakes, or the task is clearly something you can offer to take off
someone's hands because you've already demonstrated in the past you can do
it end to end." Follows P-054 (`docs/plans/2ec5bd16-ops-role.md`).

## What is built

1. **The default role is ops.** `intake.role` returns `ops` for a chat a
   spec takes (by id or by a workspace catch) whose spec sets no
   `chat_roles` entry. Unchanged: Tom's own chats (still no role: his room
   line and the persona carry them), and email (its project's
   `chat_roles.email`, else none).
2. **A channel catch for a Slack workspace.** A new `chats` entry form,
   `slack:<team>/#*`, takes every channel (public or private) of that
   workspace that Valor is in and no spec lists by id. It has its own
   `rooms`, `chat_roles` and `mentions` entries, as `/*` does. `/*` stays
   DMs and group DMs only, so the Yudame workspace's catch does not start
   taking its channels.
   - **The kind travels with the chat.** The Slack bridge already knows it:
     `channel_type` on an event, and `is_im`/`is_mpim` in
     `conversations.list`. `intake.owns(..., catchable=)` becomes
     `kind=` ("dm" for im/mpim, "channel" for channel/group). Slack's
     inbound `chat_kind` is `"channel"` for a channel event and for a caught
     channel in gap fill. `team_spec` accepts it. `Spec.takes` and
     `_taking` take the kind. `_mentions_only` reads it from the message.
     The session's Brief `chat` keeps it, so `room` and `role` at dispatch
     pick `/#*` over `/*`. An old session's chat has no kind and resolves
     as today.
   - **Gap fill.** For a team with a `/#*` here, `conversations.list` also
     lists `public_channel,private_channel`. A caught channel starts from
     its own catch mark (`<team>/#*` in seen, set to now on the first round),
     so no channel's backlog is ingested.
   - `channels.py`'s Slack chat pattern accepts `/#*`. `owned()` and
     `catching()` treat it like `/*` (never read as a chat id).
3. **Wording.** `teammate.md` opens as the rare exception: a public or
   outside group Tom names. Team chats and DMs are ops rooms. Its "How you
   sound here" moves to its one home in `persona/voice.md`'s chat bullet,
   which applies it in a team chat or someone's DM, whatever the role. That
   keeps Tom's 2026-11-17 voice rule on the rooms it was made for once they
   are ops. `persona/delivery.md`'s lower bar for a made thing applies in the
   same rooms (a team chat, someone's DM, or a task started from one), and
   `converse.md:28` follows it. Engineer rooms, ops rooms that are not team
   chats or DMs, and Tom's own rooms keep the ordinary document. Mirrored
   in `docs/persona.md`, `ONTOLOGIES.md` (Role), `projects/README.md` (the
   `chat_roles`, `mentions` and `projects` lines, plus `/#*`),
   `projects/example.toml` (DMs and the team chat on ops, a `/#*` example),
   `docs/bridges/slack.md` (`/#*`, the kind) and `docs/bridges/telegram.md`.
4. **Specs (private iCloud folder, no repo change), after every Mac runs the
   merge.** These entries move from teammate to ops (DMs and chat groups):
   - gato-os: one Telegram DM
   - mastery: one Telegram team group, three Slack team channels, and the
     Slack `/*`
   - psyoptimal: two team groups and two DMs
   - satsol: one team group and one DM
   - solace: the Slack `/*`
   - valor: the outside build-comp group, one DM, and Slack #general
   - yudame: the Telegram team group and the Slack `/*`

   `mentions` entries stay; what an untagged message there gets is item 5. Mastery and Solace each gain a `/#*`: ops,
   mentions-only, and a room line. The line says this is a channel someone
   in the client's team made and added Valor to, for a new project or
   initiative; its name, topic and first messages say what it is for; and
   engineering goes to the project's Eng chat. The moved rooms' lines are
   read, and any that call the room Q&A or teammate are fixed.

   **Stays teammate:** the agent-builders group, and the email lanes
   (`chat_roles.email`), which are email, not DMs or chat groups.

5. **The untagged-message judgement (one mechanism: `ADDRESSED` in
   `core/judgement_tasks.py`, consumed by `intake.address`).** Its rule
   becomes: not named, stay out by default. `aside` is replaced by two
   labels, each steering the session marked not addressed, with its reason:
   - `mistake`: a step about to go wrong, or a wrong claim, that one short
     line would prevent;
   - `offer`: a task like one Valor has already done end to end for this
     project, which he can offer to take off someone's hands in one line.

   **How the check knows "done before":** a new input, `done_before`. It
   lists the instruction lines of the project's tasks that ended merged or
   delivered, newest first, about 20. The message must match one of them in
   kind.

   `engaged`, `react` and `none` stay. The question text drops "a
   teammate", so it is role-neutral. Old rows marked `aside` still render.
   `converse.md`'s "Untagged messages", the `ADDRESSED` comment and
   `projects/README.md`'s `mentions` line say the new rule, each in one
   place.

## Not here

No new check, gate or guard. Governance: none is added, so no grant is
needed. No greeting when Valor is added to a channel; the first message
starts the session. Tom's own chats get no role. Engineer and
customer-service rooms are unchanged. Nothing is posted in any client room.
No client name, chat id or workspace id goes in the repo.

## Tests

- `role`: a listed DM and a listed group with no `chat_roles` give `ops`;
  `/*` and `/#*` with none give `ops`; an explicit `teammate` stays; Tom's
  own chat gives None; email is unchanged.
- `owns` and `takes`: `/#*` takes a channel (kind "channel") and not a DM;
  `/*` takes a DM or group DM and not a channel; an id any spec lists wins
  over both, on this Mac or another.
- Intake: in a `/#*` channel on mentions, an untagged message is heard and
  goes to the addressed judgement, and a mention wakes the session. A DM caught by `/*` in the same
  workspace wakes on every message. The session's room and role come from
  `/#*`, and the DM's from `/*`.
- Slack bridge: a channel event in a workspace with `/#*` is received; with
  only `/*`, it is acked and dropped. Gap fill lists channels only for
  `/#*` teams and starts from that catch mark. The emulator style of
  `tests/test_workspace_dms.py` is extended.
- Addressed: `mistake` and `offer` steer marked with their reason, with no
  eyes. `done_before` lists only the project's merged or delivered tasks,
  not another project's and not open or stopped ones. An old `aside` row
  renders. A live replay (made-up cases, as `test_live_call_addressed.py`
  does) covers three cases each: a mistake about to be made, a task Valor
  has done before, and ordinary talk between people, which must come back
  `none` or `react`. The private 2026-11-17 cases are re-run as evidence.
- Wording: teammate.md reads as the rare exception. The chat voice and the
  made-thing bar sit in the persona for team chats and DMs. The role set is
  unchanged. `test_kernel.py`'s teammate-voice test moves with the text.
- The full suite stays under 5 minutes.

## Rollout and acceptance

1. Merge, then trigger each Mac's own update job (Cowboy, Bald, Captain,
   Pirate; not `core update` over ssh). Confirm each is at the merge.
2. Before the spec edit, list the unlisted channels Valor is in, in each
   client workspace (read-only `conversations.list`). Those start being
   caught, from now; the report names how many.
3. Edit the specs. On each Mac, run `intake.role`, `intake.room` and
   `tasks.role_text` for every `chats` entry; none may raise. Restart the
   Slack bridge where the update skill says a spec change needs it.
4. Proof:
   - Create a test channel in the Yudame workspace and add a temporary
     Yudame `/#*`, mentions-only.
   - Show from the bridge log that its events arrive and are taken, and
     that the real Mastery and Solace channels answer `owns(kind="channel")`
     as true.
   - Then remove the temporary entry and archive the test channel. Valor's
     own posts are dropped, so a reply to another person's message is not
     shown end to end; the report says so.
5. Report in two plain lines: which rooms moved, and which stayed teammate.
   Add what a new client channel gets on its first message: a session under
   that workspace's project, as ops, woken when someone names Valor or
   replies to him; an untagged message gets him only when it is meant for him,
   would prevent a mistake, or is a task he has done before and can offer to
   take on.
