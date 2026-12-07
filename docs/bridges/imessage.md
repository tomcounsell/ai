# iMessage bridge

The iMessage bridge connects Valor's own Apple ID, signed in to Messages on a
Mac, to `core/`. It records each message as an `Inbound` and sends the
messages the broker releases. It conforms to the bridge port in
[telegram.md](telegram.md#the-bridge-port). This doc covers what is
particular to iMessage. Tom asked for it on 2026-12-02 ("imessage support as
an additional comms channel alongside telegram and slack ... using Valor's
icloud and imessage account on the Mac's and iphone"), and its plan is
[4f57aac4-imessage-bridge.md](../plans/4f57aac4-imessage-bridge.md).

**Status.** Built in `bridges/imessage/`. `python -m bridges.imessage run` runs
it under `bridge.serve`, and `--plist` prints its launchd job,
`com.valor.kernel.imessage`. It is the basic bridge: text and files both
ways, a chat session per conversation. Tapbacks, inline replies, typing
indicators, read receipts, voice-message bubbles and message effects wait on
the Instinct research (task 21f9fc83bdc9).

## What it serves

| Mechanism | Serves |
|---|---|
| Valor's own Apple ID, on the Mac's own Messages, with no relay | Mission item 1: work arrives the way the people around Tom already send it |
| Tom's handles start, answer, steer and stop work, as on Telegram | Mission item 1; Constraint "Reliable stop, recovery, and correction" |
| Every send an `act` effect, with its message guid recorded in the outcome | Constraint "Bounded authority, metered spending" |
| The cursor saved only after the ledger commits; a send in doubt found by its text | Constraint "Reliable stop, recovery, and correction": nothing lost or sent twice |

## The account and the mechanism

The account is Valor's Apple ID, already signed in to Messages on every Mac.
It reaches people at its email address and at Valor's phone number, which
the iPhone carries. The bridge does not write its own reader for Messages'
database: it runs [`imsg`](https://github.com/openclaw/imsg) (MIT) as one long-lived child, `imsg rpc`, speaking JSON-RPC over stdio
(`bridges/rpc.py`, shared with the WhatsApp bridge). imsg reads `~/Library/Messages/chat.db`
read-only and sends through Messages' own AppleScript. It loads no private
framework, so nothing needs SIP turned off. `VALOR_IMSG` names the binary,
`~/.local/lib/imsg/imsg` by default: the release's zip (`imsg-macos.zip`,
notarized, Developer ID Peter Steinberger, Y5PE65HELJ), its sha256 checked
against the release's `SHA256SUMS` and unzipped there whole, since the
binary reads the bundles beside it. Homebrew's `steipete/tap/imsg` builds
from source and needs Command Line Tools for macOS 26, which the main Mac did
not have on 2026-12-03, so the bridge does not use it. The main Mac has 0.21.1.

**What the iPhone is for.** It is needed only for the phone number. An
iMessage to Valor's email address reaches the Macs with the iPhone off. One
to the phone number reaches the Macs while the number is registered to the
Apple ID, which the iPhone keeps up. SMS from non-Apple phones reaches a Mac
only through the iPhone's Text Message Forwarding. Nothing in the bridge
talks to the iPhone.

**Permissions.** The job runs through Valor.app (`core/permissions.py`). Its
Full Disk Access covers reading `chat.db`, and its Automation of Messages
covers sending. `python -m core permissions` asks for both at the Mac, and
every Mac has them since that setup. The main Mac's privacy database showed
both allowed on 2026-12-02. A process outside Valor.app, such as a turn's
sandbox, is refused (`osascript` there gets -10004).

## Which Mac

One Apple ID on four Macs means every Mac's Messages gets every message.
Each bridge watches everything and records only the chats its Mac owns
(`intake.owns`). A chat is owned by the Mac its project's spec is placed on,
the spec's `machine` ([projects/README.md](../../projects/README.md)), as on
Slack. So exactly one Mac receives and answers a chat. Tom's 1:1 is listed in
the private `valor.toml`, placed on the main Mac. Every update installs and
loads the job on a Mac where a spec placed there lists an `imessage:` chat
(`permissions.imessage`), and on no other Mac. A rollout restarts the bridge
when its code changes (`rollout.BRIDGES`).

## Chats and ids

| Port field | iMessage |
|---|---|
| `chat_id` | A 1:1's other handle: an email lowercased, a phone as Messages writes it (E.164). A group's chat guid (`any;+;chat...`), kept exactly, since Messages is sent to by it |
| `chat_kind` | `dm` or `group` (a guid with `;+;`, `channels.group`) |
| `message_id` | The message guid, the same on every device |
| `sender_id` | The sender's handle, written the same way |
| `reply_to`, `thread` | An inline reply's parent guid, and its text when Messages holds it |
| `headers.service` | The message's own service, `iMessage` or `SMS`, read from `chat.db` by its guid (imsg's message carries none) |
| `attachments` | Each file copied from Messages into `VALOR_INBOUND/imessage/`, named by its sha256; audio transcribed as on Telegram; a file Messages no longer holds is `skipped` |

A project lists a chat as `imessage:<handle>` or `imessage:<chat guid>`, as
written above. `rooms`, `chat_roles` and `mentions` work as for any chat. A
group is a team chat: list it in `mentions` and it stays quiet until a
message names Valor or replies to one of his messages. To find a new group's
guid, run `imsg chats --json` on the Mac.

**Tom.** `VALOR_OPERATOR_IMESSAGE` lists Tom's handles, comma-separated, in
the kernel's job (`core serve`'s `PLIST_ENV`). A message from one of them in
his 1:1 is Tom's own chat (`intake._toms_own`), where every message wakes
the session and an exact `stop` stops. **Verified.** Apple authenticates an
iMessage sender, but not an SMS one. A record is verified only when the
message itself came over iMessage (`intake.VERIFY`). Its chat's service is
not enough: Messages keys a 1:1 by the handle (`any;-;<handle>`), so one chat
can hold both. An SMS from Tom's number is
someone's message in the chat, never Tom's.

## Receiving

The bridge subscribes to imsg's watch from the rowid saved in
`imessage-cursor.json`, in the kernel key directory. With no cursor it
starts at the newest message. For each new row it skips Valor's own
messages, sent from any Mac or device, and rows in chats this Mac does not
own. It records the rest, then saves the cursor. A crash between the two
replays the row, and the port's unique index absorbs it. Edits and unsends
reuse an old row and are skipped. When imsg's buffer overflows, the bridge
resubscribes from the rowid imsg names. Receiving and sending run side by side.
When the child exits, whichever stops first ends the bridge, even with
nothing to send, and launchd starts it again.

## Sending

`imessage.send_message`: target the chat id, payload `{text, reply_to,
files: [{path, sha256}]}`. The text goes as one message, then each file as
its own, through imsg's `send`: a 1:1 to the handle, a group to its guid.
`reply_to` is accepted and sent as a plain message, since inline replies
need imsg's private-framework helper. Each file is read once, refused when
its sha256 differs from the request, and copied to a private temporary file
that imsg stages for Messages. The outcome lists each message's guid,
which is how a reply to Valor's message binds to its session.

imsg says whether a failed send may have gone (`retry_safe`, or its codes
-32001 and -32004). If it may have gone, the outcome is `broker.Unknown`.
If the first part never started, the send failed. If a later part never
started, the send ends with the parts that went, and its outcome's
`unsent` names the part, of how many, and imsg's reason, so the session can
say the file did not go. `lookup` searches
Messages for the text among Valor's own messages in the target chat since
the intent. A send of files alone is never found, so it is `failed` once ten
minutes have passed.

## Gaps

- An unlisted chat is not received; there is no `imessage:*`.
- `valor-imessage read` does not exist; a chat's history is the ledger's.
- Reactions on Valor's messages, typing, read receipts and threaded replies
  are not sent or read (task 21f9fc83bdc9).

## As built

`bridges/imessage/__init__.py` (the bridge: receive, perform, lookup),
`bridges/rpc.py` (the child), `__main__.py` (`run`, `--plist`);
`tests/test_imessage.py` over a stand-in for imsg
(`tests/fixtures/fake_imsg.py`).
