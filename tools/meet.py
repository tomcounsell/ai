"""`meet.join` (`act`): Valor into a Google Meet call, or a Zoom meeting
from its link (docs/bridges/zoom.md), asked for in a project's chat
(docs/plans/meet.md).

Offered to the session of a group chat, or of a DM a project spec takes
(Tom, 2026-12-31: "To the extent a DM chat is tied to a project, users
should be able to have a call same as if it was requested in the
respective projects Ops group channel"); a DM no spec takes and an email
thread get none. The target is a Meet link, or `new` for a Meet made now with the
Meet API (`gws meet spaces create`), open to anyone with its link, which
only the asking thread is given, so no one waits to be let in. The payload
names the thread it was asked in (`reply_to`, Telegram's `topic_id`) and
`prep`, the asking turn's notes on the topic, read before the call.

It joins as the payload's `account`, else the project's Google account,
else Valor's own (`google.Account`), on that account's call profile.
Under `meet:<machine>`, one call at a time on this Mac: it fails when the
account's call profile is not signed in as it and its Google login is not in
1Password to sign it in with (`bridges/meet/google.py`), naming the step
that signs it in, or when the Mac is in a call (naming it); otherwise it
opens the call session and its first report, that Valor is joining
(`core.call.begin`), then starts the call's process, `python -m core call
SESSION`, detached, and returns the session. The link reaches the thread
only once Valor is in (`core.call.entered`): the call posts it there for a
call a chat asked for, and its `link` report says so. A failure is reported to the asking session too, so the chat
hears why. `lookup` finds the session by the effect's key; a Meet made
before a crash is left unused, its link given to no one.
"""

import asyncio
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from bridges import zoom
from bridges.meet import google
from core import broker, call, channels, db, intake, tasks
from core.settings import settings

ROOT = Path(__file__).resolve().parents[1]
MEET_URL = re.compile(r"https://meet\.google\.com/([a-z]+-[a-z]+-[a-z]+)/?(?:\?.*)?")


def calls_from(chat: dict[str, str] | None) -> bool:
    """A group chat (`channels.group`), or a DM a project spec on any Mac
    takes, by its id or a Slack `/*` catch (`intake._taking`); never an
    email thread."""
    if not chat or chat["channel"] == "email":
        return False
    channel, chat_id = chat["channel"], chat["chat_id"]
    return (
        channels.group(channel, chat_id)
        or intake._taking(channel, chat_id, anywhere=True, kind=chat.get("chat_kind")) is not None
    )


def code_of(url: str) -> str:
    """A call link's code: a Zoom meeting's number, else the Meet's code."""
    return zoom.meeting(url)[1] if zoom.is_zoom(url) else MEET_URL.fullmatch(url)[1]


async def create_space(env: dict[str, str] | None = None) -> tuple[str, str]:
    """A new Meet, open to anyone with its link, made by the account whose
    gws `env` is given (own by default): (link, meeting code)."""
    proc = await asyncio.create_subprocess_exec(
        "gws", "meet", "spaces", "create", "--json", json.dumps({"config": {"accessType": "OPEN"}}),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env={**os.environ, **(env or {})},
    )  # fmt: skip
    out, err = await proc.communicate()
    if proc.returncode != 0:
        raise broker.Failed(f"the Meet API refused a new Meet: {err.decode(errors='replace').strip()[-300:]}")
    space = json.loads(out)
    return space["meetingUri"], space["meetingCode"]


def spawn(session_id: str) -> None:
    """The call's process, detached, its output in the log directory."""
    log = Path(settings.log_dir).expanduser() / "meet.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as out:
        subprocess.Popen(
            [sys.executable, "-m", "core", "call", session_id],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True,
        )  # fmt: skip


class MeetJoin:
    action_type = "meet.join"
    effect_class = "act"
    usage = (
        '`meet.join`: target "new" for a new Meet, a Meet link, or a Zoom meeting link (passcode kept); payload `{"reply_to": "<the thread it was '
        "asked in: on Slack its root ts, or the asking message's own ts when it was top-level; on Telegram the "
        'asking message\'s id>", "topic_id": null, "prep": "<your notes on the topic or project, as your '
        'Calls section says: each recommendation with its case>", "starts": null}`, `starts` being an '
        "invited call's start (ISO), from which its waits for others count; Valor joins the call ready "
        'on that topic; ask it in the same turn as the thread\'s "Starting a call" line, with notes from what '
        "you already hold (your Calls section): its worker reads up while Valor joins. Your next prompt says "
        "Valor is joining; once Valor is in, the call posts the link in the thread itself, so post no link "
        "yourself, and none when the call reports it could not join. Add `\"account\": \"<address>\"` to join "
        "as that Google account of Valor's (an invited call's \"Join as\"); without it the call joins as the "
        "project's account."
    )

    def __init__(self, brief: tasks.Brief, dsn: str | None = None, *, create=create_space, start=spawn):
        self.brief, self.dsn, self.create, self.start = brief, dsn, create, start

    async def refuse(self, conn, action: broker.Action) -> str | None:
        if action.target != "new" and not MEET_URL.fullmatch(action.target) and not zoom.is_zoom(action.target):
            return (
                'the target is "new", a Meet link (https://meet.google.com/abc-defg-hij) or a Zoom meeting link '
                "(https://zoom.us/j/<number>?pwd=...)"
            )
        p = action.payload
        if not all(
            p.get(k) is None or isinstance(p[k], str)
            for k in ("reply_to", "topic_id", "prep", "starts", "account")
        ):
            return "reply_to, topic_id, prep, starts and account must each be a string or null"
        if p.get("starts") is not None:
            try:
                zoned = datetime.fromisoformat(p["starts"]).tzinfo is not None
            except ValueError:
                zoned = False
            if not zoned:
                return "starts is an ISO time with its zone, such as 2026-11-12T14:00:00Z"
        return None

    async def perform(self, action: broker.Action, key: str) -> dict[str, Any]:
        async with await db.connect(self.dsn) as conn:
            lock = f"meet:{settings.machine}"
            await conn.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (lock,))
            try:
                session_id = await self._open(conn, action, key)
            except broker.Failed as exc:
                async with conn.transaction():
                    await call.to_session(conn, self.brief.chat["channel"], self.brief.chat["chat_id"],
                                          f"call:{key}:failed", f"The call did not open: {exc}",
                                          project=self.brief.project)  # fmt: skip
                raise
            finally:
                await conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (lock,))
        self.start(session_id)
        return {"session_id": session_id}

    async def _open(self, conn, action: broker.Action, key: str) -> str:
        p = action.payload
        who = google.Account(p["account"].lower()) if p.get("account") else google.Account.of(
            (self.brief.project or {}).get("name")
        )
        if not zoom.is_zoom(action.target) and not who.ready() and not google.secret("password", who):
            raise broker.Failed(
                f"this Mac's call profile for {who.email} is not signed in to Google as {who.email}; Tom signs it "
                f"in once, at the Mac in Terminal: {who.sign_in}"
            )
        busy = await call.in_progress(conn)
        if busy is not None:
            asked = busy.get("asked_by") or {}
            raise broker.Failed(
                f"Valor is already in the call {busy.get('url')}, asked for in {asked.get('channel')}:"
                f"{asked.get('chat_id')}; one call at a time on this Mac"
            )
        if action.target == "new":
            url, code = await self.create(who.env)
        else:
            url, code = action.target, code_of(action.target)
        async with conn.transaction():
            session_id = await call.begin(conn, self.brief, url=url, code=code, reply_to=p.get("reply_to"),
                                          topic_id=p.get("topic_id"), prep=p.get("prep") or "", effect_key=key,
                                          starts=p.get("starts"), account=None if who.is_own else who.email)  # fmt: skip
        return session_id

    async def lookup(self, action: broker.Action, key: str) -> dict[str, Any] | None:
        async with await db.connect(self.dsn) as conn:
            row = await (
                await conn.execute(
                    "SELECT task_id FROM events WHERE type = 'task.started' "
                    "AND payload->>'effect_key' = %s",
                    (key,),
                )
            ).fetchone()
        return {"session_id": row[0]} if row else None


def performers(brief: tasks.Brief, dsn: str | None = None) -> list:
    """`meet.join` for a group chat's session or a project DM's; none for any other task."""
    return [MeetJoin(brief, dsn)] if calls_from(brief.chat) and brief.workspace else []
