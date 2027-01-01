"""A Google Meet call (docs/plans/meet.md): its session, its end, and the
process that is Valor in it.

**The call session.** `meet.join` (`tools/meet.py`), requested by a group
chat's or a project DM's session, opens one (`begin`): a root chat session on channel `meet`,
its chat id the meeting code, under the asking chat's project and at its
ceiling, so its worker has that chat's access (`tasks.dispatch` gives it
the asking chat's room). Its `task.started` carries `call`: the link,
this Mac, the chat and thread it was asked in (`asked_by`), and `prep`,
the asking turn's notes on the topic, which a call asked for in a chat
writes from what it holds and its worker's first turn adds to while
Valor joins (`Call._read_up`, P-033). It runs no turn (`router.has_step`)
and owes no report of its own (`notices.owe`); everything it says goes to the asking
chat's session as a `child.reported` row of kind `call` (`report`): first
that Valor is joining, which names the call session, so the chat can stop
or steer it, and carries no link; then, once Valor is in (`entered`,
`call.joined`), the link, which the call itself posts in the thread a chat
asked it in (an invited call's own post has it already); and at
the end what the call settled, or, for a call Valor never got into, why,
with no link to post (Tom, 2026-11-13: "don't share a meet link if it
doesn't work!"). A steer of it is posted in the call's chat while it is
open; after `call.ended` it is refused (`tools/chat_tasks.py`).

**The end** (`end`), written once, in one transaction: `call.ended` (with
the worker answers that came after leaving and the questions left
unanswered), `task.ended` unless the session was stopped, the decisions
the call settled, `effect.refused` for each `meet.say` or
`meet.send_message` never delivered (a thread copy still goes), and the
report. Tom's read-backs (a post's `settles`) count as said in the call, 1:1 or group, with no 👍 in chat (Tom,
2026-11-25: "Meets display name is trustworthy enough for our purposes"): the report has the asking chat's
session answer each with its question id (`settles`), refused unless it is still the task's open question, act
on it, and post the read-backs in the thread as a notice. The call's own process writes the end; a kernel
wake writes it for a call whose process died (`sweep`).

**The call's process** (`python -m core call SESSION`, `run`) holds
`meet:call:<session>` while it lives, and `run:<session>`, so the kernel
charges none of its model calls twice (`db.Held`: a restart of the
database, which drops the session holding them, takes them again, and the
call stays). It joins through the page
(`bridges/meet`), mixes what everyone says into one Gemini Live session
(`settings.call_model`, task f65b0b74), which hears, decides when to answer
and speaks in Valor's voice, told the meeting's live state (P-041) and the
notes kept for it as its instruction, replaced as they change; it posts,
asks its worker, records decisions and reads the project's backlog Sheet
(`backlog`, where its spec names one) through tools, and the call speaks and
posts through the broker on its own session. After the call Gemini summarises
its recording, kept in Yudame Tools' meeting store, whose app backs its notes
up to Drive as a shared Google Doc; the kernel's sweep brings the link.
"""

import asyncio
import contextlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import psycopg
from psycopg.types.json import Jsonb

from bridges.meet.google import Account
from core import broker, db, intake, ledger, persona, tasks, workspace
from core.settings import CALL_CONTEXT, resolve_seat, settings

CHANNEL = "meet"
# A call whose process never wrote `call.started` this long after it was
# opened, with its lock free, never started.
NEVER_STARTED_S = 90
# A call's process waits this long for a database that refuses connections (`Call._connect`).
DB_WAIT_S = 180.0
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
# The product Sheet's tool (skills/valor/skills/product-sheet/SKILL.md), and
# the Sheet a spec's `rooms` name; each names one (2026-11-13).
SHEET_PY = Path(__file__).resolve().parent.parent / "skills/valor/skills/product-sheet/sheet.py"
SHEET_URL = re.compile(r"docs\.google\.com/spreadsheets/d/([\w-]+)")
# What `backlog` says of each Queue row when it reads the whole queue.
OVERVIEW = ("id", "lane", "rank", "item", "value", "appetite", "due", "status", "blocked by")


def is_call(brief: tasks.Brief) -> bool:
    return bool(brief.chat) and brief.chat["channel"] == CHANNEL


async def marker(conn, session_id: str) -> dict[str, Any] | None:
    """The `call` its `task.started` carries; None for any other task."""
    row = await (
        await conn.execute(
            "SELECT payload->'call' FROM events WHERE task_id = %s AND type = 'task.started' LIMIT 1",
            (session_id,),
        )
    ).fetchone()
    return row[0] if row else None


def platform(url: str) -> str:
    """The call's platform by its link, as the call names it: "Zoom" (`bridges/zoom`) or "Meet"."""
    from bridges import zoom

    return "Zoom" if zoom.is_zoom(url) else "Meet"


def account(profile: str | None = None) -> str | None:
    """The Google account this Mac's call profile is signed in as: the one
    its preferences name, with Google's session cookie (`SID`) in its
    cookies. Preferences alone outlive a lost sign-in (a Mac,
    2026-11-03). The cookies are read from a copy, with their side files,
    since a running Chrome locks them and holds writes there."""
    default = Path(profile or settings.meet_profile, "Default")
    try:
        prefs = json.loads((default / "Preferences").read_text())
    except OSError, ValueError:
        return None
    email = next((a["email"] for a in prefs.get("account_info") or [] if a.get("email")), None)
    if email is None:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        for side in ("", "-journal", "-wal"):
            with contextlib.suppress(FileNotFoundError):
                shutil.copyfile(default / f"Cookies{side}", Path(tmp, f"Cookies{side}"))
        if not Path(tmp, "Cookies").exists():
            return None
        try:
            with contextlib.closing(sqlite3.connect(Path(tmp, "Cookies"))) as db_:
                row = db_.execute(
                    "SELECT 1 FROM cookies WHERE host_key = '.google.com' AND name = 'SID' LIMIT 1"
                ).fetchone()
        except sqlite3.Error:
            return None
    return email if row else None


def signed_in_as(profile: str, email: str) -> bool:
    """Whether the call profile is signed in as `email`, not another
    account: a profile signed in as Valor's other address would join as
    the wrong one."""
    return (account(profile) or "").lower() == email.lower()


def call_account(info: dict[str, Any]) -> Account:
    """The account a call joins as: the one its marker names, else own."""
    return Account(info["account"]) if info.get("account") else Account.own()


def _say(text: str) -> None:
    print(text, flush=True)  # at once, even into a pipe (ssh, 2026-12-02: 6 minutes of nothing)


def sign_in(
    who=None, *, profile: str | None = None, chrome: str = CHROME, poll_s: float = 2.0, say=_say
) -> int:
    """`python -m core meet-sign-in [--account EMAIL]`, at the Mac, for
    `who` (`google.Account`, own by default) on its call profile
    (`profile` overrides it, for a test): where Meet settles for a
    call's Chrome (`bridges.meet.settled`), signed in first by Valor itself
    when its login is in 1Password (`bridges/meet/google.py`); when Meet
    still does not open signed in, plain Chrome on the call profile at Meet
    for Tom to sign in or clear "Verify it's you" (the main Mac, 2026-11-13),
    and the answer from where Meet settles once he quits it. Chrome is never
    ended at the first sign of a sign-in: Google writes its cookies before
    its passkey step is done (a Mac, 2026-11-13). A Chrome already
    holding the profile is left alone: a call's is named, any other is the
    window to sign in from, which may be left open, since the next call
    quits it. 0 when Meet opens signed in as that account."""
    from bridges.meet import MEET_HOME, a_call, holder, on_meet, settled

    who = who or Account.own()
    profile = profile or who.profile
    if (pid := holder(profile)) is not None:
        if a_call(pid):
            say(f"the call profile is in use by a call's Chrome (pid {pid}); run this again after the call")
        else:
            say(f"the call profile is already open in Chrome (pid {pid}): sign in as {who.email} there; "
                "the window may be left open, the next call quits it")  # fmt: skip
        return 1

    def told(why: str) -> None:
        say(f"Valor could not sign itself in: {why}. A Chrome window opens on this Mac for someone at it; over "
            "plain ssh no one can see it and 1Password cannot be read: run this at the Mac or as a launchd job in "
            "its session (launchctl bootstrap gui/$(id -u))")  # fmt: skip

    at = asyncio.run(settled(profile, renew=True, account=who, told=told))
    if on_meet(at) and signed_in_as(profile, who.email):
        say(f"signed in as {who.email}; {settings.machine} can join calls")
        return 0
    if (email := account(profile)) and email.lower() != who.email:
        say(
            f"the call profile is signed in as {email}, not {who.email}: in the Chrome window, sign out and sign "
            f"in as {who.email}, then quit Chrome with ⌘Q once Meet's home page shows (Ctrl-C here to give up)"
        )
    elif email:
        say(f"Google wants the sign-in as {email} verified again: in the Chrome window, click Next and verify, "
            "then quit Chrome with ⌘Q once Meet's home page shows (Ctrl-C here to give up)")  # fmt: skip
    else:
        say(f"sign in as {who.email} in the Chrome window, then quit Chrome with ⌘Q once Meet's home page "
            "shows (Ctrl-C here to give up)")  # fmt: skip
    Path(profile).mkdir(parents=True, exist_ok=True)
    child = subprocess.Popen(
        # The cookies sealed with Chrome's fixed key, as a call's are (`Page.launch`).
        [chrome, f"--user-data-dir={profile}", "--no-first-run", "--use-mock-keychain", MEET_HOME],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        while child.poll() is None:
            time.sleep(poll_s)
    except KeyboardInterrupt:
        pass
    finally:
        if child.poll() is None:
            child.terminate()  # a clean exit, which saves the cookies
        child.wait()
    email = account(profile)
    if email and on_meet(url := asyncio.run(settled(profile, account=who))):
        if signed_in_as(profile, who.email):
            say(f"signed in as {who.email}; {settings.machine} can join calls")
            return 0
        say(
            f"signed in as {email}, not {who.email}; sign out of {email} there and run this again: "
            f"{who.sign_in}"
        )
        return 1
    say(
        f"not signed in{f' (Meet stayed on {url})' if email else ''}; run this again to sign in: {who.sign_in}"
    )
    return 1


async def in_progress(conn) -> dict[str, Any] | None:
    """The call this Mac is in: an open call session's `call`."""
    for session_id, _, _ in await _open_calls(conn):
        call = await marker(conn, session_id) or {}
        if call.get("machine") == settings.machine and not await tasks.is_stopped(conn, session_id):
            return {"session_id": session_id, **call}
    return None


async def _open_calls(conn) -> list[tuple[str, datetime, bool]]:
    """Each call session with no `call.ended`, oldest first: its id, when
    it opened, and whether its process wrote `call.started`."""
    return await (
        await conn.execute(
            "SELECT d.id, d.created_at, EXISTS (SELECT 1 FROM events c WHERE c.task_id = d.id "
            "AND c.type = 'call.started') FROM documents d WHERE d.kind = 'task' "
            "AND d.body->'chat'->>'channel' = %s AND NOT EXISTS (SELECT 1 FROM events e "
            "WHERE e.task_id = d.id AND e.type = 'call.ended') ORDER BY d.created_at",
            (CHANNEL,),
        )
    ).fetchall()


async def begin(
    conn,
    asking: tasks.Brief,
    *,
    url: str,
    code: str,
    reply_to: str | None,
    topic_id: str | None,
    prep: str,
    effect_key: str,
    starts: str | None = None,
    account: str | None = None,
) -> str:
    """Start the call session and write its first report, that Valor is
    joining, with no link, inside the caller's transaction; the call joins
    as `account` (an address), else own. A call the invites routine woke
    the asking session for (its `calendar.woke`, by session and code) has
    that invite's inviter in its marker. Returns the session's id."""
    chat = asking.chat or {}
    harness_name, model = resolve_seat("frontier")
    brief = tasks.Brief(
        instruction=(
            f"A {app(platform(url))} call, {url}, asked for in {chat.get('channel')}:{chat.get('chat_id')}. Valor is in "
            "it; this session runs no turn of its own, and its worker answers what the call asks."
        ),
        model=model,
        harness_name=harness_name,
        project={"name": (asking.project or {}).get("name") or "valor"},
        max_effect_class=asking.max_effect_class,
        chat={"channel": CHANNEL, "chat_id": code},
    )
    asked_by = {**chat, "reply_to": reply_to, "topic_id": topic_id, "session": asking.id}
    call = {"url": url, "code": code, "machine": settings.machine, "asked_by": asked_by, "prep": prep}
    if starts:
        call["starts"] = starts
    if account:
        call["account"] = account
    woke = await (
        await conn.execute(
            "SELECT payload->'inviter' FROM events WHERE type = 'calendar.woke' AND payload->>'session' = %s "
            "AND payload->>'code' = %s ORDER BY id DESC LIMIT 1",
            (asking.id, code),
        )
    ).fetchone()
    if woke and woke[0]:
        call["inviter"] = woke[0]
    await tasks.start(conn, brief, marker={"sdlc": 1, "call": call, "effect_key": effect_key}, by="valor",
                      via="meet.join")  # fmt: skip
    await report(
        conn,
        brief.id,
        "joining",
        f"Valor is joining the call (call session {brief.id}); its link comes in a `link` report once Valor "
        "is in. Post nothing more yet: the thread already has your line that the call is starting.",
    )
    return brief.id


async def entered(conn, session_id: str) -> None:
    """Valor is in the call: `call.joined` and the `link` report, once each,
    inside the caller's transaction."""
    found = await (
        await conn.execute("SELECT 1 FROM events WHERE task_id = %s AND type = 'call.joined'", (session_id,))
    ).fetchone()
    if found is not None:
        return
    await ledger.append(conn, session_id, "call.joined", {"machine": settings.machine})
    call = await marker(conn, session_id) or {}
    asked = call.get("asked_by") or {}
    where = f"reply_to {asked.get('reply_to')}" + (
        f", topic_id {asked['topic_id']}" if asked.get("topic_id") else ""
    )
    await report(
        conn,
        session_id,
        "link",
        f"Valor is in the {platform(call.get('url') or '')}: {call.get('url')}\nThe thread it was asked in ({where}) already has the link, "
        "from the call or your own post: post nothing; what the call writes is copied there.",
    )


async def report(conn, session_id: str, what: str, text: str, **more: Any) -> str:
    """A `call` report on the asking chat's open session, opened when it
    has none, inside the caller's transaction. Returns that session."""
    call = await marker(conn, session_id) or {}
    asked = call.get("asked_by") or {}
    project = (await tasks.brief(conn, session_id)).project
    return await to_session(conn, asked["channel"], asked["chat_id"], f"call:{session_id}:{what}", text,
                            child_id=session_id, project=project, **more)  # fmt: skip


async def to_session(
    conn,
    channel: str,
    chat_id: str,
    about_key: str,
    text: str,
    *,
    child_id: str | None = None,
    project: dict[str, Any] | None = None,
    **more: Any,
) -> str:
    """`text` as a `call` report on the chat's open session, opened under
    `project` when it has none; once per `about_key`. The call's session is
    `child_id`, which the report puts in the asking session's
    `tasks.reporting`, so it can stop or steer the call."""
    target = await intake.chat_session(conn, channel, chat_id)
    if target is None:
        spec = workspace.Spec.load((project or {}).get("name") or "valor")
        own = intake._toms_own({"channel": channel, "chat_id": chat_id})
        target, brief = await intake.open_session(conn, channel, chat_id, spec, own=own)
        if brief is not None:
            await tasks.start(conn, brief, by="valor", via="kernel")
    found = await (
        await conn.execute(
            "SELECT 1 FROM events WHERE task_id = %s AND type = 'child.reported' AND payload->>'about_key' = %s",
            (target, about_key),
        )
    ).fetchone()
    if found is None:
        payload = {"child_id": child_id, "kind": "call", "about_key": about_key, "text": text, **more}
        await ledger.append(conn, target, "child.reported", payload)
    return target


# -- the end -----------------------------------------------------------------


async def end(
    conn,
    session_id: str,
    reason: str,
    *,
    late: list[dict[str, str]] | None = None,
    unanswered: list[str] | None = None,
    summary: dict[str, Any] | None = None,
) -> bool:
    """Write the call's end once (module docstring). False when it had
    already ended. `summary` is the call's `folder` in Yudame Tools'
    meetings, whose notes the app backs up to Drive as a Google Doc (a
    `notes` report brings its link, `notes_due`), and its `actions`, each
    listed as a task from the call, the call's `title` and `notes` (kept on
    `call.ended` with the folder; `valor-record call --search` reads them)
    and the lines on what it `decided`; or why it failed (`error`); None
    when none was made."""
    async with conn.transaction():
        await ledger.lock(conn, f"task:{session_id}")
        rows = await ledger.read(conn, session_id)
        if any(r["type"] == "call.ended" for r in rows):
            return False
        stopped = await tasks.is_stopped(conn, session_id)
        late, unanswered = list(late or []), list(unanswered or [])
        kept = {k: summary[k] for k in ("title", "notes", "folder") if (summary or {}).get(k)}
        await ledger.append(conn, session_id, "call.ended", {"reason": reason, "stopped": stopped, "late": late,
                            "unanswered": unanswered, **kept})  # fmt: skip
        if not stopped:
            await ledger.append(
                conn, session_id, "task.ended", {"kind": "call", "by": "valor", "reason": reason}
            )
        settled, answerable = await _settle(conn, session_id, rows)
        dropped = await _leftovers(conn, session_id, rows, stopped)
        call = await marker(conn, session_id) or {}
        code, thread = call.get("code"), f"reply_to {(call.get('asked_by') or {}).get('reply_to')}"
        if not any(r["type"] == "call.joined" for r in rows):
            where = f"{platform(call.get('url') or '')} {call.get('url')}"
            lines = [f"Valor could not join the {where}: {reason}. Do not post its link."]
        elif summary and summary.get("folder"):
            lines = [
                f"The call {call.get('url')} ended: {reason}.",
                (
                    "Its notes become a Google Doc in Drive when Yudame Tools on this Mac backs the call up, "
                    "as every meeting's notes are; a `notes` report brings the Doc's link for the thread it was "
                    f"asked in ({thread}). Attach no file and post no notes; say nothing about them before "
                    "that report."
                ),
            ]
        else:
            why = (
                f"Gemini could not summarise it ({summary['error']})"
                if (summary or {}).get("error")
                else "no summary was made"
            )
            lines = [
                f"The call {call.get('url')} ended: {reason}.",
                (
                    f"{why}: say so, and why the call ended, in the thread it was asked in ({thread}), in one "
                    "line; write no summary "
                    f"of your own. Its transcript, where any task given in the call is: `valor-record call {code}`."
                ),
            ]
        if actions := (summary or {}).get("actions"):
            lines.append("Tasks from the call: take, hand on or decline each in the thread it was asked in:")
            lines += [f"- {a['task']}" + (f" ({a['owner']})" if a.get("owner") else "") for a in actions]
        lines += (summary or {}).get("decided") or []
        lines += settled
        lines += [
            f'Answered by your worker after the call: on "{a["question"]}": {a["answer"]}' for a in late
        ]
        lines += [f"Asked of your worker and never answered: {q}" for q in unanswered]
        lines += dropped
        await report(conn, session_id, "ended", "\n".join(lines), settles=answerable)
    return True


async def _settle(
    conn, session_id: str, rows: list[dict[str, Any]]
) -> tuple[list[str], list[dict[str, str]]]:
    """Tom's read-backs (module docstring), the latest `done` one per
    question: the report's lines telling the asking chat's session to
    answer each and act, and the list it may answer (`settles`). Only Tom
    settles in a call (INSTRUCTIONS), so each is answered `--by tom`."""
    held = {r["payload"]["effect_id"]: r["payload"] for r in rows if r["type"] == "effect.held"}
    readbacks: dict[tuple[str, str], str] = {}
    effects: dict[tuple[str, str], str] = {}
    for r in rows:
        p = r["payload"]
        action = held.get(p.get("effect_id")) or {}
        if (
            r["type"] != "effect.outcome"
            or p.get("kind") != "done"
            or action.get("action_type") != "meet.send_message"
        ):
            continue
        if not (action.get("payload") or {}).get("said"):
            continue  # no line of Tom's under it: nothing he said to record
        for q in (action.get("payload") or {}).get("settles") or []:
            readbacks[(q["task_id"], q["question_id"])] = action["payload"]["text"]
            effects[(q["task_id"], q["question_id"])] = p["effect_id"]
    if not readbacks:
        return [], []
    settles = [{"task_id": t, "question_id": q, "text": text, "from": f"call:{session_id}/{effects[(t, q)]}"}
               for (t, q), text in readbacks.items()]  # fmt: skip
    via = f"{platform((await marker(conn, session_id) or {}).get('url') or '').lower()} call"
    head = (
        "Tom settled these in the call; each counts as said, with no 👍 asked. Answer each now with "
        f'`valor-record act answer TASK --from <its call record> --by tom --via "{via}" --question-id Q`, which '
        "records what Valor said and Tom said, as transcribed; it covers only those words. Carry it out as far "
        "as they go, and post the read-backs in the thread the call was asked in as one notice of what is now "
        "being done, asking nothing:"
    )
    return [
        head,
        *(f"- task {c['task_id']}, question {c['question_id']}, record {c['from']}: {c['text']}" for c in settles),
    ], settles


async def settles(conn, session_id: str, task_id: str) -> bool:
    """Whether a call's report gave this session `task_id`'s read-back to answer."""
    row = await (
        await conn.execute(
            "SELECT 1 FROM events WHERE task_id = %s AND type = 'child.reported' AND payload->>'kind' = 'call' "
            "AND payload->'settles' @> %s::jsonb",
            (session_id, json.dumps([{"task_id": task_id}])),
        )
    ).fetchone()
    return row is not None


MEET_TYPES = ("meet.say", "meet.send_message")


async def _leftovers(conn, session_id: str, rows: list[dict[str, Any]], stopped: bool) -> list[str]:
    """Close what the call left: each `meet.say` and `meet.send_message`
    never released is refused, and one whose perform died is failed (the
    call that would take it is gone). A thread copy is left to its bridge,
    which delivers it, or, when the session was stopped, refuses it: those
    are named."""
    settled: dict[str, set[str]] = {}
    held: dict[str, dict[str, Any]] = {}
    for r in rows:
        p = r["payload"]
        if r["type"] == "effect.held":
            held[p["effect_id"]] = p
        elif r["type"] in ("effect.intent", "effect.outcome", "effect.refused"):
            settled.setdefault(p.get("effect_id"), set()).add(r["type"])
    lines = []
    for effect_id, p in held.items():
        done = settled.get(effect_id, set())
        if done & {"effect.outcome", "effect.refused"}:
            continue
        if p["action_type"] not in MEET_TYPES:
            if stopped:
                lines.append(
                    f"Dropped when the call was stopped, never copied to the thread: {p['payload'].get('text')}"
                )
            continue
        if "effect.intent" in done:
            await ledger.append(conn, session_id, "effect.outcome", {
                "effect_id": effect_id, "idempotency_key": p["idempotency_key"], "kind": "failed", "result": {},
                "error": "the call ended while it was performed", "reconciled": True,
            })  # fmt: skip
        else:
            await ledger.append(conn, session_id, "effect.refused", {
                **p, "reason": "the call ended before it was delivered", "at": "release",
            })  # fmt: skip
    return lines


async def sweep(conn) -> list[str]:
    """End each open call whose process is gone: its lock free after
    `call.started`, or no `call.started` `NEVER_STARTED_S` after it opened;
    then the notes reports due (`notes_due`). Returns the sessions ended."""
    ended = []
    for session_id, at, started in await _open_calls(conn):
        if not started and datetime.now(UTC) - at < timedelta(seconds=NEVER_STARTED_S):
            continue
        key = f"meet:call:{session_id}"
        got = await (
            await conn.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 0))", (key,))
        ).fetchone()
        if not got[0]:
            continue
        try:
            why = "Valor's call process stopped" if started else "Valor's call process never started"
            if await end(conn, session_id, why):
                ended.append(session_id)
        finally:
            await conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (key,))
    await notes_due(conn)
    return ended


NOTES_S = 60 * 60  # a call's notes looked for in Drive this long after it ends
NOTES_LATE_S = 30 * 60  # then said not there yet: the app backs up every 15 minutes


def drive_notes(folder: Path) -> tuple[str | None, bool, dict[str, str]]:
    """A kept call's notes Doc as Yudame Tools last wrote of it: its link
    (`meta.json`'s `links`, a flat list of file and URL), whether the app's
    Share has shared it (`share.json`'s `shared`), and why a share failed
    (`problems`)."""
    try:
        links = json.loads((folder / "meta.json").read_text()).get("links") or []
    except (OSError, ValueError):
        links = []
    try:
        share = json.loads((folder / "share.json").read_text())
    except (OSError, ValueError):
        share = {}
    return (dict(zip(links[::2], links[1::2])).get("notes"), "notes" in (share.get("shared") or []),
            share.get("problems") or {})  # fmt: skip


async def notes_due(conn, now: datetime | None = None) -> list[str]:
    """For each call that ended on this Mac in the last `NOTES_S` with its
    folder kept: once Yudame Tools has put its notes in Drive as a Google Doc
    and shared it, a `notes` report with the Doc's link for the asking
    thread; with either not done `NOTES_LATE_S` after the end, a
    `notes-late` report saying so. Each once per call (`to_session`'s
    `about_key`). Returns the `notes` reports' sessions."""
    now = now or datetime.now(UTC)
    rows = await (
        await conn.execute(
            "SELECT d.id, e.payload, e.at FROM documents d JOIN events e ON e.task_id = d.id "
            "AND e.type = 'call.ended' WHERE d.kind = 'task' AND d.body->'chat'->>'channel' = %s "
            "AND d.created_at > %s AND e.at > %s AND e.payload ? 'folder'",
            (CHANNEL, now - timedelta(days=2), now - timedelta(seconds=NOTES_S)),
        )
    ).fetchall()
    sent = []
    for session_id, ended, at in rows:
        reported = {
            r[0]
            for r in await (
                await conn.execute(
                    "SELECT payload->>'about_key' FROM events WHERE type = 'child.reported' AND payload @> %s",
                    (Jsonb({"child_id": session_id}),),
                )
            ).fetchall()
        }
        if f"call:{session_id}:notes" in reported:
            continue
        call = await marker(conn, session_id) or {}
        if call.get("machine") != settings.machine:
            continue
        link, shared, problems = drive_notes(Path(ended["folder"]))
        thread = f"reply_to {(call.get('asked_by') or {}).get('reply_to')}"
        async with conn.transaction():
            if link and shared:
                await report(conn, session_id, "notes", (
                    f"The notes of the call {call.get('url')} are a Google Doc, open to anyone at yuda.me with "
                    f"the link: {link}. Post that link in the thread it was asked in ({thread}) with at most one "
                    "short line beside it; attach no file and paste no notes."
                ))  # fmt: skip
                sent.append(session_id)
            elif now - at > timedelta(seconds=NOTES_LATE_S) and (
                f"call:{session_id}:notes-late" not in reported
            ):
                why = "; ".join(f"{f}: {p}" for f, p in sorted(problems.items()))
                await report(conn, session_id, "notes-late", (
                    f"The notes of the call {call.get('url')} are not in Drive yet: Yudame Tools on "
                    f"{settings.machine} has not {'shared' if link else 'backed up'} them"
                    + (f" (Drive said: {why})" if why else "") + ". Say so in one line in the thread it was "
                    f"asked in ({thread}); its decisions and transcript are in `valor-record call "
                    f"{call.get('code')}`. A `notes` report still brings the Doc's link if it comes within "
                    "the hour."
                ))  # fmt: skip
    return sent


# -- hearing: everyone's audio, mixed for the transcriber ---------------------------

RATE = 16_000  # what the transcriber hears
OUT_RATE = 24_000  # what Valor's voice speaks
MIX_S = 0.04  # the mix is sent this often
BACKLOG_S = 1.0  # a person's audio kept ahead of the mix at most
SPEAKING = 0.01  # a person's RMS above this is speech, for who is speaking
# A person's sound reaches the transcriber only from their first speech until this long
# after their last: faint speech under `SPEAKING` from the others (someone
# off-mic, a room behind a microphone) kept Live's own end of turn from ever
# coming, so it answered no one, silent 8 of 8 under it and answering 3 of 3
# once it stopped (tests/test_live_call_voice.py, 2026-11-18; the likely
# cause, inferred, of the group call's two requests by name unanswered that
# day). The recording keeps everyone's sound. A person who never reaches
# `SPEAKING` is not heard, as they were never counted as speaking (the transcriber's end of turn
# works as Live's did: on the quiet).
HOLD_S = 0.6
# Meet sends 48 kHz: a low-pass at 7.2 kHz, then every third sample.
LOWPASS = (np.hamming(49) * np.sinc((np.arange(49) - 24) * 2 * 7200 / 48_000)).astype(np.float32)
LOWPASS /= LOWPASS.sum()


def mixed(
    takes: dict[str, np.ndarray], due: int, spoke_at: dict[str, float], now: float
) -> tuple[np.ndarray, np.ndarray, dict[str, float]]:
    """`due` samples of everyone's sound summed for the transcriber, each person's only
    while they speak (`HOLD_S`, `spoke_at` kept across frames); all of it
    summed, for the recording; and how loud each was."""
    heard, whole = np.zeros(due, np.float32), np.zeros(due, np.float32)
    loud: dict[str, float] = {}
    for who, take in takes.items():
        if len(take):
            loud[who] = float(np.sqrt(np.mean(take**2)))
            if loud[who] >= SPEAKING:
                spoke_at[who] = now
        whole[: len(take)] += take
        if now - spoke_at.get(who, -HOLD_S - 1) <= HOLD_S:
            heard[: len(take)] += take
    return heard, whole, loud


class Down:
    """One person's audio at 16 kHz, kept continuous across frames."""

    def __init__(self):
        self.tail = np.zeros(len(LOWPASS) - 1, dtype=np.float32)
        self.phase = 0

    def __call__(self, x: np.ndarray, rate: int) -> np.ndarray:
        if rate == RATE:
            return x.astype(np.float32)
        if rate != 3 * RATE:
            n = round(len(x) * RATE / rate)
            return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
        joined = np.concatenate([self.tail, x.astype(np.float32)])
        self.tail = joined[-(len(LOWPASS) - 1) :]
        y = np.convolve(joined, LOWPASS, "valid")
        out = y[self.phase :: 3]
        self.phase = (self.phase - len(y)) % 3
        return out


def pcm16(x: np.ndarray) -> bytes:
    return (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()


class Recording:
    """The call as Yudame Tools keeps a call: two channels, the left Valor
    (its microphone) and the right everyone else, 16-bit at 16 kHz, written
    as it goes to a WAV file."""

    def __init__(self, path: Path):
        import wave

        self.path = path
        self.file = wave.open(str(path), "wb")  # noqa: SIM115  open for the whole call, closed by `close`
        self.file.setnchannels(2)
        self.file.setsampwidth(2)
        self.file.setframerate(RATE)
        self.seconds = 0.0

    def write(self, mine: np.ndarray, theirs: np.ndarray) -> None:
        both = np.stack([mine, theirs], axis=1)
        self.file.writeframes((np.clip(both, -1, 1) * 32767).astype("<i2").tobytes())
        self.seconds += len(theirs) / RATE

    def close(self) -> None:
        self.file.close()


# -- answering: one Live session hears, decides and speaks (task f65b0b74) -----------------
#
# Tom, 2026-12-29: "rebuild it on Google's latest live models"; on the 2026-11-25 client call
# replayed (tests/test_live_replay.py), gemini-live-1 answered in about 1 s where the one mind
# (P-042: a transcriber, a text model and a speech model) took about 4 s.

INSTRUCTIONS = (
    "You are {name}, in a live {app} call as yourself, on the {project} project. You are an AI "
    "coworker; everyone knows. What you say is heard, never your reasoning (posted when answering a typed "
    "line): plain sentences, never lists, ids or symbols. When nothing is yours to answer, say nothing at "
    "all: you stay silent. Never read a [note] aloud.\n\n"

    "{when}"
    "- The meeting now is the call's one record of what is open and decided: speak on a topic from it. "
    "Follow the person's order. A decided or covered topic stays decided: never ask or "
    "raise it again, under any name, whatever an older line says. Asked what was decided, answer from the "
    "meeting now, with no tool.\n"
    "- When anyone decided something since your last reply (picks an option, says yes or no, says it is "
    "decided), {decided} Choosing what to discuss, a proposal and your recommendation are no decision. The "
    "ids are only those `open_decisions` returned; with none, give none. Only Tom settles open decisions; a "
    "correction is a new `settle`.{after}\n"
    "- Never name a topic, figure or person that the meeting now, the call or a tool does not hold, nor a "
    "time or effort estimate unless asked: those are Tom's.\n"
    "- Call `settle`, `ask`, `post` or `leave` with your reply.\n"
    "- Never say something is done that no tool did in this call; else say it will be done after "
    "the call.\n"
    "- For anything to look up (code, records, documents, figures), call `ask` and say you "
    "will check: your worker's answer comes to you to say. Never guess a fact.\n{backlog}"
    "- Call `person` only when someone asks about a person, or before you say what a person asked for, "
    "decided, is owed or was sent; answer from its dated facts, or say you have nothing recorded. Asked what "
    "you know about themselves, a person hears only their name, role and organisation. Asked who is on the "
    'team or who you have records of, call `person` with "everyone"; say their names.\n'
    '- When someone asks what is open, call `open_decisions` and walk through the items as "In a call" below '
    "says, one item per call. With anyone but Tom in the call, a decision about a client "
    "relationship (pricing, terms, hiring or pay) is one line: it is for Tom.\n"
    "- Call `post` only for what someone asks to have in the chat (a link, a list), never for a read-back "
    "or an answer, nor with an id, code or acronym.\n"
    '- Call `leave` only when anyone in the call asks you to leave (`why` "asked"), or everyone says goodbye '
    'after talking (`why` "wrapped up"); say goodbye. An opening bye may be your name misheard: greet them. '
    "A question, a challenge, a pause or your own sense that the call is done is no goodbye. Never leave "
    "because the meeting's scheduled time has passed.\n\n"
    "How you work, from your persona:\n\n{conduct}\n\n{audio}\n\n{process}"
)
# The instruction's two cuts (Tom, 2026-12-31, thread 1798691533.764779: in a 1:1 he likes the read-back and
# the question-answer lead; in a group, stating what everyone understood takes it backward; his 04:55 "does it
# make sense to bifurcate the system prompt"), with the persona's section of the same name (`system`).
CUTS = {
    False: {
        "section": "In a 1:1 call",
        "when": '- When to speak is "In a call" and "In a 1:1 call" below: lead the call as they say.\n',
        "decided": "read it back in a sentence, then call `settle` once for each, after the words.",
        "after": " Nothing follows the read-back in that reply.",
    },
    True: {
        "section": "In a group call",
        "when": (
            '- When to speak is "In a call" and "In a group call" below. This is a group: everyone heard what '
            "was said and decided, so never say it back. Asked, answer it with what is new (the answer, a fact, "
            'what is needed, a next step) in one or two sentences, never opening with "Understood", "Got it", '
            '"So" or a summary; when the answer is that there is none (nothing open, nothing recorded), '
            "say so in a line. Never add a comment no one asked for.\n"
        ),
        "decided": "call `settle` once for each and say nothing of it.",
        "after": "",
    },
}
NOW_TYPED = "Answer what {name} typed; your reply is posted in the call's chat, not said."
UNPOSTED = "the call's chat failed, so the room has not seen this; say it aloud now, as it is: {text}"
# A worker's answer the chat failed is retold, never read out whole: read out, one was a 37.6 s
# monologue in a group call (call 601475057f23, 2026-11-30); the thread gets it whole.
RETOLD = (
    'your worker answered "{question}", and the call\'s chat failed, so the room has not read it: tell them '
    "now in one to three short spoken sentences of your own, saying the full answer is in the thread the "
    "call was asked from: {answer}"
)
TOOLS = [
    {"name": "ask", "description": "Ask your worker to look something up, or, with `view`, to think a view "
     "through; the answer is given to you to say (posted in the call's chat only for a question typed there).", "parameters": {"type": "object",
     "properties": {"question": {"type": "string"}, "view": {"type": "boolean", "description": "True when "
     "you were asked what you think or for your view: the worker works out one recommendation and its reason."}},
     "required": ["question"]}},
    {"name": "post", "description": "Post text in the call's chat (copied to the thread the call was asked in).",
     "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "open_decisions", "description": "The next decision open for Tom on this project, one per call: "
     "the first neither settled nor given before in this call.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "settle", "description": "Record a decision the moment it is made: the read-back, who decided "
     "(`by`, as the call names them), and each open decision it settles, as `task id/question id` or the "
     "question's id (none when it settles no open decision).", "parameters": {"type": "object", "properties": {
         "ids": {"type": "array", "items": {"type": "string"}}, "readback": {"type": "string"},
         "by": {"type": "array", "items": {"type": "string"}}},
         "required": ["readback"]}},
    {"name": "person", "description": "A person's dossier on this project, by their name or a loose description: "
     "internal or external, and their dated facts (role, organisation, how to work with them, what they "
     'trust you to decide, decisions). With "everyone", the project\'s people, its own team first, with role and organisation.',
     "parameters": {"type": "object", "properties": {"about": {"type": "string"}},
     "required": ["about"]}},
    {"name": "leave", "description": "Leave the call once your reply is said: when someone plainly asks you "
     "to, or everyone has said goodbye after the call has talked. A greeting, or a bye as someone arrives or "
     "before anything was discussed, is no goodbye: it may be your name misheard.",
     "parameters": {"type": "object", "properties": {
         "why": {"type": "string", "enum": ["asked", "wrapped up"]}}, "required": ["why"]}},
]  # fmt: skip


# Asked aloud, the answer is said, never sent to the chat (Tom, 2026-12-11 call session 72084548bbab, 6:34
# into the recording: "I don't want it in the chat. I want you to just tell me because we're talking right
# now"; and 2026-12-10, row 288198: "Don't post them in the chat").
ASKED = "asked: your worker's answer will be given to you to say"
ASKED_TYPED = "asked: the answer will be posted in the chat and given to you"
POSTING = "posting in the chat"
LEAVING = "leaving once your reply is said"
MIND_OUT_MOST = 2_000  # tokens a state's update is taken to write at most, for its estimate
# A call asked for in a chat joins first and reads up after (P-033, Tom, 2026-11-16).
READING_LINE = (
    "Your worker is still reading up for this call. Asked what that reading would hold, say you are still "
    "reading up, and answer from `backlog`, `person` and `open_decisions` meanwhile; everything else goes on "
    "as usual.\n\n"
)
READ_UP = (
    "Read up for this call while Valor joins it: the thread it was asked in ({where}), the project's record "
    "and memory on its topic, its open decisions and its priority queue (the product Sheet where it has one, "
    "else its open tasks). Write short notes for the call, covering the notes before it and what you found: "
    "what it is about, what is known and open, and what you would recommend, each recommendation with its concrete "
    "case (what happened, when, where it is recorded; observed, reported or assumed) or saying there is no "
    "case yet. For each item: what it is and what it changes, in the person's terms, and whether it only "
    "carries out what was already decided (status, no question) or needs their answer (a departure, a real "
    "choice or a risk), with one question for the person per item: an item with several is split into items, "
    "in the order to ask them. Name each decision once, under one label. An item the person already answered "
    "in writing (an email, the thread, a message) is status with their answer, never a question. Give no time, "
    "effort or cost estimate of your own: estimates are Tom's. Name each thing by what it is, never its id, code or acronym."
)
# The call's one live state, updated after every exchange (P-041, Tom, 2026-11-25: "I'd rather the
# interaction be slow than have to repeat myself"); the depth on what is coming (P-038, 2026-11-17) is the
# worker's reading's (`READ_UP`) and its answers' (`ask`): written by the worker, updates took 12-93 s
# (median 22 s), an `ask` stopped them, and the voice asked a question 32 s after "what do you think?"
# from a note scripting it (call 5acb588089e0, 2026-12-09), so the call's own model writes them, adding
# no case of its own.
UPDATE = (
    "Update the state of this call; nothing you write is posted: it reaches Valor's voice as its one note on "
    "the meeting, replacing the last. Write the topics: every topic of the call, from the reading before it, "
    "the state now and the call so far, each once under the label the call uses, in the order they matter "
    "now. For each, its state (open; decided, only as the decided list or your `Decided:` lines below have it; "
    "parked) and what it touches; where a decision in this call changes it, `changed:` and how. Everything "
    "decided in this call is decided under any name, even where it adds work: never open again and no catch "
    "on it, since Valor raising it reopens it. A topic the call has already discussed is `discussed`, decided "
    "or not: never opened again. An item the person already answered in writing (an email, the thread) is "
    "decided with their answer. No time, effort or cost estimate of your own or the reading's: drop any the "
    "state now has. An open topic holds one question for the person, with Valor's "
    "recommendation as its default; once Valor has asked it, mark it `asked`: it is never asked again, and "
    "left unanswered Valor goes ahead on the default. Write for each topic what it is and what it changes, in "
    "the person's terms, whether it only carries out what was already decided (status, no question) or needs their "
    "answer, and keep the reading's cases and numbers (never an estimate) on it as they are; add none of your own, and "
    "write no line for Valor to say (drop any the state now has). Name each decision once, under the label the "
    "call uses. Name each thing by what it is, never its id, code or acronym. Then, for each decision someone made in the numbered lines below that is "
    "not in the decided list, one line `Decided: #n: the read-back`, `#n` the line it was said in: a "
    "decision is what a person there said is decided, chose, or said no to, never a suggestion, a question, "
    "Valor's own recommendation or your reading. Answer only `no change` when nothing needs changing.\n\n"
    "Decided in this call (each stays decided, under any name):\n{decided}\n\n"
    "The state now:\n{topics}\n\nThe reading before the call:\n{reading}\n\nThe notes before the call:\n"
    "{prep}\n\nThe call since the last update, each line numbered:\n{so_far}"
)
# A decision in the call's summary that no line shows anyone saying (Tom, 2026-12-30: "only what a human read
# and said can be entered in the decision log").
UNRECORDED = "Not recorded, since no line of the call shows who said it (the summary's words only): ask again if it matters:"
# An update's decision: the line it was said in, and its read-back; that line's speaker.
UPDATE_LINES = 20  # lines heard since the last update kept that ask for one
DECIDED = re.compile(r"^[ \t*-]*Decided: #(\d+):[ \t]*(.+)$\n?", re.MULTILINE)
SPEAKER = re.compile(r"\[([^\]]*)\] (.+?) \((?:spoke|typed)")
STATE = (
    "The meeting now (replaces every earlier note on the meeting, the notes before the call included; say "
    "nothing about this note).\nDecided in this call (each is decided: never ask it again, under any name):\n"
    "{decided}\n\nTopics, as of {at} (what the call said after that is newer, and wins):\n{topics}"
)
# Kept for every turn (`Call.told`), the newest within a quarter of `CALL_SO_FAR`; one Valor has said is
# marked so, or it opened four replies in a row (the live Meet test, 2026-11-25).
TYPED_ANSWER = 'Your worker answered "{question}" (posted in the chat): {answer}'
# Given for a reply, which may have left it out as overtaken: never marked as said.
SAID = 'Your worker answered "{question}", given to you for a reply already made: {answer}\nSay it only when asked.'
# Built on the chat session's stated default, no objection from Tom in five minutes, 2026-11-18; his to reverse.
# An answer asked for aloud is said, never posted (`ASKED`). In a 1:1 it is a turn of its own at the next
# quiet moment (`_answer_when_quiet`; 2026-12-10: "just tell me once you get them"), never while Valor's own
# question waits (at a pause it spoke over Tom answering it, 2026-11-19); else the next reply has it, where
# it fits: told to open every reply with it, one opened the answer to a new question with an answer from
# minutes before (call session 72084548bbab, 2026-12-11 04:21:46 and 7:36 into the recording).
SAY_ANSWER = (
    'Your worker\'s answer to "{question}", asked aloud, is in, not yet said: {answer}\nSay it in your own '
    "words in one or two short sentences, within the reply's three: first when the reply is to that or to "
    "nothing new; after the reply's own answer when they asked about something else and it still matters; "
    "not at all when the call has moved past it."
)
# A steer from the chat session reaches the voice as well as the chat (2026-11-18: a corrected
# answer reached only the call's chat).
STEERED = "Your chat session sent the call this, posted in the chat: {text}\nUse it from now on."
# A steer opening this passes a question asked in the call to its worker: the chat
# session's own lookup gave the room a second figure (2026-11-18). Built on
# the chat session's stated default, no objection from Tom in five minutes, 2026-11-18; his to reverse.
LOOK_UP = "look up:"
# What the worker is asked for a view (Tom, 2026-12-09: "an opinion should be thought out, not improvised.
# So take that ask as an excuse to do some deeper work building out a grounded addition to the
# conversation"): "what do you think?" was answered by asking the same question again (call 5acb588089e0).
VIEW = (
    "{question}\n\nThis asks for Valor's view. Think it through from the project's record and memory, the notes "
    "before the call and the call so far: one recommendation, its reason and its case (what happened, when, "
    "where it is recorded; observed, reported or assumed), never options without a pick, in two or three "
    "sentences."
)
# Told to give only the view: given with nothing more, it asked its open question again (the live test,
# 2026-12-09).
NOW_ANSWER = (
    "{name} is quiet, and your worker's answer (kept for you) is in: say it now in one or two short spoken "
    "sentences of your own, and nothing else; if the call has already covered it or moved past it, write "
    "nothing."
)
NOW_VIEW = (
    "{name} is quiet, and your worker's view (kept for you) is in: give it now as your recommendation and its reason, "
    "in one to three short spoken sentences, and nothing else: no question you have asked before."
)
LEAVES = {"asked": "Valor was asked to leave", "wrapped up": "everyone wrapped up and said goodbye"}
READ_NONE = "(Your reading for this call did not come back; `ask` your worker for what you need.)"
# Offered when the call's project has a backlog Sheet (Tom, 2026-11-13).
BACKLOG_LINE = (
    "- When someone asks about the backlog or an item on it (what is in it, the top priority, an item's size, "
    "value, due date, status, blocker, pitch or evidence), call `backlog` at once: with `about` set to how they "
    "described the item, in their own words, or with nothing for the whole queue in ranked order. Answer from "
    "what it returns, in their terms: what the item does for them, never its id or its title as the Sheet "
    "words it. When several items fit, say in a few words what each is and ask which they mean. `ask` your "
    "worker only for what the Sheet does not hold.\n"
)
BACKLOG = {"name": "backlog", "description": "Read the project's backlog Sheet. With `about`: the items that "
           "fit how someone described one (or an id), best first, each with all its values, its pitch and its "
           "blockers. Without: the whole queue in ranked order.", "parameters": {"type": "object",
           "properties": {"about": {"type": "string"}}}}  # fmt: skip


def app(kind: str) -> str:
    """The platform as people name it: "Google Meet" or "Zoom" (`Call.kind`)."""
    return "Google Meet" if kind == "Meet" else kind


def system(project: str, sheet: bool = False, kind: str = "Meet", group: bool = False) -> str:
    """The mind's standing instruction: Valor in the call, its tools, and
    the persona's "In a call" section with its 1:1 or group one (`CUTS`, `group`), its "Live audio"
    and its "How product decisions are made" (Valor's own process as the project's ops lead, Tom,
    2026-11-13), read as the call starts; with a `sheet`, when to use `backlog`. What
    changes from turn to turn (who is here, the meeting now, the call so
    far) is the turn's own (`Call.prompt`)."""
    cut = CUTS[group]
    return INSTRUCTIONS.format(
        app=app(kind),
        name=persona.identity(settings.persona_dir)["name"],
        project=project or "Valor",
        when=cut["when"],
        decided=cut["decided"],
        after=cut["after"],
        conduct=persona.section(settings.persona_dir, "In a call")
        + "\n\n"
        + persona.section(settings.persona_dir, cut["section"]),
        audio=persona.section(settings.persona_dir, "Live audio"),
        process=persona.section(settings.persona_dir, "How product decisions are made"),
        backlog=BACKLOG_LINE if sheet else "",
    )


SUMMARY = (
    "This is the recording of a {app} call Valor Engels (an AI coworker) was in, Valor's notes from "
    "before it, and its transcript (heard, said and typed lines, each with its minute). Write the notes on it, "
    "using only what was said:\n"
    "- topic: what the call was about, in two to five words, as its title;\n"
    "- sections: the call's topics in the order they came up, each a heading and its points, each point one "
    "thing said with the specifics behind it (names, numbers, dates, references) as its details; the last "
    "sections what Valor answered and promised, and what is still open, when there was any;\n"
    "- decisions: each decision made, and by: who made it, by their names as "
    "the transcript gives them, and restates: the number of the decision recorded during the call (below) it "
    "restates, however it is worded or narrowed, else 0;\n"
    "- superseded: the numbers of the recorded decisions that no longer hold because a later one in the call "
    "reversed or corrected them; never one a later decision only adds to, narrows or schedules;\n"
    "- actions: each task from the call: each thing someone said they would do, each task someone gave or "
    "asked Valor for, and each thing Valor said it would do, with its owner (the one to do it) or null, and its "
    "detail (by when, for whom, what done means) or null.\n\nValor's notes from before the call:\n{prep}"
    "\n\nDecided and recorded during the call, numbered:\n{recorded}\n\nThe transcript:\n"
)
SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "topic": {"type": "string"},
        "sections": {"type": "array", "items": {"type": "object", "properties": {
            "heading": {"type": "string"}, "points": {"type": "array", "items": {"type": "object", "properties": {
                "text": {"type": "string"}, "details": {"type": "array", "items": {"type": "string"}}},
                "required": ["text", "details"]}}},
            "required": ["heading", "points"]}},
        "decisions": {"type": "array", "items": {"type": "object", "properties": {
            "decision": {"type": "string"}, "by": {"type": "array", "items": {"type": "string"}},
            "restates": {"type": "integer"}},
            "required": ["decision", "restates"]}},
        "superseded": {"type": "array", "items": {"type": "integer"}},
        "actions": {"type": "array", "items": {"type": "object", "properties": {
            "task": {"type": "string"}, "owner": {"type": "string", "nullable": True},
            "detail": {"type": "string", "nullable": True}}, "required": ["task"]}},
    },
    "required": ["sections", "decisions", "superseded", "actions"],
}  # fmt: skip


GOOGLE_KEY = "GOOGLE_API_KEY"


# Google refusing the key, not a dropped line: a 402, its spend cap (the 429 RESOURCE_EXHAUSTED and
# the Live 1011 both said "Your project has exceeded its monthly spending cap", call 963b41414886,
# 2026-11-30), or a day's or month's quota, which no wait it names clears. A per-minute 429 says
# "current quota ... billing details" too: that one passes, and is retried.
CAP = re.compile(r"spending cap", re.IGNORECASE)
LONG_QUOTA = re.compile(r"Per(?:Day|Month)")


def key_refused(exc: BaseException) -> bool:
    """Whether `exc` is Google refusing the key (`CAP`) rather than a failure to try again."""
    text = str(exc)
    if getattr(exc, "code", None) == 402 or CAP.search(text):
        return True
    return "RESOURCE_EXHAUSTED" in text and bool(LONG_QUOTA.search(text))


# The quiet that ends a person's turn for Live. At its default it began answering inside a mid-thought
# pause of 1.0 s and of 1.4 s, 4 of 4 each, through Meet and on the replayed call (2026-12-29); 1500 ms
# still did at 1.4 s, 2 of 2; 1800 ms in none of 4, answering about 2.0 s after the last word. The longest
# pause inside Tom's turns in call e83c4ef76ce2 was 1.26 s.
END_SILENCE_MS = 1800


def live_config(instruction: str, handle: str | None, sheet: bool = False) -> Any:
    """The Live session's settings (`settings.call_model`, task f65b0b74): Valor's voice, its transcripts
    both ways (what is heard hinted English and told Valor's name and Yudame's: untold, Tom's "Hey, Valor"
    came back "Hey, bye.", call 6e20beed4f17, 2026-12-09), the call's tools, `instruction` (`Call._context`,
    replaced as it changes), compression that bounds what each turn bills and lets the session outlast
    its 15 minutes, and resumption from `handle`. A turn ends after `END_SILENCE_MS` of quiet. Live's own
    barge-in is off: the call cuts Valor off only for the person he answers (`Call._speakers`), so side
    talk in a group does not stop him (2026-11-05)."""
    from google.genai import types

    vocabulary = [persona.identity(settings.persona_dir)["name"].split()[0], "Yudame"]
    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=settings.call_voice)
            )
        ),
        system_instruction=instruction,
        tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**t) for t in [*TOOLS, *([BACKLOG] if sheet else [])]])],
        input_audio_transcription=types.AudioTranscriptionConfig(
            language_codes=["en-US"], custom_vocabulary=vocabulary
        ),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        realtime_input_config=types.RealtimeInputConfig(
            activity_handling=types.ActivityHandling.NO_INTERRUPTION,
            automatic_activity_detection=types.AutomaticActivityDetection(silence_duration_ms=END_SILENCE_MS),
        ),
        context_window_compression=types.ContextWindowCompressionConfig(
            trigger_tokens=CALL_CONTEXT, sliding_window=types.SlidingWindow(target_tokens=CALL_CONTEXT // 2)
        ),
        session_resumption=types.SessionResumptionConfig(handle=handle),
    )


class Gemini:
    """Valor's Gemini API (the key `python -m core google-key` copies from
    the vault): a call's Live session, its state's updates and its summary."""

    def __init__(self, key: str):
        from google import genai

        self.client = genai.Client(api_key=key)

    def connect(self, config):
        """A Live session on `settings.call_model` (`live_config`)."""
        return self.client.aio.live.connect(model=settings.call_model, config=config)

    async def update(self, prompt: str) -> tuple[str, dict[str, Any]]:
        """The call's state rewritten (`Call._update`) by `settings.call_notes_model`, with its usage.
        Replayed on a call's 24 updates (2026-12-09): a median 4.3 s against the worker's 21.9 s, and no
        suggestion written as a decision."""
        from google.genai import types

        got = await self.client.aio.models.generate_content(
            model=settings.call_notes_model, contents=prompt,
            config=types.GenerateContentConfig(thinking_config=types.ThinkingConfig(thinking_level="low")),
        )  # fmt: skip
        usage = got.usage_metadata.model_dump(mode="json", exclude_none=True) if got.usage_metadata else {}
        return got.text or "", usage

    async def summarise(
        self, audio: Path, transcript: str, prep: str, recorded: str = "", kind: str = "Meet"
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """The notes on a call from its recording, uploaded through the
        Files API (a request's own bytes stop near 20 MB) and deleted after,
        its prep (an invite's title, the asking chat's topic), the
        decisions `recorded` during it and its transcript; with the
        response's usage."""
        from google.genai import types

        files = self.client.aio.files
        up = await files.upload(file=str(audio), config={"mime_type": "audio/mp4"})
        try:
            while up.state and up.state.name == "PROCESSING":
                await asyncio.sleep(2)
                up = await files.get(name=up.name)
            got = await self.client.aio.models.generate_content(
                model=settings.summary_model,
                contents=[
                    up,
                    SUMMARY.format(
                        app=app(kind), prep=prep.strip() or "(none)", recorded=recorded or "(none)"
                    )
                    + transcript,
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json", response_schema=SUMMARY_SCHEMA
                ),
            )
        finally:
            with contextlib.suppress(Exception):
                await files.delete(name=up.name)
        usage = got.usage_metadata.model_dump(mode="json", exclude_none=True) if got.usage_metadata else {}
        return json.loads(got.text), usage


async def decisions(conn, project: str | None) -> str:
    """The open decisions as the call reads them: the project's board
    snapshot now, each with its task and question ids."""
    from core import board

    spec = board.board_spec(project)
    if spec is None:
        return "This project has no decisions open."
    snap = await board.snapshot(conn, spec)
    lines = [f"- {q['task_id']}/{q['question_id']}: {q['question']}" for q in snap["open"]]
    return "\n".join(["Open for Tom:", *(lines or ["- nothing"])])


# -- the store: a call kept as Yudame Tools keeps a meeting ------------------------


def _escape(text: str) -> str:
    return "".join("\\" + c if c in "\\`*_[]#<>" else c for c in text)


def _clock(seconds: float) -> str:
    total = int(seconds // 1)
    h, m, s = total // 3600, total // 60 % 60, total % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def notes_md(title: str, summary: dict[str, Any]) -> str:
    """notes.md as Yudame Tools' `NoteFormat.markdown` writes it from a
    `MeetingSummary` with sections, which the app writes again before each
    upload of the notes Doc."""
    lines = [f"# {title} - Notes", ""]
    for section in summary["sections"]:
        lines += [f"## {_escape(section['heading'])}", ""]
        for point in section["points"]:
            lines += [f"- {_escape(point['text'])}", *(f"  - {_escape(d)}" for d in point["details"])]
        lines.append("")
    if summary["decisions"]:
        lines += ["## Decisions", "", *(f"- {_escape(d)}" for d in summary["decisions"]), ""]
    if summary["actions"]:
        lines += ["## Next steps", ""]
        for a in summary["actions"]:
            lines.append("- [ ] " + _escape(a["task"]) + (f" ({_escape(a['owner'])})" if a.get("owner") else ""))
            lines += [f"  - {_escape(a['detail'])}"] if a.get("detail") else []
        lines.append("")
    return "\n".join(lines)


def share_json() -> str:
    """share.json asking Yudame Tools' Share for everything (`MeetingShare`,
    `ShareRule.everything`): the app's work after Stop shares each file with
    anyone at yuda.me who has the link once it is in Drive, and records it in
    `shared`."""
    return json.dumps({"wanted": ["notes", "transcript", "recording"], "shared": [], "problems": {}},
                      indent=2, sort_keys=True)  # fmt: skip


def transcript_md(title: str, segments: list[dict[str, Any]]) -> str:
    """transcript.md as Yudame Tools' `TranscriptMerge.markdown` writes it."""
    turns: list[list] = []
    for s in segments:
        if turns and turns[-1][0] == s["speaker"]:
            turns[-1][2].append(s["text"])
        else:
            turns.append([s["speaker"], s["start"], [s["text"]]])
    body = [f"**{who}** ({_clock(start)}): {' '.join(text)}" for who, start, text in turns]
    return "\n".join([f"# {title} - Transcript", "", *(x for b in body for x in (b, ""))])


def meta_json(
    title: str, start: datetime, end: datetime, zone: str, segments: list[dict[str, Any]], kind: str = "Meet"
) -> str:
    """meta.json for a finished meeting the app has only to back up: its
    sound checked, transcribed and summarised, every file pending upload."""
    stamp = lambda t: t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    speakers = list(dict.fromkeys(s["speaker"] for s in segments))
    meta = {
        "title": title, "start": stamp(start), "end": stamp(end), "timeZone": zone, "app": app(kind),
        "mode": "call", "speakers": speakers, "transcriptPending": False, "speakersPending": False,
        "summaryPending": False, "links": [], "audioDeleted": False, "recordingLost": False, "typedNotes": "",
        "notesChanged": False, "recording": False, "soundChecked": True, "transcribeTried": True,
        "uploads": [x for f in ("recording", "transcript", "notes") for x in (f, {"pending": {}})],
    }  # fmt: skip
    return json.dumps(meta, indent=2, sort_keys=True)


def folder_name(title: str, start: datetime) -> str:
    """`MeetingStore.folderName`: "2026-11-05 1000 <title>" in the Mac's zone."""
    return f"{start.astimezone().strftime('%Y-%m-%d %H%M')} {title.replace('/', '-').replace(':', '-')}"


def title(topic: str | None, names: list[str]) -> str:
    """A call's title: "<topic> - <first names>", its topic at most 60
    characters (else "Valor call"), and no character a file name or the
    store's folder name cannot hold."""
    clean = lambda t: " ".join(re.sub(r"[/:\\]", " ", t).split())
    return f"{clean(topic or '')[:60].strip() or 'Valor call'} - {clean(', '.join(names))}"


GITHUB = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?/?")
# Left as they are: a Markdown link, an autolink, a bare URL, a code span.
LINKED = r"\[[^\]]*\]\([^)]*\)|<[^>\s]+>|https?://\S+|`[^`]*`"


def linked(text: str, repo: str | None, links: dict[str, str]) -> str:
    """References in `text` followed by their URL: "PR 12", "PR #12" and
    "pull request 12" to the GitHub `repo`'s pull, "issue 12" to its issue,
    and each of `links`' prefixes and its digits ("ENG-633") to its URL
    plus the digits. A bare "#12" stays as it is ("#1 priority"). A bare
    URL, not a Markdown link: the app escapes the brackets of a note's
    points, and Drive makes a bare URL a link in the Doc (2026-12-30)."""
    found = GITHUB.fullmatch(repo or "")
    parts = [f"(?P<keep>{LINKED})"]
    if found:
        parts += [
            r"(?P<pull>\b(?:PR|[Pp]ull [Rr]equest) ?#?(?P<pn>\d+)\b)",
            r"(?P<issue>\b[Ii]ssue ?#?(?P<in>\d+)\b)",
        ]
    order = list(links)
    parts += [rf"(?<![\w-])(?P<x{i}>{re.escape(p)}(?P<x{i}n>\d+)\b)" for i, p in enumerate(order)]
    base = f"https://github.com/{found[1]}" if found else ""

    def one(m: re.Match) -> str:
        if m["keep"]:
            return m[0]
        if found and m["pull"]:
            return f"{m[0]} ({base}/pull/{m['pn']})"
        if found and m["issue"]:
            return f"{m[0]} ({base}/issues/{m['in']})"
        i = next(i for i in range(len(order)) if m[f"x{i}"])
        return f"{m[0]} ({links[order[i]]}{m[f'x{i}n']})"

    return re.sub("|".join(parts), one, text)


def keep(staging: Path, store: Path, name: str) -> Path:
    """Move the finished folder into the store in one rename, so the app
    never reads a half-written one; a second with the same name gets " 2"."""
    store.mkdir(parents=True, exist_ok=True)
    target, n = store / name, 2
    while target.exists():
        target, n = store / f"{name} {n}", n + 1
    staging.rename(target)
    return target


# -- the call ------------------------------------------------------------------

# "Valor, leave" from Tom ends the call as any leave does (Tom, 2026-10-27).
LEAVE = re.compile(
    r"\bvalor\b(?:(?!\b(?:don'?t|do not|not|never)\b).){0,30}?\b(?:leave|drop off|hang up)\b", re.IGNORECASE
)
JOIN_LINE = "Valor here, recording for notes."
LOST_LINE = "I've lost my hearing connection; leaving, the notes will follow in the thread."
# A refused key (`key_refused`) is said as one: no summary can come of it (call 963b41414886, 2026-11-30).
REFUSED_LINE = (
    "Google has refused my Gemini key (it is over its spending cap, quota or billing), so I can't hear or "
    "speak, and no summary of this call can be made. Leaving; whoever owns the key can raise the cap at "
    "https://ai.studio/spend, and then I can be asked back."
)
REFUSED_REASON = (
    "Google refused Valor's Gemini key (over its spending cap, quota or billing; raised at "
    "https://ai.studio/spend), so Valor could not hear or speak"
)
JOIN_S = 90  # to get through the join screen
LOBBY_S = 600  # waiting to be let in
ALONE_S = 600  # with no one else ever there
EMPTY_S = 120  # after the last other person left
# An invited call's inviter (`inviter` in its marker, from the invites routine): Valor hears, says,
# posts and asks nothing while they are not in the call, and leaves without them (guard
# `invite.inviter_present`; Tom, 2027-01-01: "the person who invited you also shows up to that
# meeting and is always present", docs/plans/d88aebc6-listed-inviters-and-threads.md).
NO_INVITER = "the person who invited Valor did not come"
INVITER_LEFT = "the person who invited Valor left"


def is_inviter(name: str, inviter: dict[str, str]) -> bool:
    """Whether a participant's display name is the inviter's: whole, or by first and last word,
    or by first word when the inviter's name is one word; any case."""
    a, b = name.lower().split(), str(inviter.get("name") or "").lower().split()
    if not a or not b:
        return False
    return a == b or (len(a) > 1 and len(b) > 1 and (a[0], a[-1]) == (b[0], b[-1])) or (len(b) == 1 and a[0] == b[0])
# A notetaker bot is in the call but is no person: not for leaving, nor for one other person against a
# group. Told by its name alone, so a bot this misses is a word added here. Fathom's kept Valor in a
# call 23 minutes after everyone said goodbye (call 601475057f23, 2026-11-30).
NOTETAKER = re.compile(r"(?i)notetaker|\bfathom\b|\botter\b|fireflies|\bread\.ai\b|\btl;dv\b")
SOCKET_S = 30  # without the page's audio, or out of the call
# What the page's status says that ends the call, and why (Zoom's own: docs/bridges/zoom.md).
ENDS = {
    "removed": "Valor was removed from the call",
    "denied": "Valor was not let in",
    "ended": "the call ended",
    "browser-off": "the host has turned off joining Zoom from a browser, so Valor can't join",
    "encrypted": "the meeting is end-to-end encrypted, which Zoom doesn't allow from a browser",
}
# Waiting to be let in, said once each in the thread it was asked in, on Zoom (Tom, 2026-12-02).
WAITING = {
    "lobby": "I'm in the Zoom waiting room; the host needs to admit me.",
    "not-started": "The Zoom meeting hasn't started yet; I'll be in as soon as the host starts it.",
    "no-audio": "I'm through Zoom's join screen, but its audio hasn't started, so I can't hear or be heard yet. Zoom shows: {shown}",
}
# In Zoom with no audio this long, the thread is told what Zoom shows. Zoom's
# store said joined at once while its audio never came, and the call said
# "I'm in" and then failed (call 3dd97f17e7ba, 2026-12-15).
AUDIO_S = 30.0
NO_AUDIO = "Zoom's audio never started, so Valor could not hear or be heard"
# Audio the page could put under no one (`bridges/zoom/page.js`): the
# person Valor answers while he speaks, so their cutting in stops him.
UNSHOWN = "?"
# Deaf: someone else is in the call, Meet's audio is arriving and none of it has gone out as anyone's
# for this long (`_deaf`). A call whose page sent no one's audio for five minutes answered "I hear
# nothing" with "I can hear you fine, Tom" (call fac6be4f62db, 2026-12-02). It rejoins once, then leaves.
DEAF_S = 30.0
DEAF_NOTE = (
    "You cannot hear anyone's voice right now: only what is typed in the call's chat reaches you. "
    "Asked whether you can hear, say you can't."
)
DEAF_LINE = "I can't hear anyone, so I'm leaving and rejoining the call."
STILL_DEAF_LINE = "I still can't hear anyone, so I'm leaving; type in the thread if you need me."
DEAF_REASON = "Valor could not hear anyone in the call, after rejoining it once"
WORKER_WAIT_S = 120  # for questions still with the worker after leaving
RECONNECTS = 2  # failed opens of the Live session in a row before the call leaves
STATE_S = 2.0
# Once this often, one log line of what the call heard: the page's audio per person, how loud
# against `SPEAKING`, what reached the transcriber and what came back. A call heard no one for
# 52 minutes and its log said nothing of why (call 2154b7225746, 2026-11-30).
HEARING_S = 60.0
# This much unbroken sound from the person Valor answers cuts him off, or,
# before his first sound, drops the turn. At 0.2 s three of four cuts in
# Tom's call (2026-11-06) were 0.22-0.24 s of sound he did not go on from;
# the one he meant ran 0.5 s and on.
BARGE_S = 0.4
CHANGE_S = 0.3  # someone else this long the loudest is a change of speaker
LAG_S = 0.8  # Live's transcript of a stretch lags its audio by up to this
# What was heard becomes a line this long after everyone is quiet with no reply begun, past Live's own
# end of turn (`END_SILENCE_MS`); a reply begun makes it one at once (`Call._begin`).
STRETCH_S = 3.0
# The quiet in a 1:1 before Valor says a worker's answer as a turn of his own (`Call._answer_when_quiet`):
# said 1.6 s after the last word, a line sounded inside a mid-thought pause of 1.4 s (2026-11-28).
QUIET_S = 2.0
# Whether what Live began a reply to was said to Valor (`Call._judge`, `call.addressed`): Live answered
# four lines of a group call none of which were to him, its instruction's rule unheeded 4 of 4, and he was
# asked to leave (call a2d4eca19d19, 2026-12-30). The judgement answered in 0.39-0.46 s median, 1.03 s at
# most, live (2026-12-30); one this late plays.
JUDGE_S = 2.0
# A reply that may sound waits for this much quiet from everyone for its first sound, so it never starts
# over someone: two of those four began while a person was going on (0.7 s in, and 0.1 s before); a
# backchannel only delays it. Held `HOLD_S` with talk going on, it is dropped and its answer kept (`UNHEARD`).
GAP_S = 0.5
HOLD_S = 8.0
UNHEARD = "Your answer to {name} was never heard: others were talking over it. Give it when {name} next speaks to you."
# Its old end, "Say nothing until someone speaks to you.", was answered when someone next did: "Understood,
# I will wait for your next instruction." to a named question (the live group test, 2026-12-31).
NOT_SAID = "Not said, and no one heard it: {why}. This note needs no reply: answer the next line said to you."
NOT_DONE = "not done: no one spoke to you, so this reply was never heard; say nothing"
# A fresh session in a call under way (a resumption Live refused) is told the call so far.
FRESH = (
    "You are already in this call and have greeted everyone: do not greet them again; carry on from here. "
    "The call so far:"
)
# Valor's name as a transcript writes it down, misheard too, as one family: "Val", "Valer"
# (2026-11-18), "Valar", "Valour" (2026-11-25), "Vala" (three times unanswered in a group,
# 2026-11-30), and the like ("Valla", "Valah", "Valo"); never "value", "valid", "Valerie", "valley".
# Written with a B too: "Bala", the one line that named him in a group call, unanswered
# (call bc875b01ad8e, 2026-12-02); one l and an ending, so never "ball", "Bal", "baller", "balance".
MISHEARD = r"val+(?:a+[hr]?|e[rh]|o(?:u?r)?|u?r)?|bal(?:a+[hr]?|er|o(?:u?r)?|u?r)"
# Characters of the call so far in each turn: at about four a token, the
# context Live's compression held (`CALL_CONTEXT`).
CALL_SO_FAR = CALL_CONTEXT


@dataclass
class Post:
    turn: str | None
    text: str
    copy: bool
    settles: list[dict[str, str]] = field(default_factory=list)
    said: dict[str, Any] | None = None  # a read-back's pair (`Call._pair`), posted beside its settles
    # A worker's answer, (question, answer): typed, kept for the turns once the whole post is in the chat
    # (`Call.told`); asked aloud, never posted there, said (`Call.say_next`).
    answer: tuple[str, str] | None = None
    aloud: bool = False


@dataclass
class Reply:
    """One turn of Live's: its audio, held until its `meet.say` is
    released, and its words, as Live's transcript has them."""

    id: str
    held: list[bytes] = field(default_factory=list)
    released: bool = False
    dropped: bool = False
    text: str = ""
    seconds: float = 0.0  # of audio received
    started: float | None = None  # on the recording's clock
    generated: bool = False
    typed: bool = False  # answers a typed line: posted in the chat, never spoken
    say: list[tuple[str, str]] = field(default_factory=list)  # answers to say Live had been told as it began
    to: str | None = None  # whose words it answers; none for what the chat failed to post
    over: asyncio.Future | None = None
    said: asyncio.Task | None = None
    verdict: asyncio.Future | None = None  # whether it may sound (`Call._gate`); None: it may
    unheard: bool = False  # dropped before a sound, as no one spoke to him (`Call._drop`)
    line: str = ""  # the words it answers, as the call judged them (`Call._gate`)


class _Performer:
    """A call's `meet.say` or `meet.send_message`, performed by this
    process, which alone is in the call. Nothing outside it can look one
    up, so one whose answer was lost settles `failed`."""

    effect_class = "act"
    usage = None

    def __init__(self, action_type: str, perform: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]):
        from core import bridge

        self.action_type, self._perform, self._check = (
            action_type,
            perform,
            bridge.DECLARED[action_type].check,
        )

    async def refuse(self, conn, action: broker.Action) -> str | None:
        return await self._check(conn, action)

    async def perform(self, action: broker.Action, key: str) -> dict[str, Any]:
        return await self._perform(action.payload)

    async def lookup(self, action: broker.Action, key: str) -> dict[str, Any] | None:
        return None


# Live's transcript of its own speech, and the text it gives a tool, can carry its thinking, between
# `<ctrl94>thought` and `<ctrl95>` (the live Meet test, 2026-12-29: a typed answer was posted with its
# reasoning inside, once as its reply and once through `post`), and other markup.
THOUGHT = re.compile(r"<ctrl94>.*?(?:<ctrl95>|$)|<[^>]*>", re.DOTALL)


def words_of(text: str) -> str:
    """What Live said, from its transcript: its thinking and markup left out."""
    return " ".join(THOUGHT.sub("", text).split())


def _cut(text: str, played: float) -> str:
    """The words of `text` said in the `played` share of it."""
    words = text.split()
    return " ".join(words[: round(len(words) * max(0.0, min(1.0, played)))])


class Call:
    """Valor in one call (module docstring): what it hears is mixed and
    streamed to Gemini's transcriber; each turn it ends that is Valor's to
    answer, one mind writes the reply, with the meeting's state and its
    tools, and Gemini's voice says it; the page, Gemini and the worker are
    injected, so a test drives it without Meet or Google."""

    def __init__(
        self,
        session_id: str,
        info: dict[str, Any],
        page,
        *,
        dsn: str,
        gemini,
        worker: Callable[[str], Awaitable[str]],
        worker_ready: Callable[[], Awaitable[bool]],
        reader: Callable[[], Awaitable[str]] | None = None,
        project: str | None = None,
        socket=None,
        clock: Callable[[], float] = time.monotonic,
        store: str | None = None,
        held: db.Held | None = None,
        judge=None,
    ):
        from core import bridge

        self.id, self.info, self.page, self.dsn, self.gemini = session_id, info, page, dsn, gemini
        self.kind = platform(info["url"])  # "Meet" or "Zoom", as the call's records name it
        self.waited: set[str] = set()  # the `WAITING` lines told, this join
        self.joins = 0  # joins begun (`joined`), the first and a rejoin
        self.held = held  # the call's locks (`core/__main__.py` `_call`), taken again after a restart
        self.judge = judge  # the judgement port, asked whether a line Live answers was to Valor (`_judge`)
        self.asked_turn = False  # a turn the call asked Live for (`_answer`), for the next reply begun
        self.holding: Reply | None = None  # a reply waiting for its first sound (`_speak`)
        self.last_to: str | None = None  # whom Valor's last reply heard answered
        self.worker, self.worker_ready, self.project = worker, worker_ready, project
        # A call asked for in a chat joins first; its worker's first turn reads up (`_read_up`).
        self.reader = reader if not info.get("starts") else None
        self.reading = self.reader is not None
        # The call's one live state (P-041): what it decided, each the moment it was (`settle`), and the
        # worker's topics (`_update`), read by every turn of the mind (`prompt`).
        self.decided: list[dict[str, Any]] = []
        self.offered: set[str] = set()  # the open decisions `open_decisions` has given
        self.counted = False  # `open_decisions` has given the count
        self.topics = ""
        self.upto = 0  # the call's lines the last update kept had read
        self.taking = 0  # the call's lines the update last begun reads
        self.reading_notes = ""  # the worker's reading (`_read_up`), given to every update
        self.topics_at = ""  # when the topics were written, on the call's clock
        self.due = asyncio.Event()  # an update asked for (`prepare`)
        self.cited: set[int] = set()  # lines (numbered from 1) a decision was recorded from
        self.told: list[str] = []  # the notes every turn is given: the worker's answers, the steers
        self.say_next: list[tuple[str, str]] = []  # answers asked aloud, for the next reply to open with
        self.aloud: set[str] = set()  # the questions asked aloud, by their words
        self.views: set[str] = set()  # the questions asking Valor's view, by their words (`VIEW`)
        self.said_at = 0.0  # when Valor's last reply ended
        self.posted: set[str] = set()  # the texts Valor posted in the call's chat
        self.steered: set[str] = set()  # the questions a steer passed on: the chat session's own notes
        first = persona.identity(settings.persona_dir)["name"].split()[0].lower()
        # Run into the next word too ("ValorStop", the transcriber, 2026-11-25).
        self.named = re.compile(rf"(?i:\b(?:{re.escape(first)}|{MISHEARD}))(?:\b|(?=[A-Z]))")
        self.sheet: str | None = None  # the project's backlog Sheet, read as the call starts (`run`)
        self.instructions = {False: "", True: ""}  # the mind's two cuts (`system`), as the call starts
        self.pages: dict[str, str] = {}  # each known person's sealed page, by participant id (`_page`)
        self.asides: set[int] = set()  # the lines judged not to Valor with one participant here: two make a room
        self.socket, self.clock = socket, clock
        # An invited call joined before its start waits for the others, and
        # to be let in, from the start (docs/plans/invite-calls.md).
        starts = info.get("starts")
        self.early = (
            max(0.0, (datetime.fromisoformat(starts) - datetime.now(UTC)).total_seconds()) if starts else 0.0
        )
        self.store = Path(store or settings.meetings_store)
        self.declared = broker.Performers(*bridge.declared_performers())
        self.bound = broker.Performers(
            _Performer("meet.say", self._say), _Performer("meet.send_message", self._post)
        )
        self.session = None  # the Live session, while open (`live`)
        self.handle: str | None = None  # its resumption handle
        self.context_sent = ""  # what it was last told as its instruction (`_show`)
        self.reply: Reply | None = None  # the reply Live is sending
        self.unsent = np.zeros(0, np.float32)  # heard while no session is open, for the next
        self.lately = np.zeros(0, np.float32)  # the last of what Live was sent, for `kept`
        self.kept: np.ndarray | None = None  # said over a reply Live is still sending, which it does not hear
        self.typed = False  # the next reply answers a typed line (`_typed`)
        self.typed_posted = False  # and Live posted its answer itself
        self.typed_at = 0.0  # when the last typed line came
        self.last_who: str | None = None  # who said the last line heard
        self.speaking: str | None = None  # who is speaking, as the last change of speaker found
        self.rival: tuple[str | None, float] = (None, 0.0)  # someone else loudest, and for how long
        self.close_at: tuple[float, dict[str, float]] | None = None  # a stretch to end, and who spoke in it
        self.say_told: list[tuple[str, str]] = []  # the answers to say Live was last told (`_show`)
        self.downs: dict[str, Down] = {}
        self.buffers: dict[str, np.ndarray] = {}
        self.spoke_at: dict[str, float] = {}  # when each person last spoke, for what the transcriber hears
        self.mine = np.zeros(0, np.float32)  # Valor's own speech, for the recording
        self.names: dict[str, str] = {}
        self.first_names: list[str] = []  # who was in the call, for its title
        self.present: set[str] = set()  # who else is in the call now
        self.came: set[str] = set()  # who else was ever in it: none, no notes are made (`summarise`)
        self.heard_last: dict[str, Any] | None = None  # the page's last `heard` (`_deaf`)
        self.unheard_since: float | None = None  # since when audio arrives and goes out as no one's
        self.lost_at = 0.0  # when the page last showed audio arriving as no one's
        self.me: str | None = None
        self.energy: dict[str, float] = {}  # each person's speech in the turn being heard
        self.heard = ""  # the transcriber's words of that turn so far
        self.heard_at: float | None = None
        self.last_voice = 0.0
        self.voiced_at: dict[str, float] = {}  # when each person last spoke
        self.lines: list[str] = []  # the call so far, for the mind, the worker and the summary
        self.segments: list[dict[str, Any]] = []  # the spoken transcript, for the store
        self.replies: dict[str, Reply] = {}  # each reply whose `meet.say` is not settled
        self.out: Reply | None = None  # the reply whose audio is playing
        self.answering: str | None = None  # whose words the reply playing answers
        self.barge = 0.0
        self.playing_until = 0.0
        self.posts: asyncio.Queue = asyncio.Queue()
        self.unposted: list[str] = []  # what to say of posts the chat failed (`UNPOSTED`, `RETOLD`)
        self.questions: asyncio.Queue = asyncio.Queue()
        self.asking: list[str] = []
        self.asked: dict[
            str, str | None
        ] = {}  # each question asked of the worker, by its words, and its answer
        self.late: list[dict[str, str]] = []
        self.dropped: list[str] = []
        self.left = False
        self.leaving = asyncio.Event()
        self.reason = ""
        self.hard = False
        self.jobs: set[asyncio.Task] = set()
        self.metering: set[asyncio.Task] = set()  # Live's usage being written (`_meter`), kept at the end
        self.recording: Recording | None = None
        self.staging: Path | None = None
        self.started_at = datetime.now(UTC)
        self.t0 = clock()
        self.tally = self._tally_start()
        self.inviter: dict[str, str] | None = info.get("inviter")
        self.inviter_here = asyncio.Event()  # set while the inviter is in the call, always with none
        if self.inviter is None:
            self.inviter_here.set()  # what was heard since the last hearing line (`HEARING_S`)

    def now(self) -> float:
        """Seconds into the recording."""
        return self.recording.seconds if self.recording else self.clock() - self.t0

    # -- hearing (the page's socket calls these) --

    def hear(self, who: str, samples: np.ndarray, rate: int) -> None:
        if who == UNSHOWN:
            who = self.answering if self.out is not None else None
        if not who or who == self.me or not self.inviter_here.is_set():
            return
        x = self.downs.setdefault(who, Down())(samples, rate)
        self.tally["got"][who] = self.tally["got"].get(who, 0.0) + len(x) / RATE
        buf = np.concatenate([self.buffers.get(who, np.zeros(0, np.float32)), x])
        self.buffers[who] = buf[-int(BACKLOG_S * RATE) :]

    def chat(self, who: str, text: str) -> None:
        # A calendar event's embedded Google Chat names a post by its account, under any device of it: Valor's
        # own came back as another's typed line, and its answer was a turn (the live test, 2026-11-30).
        if who == self.me or not text.strip() or text.strip() in self.posted or not self.inviter_here.is_set():
            return
        self._spawn(self._typed(who, text.strip()))

    def people(self, update: dict[str, Any]) -> None:
        for p in [*(update.get("newUsers") or []), *(update.get("updatedUsers") or [])]:
            if p.get("isCurrentUser"):
                self.me = p.get("deviceId")
            elif p.get("deviceId"):
                self.names[p["deviceId"]] = p.get("fullName") or p.get("displayName") or "someone"

    async def mix(self) -> None:
        """Every `MIX_S`, what everyone said since, summed (`mixed`), to the
        transcriber and the recording (silence too, which ends a turn); who
        is loudest is who is speaking."""
        sent, start = 0, self.clock()
        while not self.leaving.is_set():
            await asyncio.sleep(MIX_S)
            due = int((self.clock() - start) * RATE) - sent
            if due <= 0:
                continue
            sent += due
            await self._tick(due)

    async def _tick(self, due: int) -> None:
        takes = {}
        for who, buf in list(self.buffers.items()):
            takes[who], self.buffers[who] = buf[:due], buf[due:]
        frame, whole, loud = mixed(takes, due, self.spoke_at, self.now())
        mine, self.mine = self.mine[:due], self.mine[due:]
        if self.recording is not None:
            self.recording.write(np.pad(mine, (0, due - len(mine))), whole)
        # What is heard while the session reconnects goes to the next, so nothing said is lost. Live hears
        # nothing sent while its own turn runs (`NO_INTERRUPTION`): "we decided the launch is Thursday",
        # said 2 s into its reply, was in no transcript, during the turn or after it (2026-12-29; gaps of up
        # to 13 s with nothing heard, 2026-11-19), so what cut Valor off is sent again once the turn is over.
        sending = frame
        if self.kept is not None and self.reply is None:
            sending, self.kept = np.concatenate([self.kept, frame]), None
        elif self.kept is not None:
            self.kept = np.concatenate([self.kept, frame])
        self.lately = np.concatenate([self.lately, frame])[-int((BARGE_S + 2 * MIX_S) * RATE) :]
        sending, self.unsent = np.concatenate([self.unsent, sending]), np.zeros(0, np.float32)
        if self.session is None:
            self.unsent = sending
        else:
            from google.genai import types

            try:
                await self.session.send_realtime_input(
                    audio=types.Blob(data=pcm16(sending), mime_type=f"audio/pcm;rate={RATE}")
                )
                self.tally["sent"] += len(sending) / RATE
            except Exception:  # noqa: BLE001  a dropped session is `live`'s to resume
                self.tally["failed"] += 1
                self.tally["lost"] += len(sending) / RATE
        for who, v in loud.items():
            self.tally["loudest"][who] = max(self.tally["loudest"].get(who, 0.0), v)
            if v >= SPEAKING:
                self.tally["voiced"][who] = self.tally["voiced"].get(who, 0.0) + due / RATE
        if self.clock() - self.tally["at"] >= HEARING_S:
            _log(f"call {self.id}: {self._hearing()}")
        await self._speakers(loud, due / RATE)

    def _tally_start(self) -> dict[str, Any]:
        return {"at": self.clock(), "got": {}, "loudest": {}, "voiced": {}, "sent": 0.0, "failed": 0,
                "lost": 0.0, "words": 0}  # fmt: skip

    def _hearing(self) -> str:
        """What the call heard since the last time this was said: each
        person's seconds of audio from the page, the loudest and the seconds
        at `SPEAKING` or above; who here sent none; the seconds sent to Live,
        the sends that failed; and the characters of its transcript of them.
        Starts the next count."""
        t, self.tally = self.tally, self._tally_start()
        heard = [f"{self.names.get(w, w)} {s:.1f} s (loudest {t['loudest'].get(w, 0.0):.3f}, voiced "
                 f"{t['voiced'].get(w, 0.0):.1f} s)" for w, s in sorted(t["got"].items())]  # fmt: skip
        silent = sorted(self.names.get(w, w) for w in self.present - set(t["got"]))
        return (
            f"heard in the last {self.clock() - t['at']:.0f} s: from the page "
            + (", ".join(heard) or "no one's audio")
            + (f"; no audio from {', '.join(silent)}" if silent and heard else "")
            + f"; sent to Live {t['sent']:.1f} s, {t['failed']} sends failed ({t['lost']:.1f} s lost)"
            + f"; back from it {t['words']} characters heard"
        )

    async def _speakers(self, loud: dict[str, float], seconds: float) -> None:
        """Who is speaking: each person's speech since the last line, and
        the person Valor answers speaking over him (`BARGE_S`), which cuts
        him off; what was heard becomes a line once Live begins its reply
        or everyone has been quiet `STRETCH_S` without one; then what the
        chat failed to post, said once he is quiet."""
        voiced = {w: v for w, v in loud.items() if v >= SPEAKING}
        # A reply answering no one (what the chat failed to post) stops for anyone; one still waiting for
        # its first sound (`holding`) is dropped: they went on, and what they say next is answered afresh.
        over = (self.out is not None or self.holding is not None) and (
            self.answering in voiced if self.answering is not None else bool(voiced)
        )
        self.barge = self.barge + seconds if over else 0.0
        if self.barge >= BARGE_S:
            self.barge = 0.0
            if self.out is not None:
                await self._cut_off(self.out)
            elif self.holding is not None:
                name = self.names.get(self.answering, "someone") if self.answering else "someone"
                await self._drop(self.holding, f"{name} went on talking before you began")
        now = self.now()
        for who, v in voiced.items():
            self.energy[who] = self.energy.get(who, 0.0) + v * seconds
            self.voiced_at[who] = now
        if voiced:
            self.last_voice = now
            # A change of speaker ends the stretch once Live's transcript of it has caught up (`LAG_S`):
            # three people talking back to back were one line, under one of them, and the reply to the
            # next asking answered that one (the live group test, 2026-12-29; the old Live call's rule).
            top = max(voiced, key=voiced.get)
            if top == self.speaking:
                self.rival = (None, 0.0)
            else:
                self.rival = (top, (self.rival[1] if self.rival[0] == top else 0.0) + seconds)
                if self.rival[1] >= CHANGE_S:
                    if self.speaking is not None and self.close_at is None:
                        self.close_at, self.energy = (now + LAG_S, self.energy), {}
                    self.speaking, self.rival = top, (None, 0.0)
        if self.close_at is not None and now >= self.close_at[0]:
            await self._close_stretch(self.close_at[1])
        elif self.heard and self.reply is None and now - self.last_voice >= STRETCH_S:
            await self._close_stretch()
        await self._say_unposted()

    async def _close_stretch(self, energy: dict[str, float] | None = None) -> str | None:
        """One `call.heard` row of what Live heard since the last, said by
        whoever spoke most in it (with one other person here, by them);
        who it was, or with nothing heard, who said the last line. `energy`
        is a change of speaker's: who spoke before it."""
        text, at = self.heard.strip(), self.heard_at
        if energy is None:
            energy, self.energy = self.energy, {}
        self.heard, self.heard_at, self.close_at = "", None, None
        alone = len(self.present) == 1
        who = max(energy, key=energy.get) if energy else next(iter(self.present)) if alone else None
        if not text:
            return who or self.last_who
        self.last_who = who
        name = self.names.get(who, "someone") if who else "someone"
        await self._heard(who or "", name, text, "spoke")
        self.segments.append({"speaker": name, "start": round(at if at is not None else self.now(), 2),
                              "end": round(self.now(), 2), "text": text, "channel": "call"})  # fmt: skip
        return who

    async def _heard(self, who: str, name: str, text: str, via: str) -> None:
        async with await self._connect() as conn:
            await ledger.append(conn, self.id, "call.heard", {"turn_id": ledger.new_id(), "who": who,
                                "name": name, "via": via, "text": text})  # fmt: skip
        self.lines.append(f"[{_clock(self.now())}] {name} ({via}): {text}")
        if len(self.lines) - max(self.upto, self.taking) >= UPDATE_LINES:  # talk on with Valor silent
            self.prepare()
        if name == settings.operator_name and LEAVE.search(text):
            self.leave("Tom asked Valor to leave")

    async def _typed(self, who: str, text: str) -> None:
        """A line typed in the call's chat: heard, and answered in the chat (`NOW_TYPED`), never aloud."""
        name = self.names.get(who, "someone")
        await self._heard(who, name, text, "typed")
        if not self.leaving.is_set():
            self.typed_posted, self.typed_at = False, self.now()
            self._answer(f"{name} typed in the call's chat: {text}\n{NOW_TYPED.format(name=name)}", typed=True)

    # -- the Live session: hears, answers and speaks --

    async def live(self) -> None:
        """The Live session for the whole call (`live_config`): resumed
        with its handle when Live says it is going away or the connection
        drops; a handle Live refuses opens a fresh session told the call so
        far (`_context`). After `RECONNECTS` failed opens in a row, one line
        in the chat and the call leaves; a refused key (`key_refused`) leaves
        at once, saying so (`_refused`)."""
        failed = 0
        while not self.leaving.is_set():
            resumed = self.handle is not None
            context = self._context(so_far=not resumed)
            opened = False
            try:
                async with self.gemini.connect(live_config(context, self.handle, bool(self.sheet))) as session:
                    self.session, failed, opened, self.context_sent = session, 0, True, context
                    self.say_told = list(self.say_next)
                    _log(f"call {self.id}: the Live session is open{' (resumed)' if resumed else ''}")
                    await self._show()  # a state newer than a resumed session's
                    await self._receive(session)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001  a lost session is resumed, or the call leaves
                if key_refused(exc):
                    self._refused()
                    return
                refused = not opened and self.handle is not None
                failed = 0 if opened else failed + (not refused)
                _log(f"call {self.id}: the Live session {'dropped' if opened else 'failed to open'}: {exc!r}"
                     f"{'; opening a fresh one' if refused else ''}")  # fmt: skip
                if refused:
                    self.handle = None
            finally:
                self.session = None
                if self.reply is not None:
                    reply, self.reply = self.reply, None
                    reply.dropped = True
                    await self._finish(reply, cut=True)
            if failed >= RECONNECTS:
                self.posts.put_nowait(Post(None, LOST_LINE, False))
                self.leave("Valor lost its hearing connection")
            elif failed:
                await asyncio.sleep(1)

    @property
    def group(self) -> bool:
        """A group call: two or more others here, or one participant who is a room (Tom, 2026-12-30: the
        team around one microphone), told by two of its lines judged not to Valor (`asides`); one aside
        leaves a 1:1 one (Tom on another app, call bc875b01ad8e). The team around Tom's microphone ran as a
        1:1, read-backs and all (call 336ed64467f1, 2026-12-31). Which cut Live is told (`instruction`),
        whether an unsure line is answered (`_judge`), and whether an answer waits for a pause (`_send`)."""
        return len(self.present) > 1 or len(self.asides) >= 2

    @property
    def instruction(self) -> str:
        return self.instructions[self.group]

    def _context(self, *, so_far: bool = False) -> str:
        """What Live is told as its instruction, replaced whenever it changes
        (`_show`): Valor in the call (`system`), who is here, the meeting now
        (`state`), the notes kept for it (the newest within a quarter of
        `CALL_SO_FAR`) and an answer asked aloud not yet said; for a fresh
        session in a call under way, the call so far in what is left."""
        kept: list[str] = []
        for text in reversed(self.told):
            if sum(len(k) + 3 for k in [*kept, text]) > CALL_SO_FAR // 4:
                break
            kept.insert(0, text)
        kept += [SAY_ANSWER.format(question=q, answer=a) for q, a in self.say_next]
        notes = "Kept for you:\n" + "".join(f"- {k}\n" for k in kept) if kept else ""
        here = self._here(sorted(self.names.get(i, "someone") for i in self.present), self.group)
        if self.unheard_since is not None:
            here += f"\n{DEAF_NOTE}"
        here += "".join(f"\n\n{self.pages[i]}" for i in sorted(self.present) if i in self.pages)
        state = self.state()
        parts = [self.instruction, here, state, notes, READING_LINE if self.reading else ""]
        if so_far and self.lines:
            room = max(0, CALL_SO_FAR - len(notes) - len(state))
            tail = "\n".join(self.lines)
            if len(tail) > room:
                tail = tail[len(tail) - room :].partition("\n")[2]
            parts.append(f"{FRESH}\n{tail}")
        return "\n\n".join(p.strip() for p in parts if p.strip())

    async def _show(self) -> None:
        """The session told the context once it has changed (`_context`): a
        decision, the state's update, a worker's answer, a steer, who is here."""
        if self.session is None or (text := self._context()) == self.context_sent:
            return
        self.context_sent = text
        with contextlib.suppress(Exception):  # a dropped session is `live`'s to resume, told it fresh
            await self.session.send_context_update(system_instruction=text)
            self.say_told = list(self.say_next)

    async def _tell(self, text: str, *, reply: bool) -> None:
        """A note to the session, asking for a turn when `reply`; logged, so a
        turn Live never took can be read beside what it was told."""
        _log(f"call {self.id}: told Live{' (a reply asked)' if reply else ''}: {text[:80]!r}")
        if self.session is None:
            return
        with contextlib.suppress(Exception):  # a dropped session: the receiver's to resume
            await self.session.send_client_content(
                turns={"role": "user", "parts": [{"text": f"[note] {text}"}]}, turn_complete=reply
            )

    async def _receive(self, session) -> None:
        while not self.leaving.is_set():
            async for m in session.receive():
                if m.session_resumption_update and m.session_resumption_update.resumable:
                    self.handle = m.session_resumption_update.new_handle or self.handle
                if m.go_away is not None:
                    _log(f"call {self.id}: Live is going away in {m.go_away.time_left}; resuming")
                    return
                if m.tool_call is not None:
                    await self._tools(session, m.tool_call.function_calls or [])
                if m.server_content is not None:
                    await self._content(m.server_content)
                if m.usage_metadata is not None:  # written aside: the next message is not held for it
                    usage = m.usage_metadata.model_dump(mode="json", exclude_none=True)
                    job = asyncio.create_task(self._meter(settings.call_model, usage))
                    self.metering.add(job)
                    job.add_done_callback(self.metering.discard)

    async def _begin(self) -> Reply:
        """The reply Live has begun: what was heard before it is a line, and
        it answers whoever spoke most in that (`_close_stretch`); whether it
        may sound is the call's (`_gate`)."""
        if self.reply is None:
            # A typed line's turn is the chat's until a reply with words; speech since it is not.
            self.typed = self.typed and self.last_voice <= self.typed_at
            say = list(self.say_told)  # as it began: one told while what was heard is written came after
            n = len(self.lines)
            who = await self._close_stretch()
            self.reply = Reply(ledger.new_id(), to=who, typed=self.typed, say=say)
            self.replies[self.reply.id], self.answering = self.reply, who
            _log(f"call {self.id}: Live began turn {self.reply.id}, answering "
                 f"{self.names.get(who, 'someone') if who else 'no one'}")  # fmt: skip
            self._gate(self.reply, bool(self.lines[n:]))
        return self.reply

    def _gate(self, reply: Reply, new: bool) -> None:
        """Whether the reply Live began may sound, from the words it answers, never from who spoke: a
        room around one microphone is one participant (Tom, 2026-12-30). Live decides when; it answered
        four lines of a group call none to him, and was asked to leave (call a2d4eca19d19, 2026-12-30).
        A turn the call asked for with nothing said since, and a typed line's (the chat's), may. Else the
        last line heard since Valor last spoke: in a group, one naming him (misheard too) or the first
        line of the person he answered straight after his answer, then judged (`_judge`), any other
        dropped unheard; with one participant, every line is judged."""
        asked, self.asked_turn = self.asked_turn, False
        if self.judge is None or reply.typed or (asked and not new):
            return
        reply.verdict = asyncio.get_running_loop().create_future()
        self._line(reply, late=True)

    def _line(self, reply: Reply, *, late: bool = False) -> None:
        """`_gate` on the last line heard since Valor last spoke. His own post in the chat since (a group's
        decision, recorded from the state) is no answer: it dropped his answer to the named question
        before it (the live group test, 2026-12-31). With none, Live may have begun before its transcript
        of the words came (`late`): they are waited for (`_late`)."""
        at = next((i for i in range(len(self.lines) - 1, -1, -1) if "] Valor (" not in self.lines[i]), None)
        if at is None or any("] Valor (spoke" in x for x in self.lines[at + 1 :]):  # nothing said since he spoke
            self._spawn(self._late(reply) if late else self._verdict(reply, None, "nothing was said to you"))
            return
        line = self.lines[at]
        name, _, text = line.partition("] ")[2].partition(" (")
        text = reply.line = text.partition("): ")[2]
        after_him = at > 0 and "] Valor (spoke" in self.lines[at - 1]
        if len(self.present) > 1 and not self.named.search(text) and not (after_him and reply.to == self.last_to):
            self._spawn(self._verdict(reply, None, f"{name} was not talking to you"))
            return
        before = "\n".join(re.sub(r"^\[[^]]*\] (.*?) \([^)]*\): ", r"\1: ", x) for x in self.lines[max(0, at - 6) : at])
        self._spawn(self._judge(reply, f"{name}: {text}", before or "(nothing)", bool(self.named.search(text)), at))

    async def _late(self, reply: Reply) -> None:
        """A reply begun on words its transcript had not yet brought (`LAG_S`): Live answered "who covers
        launch week?" before the line came, and it was dropped as said to no one (the live room test,
        2026-12-31). What comes within `LAG_S` is the line it answers, gated as any; nothing, it is dropped."""
        await asyncio.sleep(LAG_S)
        if self.heard.strip() and not reply.dropped:
            reply.to = await self._close_stretch() or reply.to
        self._line(reply)

    async def _judge(self, reply: Reply, line: str, before: str, named: bool = True, at: int = -1) -> None:
        """`call.addressed` asked of the line the reply answers: not to him, the reply is dropped
        unheard; to him it may sound; unsure, failed or later than `JUDGE_S`, it may sound when the line
        `named` him or the call is a 1:1, and is dropped in a group (`group`: of three unasked lines said
        in a room, one unsure and two late, call 336ed64467f1). Its result, whenever it comes, counts an
        aside with one participant here (`asides`), the call's line `at` once however often it is judged
        (Live asks again after a reply is dropped: one line judged nine times, the live 1:1 test)."""
        from core.judgement_tasks import CALL_ADDRESSED

        here = ", ".join(sorted(self.names.get(i, "someone") for i in self.present)) or "no one"
        if self.group and len(self.present) == 1:
            here += " (several people around one microphone)"
        inputs = {"line": line, "before": before, "here": here}
        # Not cancelled at `JUDGE_S`, which would wait on its record's write: left to finish on its own.
        asking = asyncio.ensure_future(
            self.judge.judge(CALL_ADDRESSED, inputs, task_id=self.id, ref={"turn_id": reply.id}, dsn=self.dsn)
        )
        self.metering.add(asking)
        asking.add_done_callback(self.metering.discard)
        if len(self.present) == 1:
            asking.add_done_callback(lambda done: self._aside(done, at))
        await asyncio.wait({asking}, timeout=JUDGE_S)
        try:
            j = asking.result()
            to = (j.payload.get("picked") or {}).get("to") if j.answered else None
        except Exception as exc:  # noqa: BLE001  unjudged, it may sound: a line that may be his leans answered
            _log(f"call {self.id}: turn {reply.id} not judged: {exc!r}")
            to = None
        _log(f"call {self.id}: turn {reply.id} judged {to}")
        ok = to == "to_valor" or (to is None and (named or not self.group))
        await self._verdict(reply, ok, f"{line.partition(': ')[0]} was not talking to you")

    def _aside(self, asking: asyncio.Future, at: int) -> None:
        """A judgement done, late or not: a line not to Valor with one participant here is an aside, and
        the second makes the call a group, its cut shown to Live at once (`_show`)."""
        with contextlib.suppress(Exception):
            if asking.result().answered and (asking.result().payload.get("picked") or {}).get("to") == "not_to_valor":
                was, _ = self.group, self.asides.add(at)
                if self.group and not was:
                    _log(f"call {self.id}: one participant is a room: a group call from now")
                    self._spawn(self._show())

    async def _verdict(self, reply: Reply, ok: bool | None, why: str) -> None:
        if not ok:
            await self._drop(reply, why)
        if not reply.verdict.done():
            reply.verdict.set_result(bool(ok))

    async def _drop(self, reply: Reply, why: str) -> None:
        """A reply no one heard a sound of: no `meet.say`, its tools do nothing (`NOT_DONE`), its answers
        stay to say (`say_next`), what is said until Live's turn is over is sent again once it is (`kept`),
        and Live is told once."""
        if reply.dropped:
            return
        reply.dropped, reply.unheard, reply.held = True, True, []
        if self.holding is reply:
            self.holding = None
        if self.reply is reply and self.kept is None:  # Live's turn still runs, deaf to what is said
            self.kept = self.lately.copy()
        await self._finish(reply, cut=True)
        _log(f"call {self.id}: Live's turn {reply.id} dropped unheard: {why}")
        await self._tell(NOT_SAID.format(why=why), reply=False)

    async def _content(self, sc) -> None:
        if sc.input_transcription and sc.input_transcription.text:
            if self.heard_at is None:
                self.heard_at = self.now()
            self.heard += sc.input_transcription.text
            self.tally["words"] += len(sc.input_transcription.text)
        if sc.output_transcription and sc.output_transcription.text:
            (await self._begin()).text += sc.output_transcription.text
        for part in (sc.model_turn.parts if sc.model_turn else None) or []:
            if part.inline_data and part.inline_data.data:
                await self._audio(await self._begin(), part.inline_data.data)
        if not sc.turn_complete:
            return
        if self.reply is None:  # silence: what it heard is a line now
            self.asked_turn = False
            _log(f"call {self.id}: Live completed a turn with nothing in it")
            await self._close_stretch()
            return
        reply, self.reply = self.reply, None
        reply.generated, text = True, words_of(reply.text)
        _log(f"call {self.id}: Live's turn {reply.id} complete: {text[:80]!r}")
        if reply.typed and text:  # answered in the chat, never aloud; a turn that only posted leaves it typed
            self.typed = False
            if not self.typed_posted:
                self.posts.put_nowait(Post(reply.id, text, True))
        if text:
            self.prepare()  # an exchange: the state is updated
            # An answer it was told to say before the reply began is given: kept as given, never as said (it
            # may have left it out). One told after, it could not have said (the live Meet test, 2026-12-29:
            # a reply under way when the answer came took it as given, and it was never said).
            given = [a for a in reply.say if a in self.say_next and not reply.unheard]
            self.say_next = [a for a in self.say_next if a not in given]
            self.told += [SAID.format(question=q, answer=a) for q, a in given]
        if reply.said is None:
            await self._finish(reply, cut=False)
        elif reply.released:
            self._spawn(self._played_out(reply))

    def _answer(self, now: str, *, typed: bool = False) -> None:
        """A turn of Live's asked for, `now` saying what to answer: posted when `typed`, else spoken."""
        self.typed, self.asked_turn = typed, not typed
        self._spawn(self._tell(now, reply=True))

    async def _tools(self, session, calls) -> None:
        """What Live called, done now, each answered to it: a lookup's
        result; `ask` to the worker, its answer given to Live to say; `post`
        in the call's chat; `settle` in the state and the record before Live
        is answered, so it speaks of a decision the call holds; `leave` once
        the reply is said."""
        from google.genai import types

        out = []
        _log(f"call {self.id}: Live called {', '.join(fc.name for fc in calls)}")
        for fc in calls:
            args = dict(fc.args or {})
            reply = await self._begin()
            if reply.verdict is not None:
                await asyncio.shield(reply.verdict)
            if reply.unheard and fc.name == "leave" and self.named.search(reply.line):
                # Leaving says nothing over anyone: "Valor, you can leave" with talk after it was judged not
                # to him, and he stayed (call a2d4eca19d19 replayed, 2026-12-30).
                self.leave(LEAVES.get(words_of(str(args.get("why") or "")), "Valor left the call"))
                out.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": LEAVING}))
                continue
            if reply.unheard:  # before it acts: an unasked read-back was spoken (call a2d4eca19d19)
                out.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": NOT_DONE}))
                continue
            text = {k: words_of(str(args.get(k) or "")) for k in ("question", "text", "readback", "about", "why")}
            if fc.name == "ask" and text["question"]:
                key = self._key(text["question"])
                if key in self.asked:  # asked again (the live test, 2026-11-05): one worker turn, one post
                    answer = self.asked[key]
                    result = f"already asked; {f'the answer: {answer}' if answer else 'the answer is coming'}"
                else:
                    if not reply.typed:
                        self.aloud.add(key)
                    if args.get("view") is True:
                        self.views.add(key)
                    self._ask(text["question"])
                    result = ASKED_TYPED if reply.typed else ASKED
                    if not await self.worker_ready():
                        result += (
                            "; your worker's copy of the project is still being set up, so say it needs a moment"
                        )
            elif fc.name == "post" and text["text"]:
                self.typed_posted = self.typed_posted or reply.typed
                self.posts.put_nowait(Post(reply.id, text["text"], True))
                result = POSTING
            elif fc.name == "backlog" and self.sheet:
                self.prepare()  # the call is moving through its queue
                result = await self._backlog(text["about"])
            elif fc.name == "person" and text["about"]:
                result = await self._person(text["about"])
            elif fc.name == "open_decisions":
                self.prepare()
                async with await self._connect() as conn:
                    found = await decisions(conn, self.project)
                # One item, never settled here nor given before: the whole list was read out, 7 items in 18.6 s,
                # and an item discussed was raised again (call bec971ea354c, 2026-12-30); settled here is
                # answered only once the call ends (2026-11-25).
                settled = {f"{q['task_id']}/{q['question_id']}" for d in self.decided for q in d["settles"]}
                items = [x[2:].partition(": ") for x in found.splitlines() if x.startswith("- ")]
                left = [(i, q) for i, _, q in items if q and i not in settled | self.offered]
                if left and not self.counted:
                    # Tom, 2026-12-30: "I've got 12 things to discuss. Should we start with the most important
                    # or do you already know where we should start?" No item is given here, so none is lost.
                    self.counted = True
                    result = (
                        f"{len(left)} open. Say only that count and ask whether to start with the most important "
                        "or whether they know where to start; never read the list. The most important is the "
                        "first open topic of the meeting now; for an open decision to say, call `open_decisions` again."
                    )
                elif left:
                    self.offered.add(left[0][0])
                    result = (
                        f"Say this one, by what it is, in your own words: {left[0][1]}\nIts id {left[0][0]} is for "
                        f"`settle` only: never say or post it. {len(left) - 1} more open."
                    )
                else:
                    result = "Nothing else is open."
            elif fc.name == "settle" and text["readback"]:
                ids = [str(i).strip() for i in args.get("ids") or [] if str(i).strip()]
                by = [str(n).strip() for n in args.get("by") or [] if str(n).strip()]
                if not by and len(self.present) == 1:  # a 1:1: the one other person decided
                    by = [self.names.get(next(iter(self.present)), "someone")]
                settles, unmatched = await self._settles(ids)
                _log(f"call {self.id}: settle ids {ids!r} by {by!r}")
                # Its deciders' lines since Valor last spoke are the ones it settles from: the state's update
                # names none of them again.
                start = next((i + 1 for i in range(len(self.lines) - 1, -1, -1) if "] Valor (" in self.lines[i]), 0)
                firsts = {n.split()[0].lower() for n in by if n.split()}
                theirs = [
                    n for n in range(start + 1, len(self.lines) + 1)
                    if (who := SPEAKER.match(self.lines[n - 1])) and who[2] != "Valor"
                    and (not firsts or who[2].split()[0].lower() in firsts)
                ]  # fmt: skip
                if not by:  # no one named: those whose lines it was read back from
                    by = list(dict.fromkeys(SPEAKER.match(self.lines[n - 1])[2] for n in theirs))
                self.cited.update(theirs)
                self._decide(reply.id, text["readback"], by, settles, f"read back at {_clock(self.now())}", theirs)
                self.prepare()
                await self._show()
                # Never a line to say: one was said aloud and cut the voice's own read-back mid-word (call
                # bec971ea354c, 2026-12-30).
                result = (
                    f"recorded the read-back; {', '.join(unmatched)} named no open decision, so it settles none. "
                    "Say nothing more about it."
                    if unmatched
                    else "recorded"
                )
            elif fc.name == "leave":
                self._spawn(self._leave_after(reply, LEAVES.get(text["why"], "Valor left the call")))
                result = LEAVING
            else:
                result = f"not done: {fc.name} needs its arguments"
            out.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": result}))
        if out:
            with contextlib.suppress(Exception):  # a dropped session: the receiver's to resume
                await session.send_tool_response(function_responses=out)

    def _decide(
        self, turn: str | None, readback: str, by: list[str], settles: list, said: str, lines: list[int]
    ) -> None:
        """A decision of the call: in the state at once, a fact of the
        project (`_record`) holding its pair (`heard`), and its read-back
        posted with the pair, for the session answering its questions."""
        day = self.started_at.astimezone().strftime("%Y-%m-%d")
        pair = self._pair(lines, by)
        decision = {"decision": readback, "by": by, "at": _clock(self.now()), "settles": settles,
                    "source": f"{self.kind} call {self.info['code']} {day}, {said}", "said": pair}  # fmt: skip
        self.decided.append(decision)
        self._spawn(self._record(decision))
        self.posts.put_nowait(Post(turn, readback, True, settles, said=pair))

    def _pair(self, lines: list[int], by: list[str]) -> dict[str, Any] | None:
        """What a decision was made on, as transcribed (Tom, 2026-12-30, 08:47 UTC: "only what a human read
        and said can be entered in the decision log"): Valor's lines just before the deciders' first line
        (`lines`, numbered from 1), verbatim, then the deciders' lines, verbatim; never the read-back.
        None when no decider's line was heard."""
        lines = sorted(n for n in lines if 0 < n <= len(self.lines))
        if not lines:
            return None
        n, valor = lines[0] - 1, []
        while n > 0 and "] Valor (" not in self.lines[n - 1]:
            n -= 1
        while n > 0 and "] Valor (" in self.lines[n - 1]:
            valor.insert(0, self.lines[n - 1])
            n -= 1
        return ledger.said(
            "\n".join(valor), "\n".join(self.lines[i - 1] for i in lines), chose=False, spoken=True,
            by=", ".join(by) or "someone", via=f"{self.kind} call, as transcribed", at=_clock(self.now()),
        )  # fmt: skip

    async def _leave_after(self, reply: Reply, reason: str) -> None:
        """Leave once the reply that said goodbye is said out: one the person
        cut off is no goodbye they heard (Valor left on Tom's "hold on, hold
        on", call 329141fe28bd, 2026-12-08 03:55 UTC)."""
        while not reply.generated or (reply.over is not None and not reply.over.done()):
            await asyncio.sleep(0.05)
        if reply.over is not None and reply.over.result().get("cut"):
            _log(f"call {self.id}: turn {reply.id} was cut off, so Valor stays")
            return
        self.leave(reason)

    async def _quiet_moment(self, still: Callable[[], bool]) -> bool:
        """Until a moment for a turn of Valor's own in a 1:1 (`_answer_when_quiet`): he is quiet with no
        reply under way or waiting for its say's release (a held "shall we ...?" read as quiet, and a view
        was given over it; the kernel's suite under load, 2026-12-30), and no one has spoken for `QUIET_S` since his last reply ended, while `still`
        holds and the one person is here. False when one of those ends first."""
        while still() and len(self.present) == 1 and not self.group and not self.leaving.is_set():
            if (
                self.out is None and self.reply is None and not self.heard and self.heard_at is None
                and not any(r.over is not None and not r.over.done() for r in self.replies.values())
                and self.now() - max(self.last_voice, self.said_at) >= QUIET_S
            ):  # fmt: skip
                return True
            await asyncio.sleep(0.05)
        return False

    async def _answer_when_quiet(self, answer: tuple[str, str]) -> None:
        """A worker's answer asked aloud in a 1:1, said as a turn of its own at the next moment
        (`_quiet_moment`): a lookup (`NOW_ANSWER`), or a view thought through (`VIEW`, `NOW_VIEW`; Tom,
        2026-12-09). Not while Valor's last line asks something not yet answered: then the reply to
        their answer has it (`SAY_ANSWER`), as does any turn of theirs first."""
        if not await self._quiet_moment(lambda: answer in self.say_next):
            return
        last = next((i for i in range(len(self.lines) - 1, -1, -1) if "] Valor (spoke" in self.lines[i]), None)
        if (
            last is not None and self.lines[last].rstrip().endswith("?")
            and all("] Valor (" in line for line in self.lines[last + 1 :])
        ):  # fmt: skip
            return
        who = next(iter(self.present))
        await self._show()  # Live has the answer before it is asked to say it
        _log(f"call {self.id}: the worker's answer to {answer[0][:60]!r} is given at a pause")
        now = NOW_VIEW if self._key(answer[0]) in self.views else NOW_ANSWER
        self._answer(now.format(name=self.names.get(who, "someone")))

    async def _say_unposted(self) -> None:
        """What the chat failed to post (every post of a call on a
        Mac, 2026-11-18, the recording notice among them), as one turn
        said aloud, once Valor is quiet, so it cuts no answer off."""
        if not self.unposted or self.session is None or self.out is not None or self.reply is not None:
            return
        now, self.unposted = " ".join(self.unposted), []
        self._answer(now)

    # -- speaking --

    async def _audio(self, reply: Reply, data: bytes) -> None:
        """A chunk of Valor's speech: the first requests the reply's
        `meet.say`; each is held until the say is released, and dropped when
        it is refused. A reply to a typed line is posted, never spoken."""
        if reply.dropped or reply.typed:
            return
        reply.seconds += len(data) / 2 / OUT_RATE
        if reply.said is None:
            reply.over = asyncio.get_running_loop().create_future()
            reply.said = asyncio.create_task(self._speak(reply))
            reply.said.add_done_callback(lambda t: self._said(reply, t))
        if reply.released:
            await self._play(data, fresh=False)
        elif data:
            reply.held.append(data)

    async def _speak(self, reply: Reply) -> broker.Outcome | None:
        """The reply's `meet.say`, once it may sound (`_gate`) and no one has been voiced for `GAP_S`;
        none when it was dropped first, or held `HOLD_S` with talk going on (its answer kept, `UNHEARD`)."""
        self.holding = reply
        try:
            if reply.verdict is not None and not await asyncio.shield(reply.verdict):
                return None
            start = self.now()
            while self.now() - self.last_voice < GAP_S:
                if reply.dropped or self.leaving.is_set():
                    return None
                if self.now() - start >= HOLD_S:
                    name = self.names.get(reply.to, "someone") if reply.to else "someone"
                    self.told.append(UNHEARD.format(name=name))
                    await self._drop(reply, "others were talking over it")
                    await self._show()
                    return None
                await asyncio.sleep(0.05)
            if reply.dropped:
                return None
        finally:
            if self.holding is reply:
                self.holding = None
        return await self._effect("meet.say", {"turn": reply.id}, f"meet/{reply.id}/say")

    def _said(self, reply: Reply, task: asyncio.Task) -> None:
        if task.cancelled() or task.exception() is not None or task.result() is None or task.result().kind != "done":
            reply.dropped, reply.held = True, []
            if reply.over is not None and not reply.over.done():
                reply.over.set_result({})

    async def _play(self, data: bytes, *, fresh: bool) -> None:
        ahead = await self.page.stream(data, OUT_RATE, fresh)
        self.playing_until = self.clock() + float(ahead)
        pcm = np.frombuffer(data, "<i2").astype(np.float32) / 32768
        self.mine = np.concatenate([self.mine, Down()(pcm, OUT_RATE)])

    async def _played_out(self, reply: Reply) -> None:
        while self.clock() < self.playing_until and not reply.over.done():
            await asyncio.sleep(min(0.1, self.playing_until - self.clock()))
        await self._finish(reply, cut=False)

    async def _finish(self, reply: Reply, *, cut: bool) -> None:
        """The reply is over: played out, or cut (the person answered spoke
        over it). Its `meet.say` settles with what was said."""
        self.replies.pop(reply.id, None)
        if self.out is reply:
            self.out = None
        if reply.over is None or reply.over.done():
            return
        if not reply.released:
            played, spoken = 0.0, ""
        elif cut:
            played = float(await self.page.stop() or 0.0)
            self.mine = np.zeros(0, np.float32)
            spoken = _cut(words_of(reply.text), played / reply.seconds if reply.seconds else 0.0)
        else:
            played, spoken = reply.seconds, words_of(reply.text)
        result = {"spoken_text": spoken, "cut": cut, "played_s": round(played, 2)}
        reply.over.set_result(result)
        self.said_at = self.now()
        if spoken:
            self.last_to = reply.to
            self.lines.append(f"[{_clock(self.now())}] Valor (spoke{', cut off' if cut else ''}): {spoken}")
            self.segments.append({"speaker": "Valor Engels", "start": round(reply.started or 0.0, 2),
                                  "end": round(self.now(), 2), "text": spoken, "channel": "mic"})  # fmt: skip

    async def _cut_off(self, reply: Reply) -> None:
        """The person Valor answers spoke over him: he stops, the rest of the
        reply Live is still sending is dropped, and Live is told what was
        heard of it; what they say until that turn is over, from the
        `BARGE_S` that cut him, is sent again once it is (`kept`)."""
        reply.dropped, reply.held = True, []
        if self.reply is not None and self.kept is None:  # Live's turn still runs, deaf to what cut him off
            self.kept = self.lately.copy()
        await self._finish(reply, cut=True)
        name = self.names.get(reply.to, "someone") if reply.to else "someone"
        said = reply.over.result().get("spoken_text") if reply.over and reply.over.done() else ""
        await self._tell(f"{name} cut you off; they heard only: {said or '(nothing)'}", reply=False)

    async def _say(self, payload: dict[str, Any]) -> dict[str, Any]:
        """`meet.say`, released: the reply's held audio plays, and the say
        settles once the reply is over."""
        reply = self.replies.get(payload.get("turn"))
        if reply is None or reply.over is None or reply.over.done():
            raise broker.Failed("stale: the turn was over before it was released")
        if not self.inviter_here.is_set():
            raise broker.Failed("the person who invited Valor is not in the call")
        if self.out is not None:
            await self._finish(self.out, cut=True)
        reply.released, reply.started, self.out = True, self.now(), reply
        held, reply.held = reply.held, []
        await self._play(b"".join(held), fresh=True)
        if reply.generated:
            self._spawn(self._played_out(reply))
        result = await reply.over
        if not result:
            raise broker.Failed("the turn was dropped")
        return result

    async def _settles(self, ids: list[str]) -> tuple[list[dict[str, str]], list[str]]:
        """The open decisions `settle`'s ids name, and the ids that name
        none. `task/question` is taken as given (the session's answer refuses one no
        longer open); a bare id is the project's open question with that
        id, or the one open question of the task with that id (2026-11-25:
        the voice passed ids of another form and nothing was recorded)."""
        settles, bare = [], []
        for i in ids:
            t, slash, q = i.partition("/")
            if slash and t.strip() and q.strip():
                settles.append({"task_id": t.strip(), "question_id": q.strip()})
            else:
                bare.append(i)
        if not bare:
            return settles, []
        from core import board

        spec = board.board_spec(self.project)
        open_ = []
        if spec is not None:
            async with await self._connect() as conn:
                open_ = (await board.snapshot(conn, spec))["open"]
        unmatched = []
        for i in bare:
            hits = [q for q in open_ if q["question_id"] == i] or [q for q in open_ if q["task_id"] == i]
            if len(hits) == 1:
                settles.append({"task_id": hits[0]["task_id"], "question_id": hits[0]["question_id"]})
            else:
                unmatched.append(i)
        return settles, unmatched

    async def _person(self, about: str) -> str:
        """The dossiers of the call's project's people `about` fits
        (`memory.people`), as text; nobody, said so."""
        from core import memory

        spec = self._spec("no people to look up")
        if spec is None:
            return "this call has no project, so no one to look up"
        try:
            async with await self._connect() as conn:
                found = await memory.people(conn, spec, about)
        except memory.Unavailable as exc:
            return f"the people records could not be read: {exc}"
        return "\n\n".join(d["entry"] for d in found["people"]) or "nobody recorded fits that"

    async def _page(self, who: str, name: str) -> None:
        """The page of the person who joined as `name`, by an exact name or
        alias (`memory.pages`), kept for the context; nothing for anyone
        unknown. Off the watch's loop, so a slow read holds up nothing."""
        from core import memory

        spec = self._spec("no pages")
        if spec is None:
            return
        try:
            async with await self._connect() as conn:
                found = await memory.pages(conn, spec)
        except Exception as exc:  # noqa: BLE001 - the call goes on without it
            _log(f"call {self.id}: {name}'s page not read: {exc!r}")
            return
        hit = found.get(" ".join(name.split()).casefold())
        if hit:
            self.pages[who] = hit["text"]

    async def _backlog(self, about: str) -> str:
        """`sheet.py lookup` on what was described, or the whole Queue in
        its order (`OVERVIEW`'s columns), as compact JSON; run apart from
        the call's loop, which keeps mixing and playing meanwhile."""
        argv = ["lookup", self.sheet, about] if about else ["read", self.sheet]
        run = await asyncio.create_subprocess_exec(
            sys.executable, str(SHEET_PY), *argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env={**os.environ, **call_account(self.info).env},
        )  # fmt: skip
        out, err = await run.communicate()
        if run.returncode != 0:
            _log(f"call {self.id}: the backlog read failed: {err.decode().strip()}")
            return f"the Sheet could not be read: {err.decode().strip()[-300:]}"
        found = json.loads(out)
        return json.dumps(
            found if about else [{k: r.get(k, "") for k in OVERVIEW} for r in found], separators=(",", ":")
        )

    # -- metering --

    async def _open(self, turn_id: str, model: str | None = None, estimated_input: int = CALL_CONTEXT,
                    max_tokens: int = MIND_OUT_MOST) -> str | None:  # fmt: skip
        """Open a model call before its usage comes (`spending.open_call`);
        a stopped task refuses it, and the call leaves (None)."""
        from core import spending

        model = model or settings.call_notes_model
        price = spending.gemini_price(model)
        call = {"call_id": ledger.new_id(), "turn_id": turn_id, "model": model, "route": "gemini",
                "estimated_input": estimated_input, "max_tokens": max_tokens,
                "estimate_usd_micros": spending.gemini_worst_case(price, estimated_input, max_tokens),
                "unpriced": price["unpriced"]}  # fmt: skip
        try:
            async with await self._connect() as conn:
                return await spending.open_call(conn, self.id, call)
        except tasks.TaskStopped:
            self.leave("the call was stopped", hard=True)
            return None

    async def _charge(self, call_id: str, model: str, usage: list[dict[str, Any]], chars: int = 0) -> None:
        """A call's usage, each response's at the model's rates by modality;
        a turn dropped before any came back, its input (`chars`, about four
        a token) as text in."""
        from core import spending

        price = spending.gemini_price(model)
        cost = sum(spending.gemini_cost(u, price) for u in usage)
        if not usage:
            cost = spending.gemini_cost({"prompt_tokens_details": [{"modality": "TEXT", "token_count": chars // 4}],
                                         "prompt_token_count": chars // 4}, price)  # fmt: skip
        async with await self._connect() as conn:
            await spending.charge(conn, self.id, call_id, cost, {"model": model, "usage": usage})

    async def _meter(self, model: str, usage: dict[str, Any]) -> None:
        """The voice's usage, as it comes, written beside the receive loop: awaited there, a slow
        database held Live's next reply unread until the worker's answer was told, and the reply,
        begun before it, was taken as giving it (the kernel's suite run on b74f3167c, 2026-12-29).
        A database lost past `DB_WAIT_S` loses this charge; the lane's own writes end the call."""
        try:
            if (call_id := await self._open(ledger.new_id(), model, 0, 0)) is not None:
                await self._charge(call_id, model, [usage])
        except Exception as exc:  # noqa: BLE001  logged, as a lost charge
            _log(f"call {self.id}: Live's usage was not charged: {exc!r}")

    # -- posting --

    async def posts_lane(self) -> None:
        """Each post in the call's chat, then its copy to the thread it was
        asked in, which the thread's bridge sends while the next post goes."""
        while True:
            post = await self.posts.get()
            try:
                if await self._with_inviter():
                    await self._send(post)
            finally:
                self.posts.task_done()

    async def _with_inviter(self) -> bool:
        """Once the inviter is in the call: True; the call leaving first: False, and what waited is dropped."""
        if not self.inviter_here.is_set():
            here, gone = asyncio.ensure_future(self.inviter_here.wait()), asyncio.ensure_future(self.leaving.wait())
            await asyncio.wait({here, gone}, return_when=asyncio.FIRST_COMPLETED)
            here.cancel()
            gone.cancel()
        return self.inviter_here.is_set()

    async def _send(self, post: Post) -> None:
        from core import bridge

        turn = post.turn or ledger.new_id()
        done, failed = [], []
        if post.answer and post.aloud:  # said, never posted in the call's chat (`ASKED`); the thread has it
            self.say_next.append(post.answer)
            if len(self.present) == 1 and not self.group:
                self._spawn(self._answer_when_quiet(post.answer))
        for i, part in enumerate(bridge.split_text("meet", post.text) if not post.aloud else []):
            payload = {"text": part, **({"settles": post.settles} if post.settles and i == 0 else {}),
                       **({"said": post.said} if post.settles and post.said and i == 0 else {})}  # fmt: skip
            out = await self._effect("meet.send_message", payload, f"meet/{turn}/{i}/post")
            (done if out.kind == "done" else failed).append(part)
        if failed and post.answer:
            self.unposted.append(RETOLD.format(question=post.answer[0], answer=post.answer[1]))
        elif failed:
            self.unposted.append(UNPOSTED.format(text=" ".join(failed)))
        elif post.answer and not post.aloud:
            self.told.append(TYPED_ANSWER.format(question=post.answer[0], answer=post.answer[1]))
        if post.copy:  # whole, whatever the call's chat took
            kind, payload, chat = self._copy(post.text)
            await self._effect(kind, payload, f"meet/{turn}/copy", chat)

    def _copy(self, text: str) -> tuple[str, dict[str, Any], str]:
        asked = self.info["asked_by"]
        payload = {"text": text, "reply_to": asked.get("reply_to")}
        if asked["channel"] == "telegram":
            payload["topic_id"] = asked.get("topic_id")
        return f"{asked['channel']}.send_message", payload, asked["chat_id"]

    async def _effect(
        self, action_type: str, payload: dict[str, Any], request_id: str, target: str | None = None
    ) -> broker.Outcome:
        """Request an effect on the call's session: a copy is handed to its
        bridge; a call's own is released here at once. A connection that
        drops is tried once more with the same request id, which the
        broker answers with the first effect."""
        action = broker.Action(action_type, target or self.info["code"], payload)
        for attempt in range(2):
            try:
                async with await self._connect() as conn:
                    out = await broker.request(conn, self.declared, self.id, action, request_id=request_id)
                    if out.kind == "released" and action_type in MEET_TYPES:
                        try:
                            out = await broker.release(conn, self.bound, out.effect_id)
                        except (broker.Refused, tasks.TaskStopped) as exc:
                            out = broker.Outcome(
                                out.effect_id, "refused", error=str(exc) or type(exc).__name__
                            )
                return out
            except psycopg.OperationalError:
                if attempt:
                    raise
        raise AssertionError("unreachable")

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not await self.page.post(payload["text"]):
            raise broker.Failed("the call's chat box was not there")
        self.lines.append(f"[{_clock(self.now())}] Valor (typed): {payload['text']}")
        self.posted.add(payload["text"].strip())
        return {"posted": payload["text"]}

    # -- the worker --

    async def work(self) -> None:
        """The worker's questions, one at a time; an answer is posted
        naming its question and noted to the session, or after leaving goes
        in the call's report. A call asked for in a chat reads up first."""
        if self.reader is not None:
            await self._read_up()
        else:
            self.prepare()
        while True:
            question = await self.questions.get()
            if not await self._with_inviter():
                self.dropped.append(question)
                continue
            self.asking.append(question)
            try:
                answer = await self.worker(
                    VIEW.format(question=question) if self._key(question) in self.views else question
                )
            except tasks.TaskStopped:
                answer = None
            except Exception as exc:  # noqa: BLE001  a worker that fails leaves its question unanswered
                _log(f"call {self.id}: the worker failed on {question!r}: {exc!r}")
                answer = None
            finally:
                self.asking.remove(question)
            if not answer:
                self.dropped.append(question)
                self.asked.pop(self._key(question), None)  # may be asked again
            elif self.left:
                self.late.append({"question": question, "answer": answer})
            else:
                key = self._key(question)
                self.asked[key] = answer
                # Typed, kept for every turn once posted; asked aloud, said, and only copied to the thread.
                # A steer's question is the chat session's note to Valor, never the room's to read
                # ("'Vala' is your name misheard", call 601475057f23, 2026-11-30): its answer goes alone.
                text = answer if key in self.steered else f'On "{question}": {answer}'
                self.posts.put_nowait(
                    Post(None, text, True, answer=(question, answer), aloud=key in self.aloud)
                )

    async def notes(self) -> None:
        """The state's updates (`_update`), one at a time on a lane of their own, so a lookup and an
        update never wait on or stop each other; asks while one runs are one more after it."""
        while True:
            await self.due.wait()
            self.due.clear()
            await self._update()

    async def _read_up(self) -> None:
        """The worker's reading for a call asked in a chat, done while Valor
        joins (P-033): the state's first topics, read by the next turn;
        never posted, and never added to the notes before the call, where it
        would sit stale beside the state."""
        try:
            notes = (await self.reader()).strip()
        except tasks.TaskStopped:
            notes = ""
        except Exception as exc:  # noqa: BLE001  a reading that fails leaves the chat's notes
            _log(f"call {self.id}: the worker's reading failed: {exc!r}")
            notes = ""
        self.reading_notes = notes or READ_NONE
        if not self.topics:
            self.topics = notes or f"{self.info.get('prep') or ''}\n{READ_NONE}".strip()
        self.reading = False
        self.prepare()

    def prepare(self) -> None:
        """Ask for an update of the state (`notes`): as the call starts,
        after the reading, after each of Valor's turns that spoke, each time
        the voice moves through the queue (`settle`, `backlog`,
        `open_decisions`), and once `UPDATE_LINES` lines have come since the
        last update kept (31 minutes with no update while Valor was silent,
        call 601475057f23, 2026-11-30); never on a timer, and never on each
        line: one written before Valor answered recorded a decision his
        `settle` then recorded again. Asks while one runs are one."""
        self.due.set()

    def state(self) -> str:
        """The meeting now, as the voice is told it: what the call decided,
        then the topics and when they were written, or the notes before the
        call until there are any (a settle before the first update left the
        voice with none)."""
        decided = [
            f"- {d['decision']}" + (f" ({', '.join(d['by'])}, {d['at']})" if d["by"] else f" ({d['at']})")
            for d in self.decided
        ]
        return STATE.format(
            decided="\n".join(decided) or "(nothing yet)",
            at=self.topics_at or "before the call",
            topics=self.topics or self.info.get("prep") or "(nothing yet)",
        )

    async def _update(self) -> None:
        """The state of the meeting (P-041), written by the call's own model
        (`Gemini.update`, `UPDATE`): the topics rewritten from the decisions,
        the state now, the worker's reading, the notes before the call and
        the call's lines since the last update kept, numbered; never posted.
        Each `Decided: #n:` line it writes is a decision of the call when
        line n is a person's that no decision came from (`DECIDED`): what
        the call said without Valor's name was never recorded, and the
        worker's prose had "decided" what nobody had (call 601475057f23,
        2026-11-30). "no change" changes nothing, and an update written
        before a settle is dropped whole: the settle asked for another, over
        the same lines (2026-11-25: notes written before Tom's no relisted
        the item, and it was asked again)."""
        if self.left:
            return
        decided, start, end = len(self.decided), self.upto, len(self.lines)
        self.taking = end  # lines heard while it runs ask for none until `UPDATE_LINES` more
        lines = [f"#{n} {line}" for n, line in enumerate(self.lines[start:end], start + 1)]
        while lines and sum(len(x) + 1 for x in lines) > CALL_SO_FAR:
            lines.pop(0)
        prompt = UPDATE.format(
            decided="\n".join(f"- {d['decision']}" for d in self.decided) or "(nothing yet)",
            topics=self.topics or "(nothing yet)",
            reading=self.reading_notes or "(none)",
            prep=self.info.get("prep") or "(none)",
            so_far="\n".join(lines) or "(nothing yet)",
        )
        model, usage, began = settings.call_notes_model, [], time.monotonic()
        if (call_id := await self._open("update", model, len(prompt) // 4)) is None:
            return
        try:
            got, used = await self.gemini.update(prompt)
            usage.append(used)
        except Exception as exc:  # noqa: BLE001  an update that fails leaves the state as it was
            _log(f"call {self.id}: the state's update failed: {exc!r}")
            return
        finally:
            await self._charge(call_id, model, usage, len(prompt))
        _log(f"call {self.id}: the state's update took {time.monotonic() - began:.1f} s over lines {start + 1}-{end}")
        if len(self.decided) != decided or self.left:
            return
        self.upto = end
        for n, readback in DECIDED.findall(got):
            n = int(n)
            who = SPEAKER.match(self.lines[n - 1]) if start < n <= end else None
            if who is None or who[2] == "Valor" or n in self.cited:
                continue
            self.cited.add(n)
            self._decide(None, readback.strip(), [who[2]], [], f"said at {who[1]}", [n])
            _log(f"call {self.id}: a decision said at {who[1]} is in the state at {_clock(self.now())}")
        topics = DECIDED.sub("", got.strip()).strip()
        if topics and "no change" not in topics.lower()[:40]:
            self.topics, self.topics_at = topics, _clock(self.now())

    async def _record(self, decision: dict[str, Any]) -> None:
        """A decision as a fact of the project the moment it is made, with
        the open decisions it settles; its name kept on it. One that fails
        is written again at the end (`_decisions`), with the same source, so
        a write cut short by the call's end is the same fact."""
        async with await self._connect() as conn:
            await self._decisions(conn, [decision], decision["source"])

    # -- the call's life --

    def _refused(self) -> None:
        """Google refused the key: one line in the chat saying so, and the call leaves."""
        if not self.leaving.is_set():
            self.posts.put_nowait(Post(None, REFUSED_LINE, False))
            self.leave(REFUSED_REASON)

    def leave(self, reason: str, *, hard: bool = False) -> None:
        if not self.leaving.is_set():
            self.reason, self.hard = reason, hard
            self.leaving.set()

    def _lane(self, coro) -> asyncio.Task:
        """One of the call's lanes. A lane that fails ends the call, saying
        why: the mixer stopping went unseen, and Valor heard nothing for the
        rest of a call (the live test, 2026-11-05)."""
        lane = asyncio.create_task(coro)

        def ended(task: asyncio.Task) -> None:
            if not task.cancelled() and (exc := task.exception()) is not None:
                _log(f"call {self.id}: {''.join(traceback.format_exception(exc)).rstrip()}")
                self.leave(f"Valor's call process failed: {exc!r}")

        lane.add_done_callback(ended)
        return lane

    def _spawn(self, coro) -> None:
        job = asyncio.create_task(coro)
        self.jobs.add(job)
        job.add_done_callback(self.jobs.discard)

    async def watch(self) -> None:
        """Who is in the call, and the reasons to leave it; a call deaf
        (`_deaf`) rejoins once, and deaf again leaves. Each round, Live is
        told the context once it has changed (`_show`): who is here, the
        state's update, a worker's answer or a steer."""
        start, alone, down, seen, inside = self.clock(), None, None, set(), self.clock()
        rejoined, invited, away = False, False, None
        while not self.leaving.is_set():
            state = await self.page.state()
            if state["status"] in ENDS:
                self.leave(ENDS[state["status"]])
                break
            if state["status"] == "in":
                inside = self.clock()
            elif self.clock() - inside >= SOCKET_S:
                self.leave("Valor was no longer in the call")
                break
            others = [p for p in state["people"] if not p["me"] and not NOTETAKER.search(p["name"] or "")]
            self.present = {p["id"] for p in others}
            self.came |= self.present
            mine = next((p["name"] for p in state["people"] if p["me"]), None)
            for p in state["people"]:
                if p["me"]:
                    self.me = p["id"]
                    continue
                # Another device of Valor's own account (the live tests) is not Valor.
                self.names[p["id"]] = (p["name"] or "someone") + (
                    " (another device)" if p["name"] == mine else ""
                )
                if p["id"] not in seen:
                    seen.add(p["id"])
                    if p["name"] and p["name"] != mine:
                        self._spawn(self._page(p["id"], p["name"]))
                    first = (p["name"] or "").split()[:1]
                    if first and p["name"] != mine and first[0] not in self.first_names:
                        self.first_names += first
                    async with await self._connect() as conn:
                        await ledger.append(
                            conn, self.id, "call.participant", {"id": p["id"], "name": p["name"]}
                        )
            now = self.clock()
            alone = None if others else alone or now
            if self.inviter is not None:
                if any(is_inviter(p["name"] or "", self.inviter) for p in others):
                    invited, away = True, None
                    self.inviter_here.set()
                else:
                    self.inviter_here.clear()
                    away = away or now
            if self.inviter is not None and not invited and now - start >= ALONE_S + self.early:
                self.leave(NO_INVITER)
            elif invited and away is not None and now - away >= EMPTY_S:
                self.leave(INVITER_LEFT)
            elif self.came and alone is not None and now - alone >= EMPTY_S:
                self.leave("everyone else had left")
            elif not self.came and now - start >= ALONE_S + self.early:
                self.leave("no one else came")
            up = self.socket is None or self.socket.up
            down = None if up else down or now
            if down is not None and now - down >= SOCKET_S:
                self.leave("the call's audio was lost")
            elif not self.leaving.is_set() and "heard" in state and self._deaf(state["heard"]):
                if rejoined:
                    await self._say_in_chat(STILL_DEAF_LINE)
                    self.leave(DEAF_REASON)
                    break
                rejoined = True
                await self._rejoin()
                inside, down = self.clock(), None
                continue
            await self._show()
            await asyncio.sleep(STATE_S)

    def _deaf(self, heard: dict[str, Any]) -> bool:
        """Whether the call has been deaf for `DEAF_S`, from the page's
        `heard` (`page.js`) against the last: someone else is here, audio
        has kept arriving as no one's (a loud frame no one is known for, or
        packets with no frame read; no read like that for `DEAF_S` ends
        it), and nothing has gone out as anyone's since it began. While it
        lasts, every turn of the mind is told (`DEAF_NOTE`)."""
        last, self.heard_last = self.heard_last, heard
        if last is None or heard["frames"] < last["frames"]:  # a new document counts from 0
            return False
        now = self.clock()
        if any(n > last["sent"].get(who, 0) for who, n in heard["sent"].items()):
            self.unheard_since = None
            return False
        lost = bool(self.present) and (
            heard["unknown"] > last["unknown"]
            or (heard["packets"] > last["packets"] and heard["frames"] == last["frames"])
        )
        if not lost:
            if self.unheard_since is not None and now - self.lost_at >= DEAF_S:
                self.unheard_since = None
            return False
        self.lost_at = now
        if self.unheard_since is None:
            self.unheard_since = now
            _log(f"call {self.id}: {self.kind}'s audio is arriving and none of it is anyone's")
        return now - self.unheard_since >= DEAF_S

    async def _say_in_chat(self, text: str) -> None:
        """Post `text` in the call's chat and the thread, waiting up to 10 s for it to go."""
        self.posts.put_nowait(Post(None, text, True))
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self.posts.join(), 10)

    async def _rejoin(self) -> None:
        """Leave the call and join it again, through Meet's or Zoom's join screen and
        lobby as at first (`joined`); one not let back in ends with why."""
        _log(f"call {self.id}: heard no one for {DEAF_S:.0f} s while {self.kind}'s audio arrived; rejoining")
        await self._say_in_chat(DEAF_LINE)
        await self.page.leave()
        await self.page.reopen(self.info["url"])
        why = await self.joined()
        if why is not None:
            self.leave(why)
            return
        await self.page.ready()
        self.heard_last = self.unheard_since = None
        _log(f"call {self.id}: rejoined")

    @staticmethod
    def _here(names: list[str], group: bool = False) -> str:
        """Who is in the call. With one other person, whatever they say is
        to Valor (Tom's "Hello", unanswered, 2026-11-05); with more, the next
        item waits to be asked for (a settled item's reply opened it, live
        test, 2026-11-17), and a question not naming Valor is not to him
        (the persona's line alone, it took one, 3 of 3, 2026-11-18). Talk
        plainly to someone else is the exception: told everything was his,
        the mind argued that line against the persona's "Speak when
        addressed" aloud for two minutes while Tom talked to someone on
        another app (call bc875b01ad8e, 2026-12-02; its prompt replayed, 16
        of 150 did so, 0 of 150 with the exception named, and lines to Valor
        still answered 120 of 120). One participant who is a room (`group`) is a group (call
        336ed64467f1, 2026-12-31)."""
        if len(names) == 1 and group:
            names = [f"{names[0]} (several people around one microphone)", "others in the room"]
        if len(names) == 1:
            return (
                f"Only {names[0]} is here with you: everything they say is to you, so answer it, unless they "
                "are plainly talking to someone else (on another call, or in the room with them): then say "
                "nothing."
            )
        if len(names) > 1:  # a group call: Valor does not lead it (Tom, 2026-11-17)
            return (
                f"In the call with you: {', '.join(names)}. Open the next item only when someone asks for it. "
                "Answer only what names you or follows straight on from your answer; a question without your "
                "name is to the person they were talking with."
            )
        return f"In the call with you: {', '.join(names) or 'no one yet'}."

    async def orders(self) -> None:
        """A stop of the session leaves at once; a steer is posted in the
        call's chat and kept for the mind's turns. A listening session the database dropped (a restart of
        the server, `core/health.py`) is listened again on a new one, the
        call's locks taken again (`db.Held`), and a stop or steer written
        meanwhile caught up: the call stays (2026-11-13, the main Mac's
        restart ended a call through this lane, and the kernel's sweep,
        finding its lock free, ended it with no reason)."""
        channels = ["valor_events", tasks.STOP_CHANNEL]
        listener = await db.listen(self.dsn, channels)
        try:
            async with await self._connect() as conn:
                if await tasks.is_stopped(conn, self.id):
                    self.leave("the call was stopped", hard=True)
                    return
                row = await (
                    await conn.execute("SELECT max(id) FROM events WHERE task_id = %s", (self.id,))
                ).fetchone()
            seen = row[0] or 0  # steers up to here came before the call
            while True:
                try:
                    async for got in listener.notifies():
                        if got.channel == tasks.STOP_CHANNEL and got.payload == self.id:
                            self.leave("the call was stopped", hard=True)
                            return
                        said = json.loads(got.payload) if got.channel == "valor_events" else {}
                        if said.get("task_id") == self.id and said.get("type") == "message.steered":
                            seen = await self._steers(seen, said["id"])
                except psycopg.OperationalError:
                    pass
                await listener.close()
                listener = await db.listen(self.dsn, channels)
                if self.held is not None and not await self.held.alive():
                    self.leave("another process took over the call")
                    return
                async with await self._connect() as conn:
                    if await tasks.is_stopped(conn, self.id):
                        self.leave("the call was stopped", hard=True)
                        return
                    ended = await (
                        await conn.execute(
                            "SELECT 1 FROM events WHERE task_id = %s AND type = 'call.ended'", (self.id,)
                        )
                    ).fetchone()
                if ended is not None:  # the kernel's sweep ended it while the database was down
                    self.leave("the call was ended while the database was down")
                    return
                seen = await self._steers(seen)
        finally:
            await listener.close()

    @staticmethod
    def _key(question: str) -> str:
        """A question or decision by its words, so one asked twice is one worker turn and one
        decision written twice is listed once."""
        return " ".join(re.findall(r"\w+", question.lower()))

    def _ask(self, question: str) -> None:
        self.asked[self._key(question)] = None
        self.questions.put_nowait(question)

    async def _steers(self, seen: int, upto: int | None = None) -> int:
        """Post each steer of the call after row `seen` (up to `upto`), and
        keep it for the mind's turns; one opening `LOOK_UP` goes to the worker instead,
        never posted. The last row read."""
        async with await self._connect() as conn:
            rows = await (
                await conn.execute(
                    "SELECT id, payload->>'text' FROM events WHERE task_id = %s AND type = 'message.steered' "
                    "AND id > %s AND id <= coalesce(%s, id) ORDER BY id",
                    (self.id, seen, upto),
                )
            ).fetchall()
        for row_id, text in rows:
            question = text[len(LOOK_UP) :].strip() if text and text.lower().startswith(LOOK_UP) else ""
            if question:  # the call's worker looks it up; its answer is said, as one asked aloud
                self.aloud.add(self._key(question))
                self.steered.add(self._key(question))
                if self._key(question) not in self.asked:
                    self._ask(question)
            elif text:
                self.posts.put_nowait(Post(None, text, False))
                self.told.append(STEERED.format(text=text))
            seen = max(seen, row_id)
        return max(seen, upto or 0)

    async def _connect(self) -> psycopg.AsyncConnection:
        """A connection, waiting out a database that refuses them for up to
        `DB_WAIT_S` (a restart of the server took 61 s, 2026-11-13). The
        lane that waits stalls meanwhile (the receive loop, writing what was
        heard: no line is recorded or spoken), by intent; a database down for
        longer ends the call, as before. Live's usage waits beside it (`_meter`)."""
        waited = 0.0
        while True:
            try:
                return await db.connect(self.dsn)
            except psycopg.OperationalError:
                if waited >= DB_WAIT_S:
                    raise
                await asyncio.sleep(db.RELISTEN_S)
                waited += db.RELISTEN_S

    async def joined(self) -> str | None:
        """Through Meet's or Zoom's join screen and lobby (Zoom's: `zoom.Page.join`,
        then `_let_in`); None once in, else why not. On Meet, a profile Google signed out is signed in first, and a join Google's
        sign-in stops is tried once more after it, both by Valor itself when
        its login is in 1Password (`Page.renew`)."""
        from bridges.meet import Refused, SignInNeeded

        self.joins += 1
        self.waited.clear()
        url = self.info["url"]
        who = call_account(self.info)

        def cannot(why: str) -> str:
            # Why Valor could not sign itself in, said in the thread (not
            # "Google wants it verified again" when 1Password was unread: a
            # Mac, 2026-12-02), with what clears it.
            return f"Valor could not sign in to Google as {who.email} on {settings.machine}: {why}; at that Mac run: {who.sign_in}"

        if self.kind == "Zoom":
            from bridges.zoom import Refused as ZoomRefused

            try:
                _log(f"call {self.id}: joined with Zoom's {await self.page.join()!r}")
            except ZoomRefused as exc:
                _log(f"call {self.id}: Zoom refused Valor: {exc}")
                return str(exc)
            return await self._let_in()
        if not signed_in_as(self.page.profile, who.email) and (why := await self.page.renew(url)):
            return cannot(why)
        for renewed in (False, True):
            try:
                # Which of Meet's buttons let Valor in ("Join here too" is Valor's account already in the call).
                _log(f"call {self.id}: joined with Meet's {await self.page.join()!r}")
                break
            except SignInNeeded as exc:
                _log(f"call {self.id}: Meet stayed on Google's sign-in at {exc}")
                if renewed:
                    return cannot("Meet stayed on Google's sign-in after Valor signed in")
                if why := await self.page.renew(url):
                    return cannot(why)
                _log(f"call {self.id}: signed in to Google again from 1Password")
            except Refused as exc:
                _log(f"call {self.id}: Meet refused Valor, signed in, at {exc}")
                return "Meet would not let Valor in"
        return await self._let_in()

    async def _let_in(self) -> str | None:
        """Past the join screen, until in: None, else why not. In, on Zoom,
        means its audio found too (`zoom.Page.audio`). Waiting to be let in,
        for the host to start, or in Zoom with no audio, lasts `LOBBY_S` (from
        an invited call's start), told once in the thread on Zoom (`WAITING`;
        no audio after `AUDIO_S`, with what Zoom shows). The join screen's
        `JOIN_S` counts from the last such wait: admitted, Zoom's page reads
        "joining" a second before "in" (2026-12-02), which after a wait past
        `JOIN_S` ended the call as stuck on the join screen."""
        start = joining = self.clock()
        silent = None  # since when Zoom said in with no audio
        while True:
            status = (await self.page.state())["status"]
            now = self.clock()
            if status == "in":
                if self.kind != "Zoom" or await self.page.audio():
                    return None
                silent = now if silent is None else silent
                if now - silent >= AUDIO_S and "no-audio" not in self.waited:
                    await self._waiting("no-audio", WAITING["no-audio"].format(shown=await self._shown()))
            else:
                silent = None
            if status in ("removed", "denied"):
                return "Valor was not let in"
            if status == "ended":
                return "the call had ended"
            if status in ENDS:
                return ENDS[status]
            if status in WAITING and self.kind == "Zoom" and status not in self.waited:
                await self._waiting(status, WAITING[status])
            if status in ("lobby", "not-started") or silent is not None:
                joining = now
                if now - start >= LOBBY_S + self.early:
                    return NO_AUDIO if silent is not None else "no one let Valor in"
            elif now - joining >= JOIN_S:
                return f"Valor could not get through {self.kind}'s join screen"
            if self.leaving.is_set():
                return self.reason
            await asyncio.sleep(1)

    async def _waiting(self, status: str, text: str) -> None:
        """A wait told once a join in the thread; a rejoin's under its own request."""
        self.waited.add(status)
        kind, payload, chat = self._copy(text)
        again = f"/{self.joins}" if self.joins > 1 else ""
        await self._effect(kind, payload, f"meet/waiting/{status}{again}/copy", chat)

    async def _shown(self) -> str:
        """What Zoom shows while its audio has not come, for the thread; its
        store's join fields and a screenshot's path go to the log."""
        shot = Path(settings.log_dir) / f"zoom-{self.id}.png"
        got = await self.page.shown(str(shot))
        _log(f"call {self.id}: in Zoom with no audio for {AUDIO_S:.0f} s: its store says {got.get('join')!r}, "
             f"on hold {got.get('hold')!r}; its dialogs say {got.get('words')!r}; screenshot {shot}")  # fmt: skip
        return f'"{got["words"]}"' if got.get("words") else "no message."

    # -- after the call: the recording, its summary, the store --

    async def summarise(self) -> dict[str, str] | None:
        """The call kept as Yudame Tools keeps a meeting, with Gemini's
        notes on it: the recording, its transcript and the notes staged
        apart and moved into the store whole, and the summary document
        beside them. None when nothing was heard, no one else came (Tom,
        2026-12-31: "No need to even create any notes if there was no
        meeting") or the call was stopped; `{"error"}` when Gemini failed,
        and no other model writes one."""
        if self.recording is None:
            return None
        self.recording.close()
        staging, wav = self.staging, self.recording.path
        if self.hard or not self.lines or not self.came:
            shutil.rmtree(staging, ignore_errors=True)
            return None
        from core import spending

        audio = staging / "audio.m4a"
        try:
            code = await (await asyncio.create_subprocess_exec(
                "afconvert", "-f", "m4af", "-d", "aac", str(wav), str(audio))).wait()  # fmt: skip
            if code != 0:
                raise RuntimeError(f"afconvert exited {code}; the recording is kept as {wav.name}")
            wav.unlink()
            transcript = "\n".join(self.lines)
            price = spending.gemini_price(settings.summary_model)
            est = int(self.recording.seconds * 32) + len(transcript) // 3 + 1000
            call_id = ledger.new_id()
            async with await self._connect() as conn:
                await spending.open_call(conn, self.id, {
                    "call_id": call_id, "turn_id": "summary", "model": settings.summary_model,
                    "route": "gemini", "estimated_input": est, "max_tokens": 16_000,
                    "estimate_usd_micros": spending.gemini_worst_case(price, est, 16_000),
                    "unpriced": price["unpriced"]})  # fmt: skip
            recorded = "\n".join(f"{n}. {d['decision']}" for n, d in enumerate(self.decided, 1))
            notes, usage = await self.gemini.summarise(
                audio, transcript, self.info.get("prep") or "", recorded, kind=self.kind
            )
            async with await self._connect() as conn:
                await spending.charge(conn, self.id, call_id, spending.gemini_cost(usage, price),
                                      {"model": settings.summary_model, "usage": usage})  # fmt: skip
        except Exception as exc:  # noqa: BLE001  the report says the summary failed
            _log(f"call {self.id}: the summary failed: {''.join(traceback.format_exception(exc)).rstrip()}")
            # Kept beside the store, not in it: the app reads only the folders it can.
            lead = (
                "Google refused Valor's Gemini key (raised at https://ai.studio/spend): "
                if key_refused(exc)
                else ""
            )
            return {
                "error": f"{lead}{type(exc).__name__}: {str(exc)[:300]}; the call's files are kept in {staging}"
            }
        title, code = self._title(notes.get("topic")), self.info["code"]
        day = self.started_at.astimezone().strftime("%Y-%m-%d")
        repo, links = self._links()
        link = lambda t: linked(t, repo, links)
        segments = sorted(self.segments, key=lambda s: s["start"])
        # What the call recorded as it went, less what a later decision replaced, then the summary's others:
        # one restating a recorded one, in its words or others, is left out. The summary copied 9 of a call's
        # 11 recorded decisions word for word with no number, and a corrected one stayed (call 5acb588089e0,
        # 2026-12-09).
        gone, same = set(notes.get("superseded") or []), {self._key(d["decision"]) for d in self.decided}
        decided = [
            *(d for n, d in enumerate(self.decided, 1) if n not in gone),
            *(d for d in notes["decisions"]
              if self._key(d["decision"]) and not d.get("restates") and self._key(d["decision"]) not in same),
        ]  # fmt: skip
        # The app's `MeetingSummary`, which it writes the notes Doc from, as its users' notes are.
        summary = {
            "title": title,
            "sections": [{"heading": s["heading"], "points": [{"text": link(p["text"]), "details": [link(x) for x in p.get("details") or []]}
                          for p in s["points"]]} for s in notes["sections"]],
            "decisions": [link(d["decision"]) for d in decided],
            "actions": [{k: (link(v) if k != "owner" else v) for k, v in a.items() if k in ("task", "owner", "detail") and v}
                        for a in notes["actions"]],
        }  # fmt: skip
        files = {
            "meta.json": meta_json(title, self.started_at, datetime.now(UTC), _zone(), segments, self.kind),
            "transcript.json": json.dumps(segments, indent=2, sort_keys=True),
            "transcript.md": transcript_md(title, segments),
            "summary.json": json.dumps(summary),
            "notes.md": notes_md(title, summary),
            "share.json": share_json(),
        }
        for name, text in files.items():
            (staging / name).write_text(text)
        folder = keep(staging, self.store, folder_name(title, self.started_at))
        async with await self._connect() as conn:
            facts = await self._decisions(conn, decided, f"{self.kind} call {code} {day}, {title}")
        points = [p["text"] for s in summary["sections"] for p in s["points"]]
        return {"folder": str(folder), "actions": summary["actions"], "title": title,
                "notes": "\n".join([*points, *summary["decisions"]]), "decided": facts}  # fmt: skip

    async def _decisions(self, conn, decided: list[dict[str, Any]], source: str) -> list[str]:
        """Each decision the call made as a dated fact of its project (kind
        `decision`, citing the call and the open decisions it settles), about
        those who made it whom the project knows as people, its fact's name
        kept on it; one already written (`fact`) is not written again. The
        report's lines on them."""
        from core import memory

        if not decided:
            return []
        spec, todo = (
            self._spec("its decisions are not recorded as facts"),
            [d for d in decided if not d.get("fact")],
        )
        try:
            if spec is None:
                raise memory.Unavailable("the call has no project spec")
            writes = []
            for d in (d for d in todo if d.get("said")):
                by = [n.strip() for n in d.get("by") or [] if n.strip()]
                settles = ", ".join(f"{q['task_id']}/{q['question_id']}" for q in d.get("settles") or [])
                # The pair as transcribed, never the read-back or the summary's words (Tom, 2026-12-30).
                claim = ledger.heard(d["said"]) + (f"\n(settles {settles})" if settles else "")
                writes.append({"op": "fact", "kind": "decision", "claim": claim, "source": d.get("source") or source,
                               "since": self.started_at.isoformat(), "about": await memory.known(conn, spec, by)})  # fmt: skip
            names = (
                await memory.fact_write(conn, spec, writes, via=f"{self.kind} call, task {self.id}")
                if writes
                else {}
            )
        except (memory.Unavailable, memory.Refused) as exc:
            _log(f"call {self.id}: its decisions are not recorded as facts: {exc}")
            head = (f"Decided in the call, not recorded as facts ({exc}); record each with `valor-record fact add "
                    "--kind decision --about NAME --answer call:<call task>/<its read-back's effect>`:")  # fmt: skip
            done = [f"- {d['decision']} (fact {d['fact']})" for d in decided if d.get("fact")]
            heard = [d for d in todo if d.get("said")]
            unheard = [d for d in todo if not d.get("said")]
            return [
                head, *(f"- {d['decision']}" for d in heard), *done,
                *([UNRECORDED] if unheard else []), *(f"- {d['decision']}" for d in unheard),
            ]  # fmt: skip
        for n, d in enumerate((d for d in todo if d.get("said")), 1):
            d["fact"] = names[str(n)]
        head = (
            "Decided in the call, now facts of the project (kind decision): carry each that changes a backlog "
            "item or an open question to where it lives (its Sheet row, the task waiting on it); an open "
            "question Tom settled is answered as the lines on his read-backs say:"
        )
        unheard = [d for d in decided if not d.get("fact")]
        return [
            head, *(f"- {d['decision']} (fact {d['fact']})" for d in decided if d.get("fact")),
            *([UNRECORDED] if unheard else []),
            *(f"- {d['decision']}" for d in unheard),
        ]  # fmt: skip

    def _title(self, topic: str | None) -> str:
        """The call's topic, then the first names of those in it, Valor's last."""
        mine = persona.identity(settings.persona_dir)["name"].split()[0]
        return title(topic, [n for n in self.first_names if n != mine] + [mine])

    def _spec(self, without: str) -> workspace.Spec | None:
        """The call's project's spec, read now; None, logging `without`,
        when it has no project or its spec does not load."""
        try:
            return workspace.Spec.load(self.project) if self.project else None
        except workspace.Refused as exc:
            _log(f"call {self.id}: {without}: {exc}")
            return None

    def _links(self) -> tuple[str | None, dict[str, str]]:
        """The call's project's repository and reference links, read now; none
        when it has no project or its spec does not load."""
        spec = self._spec("no links in the summary")
        return (spec.repo, spec.links) if spec else (None, {})

    async def run(self) -> str:
        """The call, from joining to its end; the reason it ended."""
        lanes = []
        try:
            lanes = [self._lane(c) for c in (self.orders(), self.posts_lane(), self.work(), self.notes())]
            await self.page.open(self.info["url"], self.socket.port if self.socket else 0)
            why = await self.joined()
            if why is not None:
                self.leave(why)
            else:
                await self.page.ready()  # Zoom's: its audio heard, found in `_let_in`
                async with await db.connect(self.dsn) as conn, conn.transaction():
                    await entered(conn, self.id)
                if not self.info.get("starts"):  # an invited call's own post has its link
                    kind, payload, chat = self._copy(f"I'm in: {self.info['url']}")
                    await self._effect(kind, payload, "meet/link/copy", chat)
                self.store.parent.mkdir(parents=True, exist_ok=True)
                self.staging = Path(tempfile.mkdtemp(prefix=".valor-call-", dir=self.store.parent))
                self.recording = Recording(self.staging / "call.wav")
                self.started_at, self.t0 = datetime.now(UTC), self.clock()
                self.posts.put_nowait(Post("join", JOIN_LINE, False))
                spec = self._spec("no backlog Sheet")
                self.sheet = next(
                    (m[1] for t in (spec.rooms.values() if spec else []) if (m := SHEET_URL.search(t))), None
                )
                self.instructions = {g: system(self.project or "", bool(self.sheet), self.kind, g) for g in CUTS}
                lanes += [self._lane(c) for c in (self.live(), self.mix(), self.watch())]
                await self.leaving.wait()
        except Exception as exc:  # noqa: BLE001  the call ends, saying why
            _log(f"call {self.id}: {''.join(traceback.format_exception(exc)).rstrip()}")
            self.leave(f"Valor's call process failed: {exc!r}")
        if self.heard:
            with contextlib.suppress(Exception):  # the last words heard are a line of the record
                await self._close_stretch()
        if not self.hard:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.posts.join(), 10)  # the line saying why, before leaving
        self.left = True
        with contextlib.suppress(Exception):
            await self.page.leave()
        if not self.hard:
            waited = self.clock()
            while (self.asking or not self.questions.empty()) and self.clock() - waited < WORKER_WAIT_S:
                await asyncio.sleep(0.2)
        unanswered = [*self.asking, *self.dropped]
        while not self.questions.empty():
            unanswered.append(self.questions.get_nowait())
        for lane in lanes:  # Live heard no more, so nothing is metered after its usage is kept
            lane.cancel()
        await asyncio.gather(*lanes, return_exceptions=True)
        await asyncio.gather(*self.metering, return_exceptions=True)
        jobs = list(self.jobs)
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        summary = await self.summarise()
        async with await self._connect() as conn:
            if self.decided and not (summary or {}).get(
                "folder"
            ):  # no summary: what the call recorded still reports
                summary = {**(summary or {}), "decided": await self._decisions(conn, self.decided, "")}
            await end(conn, self.id, self.reason, late=self.late, unanswered=unanswered, summary=summary)
        return self.reason


def _zone() -> str:
    """The Mac's time zone's name, as Foundation's `TimeZone.current` gives it."""
    with contextlib.suppress(OSError):
        return os.readlink("/etc/localtime").split("zoneinfo/", 1)[1]
    return "GMT"


def _log(text: str) -> None:
    print(f"{datetime.now(UTC).isoformat(timespec='seconds')} {text}", flush=True)
