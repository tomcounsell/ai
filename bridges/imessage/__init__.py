"""The iMessage bridge: Valor's own Apple ID in Messages on this Mac,
through one `imsg rpc` child (`bridges/rpc.py`). Governed by
`docs/bridges/imessage.md`.

Receiving: a watch on Messages' database from the saved rowid cursor.
Each new message from someone else in a chat this Mac owns
(`intake.owns`) becomes one `Inbound`; every Mac signed in to the account
sees every message, and only the Mac whose specs list a chat receives
it. The cursor is saved only after `intake.receive` commits, so a restart
replays and the unique index absorbs the replay. Edits and unsends are
not new messages and are skipped.

Sending (`imessage.send_message`): the text as one message, then each
file as its own, through imsg's `send` (Messages' AppleScript). A 1:1 is
sent to the handle, a group to its chat guid. imsg says whether a failed
send may have gone (`retry_safe`); one that may have is
`broker.Unknown`, and `lookup` finds it in the history by its text.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import sqlite3
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from bridges.rpc import Child, Gone, RpcError
from core import bridge, broker, db, intake
from core.settings import settings

CHANNEL = "imessage"
# How long a send's own row may take to reach the database: imsg waits
# eight seconds for it, so one not there well after is not coming.
SETTLE = timedelta(minutes=10)


def handle(raw: str) -> str:
    """A handle as a chat id and a sender id: an email lowercased, a phone
    as Messages wrote it (E.164)."""
    raw = raw.strip()
    return raw.lower() if "@" in raw else raw


def chat_of(m: dict[str, Any]) -> str:
    """A message's chat id: a group's chat guid, else the other person's handle."""
    if m.get("is_group"):
        return m["chat_guid"]
    return handle(m.get("chat_identifier") or (m.get("participants") or [""])[0])


def target(chat: str) -> dict[str, str]:
    """imsg's `send` selector for a chat id."""
    return {"chat_guid": chat} if ";+;" in chat else {"to": chat}


def key_dir() -> Path:
    """The kernel key directory, beside the database password file."""
    return Path(settings.pg_passfile).expanduser().parent


class IMessageBridge:
    channel = CHANNEL

    def __init__(
        self,
        argv: list[str] | None = None,
        cursor: Path | None = None,
        inbound_dir: str | None = None,
        dsn: str | None = None,
        transcribe=bridge.transcribe,
        chat_db: Path | None = None,
    ):
        self.imsg = Child(argv or [settings.imsg, "rpc"])
        self.cursor_path = cursor or key_dir() / "imessage-cursor.json"
        self.inbound_dir = Path(inbound_dir or Path(settings.inbound_dir).expanduser()) / CHANNEL
        self.dsn = dsn
        self.transcribe = transcribe
        self.chat_db = chat_db or Path.home() / "Library/Messages/chat.db"

    # -- the port's side --------------------------------------------------

    def performers(self):
        return {"imessage.send_message": (self.perform, self.lookup)}

    async def connected(self) -> bool:
        return self.imsg.alive()

    async def tick(self) -> None:
        return None

    async def run(self, outbox: bridge.Outbox) -> None:
        """Receive and send side by side until either ends; the one that
        ended raises (the child gone), so `serve` exits for launchd."""
        await self.imsg.start()
        receiving = asyncio.create_task(self.receive())
        sending = asyncio.create_task(self._send(outbox))
        try:
            done, _ = await asyncio.wait({receiving, sending}, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                t.result()
        finally:
            for t in (receiving, sending):
                t.cancel()
            await self.imsg.close()

    async def _send(self, outbox: bridge.Outbox) -> None:
        async for item in outbox:
            if isinstance(item, bridge.Release):
                await outbox.perform(item)

    # -- receiving ---------------------------------------------------------

    def saved(self) -> int | None:
        try:
            return int(json.loads(self.cursor_path.read_text())["rowid"])
        except FileNotFoundError:
            return None

    def save(self, rowid: int) -> None:
        tmp = self.cursor_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"rowid": rowid}))
        os.replace(tmp, self.cursor_path)

    async def subscribe(self, since: int | None) -> None:
        params: dict[str, Any] = {"attachments": True}
        if since:
            params["since_rowid"] = since
        await self.imsg.call("watch.subscribe", params)

    async def receive(self) -> None:
        """Until the child exits: each message notification taken in turn,
        the cursor saved after each new row; an overflow resubscribes
        from where imsg says to resume."""
        await self.subscribe(self.saved())
        while (note := await self.imsg.notes.get()) is not None:
            if note["method"] == "watch.overflow":
                await self.subscribe(note["resume_after_rowid"])
            elif note["method"] == "message":
                m = note["message"]
                if m.get("type"):
                    continue  # an edit or unsend of a row already taken
                await self.take(m)
                self.save(max(m["id"], self.saved() or 0))
        raise Gone("imsg exited")

    async def take(self, m: dict[str, Any]) -> None:
        """One new row: recorded when someone else wrote it in a chat this
        Mac owns."""
        chat = chat_of(m)
        if m.get("is_from_me") or not intake.owns(CHANNEL, chat):
            return
        inbound = intake.Inbound(
            channel=CHANNEL,
            chat_id=chat,
            chat_kind="group" if m.get("is_group") else "dm",
            message_id=m["guid"],
            sender_id=handle(m.get("sender") or ""),
            sender_name=m.get("sender_name") or m.get("sender") or "",
            sent_at=m["created_at"],
            text=m.get("text") or "",
            reply_to=m.get("reply_to_guid"),
            thread=(
                [{"id": m["reply_to_guid"], "text": m.get("reply_to_text") or "", "attachments": []}]
                if m.get("reply_to_guid")
                else []
            ),
            attachments=[await self.attachment(a) for a in m.get("attachments") or []],
            headers={"service": await asyncio.to_thread(self.service, m["guid"])},
        )
        async with await db.connect(self.dsn) as conn:
            await intake.receive(conn, inbound)

    def service(self, guid: str) -> str:
        """The message's own service, `iMessage` or `SMS`, from Messages'
        database (imsg's message carries none). A 1:1's chat is keyed by
        the handle (`any;-;<handle>`), so one chat can hold both."""
        with contextlib.closing(sqlite3.connect(f"file:{self.chat_db}?mode=ro", uri=True)) as conn:
            row = conn.execute("SELECT service FROM message WHERE guid = ?", (guid,)).fetchone()
        return row[0] if row and row[0] else ""

    async def attachment(self, a: dict[str, Any]) -> dict[str, Any]:
        """Messages' file copied into `inbound_dir/imessage/`, named by its
        sha256; one Messages no longer holds is listed as skipped."""
        name = a.get("transfer_name") or Path(a.get("filename") or "file").name
        shown = {"name": name, "mime": a.get("mime_type") or "", "bytes": a.get("total_bytes") or 0}
        source = Path(a.get("original_path") or "").expanduser()
        if a.get("missing") or not a.get("original_path"):
            return {**shown, "skipped": "Messages no longer has the file"}
        try:
            data = await asyncio.to_thread(source.read_bytes)
        except OSError as e:
            return {**shown, "skipped": str(e)}
        self.inbound_dir.mkdir(parents=True, exist_ok=True)
        path = self.inbound_dir / hashlib.sha256(data).hexdigest()
        await asyncio.to_thread(path.write_bytes, data)
        return await asyncio.to_thread(self.transcribe, {**shown, "bytes": len(data), "path": str(path)})

    # -- sending -----------------------------------------------------------

    async def perform(self, action: broker.Action, key: str) -> dict[str, Any]:
        """The text, then each file, each one `send`; a file whose bytes
        are not the ones requested sends nothing. A part that was not sent
        fails the send when it is the first, and ends it with the parts
        sent and `unsent` (which part, of how many, and why) when it is
        not; a part that may have gone is `Unknown`."""
        files = action.payload.get("files") or []
        with tempfile.TemporaryDirectory() as staged:
            parts: list[dict[str, Any]] = []
            if (action.payload.get("text") or "").strip():
                parts.append({"text": action.payload["text"]})
            for i, f in enumerate(files):
                data = Path(f["path"]).read_bytes()
                if hashlib.sha256(data).hexdigest() != f["sha256"]:
                    raise broker.Failed(f"files[{i}] changed after it was requested")
                copy = Path(staged) / str(i) / Path(f["path"]).name
                copy.parent.mkdir()
                copy.write_bytes(data)
                parts.append({"file": str(copy)})
            sent: list[dict[str, Any]] = []
            for n, part in enumerate(parts):
                try:
                    got = await self.imsg.call("send", {**target(action.target), **part})
                except Gone as e:
                    raise broker.Unknown(f"part {n + 1}: {e}") from None
                except RpcError as e:
                    if not _safe(e):
                        raise broker.Unknown(f"part {n + 1} may have gone: {e}") from None
                    if n == 0:
                        raise broker.Failed(str(e)) from None
                    return {"sent": sent, "unsent": [{"part": n + 1, "of": len(parts), "error": str(e)}]}
                sent.append(
                    {"channel": CHANNEL, "chat_id": action.target, "message_id": (got or {}).get("guid")}
                )
        return {"sent": sent}

    async def lookup(self, action: broker.Action, key: str, since: str) -> dict[str, Any] | None:
        """A send in doubt, found by its text among Valor's own messages in
        the chat since the intent. None once `SETTLE` has passed with
        nothing found (a send of files alone is never found); `Unknown`
        before then."""
        text = (action.payload.get("text") or "").strip()
        after = datetime.fromisoformat(since) if since else None
        if text and after is not None:
            try:
                found = await self.imsg.call(
                    "messages.search", {"query": text, "match": "exact", "limit": 20}
                )
            except (Gone, RpcError) as e:
                raise broker.Unknown(str(e)) from None
            for m in found.get("messages") or []:
                if (
                    m.get("is_from_me")
                    and chat_of(m) == action.target
                    and datetime.fromisoformat(m["created_at"]) >= after
                ):
                    return {"sent": [{"channel": CHANNEL, "chat_id": action.target, "message_id": m["guid"]}]}
        if after is not None and datetime.now(after.tzinfo) - after < SETTLE:
            raise broker.Unknown("not in Messages' history yet")
        return None


def _safe(e: RpcError) -> bool:
    """Whether imsg says the send did not start: its delivery codes and a
    `retry_safe` of false mean it may have gone."""
    if isinstance(e.data, dict) and "retry_safe" in e.data:
        return bool(e.data["retry_safe"])
    return e.code not in (-32001, -32004)
