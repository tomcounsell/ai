"""The WhatsApp bridge: Valor's own WhatsApp account, linked to this Mac as
a device, through one Node child (`child/wa.mjs`, Baileys) on
`bridges/rpc.py`. Governed by `docs/bridges/whatsapp.md`.

Receiving: each new message (`notify`; history and own-device copies are
not work) from someone else in a chat this Mac owns (`intake.owns`)
becomes one `Inbound`; a chat no spec here lists is dropped before its
media is asked for, and nothing of it is written or logged. WhatsApp's
server holds what the device has not taken, so there is no cursor: a
replay lands once on the ledger's unique index.

Sending (`whatsapp.send_message`): the text as one message, then each file
as its own, one at a time. Each part's id is derived from the intent's key
in WhatsApp's own shape, so a resend carries the same id.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import mimetypes
import os
import re
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from bridges.rpc import Child, Gone, RpcError
from core import bridge, broker, db, intake
from core.settings import settings

CHANNEL = "whatsapp"
CHILD = Path(__file__).with_name("child")
log = logging.getLogger(__name__)
# How long a send's ack may take to be seen: one not seen well after is
# not coming, once a resent id is known to show once (`RESEND_SHOWS_ONCE`).
SETTLE = timedelta(minutes=10)
# Whether WhatsApp shows a message resent with the same id once. Not yet
# tried on the live account (docs/bridges/whatsapp.md, Sending): until it
# is, a send in doubt with no ack seen stays in doubt.
RESEND_SHOWS_ONCE = False
IMAGE = (".jpg", ".jpeg", ".png", ".webp")
VIDEO = (".mp4", ".mov", ".3gp")


def auth_dir() -> Path:
    """Baileys's creds for this Mac's linked device, in the kernel key
    directory beside the database password file (0700)."""
    return Path(settings.pg_passfile).expanduser().parent / "whatsapp"


def chat_id(jid: str | None) -> str | None:
    """A jid as a chat or sender id: a person's phone in E.164, a group's
    jid as written; None for anything else (an unresolved LID, a status
    or broadcast list, a newsletter)."""
    jid = jid or ""
    if jid.endswith("@s.whatsapp.net"):
        return "+" + jid.partition("@")[0].partition(":")[0]
    if jid.endswith("@g.us"):
        return jid
    return None


def jid(chat: str) -> str:
    """The jid WhatsApp sends a chat id to."""
    return f"{chat[1:]}@s.whatsapp.net" if chat.startswith("+") else chat


def part_id(key: str, n: int) -> str:
    """Part `n`'s message id, in Baileys's own shape (`generateMessageIDV2`:
    `3EB0` and 18 upper hex), taken from the intent's key."""
    return "3EB0" + hashlib.sha256(f"{key}:{n}".encode()).hexdigest().upper()[:18]


def marks(text: str) -> str:
    """Markdown's bold, strike, headings and links as WhatsApp writes them,
    outside code (Hermes, whatsapp_common.py:278-296)."""
    out = []
    for i, piece in enumerate(re.split(r"(```.*?```|`[^`\n]*`)", text, flags=re.DOTALL)):
        if i % 2 == 0:
            piece = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: f"*{m[1] or m[2]}*", piece)
            piece = re.sub(r"~~(.+?)~~", r"~\1~", piece)
            piece = re.sub(r"(?m)^#{1,6}\s+(.+)$", r"*\1*", piece)
            piece = re.sub(r"\[([^\]]+)\]\((\S+?)\)", r"\1 (\2)", piece)
        out.append(piece)
    return "".join(out)


def kind(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".ogg":
        return "voice"
    return "image" if suffix in IMAGE else "video" if suffix in VIDEO else "document"


class WhatsAppBridge:
    channel = CHANNEL

    def __init__(
        self,
        argv: list[str] | None = None,
        inbound_dir: str | None = None,
        dsn: str | None = None,
        transcribe=bridge.transcribe,
    ):
        self.child = Child(argv or [settings.node, str(CHILD / "wa.mjs"), "run", "--auth", str(auth_dir())])
        self.inbound_dir = Path(inbound_dir or Path(settings.inbound_dir).expanduser()) / CHANNEL
        self.dsn = dsn
        self.transcribe = transcribe
        self.me: dict[str, str | None] = {"pn": None, "lid": None}
        self.unnamed = 0

    # -- the port's side --------------------------------------------------

    def performers(self):
        return {"whatsapp.send_message": (self.perform, self.lookup)}

    async def connected(self) -> bool:
        return self.child.alive()

    async def tick(self) -> None:
        return None

    async def run(self, outbox: bridge.Outbox) -> None:
        """Receive and send side by side until either ends, as iMessage's."""
        await self.child.start()
        receiving = asyncio.create_task(self.receive())
        sending = asyncio.create_task(self._send(outbox))
        try:
            done, _ = await asyncio.wait({receiving, sending}, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                t.result()
        finally:
            for t in (receiving, sending):
                t.cancel()
            await self.child.close()

    async def _send(self, outbox: bridge.Outbox) -> None:
        async for item in outbox:
            if isinstance(item, bridge.Release):
                await outbox.perform(item)

    # -- receiving ---------------------------------------------------------

    async def receive(self) -> None:
        """Until the child exits: each note in turn."""
        while (note := await self.child.notes.get()) is not None:
            if note["method"] == "message":
                await self.take(note)
            elif note["method"] == "state":
                self.state(note)
        raise Gone("the WhatsApp child exited")

    def state(self, note: dict[str, Any]) -> None:
        if note["state"] == "open":
            self.me = note.get("me") or self.me
        if note["state"] in ("logged_out", "forbidden", "replaced", "session_failing"):
            log.error("whatsapp: %s (%s)", note["state"], note.get("code") or note.get("failures"))
        else:
            log.info("whatsapp: %s", note["state"])

    async def take(self, m: dict[str, Any]) -> None:
        """One message: recorded when it is new, someone else wrote it, and
        its chat is one this Mac owns; anything else leaves nothing."""
        if m.get("upsert") != "notify" or m.get("from_me"):
            return
        chat = chat_id(m.get("chat"))
        if chat is None:
            if (m.get("chat") or "").endswith("@lid"):
                self.unnamed += 1
                log.info("whatsapp: %d messages dropped from chats with no phone number (unresolved LID)",
                         self.unnamed)  # fmt: skip
            return
        if not intake.owns(CHANNEL, chat):
            return
        sender = chat_id(m.get("sender")) or chat
        inbound = intake.Inbound(
            channel=CHANNEL,
            chat_id=chat,
            chat_kind="group" if m.get("is_group") else "dm",
            message_id=m["id"],
            sender_id=sender,
            sender_name=m.get("push_name") or sender,
            sent_at=datetime.fromtimestamp(m["ts"], UTC).isoformat(),
            text=self.named(m.get("text") or "", m.get("mentioned") or []),
            reply_to=m.get("quoted_id"),
            thread=(
                [{"id": m["quoted_id"], "text": m.get("quoted_text") or "", "attachments": []}]
                if m.get("quoted_id")
                else []
            ),
            attachments=[await self.attachment(m)] if m.get("media") else [],
        )
        async with await db.connect(self.dsn) as conn:
            await intake.receive(conn, inbound)

    def named(self, text: str, mentioned: list[str]) -> str:
        """Valor's own @-mention, by his number or his LID, written `@Valor`
        so the kernel's mention rule (`intake.MENTION`) sees it."""
        mine = [j for j in self.me.values() if j]
        for j in mine:
            text = text.replace("@" + j.partition("@")[0], "@Valor")
        if any(j in mentioned for j in mine) and "@Valor" not in text:
            text = "@Valor " + text
        return text

    async def attachment(self, m: dict[str, Any]) -> dict[str, Any]:
        """The message's media, saved into `inbound_dir/whatsapp/` by its
        sha256 and transcribed when audio; one WhatsApp no longer serves is
        listed as skipped."""
        media = m["media"]
        ext = mimetypes.guess_extension((media.get("mime") or "").split(";")[0]) or ""
        name = media.get("name") or f"{'voice' if media.get('ptt') else media['kind']}{ext}"
        shown = {"name": name, "mime": media.get("mime") or "", "bytes": media.get("bytes") or 0}
        try:
            got = await self.child.call("media.download", {"id": m["id"], "dir": str(self.inbound_dir)})
        except RpcError as e:
            return {**shown, "skipped": str(e)}
        return await asyncio.to_thread(self.transcribe, {**shown, "bytes": got["bytes"], "path": got["path"]})

    # -- sending -----------------------------------------------------------

    async def perform(self, action: broker.Action, key: str) -> dict[str, Any]:
        """The text, then each file, each one `send` with its own id; a file
        whose bytes are not the ones requested sends nothing. A part not
        sent fails the send when it is the first, and ends it with the parts
        sent and `unsent` when it is not; one that may have gone is
        `Unknown`."""
        files = action.payload.get("files") or []
        to = jid(action.target)
        with tempfile.TemporaryDirectory() as staged:
            parts: list[dict[str, Any]] = []
            if (action.payload.get("text") or "").strip():
                parts.append(
                    {"text": marks(action.payload["text"]), "quoted_id": action.payload.get("reply_to")}
                )
            for i, f in enumerate(files):
                source = Path(f["path"])
                data = source.read_bytes()
                if hashlib.sha256(data).hexdigest() != f["sha256"]:
                    raise broker.Failed(f"files[{i}] changed after it was requested")
                copy = Path(staged) / str(i) / source.name
                copy.parent.mkdir()
                copy.write_bytes(data)
                mime = mimetypes.guess_type(source.name)[0] or "application/octet-stream"
                parts.append({"file": str(copy), "kind": kind(source), "mime": mime, "name": source.name})
            sent: list[dict[str, Any]] = []
            for n, part in enumerate(parts):
                try:
                    got = await self.child.call("send", {"to": to, "message_id": part_id(key, n), **part})
                except Gone as e:
                    raise broker.Unknown(f"part {n + 1}: {e}") from None
                except RpcError as e:
                    if not (isinstance(e.data, dict) and e.data.get("retry_safe")):
                        raise broker.Unknown(f"part {n + 1} may have gone: {e}") from None
                    if n == 0:
                        raise broker.Failed(str(e)) from None
                    return {"sent": sent, "unsent": [{"part": n + 1, "of": len(parts), "error": str(e)}]}
                sent.append({"channel": CHANNEL, "chat_id": action.target, "message_id": got["id"]})
        return {"sent": sent}

    async def lookup(self, action: broker.Action, key: str, since: str) -> dict[str, Any] | None:
        """A send in doubt: present when WhatsApp acked its first part (the
        child's memory, so not across a restart). Otherwise `Unknown`, and
        absent after `SETTLE` only once a resent id is known to show once."""
        try:
            seen = (await self.child.call("sent.seen", {"id": part_id(key, 0)}))["seen"]
        except (Gone, RpcError) as e:
            raise broker.Unknown(str(e)) from None
        if seen:
            return {"sent": [{"channel": CHANNEL, "chat_id": action.target, "message_id": part_id(key, 0)}]}
        after = datetime.fromisoformat(since) if since else None
        if RESEND_SHOWS_ONCE and after is not None and datetime.now(after.tzinfo) - after >= SETTLE:
            return None
        raise broker.Unknown("no ack seen for its first part")


def install(child: Path = CHILD, run=subprocess.run) -> bool:
    """`npm ci` in the child's directory, with node's own directory first on
    PATH, when its packages were not installed from this lockfile (the
    stamp in `node_modules`); returns whether it ran."""
    lock = hashlib.sha256((child / "package-lock.json").read_bytes()).hexdigest()
    stamp = child / "node_modules" / ".valor-lock"
    if stamp.exists() and stamp.read_text() == lock:
        return False
    node = Path(settings.node).parent
    env = {**os.environ, "PATH": f"{node}:/usr/bin:/bin:/usr/sbin:/sbin"}
    run(
        [str(node / "npm"), "ci", "--no-audit", "--no-fund"],
        cwd=child,
        env=env,
        check=True,
        capture_output=True,
    )
    stamp.write_text(lock)
    return True
