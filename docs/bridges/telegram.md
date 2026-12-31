# Telegram bridge

The Telegram bridge is how Tom talks to Valor from his phone. It receives
messages on Valor's own Telegram account, hands them to `core/` as records,
and delivers the messages the broker releases. It holds no opinion about what
a message means, who should handle it, or whether a reply may go.

This doc also owns the bridge port, the contract in `core/` that every bridge
conforms to. The email bridge ([email.md](email.md)) conforms to the same port
and documents only what is particular to email.

**Status.** The port is built: `core/bridge.py` (the port, the declared
send types, their limits, and the outbox), `core/intake.py` (the record
and binding), and `core/notices.py` (reports to sessions), run by the
resident kernel, `python -m core serve`. The Telegram bridge is built in
`bridges/telegram/`, run by `python -m bridges.telegram run`; it is live
only during Tom's test windows. Its tests run over the real port and the
test database, with a local fake Telegram server in `tests/` as
Telegram. Tom also reaches a task through `python -m core` (`answer`,
`feedback`, `stop`, `correct`), and those records
carry `via: "the command line"`. The section "As built" below says what
the bridge's code does.

## What it serves

| Mechanism | Serves |
|---|---|
| Receiving Tom's messages anywhere, any time | Mission item 1 (Tom gives work in conversation, and neither Tom nor a client's lead coordinates the gaps) |
| Questions, deliveries, and reports reaching Tom where he already is | Mission item 6 (attention spent as carefully as money) |
| Tom's messages bound to his chat's session, and his `stop` to what it replies under, by structure | Constraint "Reliable stop, recovery, and correction": corrections and feedback carry provenance |
| Every send an `act` effect released by the broker | Constraint "Bounded authority, metered spending"; effect classes [11] |
| Idempotent receipt and send, acknowledged only after the ledger commits | Constraint "Reliable stop, recovery, and correction": stop and restart lose nothing |
| Inbound text treated as data, never as authority | Retrieved content can act as instructions [7]; the kernel decides what a thing may do |

The demonstration showed the need for the second door. Its second kernel
finding was "No feedback path": Tom could not send a delivery back, which
`core feedback` answers (rebuild-demonstration.md, Kernel findings,
item 2). Every PM intervention in that record went through a command line run
by the orchestrator, not through Tom's own hands (rebuild-demonstration.md,
Where Tom acted as project manager).

## The bridge port

The port lives in `core/` and is the only thing a bridge imports. It has
three parts: intake for what comes in, performers for what goes out, and the
outbox that connects released effects to the process that owns the
connection.

### Intake

A bridge turns each platform event into one `Inbound` record and passes it to
`intake.receive`. The record carries facts the platform states. It carries no
interpretation.

| Field | Meaning |
|---|---|
| `channel` | `telegram`, `email`, `slack`, `imessage`, `whatsapp`, or `local` |
| `chat_id` | The conversation: a Telegram chat id, for email the thread root's Message-ID, or for Slack `<team>/<channel>` (a DM's is the other person's `sender_id`) |
| `chat_kind` | `dm`, `group`, or `email` |
| `message_id` | The platform's id for this message, unique within `chat_id` (Slack's `ts`) |
| `sender_id` | The platform's stable id for the sender: a Telegram user id, an email address, or a Slack `<team>/<user>` |
| `sender_name` | Display name, for rendering only; never used to identify anyone |
| `sent_at` | The platform's timestamp |
| `kind` | `message` |
| `text` | The body as the platform delivered it, unaltered |
| `reply_to` | The `message_id` this message replies to, if any |
| `thread` | The ancestors the bridge could fetch, oldest first, each `{id, text, valor, attachments}` (`valor`: Valor sent it), nothing downloaded |
| `topic_id` | The Telegram forum topic, when the message is in one; for Slack, the thread root of a reply |
| `attachments` | Files the bridge downloaded, each `{name, mime, bytes, path}`, or `{name, mime, bytes, skipped}` with the reason it could not fetch the file; an `audio/*` file also has `transcript`, or `transcript_failed` with the reason |
| `headers` | Channel facts with no field above: for Telegram, `grouped_id` of an album; for email, the raw headers |
| `posted`, `posted_failed` | Slack only: Valor's own posts in the conversation since anyone else's last message, oldest first, whichever session or Mac sent them, or why they could not be read ([slack.md](slack.md), The record). The session reads them under the message (`intake.chat_line`), less its own sends |

`receive` appends one `message.received` row to the ledger on the bridge's
channel stream (the same pattern as the `corrections` stream: `task_id` names
the stream) and returns only after the transaction commits. A unique index on
`(channel, chat_id, message_id)` makes receipt idempotent: a message replayed
after a restart lands once. The bridge acknowledges the message to the
platform (advances its update state, marks it read) only after `receive`
returns. A crash between the two replays the message, and the index absorbs
the replay. This is how a stop or a restart loses nothing.

`receive` decides nothing. Turning a received message into a task, an answer,
or anything else happens afterward in `core/` (see "How a message becomes
work" below), in a separate step that reads `message.received` rows.

### Performers

Every outbound operation is a broker performer, with the same shape as the
`push_branch` performer: an `action_type`, a declared
`effect_class`, `perform(action, key)`, and `lookup(action, key, since)`.
The Telegram `lookup` does not read `since`; it works from the message id
kept in `telegram-sends.json`. The broker
performs an `act` request inside the task's ceiling, refuses one above it,
writes `effect.intent` before `perform` runs, and writes `effect.outcome`
after. A kill between the
two leaves a dangling intent, which `lookup` reconciles by asking the platform
whether the message with that idempotency key exists.

| Action type | Class | Target | Payload |
|---|---|---|---|
| `telegram.send_message` | `act` | chat id | `text`, `reply_to`, `topic_id`, `files` (each a path and its sha256) |
| `email.send` | `act` | the `To` addresses, lowercased, sorted, comma-joined | see [email.md](email.md) |
| `slack.send_message` | `act` | `<team>/<channel>`, or `<team>/<user>` for a DM | `text`, `reply_to`, `files` (each a path and its sha256); see [slack.md](slack.md) |
| `imessage.send_message` | `act` | a handle, or a group's chat guid | `text`, `reply_to` (sent as a plain message), `files` (each a path and its sha256); see [imessage.md](imessage.md) |
| `whatsapp.send_message` | `act` | `+<phone>`, or a group's `<id>@g.us` | `text`, `reply_to` (quoted), `files` (each a path and its sha256; an `.ogg` a voice note); see [whatsapp.md](whatsapp.md) |
| `local.send_message` | `act` | `local` | `text`; see [local.md](local.md) |
| `meet.say`, `meet.send_message` | `act` | the meeting code | `text` (500 characters), a post's `settles`; performed by a Meet call's own process, never offered to a turn; see [meet.md](meet.md) |

A `telegram.send_message` may target any chat Valor's account can reach,
whether or not this machine's bridge receives it: the boundary is the
account's access ([business.md](../business.md), Business item 8). A
reply in a chat the bridge does not receive is not read.

The payload is the message. The digest binds the exact text, the reply target,
and each file's bytes, so what leaves is what was requested. `text`
is absent, null, or a string; any other value is refused with "the text
must be a string". `files`
is absent, null, or a list of objects each with a string `path` and a string
`sha256`; any other shape is refused with "files must be a list of {path,
sha256} objects". Each path is absolute and inside the task's workspace: the
kernel sizes it there without reading it, and refuses one that is missing, a
link, or outside the workspace with one answer. The bridge's `perform` reads
each file once and sends nothing when its sha256 differs from the payload's.

### The outbox

The Telegram connection belongs to one process: an MTProto session cannot be
shared safely between two. So performers for a channel run inside that
channel's bridge process, not in the kernel's.

The outbox is a query over the ledger, not a separate queue: every
`release.requested` row whose `owner` is the bridge's channel and whose
effect has no intent, outcome, or `effect.refused`, then each reaction
due.

The broker writes `release.requested` with the send's `effect.held` row,
when the request passes its checks. The bridge listens on a Postgres notification channel
(`valor_events`, notified by every new row) and on each wake the outbox
yields what is due and reconciles its own dangling intents:
`Outbox.dangling()` lists them and `Outbox.settle(effect_id, conn)` asks the
target about one (`broker.reconcile`) on a connection the caller gives.
`Outbox.perform(item, conn)` calls `broker.release` in the bridge's
process, on the caller's connection when one is given: it reads the `task.stopped`
fence, writes the intent, calls the performer, and writes the outcome. A
refused release writes `effect.refused` once and is not yielded again. The bridge calls nothing the outbox did not yield.

**Connected.** Before each round the outbox asks the bridge's
`connected()` (Telegram's MTProto client, Slack's socket; a bridge without
one is up while its outbox runs) and names its listening connection
`valor-<channel>-up@<epoch>`, the second it came up, while it is up, and
`valor-<channel>-listen` while it is down, a listener `wait` replaces
included. A bridge whose `connected()` is a mapping of parts (Slack's two
workspaces) is named `valor-<channel>-up@<part>=<epoch>,<part>=0` while any
part is up, 0 for a part that is down, and the services row carries each
part's since; a mapping of one part is named as a bool. The dashboard's Services row and every update's report read
that name (`rollout.services`): the lock connection exists from start,
before the bridge connects, so it says only that the process runs.

### Reports, and one voice

Only a chat session speaks as Valor (Tom's grant of 2026-11-01,
docs/plans/one-voice.md): only a chat session's turn is offered the send
types, and the kernel posts nothing itself. What the kernel or a task has
to say (a question, an end, a merge, a failed workspace, the push
credential, a rollout, a message that could not be bound, a send in doubt)
is a report, one `child.reported` row on the session that hears it
(`core/notices.py`), which tells its chat in its own words or says nothing.

Every task reports to a Valor session (next section): a task a chat
session started reports to that session, in a team chat or in Tom's own
chat, and a root task that is no session (from the CLI, a routine, or his
email) reports to the operator chat's session, started for it when none
is open (`intake.operator_session`). Where the operator chat is one of
Tom's DMs that no spec placed on this Mac lists, it has no session here,
and a report with no session stays on its reporter, quiet. A routine's
result is quiet: it wakes no turn and is shown at the session's next one
as held in the record. A merge's report, or an end decided `Done:`,
heard by a session other than the project's `product_room` session also
reaches that session (`notices.shipped`, [projects/README.md](../../projects/README.md)),
which keeps the backlog Sheet. No turn, task, or payload names the recipient.
Each question a session puts to Tom is an attention item: the Evidence
section counts "decisions escalated to Tom per finished task".

### Reactions

The kernel marks a message Valor reads (`core/reactions.py`): every
message of Tom's in his own chat, every message in a team chat that wakes
its session (in a `mentions` chat, one naming Valor or replying to him, or
one `intake.addressed` labels `engaged`), and none that is only heard; a
`mistake` or `offer` (an `aside` before 2026-12-03) wakes it with no 👀, and a heard one labelled `react` gets only a
done reaction, picked as an acknowledgement. Binding writes `reaction.requested` with 👀, and
the outbox places it at once: on a row's wake it yields before it
reconciles and runs the gap fill. Then the reaction classifier (the
judgement port, `reaction.handling`) picks a handling reaction that shows
Valor understood the message: 🤔 for a question to think over, 🙏 for a
favour, ⏳ or an activity's emoji for bigger work. When a turn of the task
is collected, every message with 👀 it read (those that arrived since the
last turn that took the steering, and the steers it took mid-turn; a fresh
or compaction turn reads none) owes a done reaction, which the classifier
picks (`reaction.completed`) from the message, what the turn did (the
effects it requested and the tool calls in its transcript, read as `call`, `task`,
`code`, `web_search`, `lookup`, `document`, `present`, `issue`,
`schedule`, or `send`), and whether it sent text: a plain yes answered by
👍 alone, 🔍 after a web search, 🫡 for work handed to a task, 📞 for a
call joined (`meet.join`). The reply chain reaches the classifier with
whose each line is (`Valor: ` or `them: `), so it reacts to the message,
not to Valor's own line above it; a request to act now gets on it or the
activity it asks for, never a joke, and a complaint no playful emoji. A turn that
ended in an error leaves a `stalled` reaction, which the next turn's done
replaces. A message that starts a task, and one that could not be bound,
owe their done at once, as does a heard one labelled `engaged` after its
session already read it (👀 too, and no second steer; `intake.READ_FIRST`);
a `stop` gets 👌. An abstain, a failed judgement,
or a stopped task (which cannot be billed) gives 📝, as does a done the
chat refuses. Both questions pick from one palette of about forty emoji,
`reactions.PALETTE`, one table for both platforms (`reactions.REACTIONS`).
The outbox yields each as a `ReactionDue`, and the bridge sets it with
`Wire.react` (`SendReactionRequest` with one reaction). An emoji on
Telegram's reaction list (`GetAvailableReactionsRequest`, read and logged
on the first reaction) is sent as `ReactionEmoji`; any other (🔍 🧐 📤 🎫
📊 📅 📞 ✅ 🚀 ⏳ 📝) as `ReactionCustomEmoji`, the first custom emoji
Telegram's search gives for the glyph (`SearchCustomEmojiRequest`, logged
and kept), which needs the account's Premium (logged on connect). Setting
the account's list replaces its earlier reaction, so the message shows one;
a done that repeats its handling's emoji (Telegram's `MESSAGE_NOT_MODIFIED`)
is placed, not refused.
A reaction is not an effect: no approval, no report. The
session reads the reaction beside each message (`intake.chat_line`), and
what set it.

A reaction is marked through `outbox.reacted`: `reaction.placed`, or
`reaction.failed` with Telegram's refusal (`REACTION_INVALID`, a chat
that limits reactions or refuses custom emoji; a refused done is replaced
by 📝, a refused 📝 by ✍, which is on the standard list, and a refused
`stalled` by a 📝 handling). A flood wait is held and a lost connection logged, and either
leaves the reaction unmarked, so the outbox yields it again. The outbox
yields a message's reactions in order, 👀 first, and never skips one; a
👀 whose later reaction is already placed (a 👀 delayed by a flood wait),
and any other reaction below one already requested (a slow handling behind
its done), is closed `superseded`, so it never lands over the later one.

### The port in code

```python
class Bridge(Protocol):
    channel: str  # "telegram", "email", or "local"

    def performers(self) -> dict[str, tuple[PerformFn, LookupFn]]: ...
    async def run(self, outbox: Outbox) -> None: ...
    async def tick(self) -> None: ...

    # Optional: async def reconcile(self, outbox: Outbox) -> None
    # Optional: async def read(self, chat, q, limit, before) -> list[dict]
```

`performers` maps each send type the kernel declares for the channel to how
the bridge sends it and how it finds a send that happened. `run` owns the
connection: it receives, records each message through `intake.receive`,
acknowledges, and sends what the outbox yields until the process stops. The
outbox calls `tick` on every wake. A bridge may also define `reconcile`,
which then replaces the outbox's own serial reconcile at start and on each
wake: the email bridge uses it to settle each dangling send as a task of its
own, through `Outbox.dangling` and `Outbox.settle`. A bridge that defines
`read` has it served to turns (Reading history for a turn, below). A performer raises
`broker.Failed` for an outcome it knows (nothing happened: `failed`, no
lookup) and `broker.Unknown` for one it cannot know (no outcome, the intent
stays in flight). The limits (`LIMITS` in `core/bridge.py`)
are protocol facts the kernel holds, so it refuses an impossible send when
it is requested and the bridge never changes a message to send it.

## Receiving

**The account.** The bridge signs in as Valor's own Telegram user account
over MTProto, not as a bot. A bot cannot post into a user-to-user chat, so
its messages would land in a separate bot conversation, outside the thread
that binds a reply to its task, and it would be a second identity. The API
id and hash live in `telegram-keys` and the session in `telegram.session`,
both mode 600 in the kernel key directory (the one holding the database
password file), which every turn's sandbox denies.

**What arrives.** New messages in the chats this machine owns
(`intake.owned("telegram")`). The bridge delivers each as one `Inbound`
record. Edits, reactions, and deletions are not part of the port: Tom's
reactions are not read.

**Reply chains.** When a message replies to another, the bridge fetches the
ancestors through the API, back to the root of the chain, and puts them in
`thread`. The walk stops early at a deleted message or at a message it has
already passed. Fetching is I/O and belongs here. Choosing which ancestor roots the
conversation, and which task that root belongs to, is `core/`'s.

**Attachments.** Photos, documents, and voice notes are downloaded to
`inbound_dir/telegram/`, each named by its sha256, and listed with path,
type, and size. A message with a file is received off the update stream:
its download runs as its own task, so a slow download never holds up the
messages behind it. A download ends when the file is in, when the
connection fails, or when the bridge stops. Telethon pings the server every
60 seconds and drops a connection whose last ping went unanswered, which
fails every request still waiting on it; a download from another data
centre has no ping of its own. So on each tick the bridge cancels a
download that received no bytes since the previous tick, and the gap fill
retakes it. A download Telegram refuses is listed with its reason,
so a turn can say exactly what it could not read; a download cut off by a
lost connection, a stop, or a stall is taken again by the next gap-fill pass.

**Voice notes.** Once a voice note or other `audio/*` file is in, the
bridge asks the voice process for its words (`core.bridge.transcribe`, off
the loop; [tools/README.md](../../tools/README.md), Voice) and records them
as the attachment's `transcript`, beside its path, so a session reads what
was said and keeps the audio. When the voice process is down or fails,
the message is recorded with `transcript_failed` and the reason, and is
not transcribed again. The stall check watches only the download, so a
long voice note is never cancelled for taking time; it holds up nothing
behind it, being off the stream. Describing other media is not the
bridge's work, and Telegram's own transcription is not used.

**After downtime.** The bridge fills the gap itself, on every connect and
every tick: it pages back through each owned chat to the newest message
id its last pass saw, kept in `telegram-seen.json` in the key directory
(for a chat with no entry there, to the lowest id recorded for it),
and receives every message `intake.recorded` does not list. Message ids
in a Telegram chat only grow, so nothing newer is skipped. The receipt index makes each
replay land once. A pass never records a chat as seen past a message whose
download is still running.

**Reconnecting.** A dropped connection is reconnected at once and the gap
filled. When a connect fails, or a receive or a gap-fill pass fails, the
next connect waits one `serve_tick_s` first, the same wake the outbox runs
on, until a gap-fill pass completes. A flood wait on connect is waited out
for exactly the seconds Telegram gives.

**Local state.** Besides the session and `telegram-keys`, the bridge keeps
two files in the key directory:

| File | Holds | When it is unreadable |
|---|---|---|
| `telegram-seen.json` | For each owned chat, the newest message id its last completed gap-fill pass saw | Set aside (also when a value is not a whole number) as `telegram-seen.json.unreadable`; each chat's next pass starts at its lowest id in the ledger (`intake.lowest`), so nothing is missed and the receipt index drops what is already recorded |
| `telegram-sends.json` | For each send in flight (an effect with an intent and no outcome), the chat's newest message id before its first message | Set aside as `telegram-sends.json.unreadable`; a send in flight with no entry stays in doubt, because Telegram's history cannot tell it from an earlier identical message of the account's own |

Each is written whole to a temporary file, flushed to disk, renamed into
place, and the directory flushed. An entry in `telegram-sends.json` is
dropped once the ledger settles its send, with its `effect.outcome`.

## Reading history for a turn

A turn cannot open the session (its sandbox denies the key directory), and
a second client on one session would be a second connection. So the
running bridge answers reads: `bridge.serve` starts `core.bridge.reads` on
`127.0.0.1:telegram_read_port` (`VALOR_TELEGRAM_READ_PORT`, 8712) once it
holds the bridge lock, and a turn's `valor-telegram read` asks it.
`GET /history?chat=<id>&q=<text>&limit=<n>&before=<id>` answers the chat's
messages newest first (`Wire.history`, with `q` passed as Telegram's own
server-side search), at most 100, each with `id`, `sent_at`, `sender_id`,
`sender_name`, `out`, `reply_to`, `text`, and `media` kind and name;
service messages are left out. A malformed id answers 400, a wire error
503, each with its sentence. It is a `read`: nothing is sent or marked
read, and nothing is recorded.

To find a chat's id, the same server answers two listings, and
`valor-telegram chats` and `valor-telegram members CHAT` ask them (Tom
added Valor to a group and asked for it in a project, and no turn could
name it: 2026-12-21 and 2026-12-29). `GET /chats?q=<text>&limit=<n>` gives
every chat Valor's account is in (`Wire.dialogs`, Telethon's
`get_dialogs`, archived chats included), newest active first, each with
`id` (the marked id a project's spec and the ledger use), `title`, `kind`
(`dm`, `group` for a basic group or supergroup, or `channel`) and
`last_active` (its newest message's time); `q` keeps titles containing it,
before the limit. `GET /members?chat=<id>&q=<text>&limit=<n>` gives a
chat's members (`Wire.members`, Telethon's `get_participants`, `q` passed
as Telegram's own member search), each with `id`, `name`, `username` and
`bot`; a channel Valor does not administer answers 503 with Telegram's
refusal. Each `limit` is 100 unless given, at most 1000; `/history` keeps
its 50 and 100. These list only metadata, the titles, ids and names that
pick a chat, for any chat, listed in a project or not. They read no
message and record nothing, and a chat still has to be listed in a
project's spec before the bridge receives anything from it (Tom,
2026-12-03: Telegram chats "still require explicit whitelisting in order
to even read"). The Slack bridge defines neither, so its server answers
`/history` alone.

## How a message becomes work

None of this runs in the bridge. It is described here because it is what the
bridge's records feed, and the bridge's fields are shaped for it.

### Replies: decided by the kernel

In Tom's own chat every message of his from his verified `sender_id`
binds to the chat's session, a reply under any post included (Tom's grant
of 2026-11-01: his questions in a routine report's thread had been bound
as feedback and never answered). A reply under one of Valor's posts
carries the post (`replying_to`: its text, and its task when that is no
chat session); the session reads it quoted under the message, and that
task then reports to the session (`tasks.reporting`), so the session
answers it (`task.answer`, `question.answered`) or steers it
(`task.steer`, `feedback.given` on finished work).

`question.answered` and `feedback.given` carry `provenance` with `by`,
`via`, `at`, and `role_played`. A stand-in speaking for Tom does so through
the command line with `--role-played`, never through Tom's account. The
demonstration's fifth finding is why both fields exist: rows 177 and 207
both read `"by": "tom"` and 207 was role-played (rebuild-demonstration.md,
Kernel findings, item 5).

Stop binds by structure, a verified sender with a fixed token, because it
decides what may happen. In Tom's own chat an exact `stop` from Tom stops
at once the task whose post it replies under, else every open task that
reports to the session, and reaches the session as a steer so it knows; it
never stops the session. A team chat's `stop` is a message to its session
like any other. A classifier decides what a thing is; it never decides
what a thing may do. A message whose binding fails is reported to the
session that would have had it (`notices.request`, kind `binding`). How an
act leaves belongs to [architecture.md](../architecture.md).

### Chat sessions: one per chat, every message a steer

A group chat a project spec lists (other than Tom's own) is a team chat
(`intake.team_spec`), as the old system's listed groups were; so is
someone else's DM a spec lists (`valor.toml` lists the old system's DM
whitelist), never mentions only. Each has one
long-lived chat session (Tom, 2026-10-16: "more like Hermes agent
system"): a task naming the chat (`Brief.chat`), started by its first
message with the chat's last 20 recorded messages, and resumed for every
message after, anyone's, with no rights by sender. A message that wakes it
is a steer; in a chat the spec lists under `mentions` (most team chats)
only one naming Valor ("valor", "@valor", "@valorengels", or a Slack tag of Valor, which the Slack bridge labels `<@U..|valor>`) or replying to his post
wakes it, the post replied to or any up its reply chain (`thread`, which
the bridge fetches from Telegram), and the rest are heard
(`message.heard`, quiet) and reach it with the next. Each heard one is
then asked `intake.addressed` (`intake.address`, a kernel job): not named,
Valor stays out by default (Tom, 2026-12-03: "Waiting to be mentioned is
now fully a judgement call"). `engaged` steers the session with it as a
mention does (one the session already read gets its 👀 and done instead); `mistake` (one line would prevent a mistake) and `offer` (a
task like one the project's delivered tasks show he has done, its
`done_before`) steer it marked `not addressed to you` with why; `react`
owes it a done reaction; and `none`, an abstain or a failure leaves it
heard ([docs/plans/3138d3b5-addressed.md](../plans/3138d3b5-addressed.md)). Each turn's prompt is what came in since the last, with
when, who and message ids; a message that wakes it during a turn reaches
that turn after its current step, with the heard messages before it, and
one the turn did not take goes in at the next
([harnesses.md](../harnesses.md#steering-mid-turn)). A session may also
ask to be woken after a delay (`.valor/wake.md`, watching one of its
posts): if no reply to that post or message in its thread comes first, the
kernel steps it once the delay passes, with no new message
(`session.wake_due`), so a question it asked can end in "Anything I
missed? If not, I'll go ahead" when Tom stays silent. With `outcome
post: <file>` it is stepped instead once that send has its outcome, for a
note it owes after the send lands. That holds for
work it builds, never for a send: a draft goes back as text in the
asker's voice, and a send outside the chat goes only when the asker says
send or on a standing say-so from Tom
([converse.md](../../skills/sdlc/converse.md)).

Each chat (a "room") may carry a description of what it is for, beside
where it is listed: a spec's `rooms` entry for its chat (every group and
DM a spec lists), an email thread's its project's `rooms.email`, and for
Tom's own chat (his Telegram and Slack DMs, his iMessage 1:1, his WhatsApp 1:1, the local chat) and any other
email thread, the text in `core/intake.py` (`TOMS_OWN_ROOM`, `EMAIL_ROOM`;
Tom, 2026-10-17: "each 'room' should have a description that anchors the
purpose"). Beside its room every chat carries a role, the spec's
`chat_roles` entry or the default (`chat_roles.email` for its email threads; Tom's own
chats are ops), whose guidance (`skills/sdlc/roles/<role>.md`,
`intake.role`) is rendered after `converse.md` on every dispatch; a room
and its role together are what Tom calls a "hat" (ONTOLOGIES.md). A chat
a spec takes with no `chat_roles` entry is an ops room (Tom, 2026-12-03:
"This ops role should be considered the default for all DMs and chat
groups"), but someone's Telegram DM, which is a teammate's
(Tom, 2026-12-04: "Make all DMs on Telegram (except with me) a teammate role, not ops"). Every chat has a role (Tom, 2026-12-04, on "no role": "It should be ops"). Telegram, iMessage and WhatsApp still receive
only the chats a spec lists (Tom, 2026-12-03: "still require explicit
whitelisting in order to even read"); only Slack catches unlisted
channels (slack.md). The rare `teammate` role, which Tom names for a
room, is a Q&A teammate's (Tom, 2026-12-03): it answers,
researches, synthesises and recommends, web search and filing GitHub
issues included; engineering requests go to the project's Eng chat and
other real work to its ops room, or a task under the project where it has
none (Tom, 2026-10-17; guidance, not a lock: no incident yet calls for
one). The room is the
Brief's `Room:` line, read on every dispatch (`intake.room`), so it rides
in the appended system prompt beside the persona and the corrections and
no compaction removes it; editing it reaches an open session at its next
turn, in that turn's news until the Brief is next written afresh
(docs/persona.md). A chat with none has only its opening's project and kind.

The session reads and dispatches (`skills/sdlc/converse.md`): it replies
with a send to the chat, threaded; stays quiet by sending nothing; and
starts, answers and stops tasks (`task.start`, `task.answer`,
`task.stop`, `tools/chat_tasks.py`), in its turn with `valor-record act`,
reading the outcome before it writes the reply that reports it. A task it started reports its
questions, deliveries and ends to the session (`child.reported`), never
to a chat; one started with `--in` another chat of the project (a product
room approving a build in its dev channel, [slack.md](slack.md)) is that
chat's session's child instead, reads that chat and reports there; the session answers what it can of a question, raises only the
rest in the chat, and passes one `task.answer`; a project's board session
(`board` in its spec) gets its tasks' questions in its board row instead,
and may answer or stop any task of the project wherever it started
([slack.md](slack.md)). Its workspace is the project's
checkout with no setup and no services, brought up to the project's
branch before each turn, so a reply waits only for the model. Its history
compacts when the session chooses (Tom, 2026-10-17: "you control your own
compaction"): its prompt gives its context size as it passes 150k, 250k,
350k, 450k, 550k and 600k tokens, it compacts at a natural break by leaving
`.valor/compact.md`, and only past 650k is it compacted for it. Each time
it becomes one summary that keeps who is who, open asks, tasks in flight
and promises, quotes the chat's human messages verbatim, newest first,
and ends with the recent tail; an email thread's also carries its opening
forward, a Telegram or Slack chat's does not (`skills/sdlc/compact.md`,
docs/harnesses.md). A compacted message is still in the chat
(`valor-telegram read`, `valor-slack read`) and in the ledger. Its sends owe no report.

Tom's own chat (the operator chat, his DM) has a chat session the same
way, under the project listing the chat, else `valor`; its opening says
it is Tom's own chat, a 1:1 with him, not a team chat, and its room is
running the business, Yudame first, engineering only when he starts it
(the operator group's own `rooms` entry wins there). Only Tom is heard
there, and every message of his, a reply under any post included, is the
session's next prompt. Root tasks that are no session report to the
operator chat's session (on a Mac whose specs do not list his DM, to the
record alone). So the work he asks for in his DM is a task the session starts,
which reports to the session, and the session tells him.

### Started tasks

A task starts when a chat session asks for one (`valor-record act start`, `task.start`, under the
project its `--project` names, one its Brief's `Repos:` line lists, else
the session's own; the child carries
the session's chat as `project.chat`, the chat it reads, or with `--in`
the named chat of the project, under that chat's session, opened if it
has none, and the `"context"` the session wrote for it: a few lines of
where it came from and what its room allows and forbids, rendered as its
Brief's `Context:` line on every turn), or from a
message of Tom's that is not a reply and has no chat session to go to: an
email, or a chat no project lists when there is no `valor` spec. Before
its first turn, the request-underspecification classifier
(`intake.underspecified`) reads the request: an underspecified request (a
one-line ask, an ask leaning on an example, an ask naming existing UI
without scope) goes to a clarify turn, and a precise one goes straight to
build. That classifier is a guard Tom granted, ledgered with its incidents
(fabrikam #894 in rebuild-demonstration.md, Attention log; a library project's #191
and #188 in rebuild-baseline.md, "What this says about the old SDLC
stages", Clarify), serving Mission items 3 and 6, a trial with no calendar expiry, weighed at the next model-change review.

A low-confidence call takes its judgement task's abstain route
([judgement-layer.md](../judgement-layer.md), Confidence gating) rather than
being acted on. Where that route reaches Tom it costs attention, so the
floor is set from the calibration record and the attention log, not once.

A task started from a message takes the effect ceiling `act`, and a chat
session's task takes its session's (`act`), set in the kernel and never
from the message text, which would let a classifier set
authority (Tom, 2026-10-01); its pushes, sends, and merge leave at request. It runs on the `frontier` seat, like any task that goes
through the SDLC (`core/intake.py`, `_start`).

A correction or exemplar is content, rendered into turns. It never widens a
ceiling. That changes only through
`core/` commands.

### Other people

In Tom's own chat only Tom is heard: anyone else's message there is
recorded as `message.received` and binds to nothing, as does a DM no spec
lists. In a team chat everyone is heard, through its chat session (above).

## Sending

**Verbatim.** The bridge sends the payload's text as it is, with the reply
target and files the payload names. Persona rendering happens in `core/`
before the request, so the digest is of the final text. A bridge that
reformatted, trimmed, or prefixed a message would send something no one
requested.

**Length.** Telegram refuses a text message over 4,096 UTF-16 code units
after entity parsing. A longer text is sent as consecutive messages
(`split_text`), each within the limit, broken at a newline, else a space;
the bytes are unchanged, so the digest still holds. A file over 2000 MiB
is refused when it is requested.

**Voice notes.** A file named `*.ogg` (Opus, as the present skill's `tts.py` writes it) is
sent as a voice note: mime `audio/ogg`, an audio attribute with `voice`
set and its length in seconds (from the last Ogg page's granule
position), and its file name. Every other file goes as a document.

**Idempotency.** MTProto's send request carries a `random_id` the server
uses to detect a repeated send. The performer derives it from the broker's
idempotency key and the message's place in the send, so a resend of the
same effect is refused by Telegram as a duplicate rather than delivered
twice. Before a send's first message, the bridge records the chat's
newest message id under the effect id in `telegram-sends.json`.
`lookup` reconciles a dangling intent by reading the chat's history above
that id (message ids in a chat only grow) and keeping the account's own
messages, skipping ids already recorded as sent, and matching each
message of the send on its full text (trimmed, as Telegram trims), or its
file name and size (a voice note, which Telegram may keep without its
name, by kind and size), with its reply target and topic. History, not search,
since search reads an index that can lag a send. Clock skew between the
Mac and Telegram cannot hide a message, since no date is read. A key with
no record was never sent, since the record precedes the first message, so
its lookup finds nothing, and so does a record above which no message of
the send is on screen: that answer is final. A send whose record was lost
with its file is the exception and stays in doubt (Local state). Two matches for
one message is `broker.Unknown`: nothing is concluded. When some of a
split send's messages are on screen and the rest are not, `lookup` sends
the rest, each under its own `random_id`, and the send settles as done:
the request was for the whole, and a message Telegram already holds is refused
as a duplicate rather than shown twice. If a file of the send is gone or
Telegram refuses to finish it, the send settles as done with the messages
on screen. The outcome records `chat_id` and
`message_id`, which is how a later reply to the sent message binds back to
its task.

**One attempt.** `perform` makes one delivery attempt. A flood wait or a
refusal on the first message, or no connection for it, returns a failed
outcome with the reason (`NotConnected` when there is no connection) and,
for a flood wait, the wait time, which later requests wait out. A flood wait on a later message, once earlier ones are on
screen, is waited out for exactly the seconds Telegram gives, and the
send goes on. A
connection lost after a request was written is `broker.Unknown`: no
outcome, and the outbox's reconcile settles it through `lookup`. Sending again is a new request. The bridge keeps no retry loop, dead-letter queue, or resend
schedule.

## Stop and recovery

A stopped task's released sends are refused by `broker.release`, which
reads the `task.stopped` fence and records each refused once. A bridge process killed at any
point loses nothing: an unacknowledged inbound message replays and lands
once; a send killed after its intent is reconciled by `lookup` on restart; a
send killed before its intent was never sent and is still in the outbox.

launchd runs the bridge as a resident process and restarts it if it exits.
Its resident memory counts against the RAM plan in
[machine.md](../machine.md).

## What the bridge never does

- **Routing.** It does not decide which task, workspace, or repository a
  message belongs to, or whether a message deserves a response.
- **Triage or judgement.** It does not classify intent, detect requests,
  screen for prompt injection, or rank urgency. Inbound text is data [7]; the
  judgement layer reads it and the kernel decides what it may do.
- **Persona rewriting.** It does not draft, rephrase, shorten, prefix, or
  add links to outbound text.
- **Retries.** A failed send stays failed until a new request.
- **Lifecycle signalling.** It posts no typing indicators or progress
  messages of its own, and places no reaction the kernel did not request.
  Progress Tom needs comes from a chat session's send; the reactions above
  are rows `core/` writes.
- **State of its own.** It keeps no queue, deduplication store, session map,
  or message history outside the ledger. Its only local state is the
  MTProto session, the two files under Receiving, the downloaded files,
  and a flood wait held in memory.

## Conforming an implementation

An implementation conforms to the port when:

1. **It keeps the transport.** The MTProto client and sign-in, the event
   handler for new messages, reply-chain fetching, media download, and
   sending text and files. These are I/O and stay.
2. **Its handler ends at `intake.receive`.** Everything a handler does after
   building the record (choosing a project or session, deciding whether to
   respond, steering, classifying intent, starting a session, writing
   memory, reacting with emoji) moves to `core/` or is removed.
3. **Its sends are performers.** A function that sends a message becomes
   `perform`, with `random_id` derived from the key, plus a `lookup`. A
   relay that pops messages from a queue becomes the outbox loop over
   released effects. Retry counters, dead-letter routing, and requeueing are
   removed.
4. **Its ids go to the ledger.** Sent message ids are recorded in
   `effect.outcome` rows, and received ids in
   `message.received`. Any other store mapping messages to sessions is
   removed.
5. **It imports only `core/` ports.** No settings module, model, or helper
   from outside `core/`, and nothing from another bridge.
6. **It passes the integration tests** in `tests/`: the fake Telegram server as its
   own process, the bridge killed by its pid, real Telegram test servers
   with test accounts (`tests/test_live_telegram_dc.py`), and a real
   Postgres. A message replayed after a kill lands
   once; a send killed after its intent is reconciled and not repeated; a
   reply of Tom's in his own chat binds to its session.

## Gaps

- **`random_id` duplicate behaviour.** That Telegram refuses a repeated
  `random_id` from a user account, rather than silently delivering again,
  is what `tests/test_live_telegram_dc.py` checks on the test servers. The
  broker never performs one effect twice, so it is defence in depth.

## As built

`bridges/telegram/`, run as `python -m bridges.telegram run` by the launchd
job `com.valor.kernel.telegram` that `--plist` prints.

| Module | Does |
|---|---|
| `wire.py` | The only module importing Telethon: one client with sequential updates, no automatic flood sleep, reconnect, or request retry; raw `SendMessageRequest` and `SendMediaRequest` with a given `random_id`, no parse mode, no link preview; `SendReactionRequest` for a reaction |
| `inbound.py` | One message to the `Inbound` fields: raw `message.message`, the forum topic and reply target, the reply chain to its root, files by sha256 with no timer of their own |
| `gap.py`, `bridge.py` | Gap fill on connect and in `tick()`; the live handler, which drops the connection when `receive` fails so the next connect's fill takes the message, and runs a message with a file as its own task; one `serve_tick_s` between connects after a failure; the outbox loop; dropping settled send records; SIGTERM lets an in-flight send and its outcome finish |
| `send.py` | `telegram.send_message` perform and lookup, and a reaction, marked through `outbox.reacted` |
| `state.py` | The bridge's own files beside the session: `telegram-seen.json` (the newest id each chat's last gap-fill pass saw) and `telegram-sends.json` (each send in flight and the newest id in its chat before its first message), each written whole, flushed, and renamed into place; an unreadable one set aside |
| `kernel.py` | The port gathered into one object, so the bridge imports only `core.bridge`, `core.intake`, `core.broker`, `core.settings`, `core.db`, and `core.credentials` |
| `login.py`, `__main__.py` | `login` (Tom types the code and password; nothing stores them; `--test-dc` signs in on Telegram's test servers), `keys` (copies `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` from the vault into `telegram-keys`), `run`, `--plist` |

Nothing the bridge prints holds any part of the API hash.
