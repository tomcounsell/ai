# Ops is the default role; every Slack channel Valor is in is taken up

Tom, #valor-dev, 2026-12-03, as written:
- 16:06 "This ops role should be considered the default for all DMs and chat
  groups. The teammate role is now very rare (Agent Builders Chat group is
  the only one that comes to mind)"
- 16:07 "we can expect anyone to create a new Slack channel and add Valor and
  immediately get to work on a new project or initiative in the company"
- 16:10 "Waiting to be mentioned is now fully a judgement call. When not
  mentioned, lean towards not getting involved unless your preventing
  mistakes, or the task is clearly something you can offer to take off
  someone's hands because you've already demonstrated in the past you can
  do it end to end."
- 16:11 "Regarding slack channels, No more restricting to a defined list. Any
  you are suddenly a member in is allowed."
- 16:13 "Telegram and iMessage are not so safe and still require explicit
  whitelisting in order to even read"

Follows P-054 (`docs/plans/2ec5bd16-ops-role.md`).

## What is built

1. **Ops is the default role.** `intake.role` goes in this order:
   - the chat's `chat_roles` entry (an empty entry means no role);
   - none for Tom's own chats;
   - for email, `chat_roles.email`;
   - `ops` for any chat a spec takes.
2. **Every Slack channel Valor is a member of is taken.**
   - **The new entry.** `slack:<team>/#*` takes unlisted channels, with its
     own `rooms`, `chat_roles` and `mentions`. `/*` stays DMs and group DMs.
   - **How it works.** The bridge's kind ("dm", "group", "channel") replaces
     `owns(catchable=)`. It is recorded as `chat_kind` and kept in a
     session's `Brief.chat`. `room` and `role` pick the right catch from it.
     A hand-on into a caught channel arrives as one.
   - **Gap fill** lists the member channels and starts each from the `/#*`
     mark, so no backlog is ingested.
   - **Which project.** In a client's own workspace, a new channel belongs to
     that client's project (its spec carries the `/#*`). The shared Yudame
     workspace's `/#*` goes in a private `new-channels.toml`, on the main Mac,
     with no repo. That room's line and `ops.md` tell the session what to do:
     - when the channel's name or purpose names a project, start a task that
       adds the channel's id to that spec, then hand the message on;
     - otherwise, ask in the channel which project it is for.

     I chose this over slug matching in code, which would cost a Slack read
     on every unlisted event.
   - **Telegram and iMessage are unchanged:** only listed chats are read.
3. **The untagged-message judgement** stays one mechanism (`ADDRESSED`,
   `intake.address`).
   - **The rule:** not named, Valor stays out.
   - **`aside` becomes `mistake` and `offer`.** Each steers the session
     marked "not addressed", with the reason.
   - **Done before.** `offer` reads a new input, `done_before`: the project's
     delivered, unstopped tasks, newest 20.
4. **Wording.**
   - `teammate.md` reads as the rare exception.
   - Its chat voice moves to `persona/voice.md`, for any team chat or DM
     whatever the role. `delivery.md`'s lower bar for a made thing follows
     it.
   - `ops.md` gains "In a team chat or a DM".
   - The docs follow: `converse.md`, `ONTOLOGIES.md`, `projects/README.md`,
     `example.toml`, `docs/persona.md`, `slack.md`, `telegram.md`,
     `data.md` and the product-sheet skill.
5. **Specs (private, after every Mac runs the merge).**
   - **Move to ops (18 entries):**
     - client projects: 4 Telegram team groups, 3 client-Slack channels,
       4 Telegram DMs and 2 client-Slack `/*`;
     - valor: the build-comp group, one DM and #general;
     - yudame: its Telegram group and Slack `/*`.
   - **Stay teammate:** the agent-builders group, and three projects'
     `chat_roles.email` (email, not a chat; named in the report).
   - **Tom's own chats:** his Telegram DM, Slack DM and iMessage stay with no
     role. The status group gets `""`, because it is not the main Mac
     kernel's operator chat.
   - **New entries:** both client workspaces and `new-channels` gain `/#*`,
     on ops and mentions-only.
   - **The full list** of rooms before and after goes in
     `~/Desktop/Valor/projects/roles-2026-12-03.md` and the report.

## Not here

No new check, gate or guard. Governance: none is added, so no grant is
needed. The change removes the drop of unlisted Slack channels. No greeting
when Valor is added. Telegram and iMessage are not widened. Engineer and
customer-service rooms are unchanged. Nothing is posted in any room. No
client name or id goes in the repo.

## Tests

- **Role and catches:**
  - `role` with no entry, `""`, an explicit role, Tom's own chat and email;
  - `takes` and `owns` by kind, a listed id winning anywhere, and Telegram
    and iMessage unlisted chats not owned.
- **The new channel and intake:**
  - its first message opens a `/#*` session (ops), keeping the kind;
  - an untagged message is heard and asked, and a mention wakes it;
  - a report later finds the same entry, and a hand-on arrives as a
    channel.
- **Slack bridge:**
  - live events are received by kind, and dropped without `/#*`;
  - gap fill lists member channels from the `/#*` mark.
- **Addressed:**
  - `mistake` and `offer` steer with why, and an old `aside` row renders;
  - `done_before` holds only this project's delivered tasks.
  - A live replay (`VALOR_LIVE=1`) runs 3 made-up cases of each kind. The
    private cases of 2026-11-17 are re-run as evidence.
- **Wording:** the voice is in the persona once, and teammate reads as the
  exception.
- **Suite time:** the full suite stays under 5 minutes.

## Rollout and acceptance

1. **Merge and update.** Trigger each Mac's own update job and confirm the
   merge is there.
2. **Count before the edit.** Per workspace, read-only, count the member
   channels that no spec lists.
3. **Edit the specs.** On each Mac, print every `chats` entry's resolved
   role and room and diff them against item 5: nothing raises and nothing
   differs. Restart the Slack bridges if the update skill says to.
4. **Proof, read-only.** For a real unlisted channel in each workspace:
   - `owns(kind="channel")` is true on the owning Mac;
   - the seen file holds it after a gap-fill round;
   - any real message since then is received.
5. **Report** in two plain lines: which rooms moved, and which stayed
   teammate. Add what a new channel gets in each kind of workspace.
