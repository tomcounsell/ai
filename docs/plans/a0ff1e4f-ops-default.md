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

1. **Ops is the default role.** `intake.role` follows this order:
   - the chat's `chat_roles` entry;
   - else None for Tom's own chats (`_toms_own`) and email (unchanged);
   - else `ops`.

   An empty entry (`chat_roles."<chat>" = ""`) means no role. It exists for
   a Tom-and-Valor group that is not a Mac's operator chat (below).
2. **Every Slack channel Valor is a member of is taken (Slack only).**
   - **The catch.** A `chats` entry `slack:<team>/#*` takes every channel of
     that workspace, public or private, that Valor is in and no spec lists by
     id. It has its own `rooms`, `chat_roles` and `mentions` entries.
   - **What `/*` keeps.** `/*` stays for DMs and group DMs, whose line says
     to answer every message.
   - **Remove the drop.** `owns(..., catchable=)` refuses an unlisted channel
     today. It becomes `kind=` ("dm" for im and mpim, "channel" for channel
     and group), so `/#*` takes channels and `/*` takes DMs.
   - **The kind travels.** The bridge already knows it, from `channel_type`
     and `is_im`/`is_mpim`. Slack's inbound `chat_kind` becomes `"channel"`
     for a channel. `team_spec`, `Spec.takes`, `_taking` and
     `_mentions_only` take the kind, and the session's Brief `chat` keeps it,
     so `room` and `role` pick `/#*` or `/*`. An old session's chat, with no
     kind, resolves as today. An id a spec lists, on any Mac, wins.
   - **Gap fill.** For a team with a `/#*` here, `conversations.list` also
     lists `public_channel,private_channel`, keeping only those with
     `is_member`. A caught channel starts at its own catch mark (`<team>/#*`
     in seen, set to now on the first round), so no backlog is ingested.
   - `channels.py`'s Slack pattern accepts `/#*`. `owned()` and `catching()`
     treat it like `/*`.
   - **Which project.** A client's own workspace gets its project's `/#*`, so
     a new channel there is that project's.
   - **The Yudame workspace.** A new private spec, `new-channels.toml`, holds
     the shared Yudame workspace's `/#*`. It has no repo, Sheet or knowledge
     base, and runs on the default machine (the Cowboy). Its room line tells
     the session what to do on the first message addressed to it:
     - read the channel's name and purpose;
     - when they plainly name one project's slug, take it as that project's:
       add the channel id to that spec with ops, hand the message on to that
       project's new session, and say so in one line;
     - otherwise ask in the channel which project it is for, as an
       unmatched invite does, then do the same.

     This reuses the spec edit and hand-on that sessions already use, with
     no new code. I chose a judgement on the first message over code that
     matches slugs, because a bridge-side match would need a channel-info
     read on every unlisted event.
   - **Every connected workspace gets one `/#*`** (the rollout checks this
     against `slack-keys`).
   - **Telegram and iMessage are unchanged:** only listed chats are read.
     Their listed DMs and groups get ops by default, like any other. The docs
     that describe the Slack catch say this, quoting 16:13.
3. **The untagged-message judgement.** It stays one mechanism: `ADDRESSED`
   in `core/judgement_tasks.py`, used by `intake.address`.
   - **The new rule:** not named, stay out by default.
   - **`aside` becomes two labels.** Each steers the session marked not
     addressed, with its reason:
     - `mistake`: a step about to go wrong, or a wrong claim, that one line
       would prevent;
     - `offer`: a task like one Valor has already done end to end for this
       project, offered in one line.
   - **How it knows "done before":** a new input, `done_before`. It lists the
     instructions of the project's merged or delivered tasks, newest first,
     about 20.
   - `engaged`, `react` and `none` stay, and the question is role-neutral.
     Old `aside` rows still render.
   - **Wording that follows:** `converse.md`'s "Untagged messages", the
     comment and `projects/README.md`'s `mentions` line.
4. **Wording.**
   - **`teammate.md`** opens as the rare exception: a public or outside
     group Tom names.
   - **The persona.** The chat voice (from `teammate.md`'s "How you sound
     here") moves to `persona/voice.md`'s chat bullet. It applies in any
     team chat or someone's DM, whatever the role. `persona/delivery.md`'s
     lower bar for a made thing covers the same rooms, and `converse.md:28`
     follows.
   - **Mirrored in** `docs/persona.md`, `ONTOLOGIES.md`, `projects/README.md`
     and `projects/example.toml` (ops DMs and team chat, a `/#*`), plus
     `docs/bridges/slack.md` and `telegram.md`.
5. **Specs (private folder, after every Mac runs the merge).**
   - **Move to ops (18 entries):**
     - client projects: 4 Telegram team groups, 3 client-Slack team channels,
       4 Telegram DMs and 2 client-Slack `/*` catches;
     - valor: the outside build-comp group, one DM and Slack #general;
     - yudame: its Telegram group and its Slack `/*`.
   - **Stay teammate:** the agent-builders group, and three projects'
     `chat_roles.email` (email, not a DM or chat group).
   - **valor.toml's four chats with no role:**
     - Tom's Telegram DM, Tom's Slack DM and his iMessage stay None, as Tom's
       own (operator ids, checked on the Cowboy's kernel job).
     - The status-and-approvals Telegram group is not the Cowboy's operator
       chat (that is Tom's Slack DM), so it gets `""` and stays role-less.
   - **Room lines:** the moved rooms' lines are read, and any that call the
     room Q&A or teammate are fixed. The two client projects and
     `new-channels` gain `/#*` with ops, a `mentions` entry and a room line.
   - **The full list:** every DM and chat group, with its role before and
     after, goes to `~/Desktop/Valor/projects/roles-2026-12-03.md` and into
     the report. It is not in the repo.

## Not here

No new check, gate or guard. Governance: none is added, so no grant is
needed. The change removes the drop of unlisted Slack channels. No greeting
when Valor is added to a channel. Telegram and iMessage are not widened.
Engineer and customer-service rooms are unchanged. Nothing is posted in any
room. No client name, chat id or workspace id goes in the repo.

## Tests

- **`role`:**
  - a listed DM or group with no entry is `ops`, and so are `/*` and `/#*`;
  - an explicit `teammate` stays, and `""` is None;
  - Tom's own chat is None, and email is unchanged.
- **`owns` and `takes`:**
  - `/#*` takes a channel and not a DM, and `/*` takes a DM and not a
    channel;
  - a listed id wins, on this Mac or another;
  - an unlisted Telegram or iMessage group is not owned.
- **Intake:**
  - in a `/#*` channel on mentions, an untagged message is heard and asked,
    and a mention wakes the session;
  - a `/*` DM in the same workspace wakes on every message;
  - each gets its own entry's room and role.
- **Slack bridge** (in the emulator style of `test_workspace_dms.py`):
  - a channel event in a workspace with `/#*` is received, and with only
    `/*` it is dropped;
  - gap fill lists member channels only for `/#*` teams, from that catch
    mark.
- **Addressed:**
  - `mistake` and `offer` steer marked with their reason, with no eyes;
  - `done_before` lists only this project's merged or delivered tasks;
  - an old `aside` renders;
  - a live replay on made-up cases (as `test_live_call_addressed.py` does)
    runs 3 of each kind: a mistake about to be made, a task done before, and
    talk between people, which must be `none` or `react`.
- **Wording:** `teammate.md` reads as the exception, and the voice and the
  made-thing bar sit in the persona. `test_kernel.py`'s voice test moves
  with the text.
- **Suite time:** the full suite stays under 5 minutes.

## Rollout and acceptance

1. Merge. Trigger each Mac's own update job (Cowboy, Bald, Captain, Pirate)
   and confirm each is at the merge.
2. Read-only, per workspace in `slack-keys`: list the channels Valor is a
   member of that no spec lists. They start being caught from now; the
   report gives the count per workspace.
3. Edit the specs. On each Mac, print every `chats` entry's resolved `role`
   and `room` (and `role_text`) and diff the roles against the intended list
   from item 5. Nothing may raise or differ. Restart the Slack bridge where
   the update skill says a spec change needs it.
4. Proof, read-only, with no post, test channel or temporary entry:
   - `owns("slack", <team>/<channel>, kind="channel")` is true on the owning
     Mac for a real unlisted channel in each workspace;
   - after the first gap-fill round, the bridge's seen file holds that
     channel;
   - any real message since then is in the ledger as received.
5. Report in two plain lines: which rooms moved, and which stayed teammate.
   Then say what a new channel gets on its first message:
   - in a client's Slack, a session under that project as ops;
   - in Yudame's Slack, a session that asks which project, unless the name
     says so;
   - in either, an untagged message gets Valor only to prevent a mistake or
     to offer a task he has done before.
