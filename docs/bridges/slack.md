# Slack bridge

The Slack bridge connects Valor's own Slack user account to each workspace
whose tokens this Mac holds, over Socket Mode, hands each message to `core/` as a record, and posts the
messages the broker releases. It conforms to the bridge port defined in
[telegram.md](telegram.md#the-bridge-port): intake, performers, and the
outbox. This doc covers what is particular to Slack.

**Status.** Built in `bridges/slack/`. `python -m bridges.slack run` runs
it under `bridge.serve`; `keys` copies its tokens, `manifest` prints the
app manifest, and `--plist` prints its launchd job. The last section lists
the modules. It serves the Yudame workspace (`<id>`), and any other
workspace whose pair a Mac holds, one bridge per Mac, each on that Mac's own
app in each workspace. The main Mac's receives Tom's DM, #general
(`<id>`, a mentions-only team chat for general Yudame business;
Tom, 2026-10-23), and its projects' dev channels; each other Mac's, its
own projects' dev channels.

**Another workspace** (Tom, 2026-11-03: a client's workspace, served by
the Mac that runs that client's project). A Mac's one bridge serves every
workspace in its `slack-keys`, each on its own internal app (below). Once
the app is installed and its pair is in the vault, a channel there is
only an entry in that project's private spec, `slack:<team>/<channel>`,
with its room, role and `mentions` as for any chat. In a `mentions`
channel a reply in a thread with Valor's post wakes him, and an untagged
message is asked `intake.addressed`, as on Telegram (docs/bridges/telegram.md).

**Dev channels** (Tom, 2026-10-25: "private dev channels for each
project ... named like x-dev. They are equivalent to Eng: x telegram
groups"). Each is private, made by Valor with Tom invited, listed in its
project's spec, not mentions-only, its room and Slack description its Eng
group's. Which project has which channel, and on which Mac, is in the private specs
([projects/README.md](../../projects/README.md)); a project with no Eng group
has no dev channel, and one with no Mac yet goes unanswered.

**Ops channels** (Tom, 2026-12-03: one ops role for product, business
and company sites, a channel scoped to one area or covering all; it
replaced the "product" role of 2026-10-31 and the "business" role of
2026-11-05). A product channel (one project first, others when he asks) is `<project>-product`, made by
Tom (or by Valor with Tom invited, when he asks; Tom adds the other
members; public or private alike), listed in its
project's spec with `chat_roles` `ops` (ONTOLOGIES.md), not
mentions-only, and received by the same Mac as the project's dev channel.
Its room line names the project's backlog Sheet and its dev channel; the
role (`skills/sdlc/roles/ops.md`) keeps the queue in the Sheet, copied
from the product Sheet template and kept by the `product-sheet` skill
(`skills/valor/skills/product-sheet/`). Every client project has a Sheet
(Tom, 2026-11-06), product channel or not: its rooms name it, and the
skill's "Onboarding a project" checklist sets one up. Valor approves each item that
passes the skill's full readiness review (Tom, 2026-11-01: "the system
should be the approver"), with a new thread in the dev channel and a
`valor-record act start --in` the dev channel, so the task reads and reports
there (`tools/chat_tasks.py`).

A business channel (Tom, 2026-11-05: "a coworker, like a PM or
engineer, but for business paperwork and things") is private, Tom
and Valor, its own project on the work vault with `chat_roles` `ops`,
its room line scoping it to that area's paperwork, not mentions-only; which channels, and
what each may open in the vault, is in their private specs.

A company-site channel is an ops room too, its room line naming the site
and the 1Password item that logs in to it. The work runs as a task whose
worker starts the agent made for it, `valor:wordpress` for a site edit
(left a draft until the asker says publish) and `valor:marketing` for a
marketing piece (`skills/valor/agents/`).

**Decision boards** (Tom, 2026-10-27: "more like a todo board that can be
reorganized and evolve"; "I won't do work on the board. I'll chat with
you or call you, or leave emoji reactions"). Each dev channel of a project
with a Mac is its project's `board` (projects/README.md): its session
keeps a canvas tab, "Valor Decisions", of the decisions open for Tom on
that project, rewritten whole from the ledger (`core/board.py`,
`skills/sdlc/converse.md`). Tom made `#valor-dev`'s himself; the bridge
writes into it. Tom answers in the channel, or with 👍 on a decision's
post, which the bridge receives (below). The board session answers and
stops any task of its project, wherever it started (Tom, 2026-11-06: "an
emoji reaction by me is enough to keep it alive or close it out").
Whether an open question still stands is decided by the nightly review
(`routines/review`, Tom, 2026-12-18), in the chat it was asked in; the
canvas only points there.

**A channel over several repositories** (Tom, 2026-10-28: "scope this
channel to several repositories"; 2026-10-29: "fold the yudame-skills
repo into the same project"). `#yudame-dev` covers yuda.me, the Studio
Tools Mac app and the yudame Claude Code plugins (`yudame/skills`):
`yudame.toml` lists `studio-tools` and `skills` in `projects`
(projects/README.md), so its session's Brief carries a `Repos:` line,
`valor-record act start --project` starts the task in the repository the
request is about, and the board covers all three. Another repository is one
spec and one name in that list.

## What it serves

| Mechanism | Serves |
|---|---|
| Valor as a member of client workspaces under its own name, receiving and posting in project channels | Mission item 1: work arrives the way the people around Tom already send it |
| Tom's verified Slack ids start, answer, steer, and stop work, as on Telegram | Mission item 1; Constraint "Reliable stop, recovery, and correction" |
| Every post an `act` effect, with its `ts` and thread root recorded in its result | Constraint "Bounded authority, metered spending"; effect classes [11] |
| Receipt acknowledged only after the ledger commits; sends reconciled by a history scan | Constraint "Reliable stop, recovery, and correction": nothing is lost or sent twice |
| Inbound text and files treated as data, never as authority | Retrieved content can act as instructions [7] |

## The account

**One identity.** The bridge acts as Valor's own Slack user, through a
user token (`xoxp`), not a bot. Each Mac has a small internal app in the
workspace, from `python -m bridges.slack manifest`, signed in as Valor at
api.slack.com: Socket Mode on, installed to Valor's account, with the
workspace admin's approval where the workspace requires it (Yudame's did
not). The app is never distributed: a distributed app outside the
Marketplace gets one request a minute on `conversations.history` and
`conversations.replies`, and an internal app keeps Tier 3, which gap fill
assumes.

**One app per Mac per workspace.** A chat is answered only on the Mac its
project names, and Slack splits one Socket Mode app's events between the
connections open on its token, so one token runs on one bridge. An
internal app installs only in the workspace it was made in (another one
needs distribution, and its history limit), so a Mac serving a second
workspace has a second app there, made from the same manifest and
installed by Valor's own account in that workspace (the user token is
the installer's; a workspace admin only approves it). Each Mac
runs its own bridge on its own app: "Valor" on the main Mac, and
"Valor <name>" (its Mac's name without "the") on each other. All four are Valor's
user, so every app gets every message Valor can see; each bridge receives
only what its Mac's specs list. The other way, the main Mac receiving for
every Mac, needs a path from one kernel to another that does not exist.

The manifest asks for these user scopes: `channels:history`,
`groups:history`, `im:history`, `mpim:history`, `channels:read`,
`groups:read`, `groups:write` (making the dev channels, inviting to them,
setting their description), `im:read`, `mpim:read`, `im:write`, `chat:write`,
`files:read`, `files:write`, `users:read`, `reactions:read`,
`reactions:write`, `search:read`, `canvases:write`; and these
user events:
`message.channels`, `message.groups`, `message.im`, `message.mpim`,
`reaction_added`. All four apps had `reactions:read`, `canvases:write`
and `reaction_added` added and were reinstalled to Valor's account on
2026-10-27; a reinstall keeps the user token, so no key changed.

**The tokens.** `python -m bridges.slack keys` copies this Mac's pair,
`SLACK_APP_TOKEN_<MACHINE>` and `SLACK_USER_TOKEN_<MACHINE>` (the machine's
name upper-cased, each run of other characters `_`:
`SLACK_APP_TOKEN_VALOR_THE_ALPHA`), from the vault `.env` into
`slack-keys` in the kernel key directory (mode 600), each under the team
id `auth.test` names for the user token (`T0ABC_SLACK_APP_TOKEN`),
printing each name with `written`, `kept`, or `missing` and never a value,
and exits 1 when one is missing. A Mac's pair in a further workspace is
`SLACK_APP_TOKEN_<MACHINE>__<LABEL>` and `SLACK_USER_TOKEN_<MACHINE>__<LABEL>`
(any label; the double `_` keeps one Mac's names from being another's
prefix), copied the same way under its own team id. It never reads another
Mac's pair, and no Mac's is unsuffixed. `run` connects every whole pair in
the file and refuses to start with none.

**Every update makes sure of it** (Tom, 2026-10-25: "makes sure it's
Slack comms is working, the same way it ensures Telegram is connected").
On a Mac whose specs list a Slack chat, the update's setup check
(`core.permissions.slack`) runs `keys`; with none in the vault it reports
`slack: no keys` and starts nothing. A missing `com.valor.kernel.slack`
job is written from `--plist` with the settings of the Mac's Telegram
job, and loaded; a job whose keys changed is reloaded, and one that is
written but not loaded is enabled and loaded. The update then
names each bridge `connected since` the second its own connection came
up, or `not connected` ([telegram.md](telegram.md#the-outbox),
Connected), in its `rollout.ended` row, its reply in the room and `core
update --wait`. A bridge serving two workspaces is one `slack` line naming
each: `connected since … (<team> connected since …, <team> not
connected)`, connected only while both are, and after a restart the update
waits for both; with one workspace the line is as before.

**The connection.** Per workspace, `slack_sdk`'s aiohttp `SocketModeClient`
for events and `AsyncWebClient` for the Web API, with no Bolt. `auth.test`
at connect gives the team id and the token's own user id. The bridge
starts sending once every workspace has had its first try and one is
connected, so its first report names each; one whose connect fails
(a revoked token, say) is logged and tried again each `serve_tick_s`
while the others serve. The socket is kept up by
`slack_sdk`'s own session monitor. Reads (history, replies, `users.info`,
`files.info`, `conversations.open`) retry twice on a connection error, a
429, or a 5xx. Writes (`chat.postMessage` and the file upload) are never
retried by the client: a 429 surfaces with its `Retry-After` seconds, and
the send decides (below).

## Receiving

**Who is received.** The same rule as Telegram:

- Tom's DM, listed in the private `valor.toml` as `slack:<team>/<his id>`, so
  only the main Mac's bridge takes it; `VALOR_OPERATOR_SLACK_IDS` (a comma
  list of `<team>/<user>`, one per workspace) is who Tom is, on every Mac,
  and owns nothing by itself;
- the operator chat, when `VALOR_OPERATOR_CHANNEL=slack`
  (`VALOR_OPERATOR_CHAT`, uppercased like every Slack id);
- every member's message in a channel a project spec on this machine lists
  as `slack:<team>/<channel>`, and a DM a spec lists as
  `slack:<team>/<user>`;
- every other DM and group DM in a workspace whose `slack:<team>/*` a spec
  on this machine lists (Tom, 2026-11-03, each workspace's to one project;
  group DMs, 2026-12-01), with that entry's `rooms`, `chat_roles` and
  `mentions`;
- every other channel, public or private, Valor is a member of in a
  workspace whose `slack:<team>/#*` a spec on this machine lists (Tom,
  2026-12-03: "No more restricting to a defined list. Any you are suddenly
  a member in is allowed"), with that entry's `rooms`, `chat_roles` and
  `mentions`. A client's own workspace's `/#*` is in its project's spec, so
  a channel someone makes and adds Valor to is that project's at once; the
  shared Yudame workspace's is in a spec of its own, whose room line has
  the session find the channel's project from its name and purpose, or ask.
  Slack only: Telegram, iMessage and WhatsApp read only the chats a spec lists (Tom,
  2026-12-03: "Telegram and iMessage are not so safe and still require
  explicit whitelisting in order to even read").

  A group DM's id is a channel id (`<team>/C..`), so only the bridge,
  reading the event's `channel_type` (`im` or `mpim` for `/*`, `channel`
  or `group` for `/#*`), knows which catch a chat falls to: it passes the
  chat's `kind` ("dm", "group" or "channel") to `intake.owns` and records
  it as the message's `chat_kind`, and a chat session keeps a channel's
  (`Brief.chat`'s `chat_kind`), so its room and role are its `/#*`'s. A chat any
  spec on any Mac lists by id is never caught, so Tom's DM listed in
  `valor.toml` stays his own chat on the main Mac; his DM in a workspace
  whose `/*` takes it is a DM like anyone's, his messages still `by: tom`. A spec
  that does not load (or a `.paused` file) lists nothing, so its DMs fall
  to the entry; while a Mac cannot read `valor.toml`, the Mac holding the
  workspace entry answers Tom's listed DM too. A caught chat is gap-filled
  too: after the listed chats, each pass lists the workspace's open DMs
  and group DMs, and with a `/#*` its channels (`conversations.list`, once
  a round, under the budget's `list`), and fills each one a catch takes
  here, leaving out Valor's own, Slackbot's, a deleted person's, and a
  channel Valor is not a member of. A filled chat leaves the round,
  so a spent budget resumes the round where it stopped. A caught chat with
  no seen entry starts at its catch's mark (`<team>/*` or `<team>/#*` in
  `slack-seen.json`), which that catch's first round sets to now, so a
  message sent while the bridge was down or before it first connected is
  taken, and nothing older. A Slack Connect user's DM carries their home
  team, so no `/*` entry takes it.

Any other DM, group DM or channel (one in a workspace with no catch for
its kind) is not received.
Valor's own posts (the event's `user` is the token's own id) are dropped,
live and in gap fill; so are bots' posts and Slackbot's (`USLACKBOT`,
which carry no `bot_id`), and every subtype but none,
`file_share`, `thread_broadcast`, and `me_message`. They reach a session only as the
`posted` of the next message someone else writes there (The record,
below).
A bot's post is one with a `bot_id` whose `bot_profile` is missing or
names the message's `user` as its own (`inbound.is_bot`). A person
writing through an app with their own token, Tom through Yudame Tools
say, gets the app's `bot_id` too, but a `bot_profile` naming no user or
another one: that is their message, and it is received.

**Tom's reactions.** A `reaction_added` by one of
`VALOR_OPERATOR_SLACK_IDS` on Valor's own post, in a chat this bridge
owns (an unlisted one by its kind, which the event lacks, so the bridge
reads it, `conversations.info`, and a catch takes it as it takes messages),
is a record of kind `reaction`: `message_id` is `<post ts>/<emoji
name>`, `text` the name as Slack writes it (`:+1:`), `reply_to` and
`topic_id` the post's `ts`, so it binds as a reply to the post (in a team
chat, a steer of its session) and the session reads `Tom reacted :+1: to
your post <ts>`. It gets no reaction of its own. It is acked once its
receive commits; a redelivery is the same record. Anyone else's reaction,
and one on someone else's post, is acked and dropped.

**The record.** Slack fills the port's fields this way:

| Field | From |
|---|---|
| `chat_id` | `<team>/<channel>`; for a DM, the other person's `sender_id` |
| `chat_kind` | `dm` for an IM, `group` for a group DM, `channel` for a channel, public or private (`inbound.KINDS`); `group` for any non-DM whose kind the bridge does not know |
| `message_id` | The message's `ts` |
| `sender_id` | `<team>/<user>`, the team being the message's `user_team`, else its `team`, else that of the workspace it came from, uppercased. One function builds it, live, in gap fill, and in send, so a live event and its history copy are one person |
| `sender_name` | `users.info`'s real name, cached in memory |
| `text` | Slack's `text` as stored (entities and wrapped links included), then each forwarded message (an `is_share` attachment, where Slack puts a forward's words, leaving `text` empty) as `Forwarded from <author>:` and its text quoted; except that a mention of Valor's own user, `<@U..>`, is written `<@U..|valor>`, so the kernel's mention rule sees it in a mentions-only chat (the thread's texts likewise) |
| `reply_to`, `topic_id` | The thread root (`thread_ts`) of a reply; none for a top-level message |
| `thread` | The root and the replies before this one, the last 50 in all, Valor's own posts included and marked (`valor`), nothing downloaded |
| `posted`, `posted_failed` | Valor's own posts in the conversation after the last message anyone else wrote, oldest first, the newest 10 (`POSTED`), each `{id, sent_at, text, files}` (file names, nothing downloaded), whichever session or Mac sent them: for a reply, from the thread already read; for a top-level message, one `conversations.history` page ending at it. A history read that fails leaves `posted` empty and `posted_failed` naming why; the message is still received |
| `attachments` | Each file of the message, then of each message it forwards, fetched from `url_private_download` into `inbound_dir/slack/`, named by its sha256, as `{name, mime, bytes, path}`; a file Slack will not give is `{name, mime, bytes, skipped}` with the reason; an `audio/*` file (a clip, a voice memo) also has `transcript` from the voice process, or `transcript_failed` with the reason, as on Telegram ([telegram.md](telegram.md), Voice notes) |

`sender_id` is what Slack's authenticated socket asserts, so a Slack
record is `verified` the way a Telegram user id is.

**Downloads.** The token goes only to `slack.com`, `*.slack.com` and
`*.slack-files.com`. Redirects are followed by hand, each one checked: a
redirect to any other host is listed as skipped ("redirected off Slack's
hosts") and the token is never sent there. A `text/html` answer is the
sign-in page and is listed as skipped ("not signed in"). A file is written
to a temporary name and renamed into place by its sha256.

**Acknowledgement.** Every envelope that is not a wanted message is acked
on arrival, so Slack never turns event delivery off. A wanted message runs
as its own task and is acked once its `intake.receive` commits. Slack
redelivers an envelope not acked within about 3 seconds; a redelivery whose
`(chat, ts)` is still being received in this process waits for that
receive, is acked once it commits, and is received itself if it fails. A
receive that fails is not acked, so Slack retries it.

**Gap fill.** On every tick for each connected workspace, and on each new
socket session for its own workspace, for each owned chat there and
then each DM and group DM the workspace's `/*` catches here and each
channel its `/#*` catches here, the bridge
reads `conversations.history`
from the chat's seen `ts`, then `conversations.replies` from that `ts` for
every thread with recent activity: a parent in the history whose
`latest_reply` is newer, the roots of Valor's sends (and old notices) in the
chat, the threads of messages recorded there (both from the last 14 days,
`intake.threads`), and the roots of receives that failed. The receipt
index makes each replay land once.

- A chat's seen `ts` moves only after its history and every listed thread
  have been read.
- It is held at the `ts` of any receive still running or failed, and a
  read from a held `ts` is inclusive.
- A listed chat with no seen entry starts at its lowest recorded `ts`
  (`intake.lowest_ts`); with no rows either, its seen `ts` is set to its
  newest and nothing is recorded. A caught chat (a DM or group DM a
  workspace's `/*` takes, or a channel its `/#*` takes) with no seen entry
  starts at that catch's mark, rows or not.
- Reads are budgeted per method, 50 calls a minute each for history,
  replies and the caught chats' list, shared across a workspace's chats (Slack's limit is per
  workspace). A spent budget ends the pass, and the next
  tick resumes it where it stopped.
- A pass's place in a chat (its page cursor, its newest `ts`, its thread
  list) moves only once the page it read is recorded. A failed ledger read
  ends the pass, and the next tick reads that page again.
- A read Slack refuses does not stop the pass. A deleted thread root
  (`thread_not_found`) is logged and its thread dropped. A chat whose
  history or DM Slack refuses (`channel_not_found`, `not_in_channel`, when
  Valor was taken out of the channel) is logged, its pass dropped, its
  seen `ts` kept, and the pass goes on to the next chat; the next tick
  tries it again.

**Local state.** `slack-seen.json` in the key directory holds, per chat,
`{"ts", "inclusive"}`, written whole, flushed, and renamed into place. A
file that cannot be read is set aside as `slack-seen.json.unreadable`;
each listed chat then starts at its lowest recorded `ts`, and the
workspace's next round sets a new catch mark at now.

## How a message becomes work

The path is the one in [telegram.md](telegram.md#how-a-message-becomes-work).
What differs is threading: a reply in a thread names the root, not the
message it answers. So when `reply_to` matches no sent message, Tom's
thread reply resolves to the newest of Valor's posts in that thread older than
the reply (the root included), read from the `sent` entries in the ledger,
with no cap: the post the session reads it under (`replying_to`), and the
task a `stop` there stops. Bindings record `via: "slack"`.

People also answer in a DM without threading. Tom's Slack DM has a chat
session, as his Telegram DM does
([telegram.md](telegram.md#chat-sessions-one-per-chat-every-message-a-steer)),
so a top-level message there is the session's next prompt, read against
the whole DM, and the session takes it for what it is: an answer to a
question it relayed, or new work; it answers, steers and stops the tasks
that report to it. Every message of his there binds to the session, a
threaded reply included; an exact `stop` stops the task whose post it is
under, else those tasks, at once
([telegram.md](telegram.md#replies-decided-by-the-kernel)).

## Sending

**The performer.** `slack.send_message` is `act`. Its target is
`<team>/<channel>`, or `<team>/<user>` for a DM (opened through
`conversations.open`, cached in memory). Any chat Valor's account can reach
is a target, owned or not. Its payload:

| Payload field | Meaning |
|---|---|
| `text` | Sent as written |
| `reply_to` | A message `ts`; the post goes in that message's thread |
| `files` | Each a path in the task's workspace and its sha256; a voice reply is an `.mp3` from the present skill's `tts.py`, uploaded like any file, which Slack plays in the message |
| `about` | `question:<id>` on a board session's post of an open question; stored, not read by the bridge, so the next board row knows the question's post (`core/board.py`) |

A target in a workspace with no pair in `slack-keys` is `broker.Failed`
("`<team>` is not a connected workspace"), and nothing is posted; so is one
in a workspace not connected yet ("`<team>` is not connected yet"), so a
revoked workspace's sends fail where the session sees them.

**The board canvas.** `slack.write_canvas` is `act`, target
`<team>/<channel>`, payload `{"markdown"}`. The bridge reads the
channel's tabs (`conversations.info`) for a canvas titled "Valor
Decisions" (the tab's label, else the canvas's own title, since a tab
someone added keeps an empty label), and replaces its whole content
(`canvases.edit`); with none, it makes one (`conversations.canvases.create`).
Its result is `{canvas_id, url, readers}`, `readers` the names of the
channel's members other than Valor (`conversations.members`), which the
board row shows the session. Slack's refusal is `broker.Failed`; a write
cut after it was sent is `broker.Unknown`, and lookup writes it again (a
whole replace lands the same however often; a canvas made in doubt is
found by its title). A session's write to its own chat owes Tom no report.
Checked live on 2026-10-27 with the reinstalled main Mac's app: a replace of
`#valor-dev`'s canvas and a new canvas in another project's dev channel, both private
channels, were accepted.

**Posts.** Text is split by the port's `split_text` at 4,000 characters a
post (Slack's guidance for `chat.postMessage`), at a newline, else a space;
files follow, one post each. Each text post is `chat.postMessage` with
`mrkdwn: false`, `unfurl_links: false`, `unfurl_media: false`, and the
marker metadata `{event_type: "valor_send", event_payload: {key:
sha256(broker key), part, parts}}`. A file goes through
`files.getUploadURLExternal` and `files.completeUploadExternal`, then
`files.info` is read up to five times, two seconds apart, for the share's
`ts`.
Each post's `sent` entry is `{channel, chat_id, message_id (its ts),
thread_ts, conversation}`, `conversation` the Slack conversation it went to
(a DM's `D...`, which a DM's chat, the person's id, does not name), so a
link to a post in a DM can be made (`record.link`).

**The thread root.** `reply_to` resolves to its thread's root in order:
the ledger (a recorded message's `topic_id`, else its own `ts`; a `sent`
entry's `thread_ts`, else its `ts`); else one `conversations.replies(ts=
reply_to, limit=1)`; else `reply_to` as given, and Slack's own error on
that post is the outcome.

**What a failure means.**

- The first post refused, rate limited, or never sent is `broker.Failed`;
  a rate limit names Slack's `Retry-After` seconds.
- A 429 on a later post is waited out for its seconds, and the send goes
  on.
- A later post Slack refuses (`is_archived`, say) settles done with the
  posts made, as Telegram's does.
- A post in doubt (the connection cut after the request was written, a
  5xx, a later post never sent, a file share `files.info` never shows) is
  `broker.Unknown`, and the outbox's reconcile settles it through
  `lookup`.

**Lookup.** `lookup(action, key, since)` scans the target chat (the thread
when there is a root, else the history) from `since` less five minutes,
with `include_all_metadata`, keeping Valor's own posts not already claimed
by another recorded send (`intake.claimed`). The expected parts
are the split text, then the files. For each part in order:

1. if any kept post carries a marker, the post with this key's marker and
   this part number;
2. otherwise the earliest kept post after the previous part whose text,
   decoded from Slack's stored form, equals the part's, and whose thread
   is the send's. Slack keeps a mention, channel link or special mention
   (`<@U..>`, `<#C..>`, `<!..>`) as written, stores every other `&`, `<`
   and `>` as an entity, wraps a URL as `<url>` (or `<url|label>`), and
   trims the ends. The stored text is decoded: each `<x|label>` to
   `label`, each `<x>` to `x`, the entities back to characters. The
   part's own text is not decoded, so a literal `<this>` or `&amp;` in it
   still matches; its mentions and channel links are unwrapped the same
   way (or every `<...>` in it, when it wrote its links that way too). A
   file part matches on name and size.

All parts found is done. A found prefix means the rest are posted, then
done. A part found after a missing one, or two candidates for one part, is
`Unknown`. Nothing found is None, and the broker writes the send failed.
`lookup` before the target's workspace has connected is `Unknown`, so the reconcile
`serve` runs before connecting leaves the send in flight for the next wake.
There is no send state file.

**Reactions.** The kernel marks a message it acts on (`core/reactions.py`;
the Telegram port's Reactions section says when): 👀, then the
classifier's handling reaction, then its done. The outbox yields each
`reaction.requested` row as a `ReactionDue`; the bridge adds it by the
Slack name the row carries (`reactions.REACTIONS`, from the one palette:
`eyes`, `thinking_face`, `+1`, `tada`, `mag`, `saluting_face`, `memo` and
the rest; a row with no label, written before rows named their emoji, as
`eyes`) with `reactions.add`, then removes each name the message's earlier
stages placed (`ReactionDue.previous`) that differs from it, so the message
carries one, and a done that repeats its handling keeps it.
`already_reacted` and `no_reaction` count as done. Slack's refusal
(`missing_scope` until the app is reinstalled with `reactions:write`) is
written as `reaction.failed`; `message_not_found` (a message deleted after it arrived) is written `gone`, after which the message is owed no more reactions and the session's next turn reads that it is gone; a 429 or a lost connection leaves the
reaction for the next wake. A reaction below a later one of
its message (a 👀 once that is placed, any other once it is requested) is
closed `superseded` by the outbox and never added.

**Tom's Desk cards** (Tom, 2026-12-29; [plan](../plans/desk-one-tap.md)).
On the main Mac the bridge shows the top open item of Tom's Desk in his DM:
a Block Kit card whose buttons are its own words (`desk.choices`; Tom,
2027-01-01, [plan](../plans/264a2e4b-worded-buttons.md)): the recommendation,
then the alternative its writer stated (else "Not yet"), a Choose card's
options, Dismiss on a Drop card, each `desk:pick:<n>` with a tag of its words,
then Later and Answer in words (a modal). A tap records the button's words
verbatim; one whose words the row no longer has records nothing and redraws
the card. A label over 75 characters is cut, and the card then shows the
buttons in full in its text. A card posted before this keeps its Approve and
No, recorded as the recommendation and "Not yet".
Items come one project at a time, from the Items tab (the project whose
own first card ranks highest first; within it Do now, Delegate, Schedule,
Drop, then Order, then age), and a card that opens a project's run, or
follows no earlier card, carries the project's name as its heading; one that
opens a project's run after another project's card first has a grey line and
a divider (Tom's Desk, 2026-12-31, option C;
[plan](../plans/767761d6-desk-card-between-and-files.md)), as
"Alpha done · next: Beta, 3 waiting · 7 left in all": "done" only when no
item of the earlier project is open, both counts with the card itself. A card
leaves out an empty recommendation, context or link rather than print a
filler line. An item with a Copy waits at Tom's computer and has no card
(`desk.at_computer`, Tom, 2026-12-30; [plan](../plans/d4c7b143-at-your-computer.md)):
it is never offered, not again after Later, and a card posted before its
current Items row gained a Copy says "This one needs your computer, so it
waits for you there, on your desk Sheet." (`AT_COMPUTER`), here and on a
restart. Its "Open the thread" link is the first link in the row's Links not
on its `File:` line (`desk.thread`), except
that a bare `https://slack.com/archives/<C>/p<ts>` link (which opens a
browser) is swapped for the workspace's own link from `chat.getPermalink`,
which the Slack app opens in place ([plan](../plans/desk-card-links.md)):
each workspace's wire is asked in turn, the answer is kept with the card
for its redraws, and a link no workspace gives is shown as it is. The Sheet
keeps its Links. A note's `File:` line (its row's Links, after the thread) is
shown three ways side by side while Tom tries them (Tom's Desk, 2026-12-31:
"try all"): a link as "Open the file" beside the thread; any other file
uploaded into the card's thread once the card is posted, the card then
saying "1 file in the thread"; and a PNG, JPG or GIF also as an image on
the card, once Slack takes it. A relative path is in the shared Valor
folder, a `~/` one in the home folder, an absolute one as written; a file not yet
on the Mac says "The file <name> is not on this Mac yet." Each tick tries
the open card's upload and image again until they take. A changed item's
redraw keeps the card's link, line and file. `python -m core desk restart` starts the cards over: on its next
tick the bridge turns every card whose item still waits on Tom into "Replaced
by a new card below.", with nothing answered, and posts the top item with
its project heading. A
tap reaches the app over its own socket as an `interactive` envelope, acked
at once, and counts only from one of Tom's ids. It is recorded
(`core/desk_answer.py`) as the pair, the card's words and the button's label or
Tom's words (`ledger.said`); the card reads "You answered: <label or words>" with Undo for 10 seconds,
and the next item is posted. One card is open at a time; one whose item was
answered elsewhere says so. The bridge reads the Sheet every 5 minutes for
a first card, and logs the seconds from each tap to its record. Every
bridge passes on the answers to its own Mac's items. The app needs
Interactivity on (the manifest has it). Slack's docs do not say that a
button on a user-token post reaches the app; Tom's test tap did (2026-12-29).

A tap made while the socket is down is lost: Slack puts a warning sign by
the button and does not send the tap again (one outside test, 2026-10-01;
Slack's docs do not say). The card says it changes once Valor has the
answer. Each tick with Slack up touches `desk-cards-up` in the key
directory. After a tick that found it down, or 3 minutes with none, the open
card is closed with "I may have missed a tap here" and posted again; a
shorter gap leaves the card as it is. A tap the ledger could not take, or
on a card it does not know, says so on that card. Cards down for over 30
minutes are said once in Tom's DM: by the Mac that watches this one, at its
next watch run (every 30 minutes), or by this one when it is back. Each
reads the DM first, so only one says it.

## Stop and recovery

A stopped task's released sends are refused by the broker, as on every
channel. On SIGTERM an in-flight perform and its outcome finish before
`run` returns; receives still running are stopped unacked, and Slack or the
next gap fill delivers them again. A bridge killed at any point loses
nothing: an unacked message is redelivered or found by gap fill and lands
once; a send killed after its intent is found or finished by `lookup`; a
send killed before its intent is still in the outbox. launchd runs the
bridge as a resident process (`com.valor.kernel.slack`, logs in
`log_dir/slack.log`) and restarts it if it exits; its job carries the
database, machine, and operator settings, `VALOR_OPERATOR_SLACK_IDS`
among them. The kernel's job and the Telegram and email bridges' jobs
carry `VALOR_OPERATOR_SLACK_IDS` too, since a send to Tom's Slack DM is a
message to Tom in whichever process records it.

**Reading history for a turn.** As on Telegram (its port's "Reading
history for a turn"): `core.bridge.reads` on
`127.0.0.1:slack_read_port` (`VALOR_SLACK_READ_PORT`, 8713) answers a
turn's `valor-slack read`. The chat is the port's id (`T…/C…`, or `T…/U…`
for a DM, opened with `conversations.open`). With no `q` it reads
`conversations.history`, `before` passed as `latest` (strictly older).
With `q` it reads `search.messages` for `<q> in:<#C…>` (`in:<@U…>` for a
DM), sorted newest first, and keeps the matches in that channel; a search
pages by number, so `before` does not apply and answers 400.
`search.messages` needs the user scope `search:read`: until the app is
reinstalled with it, a search answers 503 with `missing_scope`, and
history still reads. Each message has `id` (its `ts`), `sent_at`,
`sender_id`, `sender_name` (`users.info`), `out`, `reply_to` (its
`thread_ts`, from the permalink for a search match), `text`, and its first
file's name.

## What the bridge never does

- **Routing, triage, or judgement.** Which chat belongs to which project is
  the specs'; what a message means is `core/`'s.
- **Formatting.** Text is sent verbatim with `mrkdwn: false`; no markdown
  to mrkdwn, no Block Kit but Tom's Desk cards. `<!channel>` and `<!here>` are not escaped.
- **Progress of its own.** No streaming or status lines, and no reaction
  the kernel did not request.
- **Edits, deletions, slash commands, or buttons**, but for Tom's Desk
  cards. Every other answer, and every stop, binds by reply text, as on
  every channel.
- **Retries of a write.** A post is retried only by waiting out a 429 on a
  later part of a send already under way.

## The implementation

| Module | Holds |
|---|---|
| `bridges/slack/wire.py` | The only module importing `slack_sdk`: the socket, the read and write clients, the IM and name caches, uploads, downloads with the host check, `reactions.add` and `reactions.remove`, and the canvas calls |
| `bridges/slack/inbound.py` | One message, or Tom's reaction, to the `Inbound` fields; `person`, the one function that builds a person's id |
| `bridges/slack/bridge.py` | `SlackBridge`: connect, the live handler and its acks, gap fill, the outbox loop, and SIGTERM |
| `bridges/slack/cards.py` | Tom's Desk cards: what one shows, a tap, the modal and Undo |
| `bridges/slack/gap.py` | The per-method budget and a chat's pass in progress |
| `bridges/slack/send.py` | `slack.send_message` and `slack.write_canvas` perform and lookup, and reactions |
| `bridges/slack/state.py` | `slack-seen.json` |
| `bridges/slack/kernel.py` | The port gathered into one object, so the bridge imports only `core.bridge`, `core.broker`, `core.db`, `core.intake`, `core.settings`, `core.credentials`, and `core.desk_answer` |
| `bridges/slack/__main__.py` | The verbs `run`, `keys`, `manifest`, and `--plist` |

## Gaps

- **Metadata on a user-token post** is unverified until the live window.
  Lookup works either way; the marker only makes the match exact.
- **File posts carry no metadata.** `completeUploadExternal` takes none, so
  a file part is matched by name and size.
- **No server-side dedupe.** Slack has no `random_id`, so a post Slack
  received and never answered is found only by `lookup`.
- **Quiet threads.** A reply, sent while the bridge is down, in a thread
  rooted at someone's top-level message, with no reply in it recorded and
  no post of Valor's in it in the last 14 days, is missed by gap fill;
  live, the socket delivers it.
- **Two workspaces a Mac.** A bridge's listening connection names each
  workspace's up-since (`valor-slack-up@<team>=<epoch>,...`), and Postgres
  keeps 63 bytes of a name: two fit, a third would be cut.
- **Reactions while the bridge is down** are missed: gap fill reads
  history, and history carries no reaction events. Tom says it in the
  channel instead.
- **A reaction undone** (`reaction_removed`) is not received: a 👍
  passed on stays passed on, and Tom corrects it in the channel. The same
  emoji removed and added again on one post is the record already made.
- **No Mac for LITWARE.** `#litware-dev` is listed, as Eng: LITWARE is, and
  answered once its spec names a Mac.
