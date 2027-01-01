# WhatsApp bridge

The WhatsApp bridge connects Valor's own WhatsApp account, linked to one Mac
as a device, to `core/`. It records each message in a chat this Mac owns as
an `Inbound` and sends the messages the broker releases. It conforms to the
bridge port in [telegram.md](telegram.md#the-bridge-port), and its model is
[imessage.md](imessage.md); this doc covers what is particular to WhatsApp.
Tom asked for it on 2026-12-07 ("add WhatsApp as an additional comms channel
next to iMessage and email. it should work with the same read restrictions
as those ... lean heavily on the Nous Research Hermes agent for best
practices"); its plan is
[326b1f22-whatsapp-bridge.md](../plans/326b1f22-whatsapp-bridge.md).

**Status.** Built in `bridges/whatsapp/`. `python -m bridges.whatsapp run`
runs it under `bridge.serve`, `pair` links the device, and `--plist` prints
its launchd job, `com.valor.kernel.whatsapp`. Text, photos, video, documents
and voice notes both ways, a chat session per conversation. Paired on the
main Mac (Valor the Cowboy) on 2026-12-09, with Tom's 1:1 listed in
`valor.toml`. Calls are neither carried nor answered: a linked device
cannot carry call audio, and which channels carry live audio is Tom's
rule in `persona/conduct.md` "Live audio" (Tom, 2026-12-14).

## What it serves

| Mechanism | Serves |
|---|---|
| Valor's own number, linked to one Mac, with no relay or business API | Mission item 1: work arrives the way the people around Tom already send it |
| Only listed chats read, decided before any media is fetched | Tom's read rule, the same as iMessage's and email's (`intake.owns`) |
| Every send an `act` effect, its message ids in the outcome | Constraint "Bounded authority, metered spending" |
| `notify` only, the ledger's unique index, ids a resend repeats | Constraint "Reliable stop, recovery, and correction": nothing lost or sent twice |

## Hermes, and where this differs

Read first: NousResearch/hermes-agent (MIT), commit 4519129, 2026-12-07:
`scripts/whatsapp-bridge/`, `plugins/platforms/whatsapp/`,
`gateway/whatsapp_identity.py`, `gateway/platforms/whatsapp_common.py`.
Hermes runs a Node child on Baileys as a linked device, and Meta's Cloud
API as a separate plugin. No code was copied; the practice was, and
`child/wa.mjs` cites each place:

- Baileys pinned at Hermes's `7.0.0-rc13` (six months in its use; 7.0.0
  final came out 2026-12-01 and 7.1.1 the day this was built).
- The socket: `markOnlineOnConnect: false`, `syncFullHistory: false`, and
  the `getMessage` placeholder Baileys 7 needs for retry receipts.
- WhatsApp's current Web build asked for on each connect, Baileys's own
  as the fallback.
- Reconnects: 1 s after WhatsApp's restart (515), backing off to 5 minutes
  while it refuses the build (405, never a logout), 3 s otherwise. A
  logout (401) moves the creds aside and exits; the job then says "not
  paired" once a minute until the device is linked again. "Replaced"
  (440, another client on the same creds) and "forbidden" (403) exit the
  child with its creds kept, and launchd starts it again after 60 s
  (`ThrottleInterval`): if another client really holds the creds, the two
  replace each other once a minute until one stops. Each exit is logged
  as an error (Sentry).
- Decrypt failures counted: five with no success since is
  `session_failing`, logged as an error (Sentry).
- A LID sender resolved to the phone number: the message's own alt jid,
  else Baileys's LID mapping.
- A voice note sent as `{audio, mimetype: "audio/ogg; codecs=opus", ptt:
  true}`; sends one at a time, 300 ms apart (Hermes #33360: overlapping
  sends crossed chats).
- Markdown's bold, strike, headings and links written as WhatsApp's marks,
  outside code.
- Ban practice: Valor's own number only, no bulk, and in practice a
  reply in a chat that wrote first. The bridge does not enforce the last:
  `whatsapp.send_message` takes any chat the account can reach, as
  iMessage's does; sessions reply in their own chat.

Where this differs, and why:

- **stdio JSON-RPC, not localhost HTTP.** The child speaks on its stdin and
  stdout through `bridges/rpc.py`, the iMessage bridge's mechanism, and
  its console output goes to stderr, so stdout carries JSON-RPC only. No
  port, bearer token or pidfile, so Hermes's port-release, pidfile and
  auth-proof fixes do not arise.
- **The read rule before any download.** Hermes's open policies download a
  group's media before its mention gate. Here the child hands every
  content message to the bridge without its media, and the bridge drops
  any chat this Mac does not own before asking for the media.
- **Nothing lost or doubled.** Hermes's queue is in memory (100, oldest
  dropped) with no dedup. Here each message is recorded as it arrives, and
  the ledger's unique index absorbs a redelivery.
- **Pairing by code.** Hermes pairs by QR (or passkey). Here `pair` asks
  WhatsApp for an 8-character code to type on the phone, so no one has to
  stand at the Mac; a QR PNG is written too, as the fallback.
- **The child logs states and counts only.** Baileys's logger is silent,
  and no text, jid or key reaches the job's log.

Not chosen: the **Cloud API** needs Meta business verification, a public
webhook, approved templates outside 24 hours, and cannot be a personal
number. **whatsmeow command-line tools** such as `wacli` store every chat's
messages on disk, which breaks the read rule.

## The account and pairing

The account is Valor's own WhatsApp, on Valor's own number, the iPhone that
carries the iMessage number. Never Tom's. Linking needs, once:

1. WhatsApp on that iPhone, registered to the number (WhatsApp texts a code
   to it).
2. On the main Mac, in a shell with the kernel's settings (ssh is enough; a
   turn cannot write the kernel key directory):
   `python -m bridges.whatsapp pair --phone +<Valor's number>`. It prints
   `code: ABCD-EFGH` and waits up to five minutes.
3. Whoever holds the iPhone: WhatsApp > Settings > Linked devices > Link a
   device > Link with phone number instead, and types the code. `pair`
   prints `paired`; the job connects within a minute. Scanning the QR
   PNG instead links the same way: a link by code or by QR counts as
   paired. On 2026-12-09 the phone refused both codes ("Couldn't link
   device") and the QR linked: `pair --phone "" --qr <png>` asks for no
   code and rewrites the PNG as each QR replaces the last. A pairing that
   did not finish leaves creds WhatsApp refuses (401); the next `pair`
   moves them aside (`whatsapp.unlinked-<ms>`) and starts fresh.

The creds are Baileys's multi-file state in the kernel key directory,
`whatsapp/` (0700). A restart reuses them: no pairing again. WhatsApp logs
a linked device out when the phone has not been online for about 14 days,
so the iPhone is opened at least that often. After a logout the child moves
the dead creds aside (`whatsapp.logged-out-<ms>`) and says "not paired"
until the device is linked again.

**Node.** The child runs on `settings.node` (`VALOR_NODE`,
`/opt/homebrew/bin/node`), the node Pi runs on, by its absolute path, since
launchd's PATH has no Homebrew. Its packages are pinned by
`child/package-lock.json`; every update runs `npm ci` there, with node's
directory first on PATH, when they were not installed from that lockfile
(the stamp `node_modules/.valor-lock`), and reloads the job
(`permissions.whatsapp` runs `python -m bridges.whatsapp install`). Only a Mac whose specs
list a `whatsapp:` chat runs npm. A kernel start ending a rollout runs
this before it restarts any bridge, so the new child never loads a
`node_modules` being rewritten (VALOR-QF, #3698).

## Which Mac

The device is linked to one Mac, and only that Mac's specs list WhatsApp
chats: Tom's 1:1 in the private `valor.toml`, placed on the main Mac. Every
update installs and loads the job where a spec placed on the Mac lists a
`whatsapp:` chat (`permissions.whatsapp`), and on no other Mac. A rollout
restarts the bridge when its code changes (`rollout.BRIDGES`).

## Chats and ids

| Port field | WhatsApp |
|---|---|
| `chat_id` | A 1:1's other person's phone in E.164 (`+<digits>`, the jid's user, its `:device` dropped); a group's jid (`<id>@g.us`) |
| `chat_kind` | `dm` or `group` (`@g.us`, `channels.group`) |
| `message_id` | WhatsApp's message id |
| `sender_id` | The sender's phone in E.164, resolved from a LID |
| `reply_to`, `thread` | The quoted message's id, and its text when it is text |
| `attachments` | Each photo, video, document, sticker or voice note fetched only for an owned chat, into `VALOR_INBOUND/whatsapp/`, named by its sha256; audio transcribed as on Telegram; one WhatsApp no longer serves is `skipped` |

A project lists a chat as `whatsapp:+<digits>` or `whatsapp:<id>@g.us`.
`rooms`, `chat_roles` and `mentions` work as for any chat. A group is a team
chat: list it in `mentions` and it stays quiet until a message names Valor
or quotes one of his. WhatsApp writes an @-mention as `@<digits>` of the
number or, in a LID-addressed group, of the LID; the bridge writes either
as `@Valor` (and adds it when the mention list names him), so the kernel's
mention rule sees it.

**Tom.** `VALOR_OPERATOR_WHATSAPP` lists Tom's numbers in E.164,
comma-separated, in `core serve`'s job (`PLIST_ENV`). A message from one in
his 1:1 is Tom's own chat (`intake._toms_own`).

## Receiving

The child hands each content message (text, or media; reactions, edits,
revokes and key-distribution stanzas are not content) as a `message` note
with its upsert type. The bridge drops, before anything else:

- every upsert but `notify`: a link's history and copies of Valor's own
  sends are not work, while messages held while the device was offline
  arrive as `notify` after a reconnect;
- Valor's own messages;
- a chat with no phone number or group id: a status, broadcast or
  newsletter, or a LID WhatsApp did not resolve. The last is counted in a
  line with no id ("N messages dropped from chats with no phone number"),
  so a 1:1 that is silently dropped shows;
- a chat this Mac does not own (`intake.owns`). Nothing of it is fetched,
  written or logged.

It records the rest. There is no cursor: WhatsApp's timestamps are the
sender's, in seconds, and offline delivery is not ordered across chats, so
a time cut would drop real messages. WhatsApp's server holds what the
device has not taken, and the port's unique index absorbs a redelivery.

## Sending

`whatsapp.send_message`: target the chat id, payload `{text, reply_to,
files: [{path, sha256}]}`. The text goes as one message, quoting `reply_to`
when the child still holds it, then each file as its own: an `.ogg` as a
voice note, `.jpg`/`.jpeg`/`.png`/`.webp` as a photo, `.mp4`/`.mov`/`.3gp`
as a video, anything else as a document. Each file is read once, refused
when its sha256 differs from the request, and staged as a private copy. A
1:1 is sent to `<digits>@s.whatsapp.net`.

Each part's id is `3EB0` and 18 upper hex digits, Baileys's own shape, the
hex taken from sha256 of the intent's key and the part's number, so a
resend carries the same id. Whether WhatsApp then shows it once has not
been tried on the live account. Trying it needs the linked device: one part sent twice with one id to a
chat Valor can see, and the chat looked at.

The child says whether a failed part may have gone (`retry_safe`). Not
connected: not started. If the first part never started, the send failed;
if a later one did not, the send ends with the parts that went and
`unsent`. A part that may have gone is `broker.Unknown`. `lookup` finds a
send by its first part's id among the ones WhatsApp acknowledged (the
child's memory, so not across a restart); otherwise the send stays in
doubt and is never resent. Calling it absent after a settling time waits
on the resend check.

## Gaps

- Baileys acknowledges a message to WhatsApp as it decrypts it. A crash
  between that and the record loses the message from the bridge; the
  phone still holds it.
- In a listed group, every member's message is recorded, as on iMessage.
- An unlisted chat is not received; there is no `whatsapp:*`.
- Typing, read receipts, reactions, edits, polls, and Hermes's merging of
  bursts into one turn are not built.

## As built

`bridges/whatsapp/__init__.py` (the bridge: receive, perform, lookup,
`install`), `child/wa.mjs` (the Baileys child, `run` and `pair`),
`child/stdio.mjs` (imported first, sends console output to stderr),
`child/linked.mjs` (whether the creds hold a completed link),
`child/package.json` and its lockfile, `__main__.py` (`run`, `pair`,
`install`, `--plist`); `bridges/rpc.py`, shared with iMessage; `tests/test_whatsapp.py`
over a stand-in for the child (`tests/fixtures/fake_wa.py`).
