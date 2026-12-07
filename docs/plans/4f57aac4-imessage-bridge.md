# iMessage as a comms channel: the basic bridge (P-051)

**Why.** Tom, #valor-product, 2026-12-02 15:29 UTC: "we need imessage support as an additional comms
channel alongside telegram and slack ... using Valor's icloud and imessage account on the Mac's and
iphone." No iMessage code exists on main or at `old-system`. Observed on the main Mac, 2026-12-02: Messages
is signed in to Valor's Apple ID, and `~/Library/Messages/chat.db` is readable (818 messages). Tom's 1:1
reaches the account's email address, and his last message there is from 15:33 UTC today ("ping me here when
you're active"). The account's phone number comes through the iPhone. Lane bet, value high, appetite medium.

**Mechanism: reuse `imsg`** (openclaw/imsg, MIT, `brew install steipete/tap/imsg`, active 2026-11-30). It
reads `chat.db` read-only, streams new rows with `imsg watch --json --attachments --since-rowid N`, and sends
text and files with `imsg send` through Messages' AppleScript (`--to <handle>` for a 1:1, `--chat-guid` for a
group). It verifies receipts and reports `not_started` / `may_have_completed`. It uses no private framework
and no relay: everything stays on the Mac. Writing our own reader for `chat.db`'s `attributedBody` and
attachment joins would duplicate it.

**Build.**
1. **Channel row** (`core/channels.py`): `imessage`. A chat id is the other person's handle for a 1:1 (an
   email lowercased, a phone in E.164) or the group's `chat_guid` (contains `;+;`), kept exactly (`case="keep"`;
   the bridge lowercases an email). `group()` is true for a guid. `replies=True`, `threaded=False`,
   `reacts=False`. A record is `verified` when its chat's service is iMessage (Apple authenticates the
   sender), read from `headers.service` by an `imessage` entry in `intake.VERIFY`. An SMS/RCS row carries
   `verified: false`. It is
   received like any row in a listed chat, so a forged SMS from Tom's number is not Tom.
2. **Intake** (`core/intake.py`, `core/settings.py`): `operator_imessage` (`VALOR_OPERATOR_IMESSAGE`, Tom's
   handles, comma-separated, in the vault env, never in the repo). `_toms_own` and `_from_operator` learn the
   channel. `owned`/`owns` need no change: a chat is received only when a spec on this Mac lists it. That is
   how "exactly one Mac" holds when all four Macs see every message. Groups use `mentions` and `MENTION`
   unchanged.
3. **Send type** (`core/bridge.py`): `imessage.send_message`, `act`, target the chat id, payload `text`,
   `reply_to` (accepted, sent as a plain message), `files` [{path, sha256}]. Offered to chat sessions like
   `slack.send_message`. A `LIMITS` row with no text split and no file cap beyond Messages' own. Files are
   sized by `_size_refusal`; `_refuse_imessage` is the port's payload contract, word for word what
   `_refuse_telegram` and `_refuse_slack` check (string fields, not both empty), not a new guard.
4. **The bridge** (`bridges/imessage/`, under `bridge.serve`), on one `imsg rpc` child (JSON-RPC over stdio):
   - `rpc.py`: the child; a call's answer or error, and its notifications in order.
   - `__init__.py`: receiving and sending side by side, either ending the bridge. Receiving: `watch.subscribe`
     from the rowid cursor (`imessage-cursor.json`, saved only after `intake.receive` commits); each new
     row from someone else in a chat this Mac owns becomes an `Inbound` (`message_id` = guid, `reply_to` =
     `reply_to_guid`, `sender_id` = the handle), its service read from `chat.db` by guid; files copied by
     sha256 into `inbound_dir/imessage` and audio transcribed; edits, unsends and from-me rows skipped.
     Sending: each file read once and refused on a sha256 mismatch; `send` to `to` (a handle) or
     `chat_guid`, the text then each file; the outcome lists each sent guid, so a reply to one binds, and
     `unsent` names a later part that did not go. `lookup` settles a dangling intent from
     `messages.search` (a from-me row in the chat after `since` with the same text).
   - `__main__.py`: `run | --plist`, launchd label `com.valor.kernel.imessage`, added to `core/rollout.py
     BRIDGES` so a rollout restarts it. Every update installs and loads the job where a spec placed on the
     Mac lists an `imessage:` chat (`permissions.imessage`, sharing Slack's steps), so it is not made by
     hand. `VALOR_OPERATOR_IMESSAGE` joins `core serve`'s `PLIST_ENV`. `imsg` is its notarized release in `~/.local/lib/imsg` (Homebrew's build needs newer Command Line Tools).
5. **Docs.** New `docs/bridges/imessage.md` covers the port facts, the account, which Mac, permissions,
   what the iPhone is for and the gaps. `bridges/README.md` and the `docs/bridges/telegram.md` port tables
   get one row each. `projects/README.md` gets the `imessage:<handle or group guid>` entry. `docs/rollout.md`
   gets the install step.
6. **Private config** (not committed): `valor.toml` lists Tom's handle and one test group (in `mentions`,
   role `teammate`). The vault env gets `VALOR_OPERATOR_IMESSAGE`. Installed on the main Mac only: it receives
   Tom's chats. Another Mac gets the job when one of its projects lists an iMessage chat.

**Which Mac, permissions, iPhone.** The main Mac. Someone must be at the main Mac once: to grant Full Disk Access
to the job's executables (`imsg`, and the bridge's Python if TCC attributes it there), and to click Allow on
"… wants to control Messages" at the first send. A turn's sandbox cannot do it (`osascript` here got
-10004). The builder confirms which binary TCC names, from the launchd job, and puts it in the doc. The
iPhone is needed only for the phone number (iMessage on the number, SMS forwarding). The email address
works without it.

**Out of scope.** Tapbacks, typing, read receipts, voice-message bubbles, effects, and SMS-specific handling.
These wait on 21f9fc83bdc9. Catching unlisted chats (no `imessage:*`): the daily-briefing 1:1 from another
agent's number would otherwise get replies. The bridge on the other three Macs. No new check, gate or guard.

**Stakes.** A wrong chat id or a double receive puts Valor's reply in the wrong conversation, or sends it
twice, under his own name. It is reversible: stop the job.

**Tests** (fake `imsg` that prints NDJSON and records argv; no real Messages):
- A 1:1 iMessage row becomes one `Inbound` (handle normalised, guid id, text from the row).
- A group row gets the guid chat id, `chat_kind` group, and `group()` true.
- An SMS row is `verified: false`, so it is not Tom's even from his number.
- From-me, edited, unsent and reaction rows are skipped. A row in an unlisted chat is not received.
- The cursor advances only after receive commits. A replay lands once.
- An attachment is copied by sha256; one missing on disk is `skipped` with the reason.
- In a `mentions` group: quiet without "Valor", a task with it (intake, channel `imessage`).
- Tom's handle (email in any case, phone) is `_toms_own` and `_from_operator`.
- Performer: a 1:1 uses `--to`, a group `--chat-guid`, files attach as `--file`. A sha mismatch sends
  nothing. `may_have_completed` leaves an intent that `lookup` settles from history. `not_started` is a
  refused outcome.
- Rollout lists the job. The bloat test passes.

**Acceptance (live, Tom).** From his phone, Tom messages valor.engels@pm.me and gets one reply from the
main Mac. He sends a photo and gets a file back. In the test group, a message without "Valor" gets nothing,
and one with it gets a reply.
