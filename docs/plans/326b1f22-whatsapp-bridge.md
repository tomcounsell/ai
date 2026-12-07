# WhatsApp as a comms channel (P-056)

**Why.** Tom, #valor-product, 2026-12-07 10:10 UTC: "We need to add WhatsApp as an additional comms channel
next to iMessage and email. it should work with the same read restrictions as those ... lean heavily on the
Nous Research Hermes agent for best practices for integration." No WhatsApp code exists on main or at
`old-system`. Value high, appetite medium (2-3 days, like P-051). The model is
[imessage.md](../bridges/imessage.md).

**Hermes, read first** (NousResearch/hermes-agent, MIT, commit 4519129, 2026-12-07; `scripts/whatsapp-bridge/`,
`plugins/platforms/whatsapp/`, `gateway/whatsapp_identity.py`, `gateway/platforms/whatsapp_common.py`).
Hermes runs a Node child on Baileys (`@whiskeysockets/baileys` 7.0.0-rc13) as a *linked device*, with Meta's
Cloud API as a separate plugin. **Taken**, cited in the code: the Baileys pin and socket options
(`markOnlineOnConnect:false`, `syncFullHistory:false`, the `getMessage` placeholder Baileys 7 needs for retry
receipts, `bridge.js:488-505`); creds in `useMultiFileAuthState`, saved on `creds.update`, dir 0700; the Web
version fetch with the default as fallback (`bridge_helpers.js:841-893`); reconnect delays, 405 never a logout,
`loggedOut` exits (`bridge.js:551`, `bridge_helpers.js:807-820`); the decrypt-failure health count
(`session_health.js`); LID senders resolved to the phone form (`participantAlt`/`remoteJidAlt`,
`whatsapp_identity.py:99-174`); `:device` stripped from ids; media by `downloadMediaMessage`; a voice note sent
as `{audio, mimetype:'audio/ogg; codecs=opus', ptt:true}` (`bridge.js:1132-1159`); sends serialised, 300 ms
apart (`bridge.js:180-240`, #33360); status/broadcast/newsletter chats dropped; markdown to WhatsApp marks
(`whatsapp_common.py:278-296`). Ban practice: a dedicated number, never message someone who has not written
first, no bulk. **Where we differ:** stdio JSON-RPC child like `imsg`, not localhost HTTP + bearer token (no
port, pidfile or token: Hermes's port-release and pidfile fixes don't arise); the listed-chat decision is
`intake.owns` in Python *before* any download, where Hermes's open policies download first; a cursor on disk
and the ledger's unique index, where Hermes's queue is in memory (100, oldest dropped) with no dedup; pairing
by phone-number code (`requestPairingCode`), which Hermes lacks, so nobody stands at the Mac. **Not chosen:**
Cloud API (Meta business verification, a public webhook, templates outside 24 h, cannot be a personal
number); whatsmeow CLIs such as `wacli` (they store every chat's messages, which breaks the read rule).

**Build.**
1. **Channel row** `whatsapp` (`core/channels.py`): a 1:1 id is the person's phone in E.164 (`+<digits>`),
   a group's `<id>@g.us`; `group()` is true for `@g.us`. `verified=True` (Signal authenticates the sending
   account), `replies=True`, `threaded=False`, `reacts=False`. An unresolved `@lid` 1:1 (no `remoteJidAlt`, no LID mapping on disk) matches no spec and is dropped; the
   bridge logs a count-only line (`whatsapp: dropped N unresolved-LID rows`, no id) so a silent drop of Tom's
   chat shows in the live acceptance.
2. **Intake** (`core/intake.py`, `core/settings.py`): `operator_whatsapp` (`VALOR_OPERATOR_WHATSAPP`, in the
   vault env and `core serve`'s `PLIST_ENV`); `_toms_own`, `_from_operator` learn it. `owns`/`MENTION` unchanged.
3. **Send type** `whatsapp.send_message` (`core/bridge.py`), `act`, target the chat id, payload `text`,
   `reply_to`, `files` [{path, sha256}]; a `_refuse_whatsapp` that is the port's payload contract word for word;
   `LIMITS` row like iMessage's; offered to chat sessions; `core/limit.py`, `core/reactions.py SENDS`.
4. **The child** `bridges/whatsapp/child/` (`package.json` + lockfile, `wa.mjs`): thin. Node is found by
   `settings.node` (`VALOR_NODE`, default `binaries.which("node")`, as `VALOR_IMSG` and git); the job's argv
   is that absolute path and `wa.mjs`, so launchd's bare PATH does not matter. Installed by `rollout.sync`,
   after `uv sync --frozen`, only on a Mac where a spec placed there lists a `whatsapp:` chat (the condition
   `permissions.whatsapp` uses), so no other Mac's update depends on Node or npm: `npm ci` in the child's dir,
   with node's directory first on PATH, when the lockfile's sha256 differs from the one stamped in
   `node_modules/.valor-lock` (or it is missing), so a Baileys pin bump reaches that Mac; `permissions.whatsapp`
   runs the same function before loading the job on a new Mac. Node joins `docs/rollout.md`'s prerequisites.
   Notifications: `message` {id, upsert type, chat (phone form), lid, is_group, from_me, sender, push_name, ts, text,
   mentioned, quoted_id, quoted_text, media {kind, mime, name, bytes, ptt}} and `state` (open, reconnecting,
   logged_out, session_failing). Calls: `media.download {id, dir}` (from a 512-message memory map, like
   Hermes's store), `send {to, text | file, ptt, quoted_id, message_id}`; Valor's phone jid *and* LID come in the `open` state. It writes nothing but Baileys's
   creds; Baileys's pino logger is set to `level: "silent"` (Hermes uses pino too) and the child prints only
   states and counts, so no message text, jid or key reaches the job's log. No creds: it exits "not paired". `pair --phone` prints the
   code and writes a QR PNG fallback.
5. **The bridge** `bridges/whatsapp/` under `bridge.serve`, on `bridges/imessage/rpc.py`'s class moved to
   `bridges/rpc.py` (one stdio child mechanism for both). Receiving: from-me, status and unowned rows dropped
   before anything else, then every upsert but `notify` and all of `messaging-history.set` (a link's history
   sync and self-device copies are not work; offline messages after a reconnect arrive as `notify`). No
   timestamp cursor: WhatsApp's ts is the sender's, in seconds, and offline delivery is unordered across
   chats, so a ts cut would drop real messages. The server's offline queue is the replay, and the ledger's
   unique index on (channel, chat, message id) absorbs a replay. An owned row becomes an `Inbound`
   (`message_id` id, `reply_to` quoted id; an `@<digits>` of Valor's phone *or* LID in the text, and either
   jid in `mentioned`, written `@Valor` so `MENTION` matches), its media downloaded into
   `inbound_dir/whatsapp/<sha256>` and audio transcribed (`bridge.transcribe`). Sending: text, then each file
   (a `.ogg` a voice note, as on Telegram; images and video as media; the rest documents). Each part's id is
   in Baileys's own shape (`generateMessageIDV2`: `3EB0` + upper hex), the hex taken from sha256(intent key,
   part), so a resend carries the same id. Before merge, one live send of a repeated id to a test chat shows
   whether WhatsApp shows it once; the result goes in the doc and the code. `lookup`: a part among ids the
   child saw acked is present; otherwise `Unknown`, and absent after ten minutes only if that check passed.
   A `logged_out` state is logged to Sentry and ends the job.
6. **Job and docs.** `__main__.py` `run | pair | --plist`, label `com.valor.kernel.whatsapp`, `rollout.BRIDGES`,
   `permissions.whatsapp` (installed where a spec on this Mac lists a `whatsapp:` chat, as iMessage).
   `docs/bridges/whatsapp.md` (port table, account, pairing, Hermes taken/differs, gaps), one row each in
   `bridges/README.md`, `telegram.md`'s port tables, `projects/README.md`, `docs/rollout.md`, `tech-stack.md`.
7. **Private config** (never committed): `whatsapp:+<Tom's number>` in `valor.toml` on the main Mac;
   `VALOR_OPERATOR_WHATSAPP` in the vault env.

**Account and the people step.** Valor's own number, the iPhone that carries iMessage; never Tom's. Needs, once:
WhatsApp on that iPhone registered to the number (an SMS code), then whoever holds the iPhone types the
8-character code the main Mac prints (Linked devices > Link a device > Link with phone number instead). After
that the iPhone can be off, but WhatsApp logs a linked device out if the phone goes ~14 days unopened.

**Where this differs from the brief.** No saved cursor: WhatsApp's server is the queue, so "nothing lost or
sent twice" is held by `notify`-only intake and the unique index. **Out of scope.** Typing, read receipts, reactions, edits, polls, Hermes's text batching, chats on other Macs,
`whatsapp:*`. **Gaps named.** Baileys acks a message to WhatsApp as it decrypts it: a crash before the commit
loses that one message from the bridge (the iPhone still holds it). In a listed group every member's message
is recorded, as on iMessage. **Governance:** none added; the read rule is the existing `intake.owns`.

**Stakes.** A wrong chat id, a double send, or a read of an unlisted chat puts Valor's words in the wrong place
or breaks Tom's read rule, and heavy-handed use can get Valor's number banned from WhatsApp, which is hard to undo.

**Tests** (a Python fake child speaking the same lines, as `fake_imsg.py`; made-up numbers):
- A 1:1 row becomes one `Inbound`: E.164 chat id, LID sender resolved to phone, quoted id as `reply_to`.
- An unlisted 1:1 and an unlisted group: no row, no `media.download` call, no file, and its id absent from
  both the bridge's logging and the job's log file (the fake child writes there as `wa.mjs` would).
- A LID-only 1:1 row with no alt: dropped before any `media.download`, one count-only log line, no id in it.
- From-me, status/broadcast, `append` and history-set rows dropped; a replayed `notify` row lands once; two
  messages in the same second land; an older-ts message in one chat after a newer one in another lands.
- A `mentions` group: quiet without Valor; `@<Valor's number>`, `@<Valor's LID>` (with the LID in
  `mentioned`), and a reply to Valor's message each start work.
- Tom's number is `_toms_own` and `_from_operator`; someone else's is not.
- Media: a photo saved by sha256; a ptt note transcribed; a failed download is `skipped` with why.
- Send: text then files; `.ogg` goes `ptt`; a sha mismatch sends nothing; ids are `3EB0`-shaped and stable
  across a resend; lookup with no ack seen stays `Unknown` unless the resend check passed;
  `Gone` is `Unknown`; a later part's failure is named in `unsent`; a 1:1 is sent to `<digits>@s.whatsapp.net`.
- Rollout lists the job; `rollout.sync` on a Mac with no `whatsapp:` spec never calls npm; with one, `npm ci`
  runs with node's directory on PATH when the lock hash changes and not otherwise; the plist's argv starts
  with an absolute node path;
  permissions installs it only where a spec lists `whatsapp:`; bloat passes.

**Acceptance (live, Tom).** Tom messages Valor's WhatsApp from his phone and gets one reply from the main Mac; an
unlisted number's message leaves nothing in the ledger, inbound dir or log; a photo and a voice note go each
way; `launchctl kickstart -k` on the job reconnects without pairing. Done when Tom has used it.

**As built, where it departs.** `settings.node` already existed (`VALOR_NODE`, `/opt/homebrew/bin/node`, Pi's
node), so it is reused, not added. `npm ci` runs from `permissions.whatsapp` (every update's setup check,
already scoped to a Mac whose specs list `whatsapp:`) through `python -m bridges.whatsapp install`, not from
`rollout.sync`: `core/` imports no bridge, and the job is reloaded when the packages change. The live
resend check waits on pairing, so `lookup` keeps a send with no ack in doubt.
