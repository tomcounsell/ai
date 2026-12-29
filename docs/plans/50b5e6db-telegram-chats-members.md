# valor-telegram chats and members (task 50b5e6db)

Tom, #valor-dev, 2026-12-29. A turn can't find the id of a Telegram group Tom has just added Valor to. `valor-telegram read` reads a chat only by its id, and the bridge drops messages from chats no project owns (`bridges/telegram/bridge.py` `handle`, `kernel.owns`). This happened three times, most recently on 2026-12-21 and 2026-12-29. Each time, the #valor-dev session got the id by copying a bridge's session file over ssh and running Telethon by hand. This change adds the missing read. It adds no limit, and it records nothing.

## Build

1. **Wire** (`bridges/telegram/wire.py`). Add these to the `Wire` protocol and to `TelethonWire`:
   - `dialogs() -> list[Chat]`, using `client.get_dialogs()`, which is Telethon's list form of `iter_dialogs`.
   - `members(chat_id, *, limit, search) -> list[Member]`, using `client.get_participants(chat_id, limit=, search=)`, which is the list form of `iter_participants`.
   - Both go through `_call`, so a dropped connection is `NotConnected` and a refusal (a channel Valor isn't an admin of, an id it can't resolve) is `Refused`.
   - `Chat(id, title, kind, last_active)`:
     - `id` is `dialog.id`, the marked peer id the ledger uses.
     - `kind` is `dm` for `is_user`, `group` for `is_group` (megagroups included), and `channel` otherwise.
     - `last_active` is `dialog.date` in UTC, or None.
   - `Member(id, name, username, bot)`. `name` comes from the existing `_name`.
2. **Bridge** (`bridges/telegram/bridge.py`):
   - `TelegramBridge.chats(q, limit)` returns the dialogs newest-active first. `q` keeps titles that contain it, case-insensitive, and the limit applies after that filter.
   - `TelegramBridge.members(chat, q, limit)` parses the id the way `read` does: a bad id raises `ValueError`, which answers 400.
   - Neither method touches `intake`, `seen`, or the ledger.
3. **The one RPC** (`core/bridge.py` `reads`). The read server already answers `/history`. It gains `GET /chats?q=&limit=` and `GET /members?chat=&q=&limit=`.
   - `reads` takes the bridge rather than its `read`, and adds each route the bridge defines (`chats`, `members`). The Slack bridge defines neither, so it keeps `/history` only.
   - The limit defaults to 100 and is clamped to 1–1000. Errors map as they do today: 400 or 503, each with its sentence. `serve` passes the bridge.
   - This adds no second client, port, or process.
4. **CLI** (`tools/valor_read.py`, still standard library and Python 3.9). Under `valor-telegram` only:
   - `chats [--search T] [-n N] [--json]` prints one line per chat: `-1001234567890  group  2026-12-29 10:02 UTC  Title`.
   - `members CHAT [--search T] [-n N] [--json]` prints `12345  Name (@user) [bot]`.
   - `CHAT` takes the same forms as `read`, with or without the `telegram:` prefix, and defaults to `$VALOR_CHAT`.
   - The error paths reuse `read`'s; the request code is factored into one `fetch(path, query)`.
5. **Emulator** (`tests/telegram_emulator.py`). Add `dialogs` and `members` endpoints and the `EmulatorWire` methods. A chat's title, kind and members come from `control(chats=[...])`.
6. **Docs.**
   - `docs/bridges/telegram.md` "Reading history for a turn" gets the two routes and commands. It states that they list only metadata (ids, titles, kinds, last-active times, member names), so they are not reading an unlisted chat under Tom's whitelisting rule. They read no messages and record nothing.
   - `tools/README.md` and the docstrings of `valor_read` and `Bridge` (the protocol comment) are updated to match.

## Tests (`tests/test_chat_history.py`; `tests/test_telegram_wire.py` for the mapping)

- **Emulator, `/chats`:**
  - A DM, a basic group, a supergroup and a broadcast channel come back as `dm`, `group`, `group` and `channel`, newest-active first, with ids and titles.
  - `q` filters titles case-insensitively, and `limit` is clamped.
  - A disconnected wire answers 503 `not connected`.
  - The ledger and `seen` are unchanged after the call. No `message.received` row is written, even for an unowned chat.
- **Emulator, `/members`:**
  - Names, ids, usernames and the bot flag come back, and `q` filters them.
  - A bad id answers 400, and a chat Telegram refuses answers 503 with its sentence.
- **`TelethonWire` mapping, on the real client with `get_dialogs` and `get_participants` stood in:**
  - The dialog kinds map correctly, a naive date becomes UTC, and a missing date is None.
  - Telethon's `ValueError` becomes `Refused`.
- **Slack's `reads`** answers 404 on `/chats`, and its `/history` is unchanged.
- **CLI:**
  - Both commands print the line shapes above, with `--json` and with the `telegram:` prefix.
  - `members` with no chat uses `$VALOR_CHAT`.
  - When the bridge is down, the CLI says so.
  - `valor-slack chats` is an argparse error.
  - The installed copy runs under `/usr/bin/python3`.
- The full suite runs in under 5 minutes.

## Rollout (after merge)

- Run each of the four Macs' own update job, which restarts the bridges a merge left on old code.
- On each Mac, check that the Telegram bridge's stamp is the merge head and that `valor-telegram chats -n 5` lists chats.
- Then confirm on one Mac that `valor-telegram members <a group's id>` works.

## Out of scope

- Slack equivalents.
- Adding a chat to a project. That stays a spec edit.
- Showing whether each chat is already listed in a project.
- Any change to what the bridge receives or records.

## Stakes and loops

Stakes: a read-only addition to the bridge's local read server and the turn CLI, reversible by revert. A mistake would at worst break `valor-telegram read` or restart-loop a bridge. It touches no stored data or sends. Critique 1, review 1.
