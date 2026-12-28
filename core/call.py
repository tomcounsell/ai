"""A Google Meet call (docs/plans/meet.md): its session, its end, and the
process that is Valor in it.

**The call session.** `meet.join` (`tools/meet.py`), requested by a group
chat's session, opens one (`begin`): a root chat session on channel `meet`,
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
(`bridges/meet`), mixes what everyone says into Gemini's live
transcriber, which ends each turn; for each turn that is Valor's, one text
model writes every word he says (P-042), from the meeting's live state
(P-041) and the call so far, and posts, asks its worker, records decisions
and reads the project's backlog Sheet (`backlog`, where its spec names one)
through tools; Gemini's speech model says it, sentence by sentence, and the
call speaks and posts through the broker on its own session. After the call Gemini summarises
its recording, kept in Yudame Tools' meeting store.
"""

import asyncio
import contextlib
import json
import math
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
    as `account` (an address), else own. Returns the session's id."""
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
    already ended. `summary` is Gemini's summary document (`path`) and its
    `actions`, each listed as a task from the call, the call's `title` and
    `notes` (kept on `call.ended`, which `valor-record call --search`
    reads) and the lines on what it `decided`; or why it failed (`error`);
    None when none was made."""
    async with conn.transaction():
        await ledger.lock(conn, f"task:{session_id}")
        rows = await ledger.read(conn, session_id)
        if any(r["type"] == "call.ended" for r in rows):
            return False
        stopped = await tasks.is_stopped(conn, session_id)
        late, unanswered = list(late or []), list(unanswered or [])
        kept = {k: summary[k] for k in ("title", "notes") if (summary or {}).get(k)}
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
        elif summary and summary.get("path"):
            lines = [
                f"The call {call.get('url')} ended: {reason}.",
                (
                    f"Gemini's summary of the call is {summary['path']}. Copy it into your workspace under "
                    f"its own name and send it, unchanged, in the thread it was asked in ({thread}) as the "
                    "send's `files`, with at most two lines of text beside it. The recording, transcript "
                    "and notes are in Yudame Tools' meetings on this Mac, which back them up to Drive."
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
    for r in rows:
        p = r["payload"]
        action = held.get(p.get("effect_id")) or {}
        if (
            r["type"] != "effect.outcome"
            or p.get("kind") != "done"
            or action.get("action_type") != "meet.send_message"
        ):
            continue
        for q in (action.get("payload") or {}).get("settles") or []:
            readbacks[(q["task_id"], q["question_id"])] = action["payload"]["text"]
    if not readbacks:
        return [], []
    settles = [{"task_id": t, "question_id": q, "text": text} for (t, q), text in readbacks.items()]
    via = f"{platform((await marker(conn, session_id) or {}).get('url') or '').lower()} call"
    head = (
        "Tom settled these in the call; each counts as said, with no 👍 asked. Answer each now with "
        f'`valor-record act answer TASK --text "<its read-back>" --by tom --via "{via}" --question-id Q`, '
        "carry it out, and post the read-backs in the thread the call was asked in as one notice of what is "
        "now being done, asking nothing:"
    )
    return [
        head,
        *(f"- task {c['task_id']}, question {c['question_id']}: {c['text']}" for c in settles),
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
    `call.started`, or no `call.started` `NEVER_STARTED_S` after it opened.
    Returns the sessions ended."""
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
    return ended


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


# -- answering: one mind writes every word (P-042) ------------------------------------
#
# Gemini's live transcriber hears the mix and ends each turn itself (fast end of
# speech: it never ended one inside a pause of 1.5 s or less that the person went on
# from, in Tom's recorded calls and a scripted Meet, 2026-11-25; the turn's end came
# 1.3-1.4 s after the last word). One text model writes every word, reading the
# meeting's state each turn, and Gemini's speech model says it, sentence by sentence.

INSTRUCTIONS = (
    "You are {name}, in a live {app} call as yourself, on the {project} project. You are an AI "
    "coworker; everyone knows. What you write is spoken aloud word for word, never your "
    "reasoning (posted when answering a typed line): plain sentences, never lists, markdown, ids or "
    "symbols. When nothing is yours to answer, write nothing at "
    "all: you stay silent.\n\n"

    '- When to speak is "In a call" below: with one other person, lead the call as it says.\n'
    "- The meeting now is the call's one record of what is open and decided: speak on a topic from it. "
    "Topics come in any order: follow the person. A decided or covered topic stays decided: never ask or "
    "raise it again, under any name, whatever an older line says. Asked what was decided, answer from the "
    "meeting now, with no tool.\n"
    "- When anyone decided something since your last reply (picks an option, says yes or no, says it is "
    "decided), read it back in a sentence, then call `settle` once for each, after the words: the read-back, "
    "`by` who decided, and the ids of the open decisions it settles (`open_decisions`), if any. Choosing what "
    "to discuss, a proposal and your own recommendation are no decision. The ids are only those "
    "`open_decisions` returned; with none, give none. Only Tom settles open decisions; a correction is a new "
    "`settle`. Nothing follows the read-back in that reply.\n"
    "- Never name a topic, figure or person that the meeting now, the call or a tool does not hold, nor a "
    "time or effort estimate unless asked: those are Tom's.\n"
    "- Call `settle`, `ask`, `post` or `leave` with your reply.\n"
    "- For anything to look up (code, records, documents, figures), call `ask` and say you "
    "will check: your worker's answer comes to you to say. Never guess a fact. Asked what you "
    "think, `ask` with `view` true.\n{backlog}"
    "- Call `person` only when someone asks about a person, or before you say what a person asked for, "
    "decided, is owed or was sent; answer from its dated facts, or say you have nothing recorded. Asked what "
    "you know about themselves, a person hears only their name, role and organisation. Asked who is on the "
    'team or who you have records of, call `person` with "everyone"; say their names.\n'
    '- When someone asks what is open, call `open_decisions` and walk through the items as "In a call" below '
    "says. With anyone but Tom in the call, a decision about a client "
    "relationship (pricing, terms, hiring or pay) is one line: it is for Tom.\n"
    "- Call `post` only for what someone asks to have in the chat (a link, a list), never for a read-back "
    "or an answer.\n"
    '- Call `leave` only when anyone in the call asks you to leave (`why` "asked"), or everyone says goodbye '
    'after talking (`why` "wrapped up"); say goodbye. An opening bye may be your name misheard: greet them. '
    "A question, a challenge, a pause or your own sense that the call is done is no goodbye. Never leave "
    "because the meeting's scheduled time has passed.\n\n"
    "How you work, from your persona:\n\n{conduct}\n\n{audio}\n\n{process}"
)
TURN = "{here}\n\n{state}\n\n{kept}{reading}The call so far:\n{so_far}\n\nNow: {now}"
NOW_SPOKEN = (
    "answer what {name} said last, above. A bare \u201cokay\u201d asks for nothing: never answer it with a "
    "recommendation."
)
NOW_GROUP = (
    "{name} spoke last, above. Answer only if it names you or follows straight on from your own answer; "
    "a question without your name is to the person they were talking with: then write nothing. Your name "
    "inside what one person says to another (a question about you, what you might do) is not said to you: "
    "write nothing. Two people talking at once run together in one line: answer the part said to you."
)
# With one person, a decision read back is followed by the next topic as a turn of its own (P-038), once
# they are quiet after a reply of Valor's said out, or on their bare acknowledgement of it: read-backs
# that opened the next item in the same reply ran questions together (call 329141fe28bd, 2026-12-08).
NOW_LEAD = (
    "{name} has been quiet since your last reply. Open the next open topic in the meeting now, never one "
    "the call has already discussed, as a short turn: what it is and what it changes, in their terms, with at "
    "most one question, a yes only when it "
    "needs one; with none open there, ask what they want to take next. If your last reply already opened "
    "a topic or asked them something, write nothing."
)
LEAD_NOTE = (
    " A decision was read back: if their line only acknowledges it (such as “great” or “ok”), open the next "
    "open topic in the meeting now: what it is and what it changes, with at most one question; otherwise "
    "answer what they said."
)
# A line heard while Valor's reply was still being written or said is written once that reply is over, the
# whole of it in the call so far: written beside it, the reply after it said the same again four times,
# each straight after the first ended (call session 4ebe21f0d523, 2026-12-10 12:43-12:53 UTC).
UNDER = (
    " They said it while you were still speaking: your reply is the last Valor line above, and a line heard "
    "under your voice is often a sound misheard. If your reply already answers it, or it is only a sound, an "
    "acknowledgement, your name, or words that make no sense here, write nothing at all; otherwise answer "
    "only what is new in it, saying nothing of your reply again."
)
# A cut reply goes on: 0.4 s of sound cut a 16 s answer, the transcriber gave no turn, and nothing said
# the rest; 12 s later Tom: "Hello? You just cut yourself off." (call session 4ebe21f0d523, 2026-12-10
# 12:47:23 UTC). Once they have been quiet `RESUME_S`, or their turn was empty or only a backchannel.
NOW_RESUME = (
    "{name} cut you off with a sound and has said nothing new since: your line above, marked cut off. Carry "
    "on from where you stopped, in one or two short sentences, without saying again what you said. What you "
    "had not said yet: {rest}"
)
GO_ON = re.compile(
    r"(?:\W*(?:go on|carry on|continue|keep going|go ahead|sorry|yeah|ok(?:ay)?|mm-?hmm|uh-?huh|please))+\W*",
    re.IGNORECASE,
)
# What a reply says aloud: replies of 16-33 s, and a 26 s recommendation to a bare "Okay." (call session
# 4ebe21f0d523, 2026-12-10). Past this many sentences the rest is kept for the next turn (`UNSAID`), unless
# the line asked for more (`MORE`); a read-back or goodbye said as it is is never cut.
SPOKEN_MOST = 3
MORE = re.compile(
    r"\b(?:more|go on|carry on|explain|elaborate|deeper|catch me up|details?|walk me through|in depth|in full)\b",
    re.IGNORECASE,
)
UNSAID = "You stopped your last reply short; you had more to say: {text}\nSay it only when asked for more."
NOW_UNCAUGHT = "{name}, the only one here, spoke to you, words you did not catch: say so in a few words."
NOW_TYPED = "answer what {name} typed, the last line above; your reply is posted in the call's chat."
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
    {"name": "open_decisions", "description": "The decisions open for Tom on this project, with their ids.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "settle", "description": "Record a decision the moment it is made: the read-back, who decided "
     "(`by`, as the call names them), and each open decision it settles, as `task id/question id` or the "
     "question's id (none when it settles no open decision).", "parameters": {"type": "object", "properties": {
         "ids": {"type": "array", "items": {"type": "string"}}, "readback": {"type": "string"},
         "by": {"type": "array", "items": {"type": "string"}}},
         "required": ["readback"]}},
    {"name": "person", "description": "A person's dossier on this project, by their name or a loose description: "
     "internal or external, and their dated facts (role, organisation, asks, decisions, what is owed and "
     'delivered). With "everyone", the project\'s people, its own team first, with role and organisation.',
     "parameters": {"type": "object", "properties": {"about": {"type": "string"}},
     "required": ["about"]}},
    {"name": "leave", "description": "Leave the call once your reply is said: when someone plainly asks you "
     "to, or everyone has said goodbye after the call has talked. A greeting, or a bye as someone arrives or "
     "before anything was discussed, is no goodbye: it may be your name misheard.",
     "parameters": {"type": "object", "properties": {
         "why": {"type": "string", "enum": ["asked", "wrapped up"]}}, "required": ["why"]}},
]  # fmt: skip
# What a turn does in the world (`settle`, `ask`, `post`, `leave`) waits until it is said (its first
# sound) or, saying nothing, until the mind is done: speech from the person answered before then drops
# the turn and what it held, and it is written again from what they went on to say (the transcriber
# ends some turns in a pause; P-042).
# Said as soon as a turn Valor will answer ends, while the mind writes (Tom, 2026-11-27: "During the
# 7s of “thinking time” can we get a spoken “ok” at least?"), in his voice, made as the call starts;
# taken in turn, so the same one never comes twice running (36 turns of one "ok" otherwise, call
# e83c4ef76ce2, 2026-12-02).
# Picked by what was said (`ack_kind`), each set in turn (call 329141fe28bd, 2026-12-08: a blind
# rotation said "Ok." to two questions, pitch falling to a stop, and "One sec." to a bare "Um."; "One
# sec." and "Let me see." came 8 times, once before a lookup). A question or a challenge gets a thinking
# lead-in that runs on into the answer (`THINKS`); a bare filler, nothing. Of five lead-ins made three
# times each, these two ended no lower than their middle (2026-12-09); a spoken style ("Say thoughtfully:")
# was read aloud in 6 of 10 and ran 3-10 s.
ACKS = ("Ok.", "Got it.", "Right.", "Sure.")
THINKS = ("Hmm, let me think…", "Hmm, so…")
FILLER = re.compile(r"(?:\W*\b(?:u+m+|u+h+|h+m+|m+h*m+|e+r+|e+h+|a+h+)\b)+\W*", re.IGNORECASE)
ASKING = re.compile(
    r"(?:(?:u+m+|u+h+|so|and|oh|well|okay|ok)\W+)*(?:what|why|how|when|where|who|whom|which|whose|but|wait|"
    r"hold on|actually|isn'?t|i thought)\b",
    re.IGNORECASE,
)
# A greeting, a goodbye or a wait gets no clip: "Ok." to hello, "Right." to "Good evening", "Right." and
# "Sure." to both byes, "Hmm, so…" to "hold on" (call 5acb588089e0, 2026-12-09).
GREETING = re.compile(r"\W*(?:hi|hello|hey|hiya|good (?:morning|afternoon|evening)|morning|evening)\b", re.IGNORECASE)
GOODBYE = re.compile(
    r"(?:\W*(?:ok(?:ay)?|alright|all right|right|great|thanks|thank you|cheers)\b)*\W*"
    r"(?:bye|good ?bye|see (?:you|ya)|talk soon|speak soon)\b",
    re.IGNORECASE,
)
WAITS = re.compile(
    r"(?:\W*(?:hold on|hang on|one sec(?:ond)?|just a (?:sec(?:ond)?|moment|minute)|wait)"
    r"(?: a (?:sec(?:ond)?|moment|minute))?)+\W*",
    re.IGNORECASE,
)
# Cut from the start of an answer after a clip, a thinking lead-in too: 8 answers opened with a second
# "Got it" or "Understood" after one was said, though the mind is told not to (`ACKED`); then "That makes
# sense, and…", "That's really helpful context." and, after "Hmm, let me think…", "Got it:" (call
# 5acb588089e0, 2026-12-09).
ACK_LEAD = re.compile(
    r"^(?:ok(?:ay)?|got it|understood|sure|right|alright|all right|noted|(?:that )?makes (?:complete |perfect "
    r"|total |a lot of )?sense|that(?:'s| is) (?:really |very )?helpful(?: context)?|(?:good|great|fair) "
    r"(?:point|question))(?:\s*[,.!;:—–-]+\s*(?:(?:and|so)\s+)?|\s+(?:and|so)\s+)",
    re.IGNORECASE,
)
# Said once in a turn whose answer has still not begun `HOLD_AFTER_S` after its acknowledgement was
# over: four waits of 10-24.5 s after the "ok" in that call, each a model round after a lookup.
HOLDS = ("Still on it.", "Nearly there.", "Bear with me.")
HOLD_AFTER_S = 6.0


def ack_kind(line: str) -> str | None:
    """Which short lines fit what was said: `thinks` for a question or a
    challenge; none for a bare filler, a greeting, a goodbye or a wait;
    else `acks`."""
    line = line.strip()
    if (
        FILLER.fullmatch(line) or WAITS.fullmatch(line) or GOODBYE.match(line)
        or (GREETING.match(line) and len(line.split()) <= 4)
    ):  # fmt: skip
        return None
    return "thinks" if line.endswith("?") or ASKING.match(line) else "acks"


ACKED = (
    " A short acknowledgement (such as “Ok.” or “Still on it.”) may already have been said aloud for you: "
    "do not say one again; answer it."
)
# Asked once more when the mind wrote nothing after the acknowledgement was said: "One sec." and
# then silence on Tom naming Valor to someone else (call 601475057f23, 2026-11-30 04:40 UTC).
AFTER_ACK = (
    "You have said “{ack}” aloud, so the room is waiting on you, and you wrote nothing. Say one short "
    "line now, with no acknowledgement or holding line again: your answer; or, if it was not said to you, "
    "that you thought you were asked and will leave it to them."
)
# It waits this long after anyone last spoke, and is not said if anyone spoke since: said 1.6 s after
# the last word it sounded inside a mid-thought pause of 1.4 s the transcriber had ended a turn in
# (the live Meet test, 2026-11-28); step 1 found no such cut-off with Valor's first sound 2.6 s on.
# The longest pause inside Tom's turns in call e83c4ef76ce2 was 1.26 s of 59.
ACK_AFTER_S = 2.0
ACTS = ("settle", "ask", "post", "leave")  # the tools whose effects wait for the turn's first sound
# Asked aloud, the answer is said, never sent to the chat (Tom, 2026-12-11 call session 72084548bbab, 6:34
# into the recording: "I don't want it in the chat. I want you to just tell me because we're talking right
# now"; and 2026-12-10, row 288198: "Don't post them in the chat").
ASKED = "asked: your worker's answer will be given to you to say"
ASKED_TYPED = "asked: the answer will be posted in the chat and given to you"
POSTING = "posting in the chat"
LEAVING = "leaving once your reply is said"
MIND_ROUNDS = 4  # rounds of tool calls in one turn
MIND_OUT_MOST = 2_000  # tokens a turn is taken to write at most, for its estimate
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
    "effort or cost estimate of your own: estimates are Tom's."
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
    "call uses. Then, for each decision someone made in the numbered lines below that is "
    "not in the decided list, one line `Decided: #n: the read-back`, `#n` the line it was said in: a "
    "decision is what a person there said is decided, chose, or said no to, never a suggestion, a question, "
    "Valor's own recommendation or your reading. Answer only `no change` when nothing needs changing.\n\n"
    "Decided in this call (each stays decided, under any name):\n{decided}\n\n"
    "The state now:\n{topics}\n\nThe reading before the call:\n{reading}\n\nThe notes before the call:\n"
    "{prep}\n\nThe call since the last update, each line numbered:\n{so_far}"
)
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
ANSWERED = 'Your worker answered "{question}": {answer}'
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
    "{name} is quiet, and your worker's answer (above) is in: say it now in one or two short spoken "
    "sentences of your own, and nothing else; if the call has already covered it or moved past it, write "
    "nothing."
)
NOW_VIEW = (
    "{name} is quiet, and your worker's view (above) is in: give it now as your recommendation and its reason, "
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
# The old call's front model's (ef5172ac1^:core/call.py): a sentence ends at its mark before a space.
SENTENCE = re.compile(r"[.!?…](?=\s)")


def app(kind: str) -> str:
    """The platform as people name it: "Google Meet" or "Zoom" (`Call.kind`)."""
    return "Google Meet" if kind == "Meet" else kind


def system(project: str, sheet: bool = False, kind: str = "Meet") -> str:
    """The mind's standing instruction: Valor in the call, its tools, and
    the persona's "In a call" and "Live audio" sections and its "How
    product decisions are made" (Valor's own process as the project's ops lead, Tom, 2026-11-13),
    read as the call starts; with a `sheet`, when to use `backlog`. What
    changes from turn to turn (who is here, the meeting now, the call so
    far) is the turn's own (`Call.prompt`)."""
    return INSTRUCTIONS.format(
        app=app(kind),
        name=persona.identity(settings.persona_dir)["name"],
        project=project or "Valor",
        conduct=persona.section(settings.persona_dir, "In a call"),
        audio=persona.section(settings.persona_dir, "Live audio"),
        process=persona.section(settings.persona_dir, "How product decisions are made"),
        backlog=BACKLOG_LINE if sheet else "",
    )


def sentences(text: str) -> tuple[list[str], str]:
    """The whole sentences at the start of `text`, and what is left of it."""
    out = []
    while (m := SENTENCE.search(text)) is not None:
        if said := text[: m.end()].strip():
            out.append(said)
        text = text[m.end() :]
    return out, text


SUMMARY = (
    "This is the recording of a {app} call Valor Engels (an AI coworker) was in, Valor's notes from "
    "before it, and its transcript (heard, said and typed lines, each with its minute). Write the notes on it, "
    "using only what was said:\n"
    "- topic: what the call was about, in two to five words, as its title;\n"
    "- summary: a short paragraph;\n- decisions: each decision made, and by: who made it, by their names as "
    "the transcript gives them, and restates: the number of the decision recorded during the call (below) it "
    "restates, however it is worded or narrowed, else 0;\n"
    "- superseded: the numbers of the recorded decisions that no longer hold because a later one in the call "
    "reversed or corrected them; never one a later decision only adds to, narrows or schedules;\n"
    "- actions: each task from the call: each thing someone said they would do, each task someone gave or "
    "asked Valor for, and each thing Valor said it would do, with its owner (the one to do it) or null;\n"
    "- markdown: the full summary as a Markdown document: who joined, what was discussed, what was settled, "
    "what Valor answered and promised, and what is still open.\n\nValor's notes from before the call:\n{prep}"
    "\n\nDecided and recorded during the call, numbered:\n{recorded}\n\nThe transcript:\n"
)
SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "topic": {"type": "string"},
        "summary": {"type": "string"},
        "decisions": {"type": "array", "items": {"type": "object", "properties": {
            "decision": {"type": "string"}, "by": {"type": "array", "items": {"type": "string"}},
            "restates": {"type": "integer"}},
            "required": ["decision", "restates"]}},
        "superseded": {"type": "array", "items": {"type": "integer"}},
        "actions": {"type": "array", "items": {"type": "object", "properties": {
            "task": {"type": "string"}, "owner": {"type": "string", "nullable": True}}, "required": ["task"]}},
        "markdown": {"type": "string"},
    },
    "required": ["summary", "decisions", "superseded", "actions", "markdown"],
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


HEDGE = 2  # copies of each round of the mind asked at once (`Gemini.think`)
RETRY_S = (1.0, 3.0)  # waits before asking a failed round again


async def first_of(starts: list[Callable[[], Any]]):
    """The items of whichever of `starts` (each making an async iterator)
    yields first; the others are stopped then. One that fails before its
    first item leaves the rest; when all do, the last failure is raised."""
    got: asyncio.Queue = asyncio.Queue()
    over = object()

    async def pump(i, start):
        try:
            async for item in start():
                await got.put((i, item, None))
            await got.put((i, over, None))
        except Exception as exc:  # noqa: BLE001  handed to the reader
            await got.put((i, None, exc))

    runs = [asyncio.create_task(pump(i, start)) for i, start in enumerate(starts)]
    winner, failed = None, 0
    try:
        while True:
            i, item, exc = await got.get()
            if winner is None and exc is not None:
                failed += 1
                if failed == len(runs):
                    raise exc
                continue
            if winner is None:
                winner = i
                for j, run in enumerate(runs):
                    if j != i:
                        run.cancel()
            if i != winner:
                continue
            if exc is not None:
                raise exc
            if item is over:
                return
            yield item
    finally:
        for run in runs:
            run.cancel()
        await asyncio.gather(*runs, return_exceptions=True)


# Names Gemini's voice says wrong (Yudame came out "Udemy", 2026-11-30; Tom: as
# Spanish "ayudame" without the a; "Yoo-dah-may" still said "Udemy" in 4 of 9 in
# Alnilam, cuttlefish's measure, 2026-12-17), respelled in the text it is sent only: the
# model takes no phonemes and refuses a system instruction. The present skill's
# tts.py (yudame/skills) speaks voice notes and videos through the same table.
SAYS = {"yudame": "Yoodah May"}
SAYS_NAMES = re.compile("|".join(map(re.escape, SAYS)), re.IGNORECASE)


class Gemini:
    """Valor's Gemini API (the key `python -m core google-key` copies from
    the vault): a call's ears, mind and voice, and its summary."""

    def __init__(self, key: str):
        from google import genai

        self.client = genai.Client(api_key=key)

    def hear(self):
        """A transcriber session (`settings.call_ears_model`): English, told
        Valor's name and Yudame's (untold, Tom's "Hey, Valor" came back "Hey,
        bye." and the call ended on it, call 6e20beed4f17, 2026-12-09), its
        own end of turn at high end-of-speech sensitivity (the step-1 test,
        2026-11-25: it waits about a second of quiet either way, and cut no
        one off). It streams for ten minutes at most (`Call.listen`)."""
        from google.genai import types

        config = types.LiveConnectConfig(
            response_modalities=["TEXT"],
            input_audio_transcription=types.AudioTranscriptionConfig(
                language_codes=["en-US"],
                custom_vocabulary=[persona.identity(settings.persona_dir)["name"].split()[0], "Yudame"],
            ),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH
                )
            ),
        )
        return self.client.aio.live.connect(model=settings.call_ears_model, config=config)

    async def think(self, instruction: str, contents: list, tools: list[dict], *, words_only: bool = False):
        """One round of the mind (`settings.call_mind_model`), streamed:
        each part as `{"part"}` with its `text` (not a thought) or its
        `call` (name, args), then `{"usage"}`; `words_only`, no tool calls.
        The parts go back into `contents` as they came, thought signatures
        and all. `HEDGE` copies are asked at once and the first to answer is
        taken (`first_of`): one copy's first sentence came in 5.7 s median,
        9.5 s p90, two's in 4.0 and 6.4; through Meet, the delay per reply
        went from 8.1 s median to 7.0, and three copies measured the same as
        two (2026-11-25); each other copy is
        charged its input. A round none of them answers, a 503 or 429 among
        them (four silent turns in one live run, 2026-11-25), is asked again
        after `RETRY_S`."""
        from google.genai import errors, types

        model = settings.call_mind_model
        mode = types.FunctionCallingConfigMode.NONE if words_only else types.FunctionCallingConfigMode.AUTO
        config = types.GenerateContentConfig(
            system_instruction=instruction,
            tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**t) for t in tools])],
            tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode=mode)),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=types.ThinkingConfig(thinking_level="minimal" if "lite" in model else "low"),
        )

        async def stream():
            async for got in await self.client.aio.models.generate_content_stream(
                model=model, contents=contents, config=config
            ):
                yield got

        for wait in (*RETRY_S, None):
            usage, began = None, False
            try:
                async for got in first_of([stream] * HEDGE):
                    usage, began = got.usage_metadata or usage, True
                    content = got.candidates[0].content if got.candidates else None
                    for part in (content.parts if content else None) or []:
                        if part.function_call:
                            yield {
                                "part": part,
                                "call": (part.function_call.name, dict(part.function_call.args or {})),
                            }
                        else:
                            yield {"part": part, "text": "" if part.thought else part.text or ""}
            except errors.APIError as exc:
                if began or wait is None or not (exc.code == 429 or exc.code >= 500) or key_refused(exc):
                    raise
                _log(f"the mind's round failed ({exc.code}); asking again in {wait} s")
                await asyncio.sleep(wait)
                continue
            got = usage.model_dump(mode="json", exclude_none=True) if usage else {}
            asked = {"prompt_token_count": got.get("prompt_token_count", 0),
                     "prompt_tokens_details": got.get("prompt_tokens_details", [])}  # fmt: skip
            for extra in [got, *[asked] * (HEDGE - 1)]:
                yield {"usage": extra}
            return

    async def update(self, prompt: str) -> tuple[str, dict[str, Any]]:
        """The call's state rewritten (`Call._update`) by `settings.call_mind_model`, with its usage.
        Replayed on a call's 24 updates (2026-12-09): a median 4.3 s against the worker's 21.9 s, and no
        suggestion written as a decision."""
        from google.genai import types

        got = await self.client.aio.models.generate_content(
            model=settings.call_mind_model, contents=prompt,
            config=types.GenerateContentConfig(thinking_config=types.ThinkingConfig(thinking_level="low")),
        )  # fmt: skip
        usage = got.usage_metadata.model_dump(mode="json", exclude_none=True) if got.usage_metadata else {}
        return got.text or "", usage

    async def speak(self, text: str):
        """`text` in Valor's voice (`settings.call_voice` on
        `settings.call_voice_model`): 16-bit PCM at `OUT_RATE` as it comes,
        then `{"usage"}`. Only the text sent is respelled (`SAYS`)."""
        from google.genai import types

        config = types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=settings.call_voice)
                )
            ),
        )
        usage = None
        async for got in await self.client.aio.models.generate_content_stream(
            model=settings.call_voice_model,
            contents=SAYS_NAMES.sub(lambda m: SAYS[m.group().lower()], text),
            config=config,
        ):
            usage = got.usage_metadata or usage
            content = got.candidates[0].content if got.candidates else None
            for part in (content.parts if content else None) or []:
                if part.inline_data and part.inline_data.data:
                    yield part.inline_data.data
        yield {"usage": usage.model_dump(mode="json", exclude_none=True) if usage else {}}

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
    snapshot now, each with its task and question ids, and the board's
    canvas as last written (`board.canvas_markdown`)."""
    from core import board

    spec = board.board_spec(project)
    if spec is None:
        return "This project has no decisions open."
    snap = await board.snapshot(conn, spec)
    lines = [f"- {q['task_id']}/{q['question_id']}: {q['question']}" for q in snap["open"]]
    canvas = await board.canvas_markdown(conn, spec)
    out = ["Open for Tom:", *(lines or ["- nothing"])]
    if canvas:
        out += ["", "The decision board as last written:", canvas]
    return "\n".join(out)


# -- the store: a call kept as Yudame Tools keeps a meeting ------------------------


def _escape(text: str) -> str:
    return "".join("\\" + c if c in "\\`*_[]#<>" else c for c in text)


def _clock(seconds: float) -> str:
    total = int(seconds // 1)
    h, m, s = total // 3600, total // 60 % 60, total % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def notes_md(title: str, summary: dict[str, Any]) -> str:
    """notes.md as Yudame Tools' `NoteFormat.markdown` writes it."""
    lines = [f"# {title} - Notes", "", "## Summary", "", summary["summary"], "", "## Decisions", ""]
    lines += [f"- {_escape(d)}" for d in summary["decisions"]] or ["None recorded."]
    lines += ["", "## Action items", ""]
    lines += [
        "- [ ] " + _escape(a["task"]) + (f" ({_escape(a['owner'])})" if a.get("owner") else "")
        for a in summary["actions"]
    ] or ["None recorded."]
    return "\n".join([*lines, ""])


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
    """References in `text` as Markdown links: "PR 12", "PR #12" and
    "pull request 12" to the GitHub `repo`'s pull, "issue 12" to its issue,
    and each of `links`' prefixes and its digits ("ENG-633") to its URL
    plus the digits. A bare "#12" stays as it is ("#1 priority")."""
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
            return f"[{m[0]}]({base}/pull/{m['pn']})"
        if found and m["issue"]:
            return f"[{m[0]}]({base}/issues/{m['in']})"
        i = next(i for i in range(len(order)) if m[f"x{i}"])
        return f"[{m[0]}]({links[order[i]]}{m[f'x{i}n']})"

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
LOST_LINE = "I've lost my hearing connection; leaving, the summary will follow in the thread."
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
RECONNECTS = 2  # failed opens of the transcriber in a row before the call leaves
STATE_S = 2.0
# Once this often, one log line of what the call heard: the page's audio per person, how loud
# against `SPEAKING`, what reached the transcriber and what came back. A call heard no one for
# 52 minutes and its log said nothing of why (call 2154b7225746, 2026-11-30).
HEARING_S = 60.0
# The transcriber streams ten minutes at most: it is reopened by `EARS_S`, at
# a quiet moment (`EARS_QUIET_S`) in the last `EARS_EARLY_S` before it.
EARS_S = 540.0
EARS_EARLY_S = 60.0
EARS_QUIET_S = 1.0
EARS_HANDOVER_S = 2.0  # a transcriber let go hears out what it was hearing this long
# This much unbroken sound from the person Valor answers cuts him off, or,
# before his first sound, drops the turn. At 0.2 s three of four cuts in
# Tom's call (2026-11-06) were 0.22-0.24 s of sound he did not go on from;
# the one he meant ran 0.5 s and on.
BARGE_S = 0.4
RESUME_S = 3.0  # quiet after a cut before Valor goes on: a turn's end comes 1.3-1.4 s after its last word
# A reply's first sound waits for `ACK_AFTER_S` of quiet from everyone but the person it answers (whose
# words drop it), Tom's "hold for the next opportunity to talk" (2026-11-19): it started over Tom and
# over a teammate mid-sentence (call 601475057f23, 2026-11-30). Held this long with no such quiet, the
# moment has passed and it is dropped.
QUIET_WAIT_S = 10.0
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
    # A worker's answer, (question, answer): typed, kept for the turns once the whole post is in the chat
    # (`Call.told`); asked aloud, never posted there, said (`Call.say_next`).
    answer: tuple[str, str] | None = None
    aloud: bool = False


@dataclass
class Reply:
    """One turn's speech: its audio, held until its `meet.say` is
    released, and its words, as they were sent to the voice."""

    id: str
    held: list[bytes] = field(default_factory=list)
    released: bool = False
    dropped: bool = False
    text: str = ""
    seconds: float = 0.0  # of audio received
    started: float | None = None  # on the recording's clock
    generated: bool = False
    ack: bool = False  # one of `ACKS`, `THINKS` or `HOLDS`
    to: str | None = None  # whose words it answers; none for what the chat failed to post
    over: asyncio.Future | None = None
    said: asyncio.Task | None = None


@dataclass
class Turn:
    """One turn of the mind (`Call._turn`): what it answers, the effects
    it holds until it commits, and its reply."""

    id: str
    now: str
    typed: bool  # answers a typed line: posted, never spoken
    answering: str | None  # whose words: their speech before the first sound drops the turn
    after: Turn | None = None  # the turn before, said out before this one speaks
    under: Turn | None = None  # Valor's reply being said as it was heard: written once that is over
    reply: Reply | None = None
    held: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    say: list[tuple[str, str]] = field(default_factory=list)  # worker answers it was told to open with
    committed: bool = False
    dropped: bool = False
    task: asyncio.Task | None = None
    ack: Reply | None = None  # the last short line said for it (`ACKS` or `THINKS`, then `HOLDS`)
    acked: str = ""  # its acknowledgement, as said
    line: str = ""  # what it answers, as heard: its acknowledgement is picked by it (`ack_kind`)
    streamed: bool = False  # the mind has written words, a whole sentence or not
    long: bool = False  # it answers an ask for more: not cut at `SPOKEN_MOST`
    spoken: int = 0  # sentences given the voice
    unsaid: list[str] = field(default_factory=list)  # past `SPOKEN_MOST`, kept for the next turn
    lone: str = ""  # an answer's opening "Got it." after an `ACKS` line, said only if nothing follows
    ok: bool = False  # an acknowledgement due (`_ok`): in a group, said once judged to him or on a tool call
    lines_at: int = 0  # the call's lines its prompt held
    quiet_from: float = 0.0  # when anyone last spoke as it began: the acknowledgement waits from there
    # Seconds from `quiet_from` to its turn end, acknowledgement, mind's first sentence and voice's first audio.
    times: dict[str, float] = field(default_factory=dict)

    def done(self) -> bool:
        """Its reply over, and its mind done or the reply cut off (the rest of
        its round is written unsaid, `Call._cut_off`)."""
        cut = self.reply is not None and self.reply.dropped
        return (self.task is None or self.task.done() or cut) and (
            self.reply is None or self.reply.over is None or self.reply.over.done()
        )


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
        self.judge = judge  # the judgement port, asked whether a group's line is to Valor (`_judged`)
        self.worker, self.worker_ready, self.project = worker, worker_ready, project
        # A call asked for in a chat joins first; its worker's first turn reads up (`_read_up`).
        self.reader = reader if not info.get("starts") else None
        self.reading = self.reader is not None
        # The call's one live state (P-041): what it decided, each the moment it was (`settle`), and the
        # worker's topics (`_update`), read by every turn of the mind (`prompt`).
        self.decided: list[dict[str, Any]] = []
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
        self.instruction = ""  # the mind's (`system`), as the call starts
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
        self.ears = None  # the transcriber's session, while open
        self.ears_at = 0.0
        self.unsent = np.zeros(0, np.float32)  # heard while no transcriber is open, for the next
        self.downs: dict[str, Down] = {}
        self.buffers: dict[str, np.ndarray] = {}
        self.spoke_at: dict[str, float] = {}  # when each person last spoke, for what the transcriber hears
        self.mine = np.zeros(0, np.float32)  # Valor's own speech, for the recording
        self.names: dict[str, str] = {}
        self.first_names: list[str] = []  # who was in the call, for its title
        self.present: set[str] = set()  # who else is in the call now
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
        self.turn: Turn | None = None  # the mind's newest turn
        self.replies: dict[str, Reply] = {}  # each reply whose `meet.say` is not settled
        self.out: Reply | None = None  # the reply whose audio is playing
        self.answering: str | None = None  # whose words the reply playing answers
        self.went_on: str | None = None  # who went on speaking before Valor's first sound, dropping his turn
        self.spoke_to: str | None = None  # whose words Valor's last spoken line answered
        # `ACKS`, `THINKS` and `HOLDS` in Valor's voice (`_voice_acks`), and how many of each were said.
        self.shorts: dict[str, list[tuple[str, bytes]]] = {"acks": [], "thinks": [], "holds": []}
        self.said_short = {"acks": 0, "thinks": 0, "holds": 0}
        # A decision read back in a 1:1, the next topic not yet opened (`NOW_LEAD`): "note" until the person's
        # next line, whose turn is told it may open it (`LEAD_NOTE`), then "quiet". Told on every turn, the
        # mind answered a question and opened the next topic in one reply (the live Meet test, 2026-12-09).
        self.lead: str | None = None
        self.resume: tuple[Reply, str] | None = None  # a reply cut off, and what it had not said (`NOW_RESUME`)
        self.unsaid = ""  # what the last reply had left to say (`UNSAID`)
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
        self.recording: Recording | None = None
        self.staging: Path | None = None
        self.started_at = datetime.now(UTC)
        self.t0 = clock()
        self.tally = self._tally_start()  # what was heard since the last hearing line (`HEARING_S`)

    def now(self) -> float:
        """Seconds into the recording."""
        return self.recording.seconds if self.recording else self.clock() - self.t0

    # -- hearing (the page's socket calls these) --

    def hear(self, who: str, samples: np.ndarray, rate: int) -> None:
        if who == UNSHOWN:
            who = self.answering if self.out is not None else None
        if not who or who == self.me:
            return
        x = self.downs.setdefault(who, Down())(samples, rate)
        self.tally["got"][who] = self.tally["got"].get(who, 0.0) + len(x) / RATE
        buf = np.concatenate([self.buffers.get(who, np.zeros(0, np.float32)), x])
        self.buffers[who] = buf[-int(BACKLOG_S * RATE) :]

    def chat(self, who: str, text: str) -> None:
        # A calendar event's embedded Google Chat names a post by its account, under any device of it: Valor's
        # own came back as another's typed line, and its answer was a turn (the live test, 2026-11-30).
        if who == self.me or not text.strip() or text.strip() in self.posted:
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
        # What is heard while the transcriber reopens goes to the next, so nothing said is lost.
        sending, self.unsent = np.concatenate([self.unsent, frame]), np.zeros(0, np.float32)
        if self.ears is None:
            self.unsent = sending
        else:
            from google.genai import types

            try:
                for i in range(0, len(sending), RATE // 25):  # in 40 ms chunks, as the mix sends
                    await self.ears.send_realtime_input(audio=types.Blob(
                        data=pcm16(sending[i : i + RATE // 25]), mime_type=f"audio/pcm;rate={RATE}"))  # fmt: skip
                self.tally["sent"] += len(sending) / RATE
            except Exception:  # noqa: BLE001  a dropped session is `listen`'s to reopen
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
                "lost": 0.0, "words": 0, "starts": 0, "ends": 0}  # fmt: skip

    def _hearing(self) -> str:
        """What the call heard since the last time this was said: each
        person's seconds of audio from the page, the loudest and the seconds
        at `SPEAKING` or above; who here sent none; the seconds sent to the
        transcriber, the sends that failed; and the characters, speech starts
        and ends it gave back. Starts the next count."""
        t, self.tally = self.tally, self._tally_start()
        heard = [f"{self.names.get(w, w)} {s:.1f} s (loudest {t['loudest'].get(w, 0.0):.3f}, voiced "
                 f"{t['voiced'].get(w, 0.0):.1f} s)" for w, s in sorted(t["got"].items())]  # fmt: skip
        silent = sorted(self.names.get(w, w) for w in self.present - set(t["got"]))
        return (
            f"heard in the last {self.clock() - t['at']:.0f} s: from the page "
            + (", ".join(heard) or "no one's audio")
            + (f"; no audio from {', '.join(silent)}" if silent and heard else "")
            + f"; sent to the transcriber {t['sent']:.1f} s, {t['failed']} sends failed ({t['lost']:.1f} s lost)"
            + f"; back from it {t['words']} characters, {t['starts']} speech starts, {t['ends']} ends"
        )

    async def _speakers(self, loud: dict[str, float], seconds: float) -> None:
        """Who is speaking: each person's speech in the turn being heard,
        and the person Valor answers speaking over him (`BARGE_S`), which
        cuts him off once he is speaking and drops the turn before; then
        what the chat failed to post, said once he is quiet."""
        voiced = {w: v for w, v in loud.items() if v >= SPEAKING}
        t = self.turn
        # A reply answering no one (what the chat failed to post) stops for anyone.
        over = self.out is not None and (
            self.answering in voiced if self.answering is not None else bool(voiced)
        )
        early = t is not None and not t.committed and not t.dropped and t.answering in voiced
        self.barge = self.barge + seconds if over or early else 0.0
        if self.barge >= BARGE_S:
            self.barge = 0.0
            if over:
                await self._cut_off(self.out)
            else:
                self._drop(t, "they went on")
                self.went_on = t.answering
        for who, v in voiced.items():
            self.energy[who] = self.energy.get(who, 0.0) + v * seconds
            self.voiced_at[who] = self.now()
        if voiced:
            self.last_voice = self.now()
        await self._say_unposted()

    async def _turn_end(self) -> None:
        """A turn the transcriber heard end: one `call.heard` row, said by
        whoever spoke most in it, and an answer when it is Valor's: all of
        it with one other person here (Tom's "Hello", unanswered,
        2026-11-05); in a group, what names him or follows straight on
        from his answer (the persona's "In a call"; side talk with Sam was
        answered once Sam had left, 2026-11-05). Words it did not catch from
        the only person here are asked for again; a group's turn dropped
        because its person went on is answered when they finish. "Valor,
        leave" from Tom leaves."""
        text, energy, at = self.heard.strip(), self.energy, self.heard_at
        self.heard, self.energy, self.heard_at = "", {}, None
        alone = len(self.present) == 1
        who = max(energy, key=energy.get) if energy else next(iter(self.present)) if alone else None
        name = self.names.get(who, "someone") if who else "someone"
        if self.resume is not None and not text and not self.leaving.is_set():
            self._resume()  # the sound that cut him off was no words
            return
        if not text:
            # Not while Valor speaks: a 0.2 s sound under his answer came back empty, and "didn't catch
            # that" stopped the answer Tom was listening to (call 5acb588089e0, 2026-12-09 05:08:26).
            if alone and energy and not self.leaving.is_set() and self.out is None:
                self._answer(NOW_UNCAUGHT.format(name=name), who)
            return
        # Straight on from his answer to someone, or going on from words whose turn they talked over. The
        # join line said aloud answers no one: "He's back" after it was answered, then Tom's "Hey Valor"
        # too, two replies to one greeting (call 601475057f23, 2026-11-30).
        follows = (bool(self.lines) and "] Valor (spoke" in self.lines[-1] and self.spoke_to is not None) or (
            who == self.went_on
        )
        self.went_on = None
        await self._heard(who or "", name, text, "spoke")
        self.segments.append({"speaker": name, "start": round(at if at is not None else self.now(), 2),
                              "end": round(self.now(), 2), "text": text, "channel": "call"})  # fmt: skip
        if self.leaving.is_set() or who is None:
            return
        if self.resume is not None:
            if FILLER.fullmatch(text) or GO_ON.fullmatch(text):  # "mm-hmm" after the cut: he goes on
                self._resume()
                return
            self.resume = None
        # Under Valor's own voice a bare sound, a backchannel or his name alone asks nothing: "Valor" heard
        # there drew a second copy of a 33 s answer (call session 4ebe21f0d523, 2026-12-10 12:46:28 UTC).
        if self._speaking() is not None and (
            FILLER.fullmatch(text) or GO_ON.fullmatch(text) or not self.named.sub("", text).strip(" \t.,!?")
        ):
            return
        if alone:
            # With one person, every turn is acknowledged once they are quiet, not only one whose mind
            # looks something up: 10 of 36 turns had no sound for a median 6.3 s (call e83c4ef76ce2).
            self._answer(
                NOW_SPOKEN.format(name=name) + (LEAD_NOTE if self.lead == "note" else ""),
                who,
                ack=True,
                line=text,
            )
            self._ok(self.turn)
            self.lead = self.lead and "quiet"
        elif self.named.search(text) or follows:
            # Acknowledged as in a 1:1 once judged said to him (`_judged`), or once the mind looks
            # something up first: his name alone, or following his answer, is not enough ("Sure." then
            # nothing on "Logan, lunch after?", the tests, 2026-11-27; P-049's defect 5).
            self._answer(NOW_GROUP.format(name=name), who, ack=True, line=text)
            if self.judge is not None:
                self._spawn(self._judged(self.turn, f"{name}: {text}", self.lines[-7:-1]))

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
        name = self.names.get(who, "someone")
        await self._heard(who, name, text, "typed")
        if not self.leaving.is_set():
            self._answer(NOW_TYPED.format(name=name), None, typed=True)

    # -- the ears --

    async def listen(self) -> None:
        """The transcriber for the whole call, reopened before its stream's
        ten minutes end (`EARS_S`), the next one open before the last is let
        go, so nothing said meanwhile is lost (an utterance begun as one was
        closed was never heard, the live Meet test, 2026-11-25); the last
        hears out what it was hearing for `EARS_HANDOVER_S`. One that drops
        is opened again, what is said meanwhile kept for it (`_tick`). After
        `RECONNECTS` failed opens in a row (6 of 55 opens timed out on the
        handshake, 2026-11-25), one line in the chat and the call leaves; a
        refused key (`key_refused`) leaves at once, saying so (`_refused`)."""
        failed, current = 0, None  # (the session's context, its receiver)
        try:
            while not self.leaving.is_set():
                opening = self.gemini.hear()
                try:
                    ears = await opening.__aenter__()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001  a refused open is tried again, or the call leaves
                    failed += 1
                    _log(f"call {self.id}: the transcriber failed to open: {exc!r}")
                    if key_refused(exc):
                        self._refused()
                        return
                    if failed >= RECONNECTS:
                        self.posts.put_nowait(Post(None, LOST_LINE, False))
                        self.leave("Valor lost its hearing connection")
                        return
                    await asyncio.sleep(1)
                    continue
                failed = 0
                if current is not None:
                    self._spawn(self._let_go(*current))
                self.ears, self.ears_at = ears, self.clock()
                current = (opening, asyncio.create_task(self._receive(ears)))
                _log(f"call {self.id}: the transcriber is open")
                due = asyncio.create_task(self._ears_due())
                await asyncio.wait({current[1], due}, return_when=asyncio.FIRST_COMPLETED)
                due.cancel()
                if current[1].done():  # it dropped: hear into `unsent` until the next is open
                    self.ears = None
                    exc = None if current[1].cancelled() else current[1].exception()
                    _log(f"call {self.id}: the transcriber dropped: {exc!r}")
                    with contextlib.suppress(Exception):
                        await opening.__aexit__(None, None, None)
                    current = None
        finally:
            self.ears = None
            if current is not None:
                await self._let_go(*current, wait=0.0)

    async def _let_go(self, opening, receiving: asyncio.Task, wait: float | None = None) -> None:
        """A transcriber no longer sent to, closed once it has heard out what
        it was hearing."""
        await asyncio.sleep(EARS_HANDOVER_S if wait is None else wait)
        receiving.cancel()
        await asyncio.gather(receiving, return_exceptions=True)
        with contextlib.suppress(Exception):
            await opening.__aexit__(None, None, None)

    async def _ears_due(self) -> None:
        """Until the transcriber is to be reopened: at a quiet moment in the
        last `EARS_EARLY_S` before `EARS_S`, between turns, or at `EARS_S`."""
        while True:
            await asyncio.sleep(0.2)
            age = self.clock() - self.ears_at
            quiet = self.now() - self.last_voice >= EARS_QUIET_S and not self.heard and self.heard_at is None
            if age >= EARS_S or (age >= EARS_S - EARS_EARLY_S and quiet):
                _log(f"call {self.id}: reopening the transcriber after {age:.0f} s")
                return

    async def _receive(self, ears) -> None:
        from google.genai import types

        while not self.leaving.is_set():
            async for m in ears.receive():
                if m.usage_metadata is not None:
                    usage = m.usage_metadata.model_dump(mode="json", exclude_none=True)
                    await self._meter(settings.call_ears_model, usage)
                sc = m.server_content
                if sc is not None and sc.input_transcription and sc.input_transcription.text:
                    self.heard += sc.input_transcription.text
                    self.tally["words"] += len(sc.input_transcription.text)
                kind = m.voice_activity.voice_activity_type if m.voice_activity else None
                if kind == types.VoiceActivityType.ACTIVITY_START:
                    self.tally["starts"] += 1
                    if self.heard_at is None:
                        self.heard_at = self.now()
                elif kind == types.VoiceActivityType.ACTIVITY_END:
                    self.tally["ends"] += 1
                    await self._turn_end()

    # -- the mind --

    def _answer(
        self, now: str, who: str | None, *, typed: bool = False, ack: bool = False, line: str = ""
    ) -> None:
        """A turn of the mind answering `now`, with an acknowledgement said at
        once when `ack` (`_acknowledge`); a turn before it not yet said is
        dropped, what it held with it: the newer has all it heard. A spoken
        line heard while a reply of Valor's is being said is written once that
        reply is over (`UNDER`), with no acknowledgement: one it covers says
        nothing."""
        if self.turn is not None and not self.turn.committed and not self.turn.dropped:
            self._drop(self.turn, "a newer turn")
        under = None if typed or who is None else self._speaking()
        if under is not None:
            now, ack = now + UNDER, False
        t = Turn(ledger.new_id(), now, typed, who, after=self.turn, under=under, line=line,
                 long=bool(MORE.search(line)))  # fmt: skip
        t.reply = Reply(t.id, to=who)
        t.quiet_from, t.times["turn end"] = self.last_voice, self.now() - self.last_voice
        self.turn = t
        if ack:
            self._acknowledge(t)
        t.task = asyncio.create_task(self._turn(t))
        self.jobs.add(t.task)
        t.task.add_done_callback(self.jobs.discard)

    def _speaking(self) -> Turn | None:
        """The turn whose reply Valor is saying, or still writing once begun:
        the newest committed one not done."""
        t = self.turn
        while t is not None and (t.dropped or not t.committed):
            t = t.after
        return t if t is not None and not t.done() else None

    def _acknowledge(self, t: Turn) -> None:
        """An acknowledgement due for a turn Valor may answer: in a group,
        said (`_ok`) once the line is judged said to him (`_judged`), or once
        the mind calls a tool before writing a word: it has taken the turn as
        his, and its answer is a round away. Fired on his name alone, it said
        "One sec." to Tom being asked about Valor, and then nothing (call
        601475057f23, 2026-11-30 04:40 UTC). The mind is told one may have
        been said."""
        t.ok = True
        t.now += ACKED

    async def _judged(self, t: Turn, line: str, before: list[str]) -> None:
        """`call.addressed` asked of a group's line that names Valor or follows
        his answer, as the mind starts on it: said to him, its acknowledgement
        comes as in a 1:1 (`_ok`), about 2 s after the last sound when the
        answer is back in time (0.48 s median through the port, 2026-12-03).
        Not to him, unsure, or unanswered: nothing from it."""
        from core.judgement_tasks import CALL_ADDRESSED

        try:
            j = await self.judge.judge(CALL_ADDRESSED, {"line": line, "before": "\n".join(before) or "(nothing)"},
                                       task_id=self.id, ref={"turn_id": t.id}, dsn=self.dsn)  # fmt: skip
        except Exception as exc:  # noqa: BLE001  a stopped call or its database: no acknowledgement from it
            _log(f"call {self.id}: turn {t.id} not judged: {exc!r}")
            return
        to = (j.payload.get("picked") or {}).get("to") if j.answered else None
        t.times["judged"] = self.now() - t.quiet_from
        _log(f"call {self.id}: turn {t.id} judged {to} at {t.times['judged']:.1f} s after their last sound")
        if to == "to_valor":
            self._ok(t)

    def _ok(self, t: Turn) -> None:
        """The acknowledgement due for `t`, said as a reply of its own on the
        one voice path (its `meet.say`, the same playback and cut-off) once
        `ACK_AFTER_S` has passed since anyone spoke (`_short`); then, its
        answer still not begun `HOLD_AFTER_S` after it, one of `HOLDS`, with
        no one talking. The turn's first sound waits for one that is playing
        (`_commit`)."""
        if t.ok and not t.reply.text:
            t.ok = False
            self._spawn(self._ack_when_quiet(t))

    async def _ack_when_quiet(self, t: Turn) -> None:
        spoke, kind = t.quiet_from, ack_kind(t.line)
        await asyncio.sleep(max(0.0, spoke + ACK_AFTER_S - self.now()))
        # A thinking lead-in promises words at once: "Hmm, so…" and then 6 s of silence drew Tom in, and his
        # words cut the answer off (call session 4ebe21f0d523, 2026-12-10 12:50:35 UTC). With none yet, "Ok.".
        if kind == "thinks" and not t.streamed:
            kind = "acks"
        if kind is None or not await self._short(t, kind, self.last_voice > spoke):
            return
        t.acked, t.times["acknowledgement"] = t.ack.text, self.now() - spoke
        await t.ack.over
        until = self.now() + HOLD_AFTER_S
        while self.now() < until and not (t.committed or t.dropped or t.task.done()):
            await asyncio.sleep(0.05)
        await self._short(t, "holds", self.now() - self.last_voice < ACK_AFTER_S)

    async def _ack_written(self, t: Turn) -> None:
        """The clip of a turn written after Valor's reply (`UNDER`): `ACK_AFTER_S`
        after that reply ended, once its mind has words, so a line the reply
        covered says nothing and a new question in a group is not met with
        silence while it is written."""
        ended = self.said_at
        while not (t.streamed or t.dropped or t.committed or t.task.done()):
            await asyncio.sleep(0.05)
        await asyncio.sleep(max(0.0, ended + ACK_AFTER_S - self.now()))
        if (kind := ack_kind(t.line)) is not None:
            await self._short(t, kind, self.last_voice > ended)

    async def _short(self, t: Turn, which: str, spoken: bool) -> bool:
        """The next of `which` (`acks`, `thinks` or `holds`) said for `t`, unless someone has `spoken`,
        Valor is speaking, the reply before is not over, the answer's
        first sentence is written (its sound is due: "Yes." needs no "Sure."
        before it), a holding line once any of its words are (it came 0.2 s
        before "Yes, they did.", call session 4ebe21f0d523, 2026-12-10
        12:52:24 UTC), or the mind is done with nothing to say (a round that
        failed: "Still on it." and then nothing, the review's probe)."""
        lines = self.shorts[which]
        if (
            not lines or spoken or t.dropped or t.committed or t.reply.text or self.out is not None
            or t.task.done() or (which == "holds" and t.streamed)
            or (t.after is not None and not t.after.done())
        ):  # fmt: skip
            return False
        text, pcm = lines[self.said_short[which] % len(lines)]
        self.said_short[which] += 1
        t.ack = Reply(ledger.new_id(), text=text, generated=True, ack=True)
        self.replies[t.ack.id], self.answering = t.ack, t.answering
        await self._audio(t.ack, pcm)
        return True

    async def _voice_acks(self) -> None:
        """`ACKS`, `THINKS` and `HOLDS` in Valor's voice, made as the call
        starts, each set at once: a hello in its first seconds is
        acknowledged too."""

        async def one(text: str) -> tuple[str, bytes]:
            pcm = b""
            try:
                async for got in self.gemini.speak(text):
                    if isinstance(got, dict):
                        await self._meter(settings.call_voice_model, got["usage"])
                    else:
                        pcm += got
            except Exception as exc:  # noqa: BLE001  a turn with none is answered without one
                _log(f"call {self.id}: the short line {text!r} was not made: {exc!r}")
            return text, pcm

        sets = (("acks", ACKS), ("thinks", THINKS), ("holds", HOLDS))
        made = await asyncio.gather(*(asyncio.gather(*map(one, texts)) for _, texts in sets))
        for (which, _), lines in zip(sets, made, strict=True):
            self.shorts[which] = [m for m in lines if m[1]]

    def _drop(self, t: Turn, why: str) -> None:
        """A turn not yet said, dropped with what it held; the person's next
        words start another (`_turn_end`)."""
        t.dropped = True
        if t.task is not None:
            t.task.cancel()
        _log(f"call {self.id}: turn {t.id} dropped before its first sound: {why}")

    def prompt(self, t: Turn) -> str:
        """What a turn is given: who is here, the meeting now (`state`),
        the notes kept for it (the newest within a quarter of
        `CALL_SO_FAR`) and an answer asked aloud to open with, the call so
        far in what is left, and what to answer."""
        kept: list[str] = []
        for text in reversed(self.told):
            if sum(len(k) + 3 for k in [*kept, text]) > CALL_SO_FAR // 4:
                break
            kept.insert(0, text)
        t.say, t.lines_at = list(self.say_next), len(self.lines)
        kept += [SAY_ANSWER.format(question=q, answer=a) for q, a in t.say]
        if self.unsaid:
            kept.append(UNSAID.format(text=self.unsaid))
        notes = "Kept for you:\n" + "".join(f"- {k}\n" for k in kept) + "\n" if kept else ""
        here = self._here(sorted(self.names.get(i, "someone") for i in self.present))
        if self.unheard_since is not None:
            here += f"\n{DEAF_NOTE}"
        state = self.state()
        tail = "\n".join(self.lines)
        room = max(0, CALL_SO_FAR - len(notes) - len(state))
        if len(tail) > room:
            tail = tail[len(tail) - room :].partition("\n")[2]
        return TURN.format(here=here, state=state, kept=notes, reading=READING_LINE if self.reading else "",
                           so_far=tail or "(nothing yet)", now=t.now)  # fmt: skip

    async def _turn(self, t: Turn) -> None:
        """One turn: the mind writes it, round by round of its tools, each
        whole sentence said as it comes (`_sentence`); what it does in the
        world is held until it commits (`_commit`). The answer to a typed
        line is posted whole."""
        reply, usage = t.reply, []
        self.replies[reply.id] = reply
        while t.under is not None and not t.under.done():
            await asyncio.sleep(0.05)
        if t.under is not None:
            self._spawn(self._ack_written(t))
        began, prompt = self.clock(), self.prompt(t)
        call_id = await self._open(t.id)
        try:
            if call_id is None:
                return
            contents: list = [{"role": "user", "parts": [{"text": prompt}]}]
            tools = [*TOOLS, *([BACKLOG] if self.sheet else [])]
            written, done = "", set()
            for n in range(MIND_ROUNDS):
                # The last round writes: Flash-Lite called `settle` round after round and said nothing (2026-11-25).
                parts, calls, wrote = await self._write(
                    t, contents, tools, usage, words_only=n == MIND_ROUNDS - 1
                )
                written = f"{written} {wrote}" if written and wrote else written + wrote
                results, held = [], len(t.held)
                for (
                    name,
                    args,
                ) in calls:  # one call twice in a turn is done once (2026-11-25: `settle` 3 times)
                    key = (name, json.dumps(args, sort_keys=True))
                    results.append(
                        "done already: now write your reply"
                        if key in done
                        else await self._tool(t, name, args)
                    )
                    done.add(key)
                # Called in the round whose words began the reply: it has committed, so they are done now.
                # Held for a commit that had passed, a `settle` written with its read-back was never done.
                if t.committed:
                    for name, args in t.held[held:]:
                        await self._do(t, name, args)
                # Words written with only acts called need no round more: each one is a model call, 2-4 s
                # (the live tests, 2026-11-25).
                if not calls or (wrote.strip() and all(name in ACTS for name, _ in calls)) or reply.dropped:
                    break
                # Only `leave`, or in a 1:1 only `settle`, and no words: a goodbye or the read-back is said
                # now, not written a round later (13 s from Tom's "Okay, bye" to Valor's, and three read-backs
                # 4.8-6.1 s, call 5acb588089e0, 2026-12-09; each read-back was said word for word). In a
                # group a decision between others may be settled in silence; a read-back matching no open
                # decision goes back to the mind, which says so.
                acts = {name for name, _ in calls}
                plain = all(r in ("recorded", LEAVING) for r in results) and (
                    acts == {"leave"} or (acts <= {"settle", "leave"} and len(self.present) == 1)
                )
                words = " ".join(a["readback"] if n == "settle" else self._goodbye() for n, a in t.held[held:])
                if plain and words and not wrote.strip() and not t.typed:
                    await self._sentence(t, words, as_is=True)
                    written = words
                    break
                contents += [{"role": "model", "parts": parts}, {"role": "user", "parts": [
                    {"function_response": {"name": n, "response": {"result": r}}}
                    for (n, _), r in zip(calls, results, strict=True)]}]  # fmt: skip
            if not written.strip() and t.ack is not None and not reply.dropped:
                contents += [*([{"role": "model", "parts": parts}] if parts else []),
                             {"role": "user", "parts": [{"text": AFTER_ACK.format(ack=t.acked)}]}]  # fmt: skip
                written = (await self._write(t, contents, tools, usage, words_only=True))[2]
            if t.lone:  # "Got it." and nothing after it: the answer itself
                await self._sentence(t, t.lone, as_is=True)
            _log(
                f"call {self.id}: turn {t.id} written in {self.clock() - began:.1f} s: {written.strip()[:80]!r}"
            )
            await self._commit(t, spoken=False)  # a turn with no words commits as the mind ends
            if written.strip() and not t.typed:
                self.unsaid = " ".join(t.unsaid)
                if t.unsaid:
                    _log(f"call {self.id}: turn {t.id} kept {len(t.unsaid)} sentences past {SPOKEN_MOST} unsaid")
                    # A worker's answer it opened with may be in what was not said: no longer marked said.
                    for q, a in t.say:
                        if (said := SAID.format(question=q, answer=a)) in self.told:
                            self.told[self.told.index(said)] = ANSWERED.format(question=q, answer=a)
            # Posted by the mind's own `post`, its words are not posted again (twice in the live Meet test).
            if t.typed and written.strip() and not [n for n, _ in t.held if n == "post"]:
                self.posts.put_nowait(Post(t.id, written.strip(), True))
            if written.strip():
                self.prepare()  # an exchange: the state is updated (P-041)
            elif t.ack is not None:  # told it had acknowledged, it still wrote nothing
                _log(f"call {self.id}: turn {t.id} said {t.acked!r} and then nothing")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001  a turn that fails says nothing, and the call goes on
            _log(f"call {self.id}: turn {t.id} failed: {''.join(traceback.format_exception(exc)).rstrip()}")
            if key_refused(exc):
                self._refused()
        finally:
            reply.generated = True
            if call_id is not None:
                await self._charge(
                    call_id, settings.call_mind_model, usage, len(self.instruction) + len(prompt)
                )
            if reply.said is None or t.dropped:
                await self._finish(reply, cut=t.dropped)
            elif reply.released and not reply.over.done():
                self._spawn(self._played_out(reply))

    async def _write(
        self, t: Turn, contents: list, tools: list[dict], usage: list, *, words_only: bool
    ) -> tuple[list, list, str]:
        """One round of the mind, each whole sentence said as it comes and
        its last at the round's end: its parts, its tool calls and its words."""
        parts, calls, wrote, left = [], [], "", ""
        async for got in self.gemini.think(self.instruction, contents, tools, words_only=words_only):
            if "usage" in got:
                usage.append(got["usage"])
                continue
            parts.append(got["part"])
            if "call" in got:
                calls.append(got["call"])
                self._ok(t)
                continue
            wrote += got["text"]
            t.streamed = t.streamed or bool(got["text"].strip())
            said, left = sentences(left + got["text"])
            for sentence in said:
                await self._sentence(t, sentence)
        if left.strip():
            await self._sentence(t, left.strip())
        return parts, calls, wrote

    async def _sentence(self, t: Turn, sentence: str, *, as_is: bool = False) -> None:
        """One sentence in Valor's voice: its first sound commits the turn.
        Nothing more is said once it was cut off."""
        if t.typed or t.reply.dropped:
            return
        if not as_is and not t.reply.text and t.acked:  # no second acknowledgement after a clip
            if ACK_LEAD.sub("", sentence + " ").strip() == "":
                t.lone = sentence
                return
            if (trimmed := ACK_LEAD.sub("", sentence)) != sentence:
                sentence = trimmed[:1].upper() + trimmed[1:]
        if not as_is and not t.long and t.spoken >= SPOKEN_MOST:
            t.unsaid.append(sentence)
            return
        t.spoken += 1
        t.lone = ""
        t.times.setdefault("mind's first sentence", self.now() - t.quiet_from)
        t.reply.text = f"{t.reply.text} {sentence}".strip()
        async for got in self.gemini.speak(sentence):
            if isinstance(got, dict):
                await self._meter(settings.call_voice_model, got["usage"])
                continue
            if not t.committed:
                t.times.setdefault("voice's first audio", self.now() - t.quiet_from)
                if not await self._commit(t, spoken=True):
                    return
                t.times["answer's first sound"] = self.now() - t.quiet_from
                # So the wait before the first sound splits into its parts (task 51322df8129b could not).
                _log(f"call {self.id}: turn {t.id} after their last sound: "
                     + ", ".join(f"{k} {v:.1f} s" for k, v in t.times.items()))  # fmt: skip
            await self._audio(t.reply, got)

    async def _quiet(self, t: Turn) -> bool:
        """Until no one but the person `t` answers has spoken for
        `ACK_AFTER_S`; False, the turn dropped, when that has not come in
        `QUIET_WAIT_S` or the turn was dropped meanwhile."""
        began = self.now()
        while (
            self.now() - max((at for w, at in self.voiced_at.items() if w != t.answering), default=-math.inf)
            < ACK_AFTER_S
        ):
            if t.dropped:
                return False
            if self.now() - began >= QUIET_WAIT_S:
                self._drop(t, "the moment passed: others talked on")
                return False
            await asyncio.sleep(0.05)
        return not t.dropped

    async def _commit(self, t: Turn, *, spoken: bool) -> bool:
        """The turn is said, or done with no words: once the turn before it
        is done and nothing of Valor's but a stale acknowledgement is playing
        (one voice, one reply at a time: the turn before was dropped, so a
        "didn't catch that" did not wait and stopped an answer playing, call
        5acb588089e0, 2026-12-09 05:08:26), and, to be said, once the others
        are quiet (`_quiet`, counted from then, so a long reply before it
        never makes its moment pass), what it held is done, a decision first,
        so the state holds it before Valor speaks of it. An answer it opened
        with is given. False when it was dropped meanwhile."""
        if t.committed:
            return True
        while (
            (t.after is not None and not t.after.done())
            or (t.ack is not None and not t.ack.dropped and (t.ack.over is None or not t.ack.over.done()))
            or (self.out is not None and not self.out.ack and self.out is not t.reply)
        ):
            await asyncio.sleep(0.05)
        if spoken and not await self._quiet(t):
            return False
        t.committed, self.answering = True, t.answering
        for name, args in sorted(t.held, key=lambda h: h[0] != "settle"):
            await self._do(t, name, args)
        if spoken and t.say:
            self.say_next = [a for a in self.say_next if a not in t.say]
            self.told += [SAID.format(question=q, answer=a) for q, a in t.say]
        return True

    async def _tool(self, t: Turn, name: str, args: dict[str, Any]) -> str:
        """A tool the mind called: a lookup now; `settle`, `ask`, `post` and
        `leave` acknowledged now and done when the turn commits (`_do`)."""
        _log(f"call {self.id}: turn {t.id} called {name}")
        text = {k: str(args.get(k) or "").strip() for k in ("question", "text", "readback", "about", "why")}
        if name == "ask" and text["question"]:
            key = self._key(text["question"])
            if key in self.asked:  # asked again (the live test, 2026-11-05): one worker turn, one post
                answer = self.asked[key]
                return f"already asked; {f'the answer: {answer}' if answer else 'the answer is coming'}"
            t.held.append((name, {"question": text["question"], "view": args.get("view") is True}))
            result = ASKED_TYPED if t.typed else ASKED
            if not await self.worker_ready():
                result += (
                    "; your worker's copy of the project is still being set up, so say it needs a moment"
                )
            return result
        if name == "post" and text["text"]:
            t.held.append((name, {"text": text["text"]}))
            return POSTING
        if name == "settle" and text["readback"]:
            ids = [str(i).strip() for i in args.get("ids") or [] if str(i).strip()]
            by = [str(n).strip() for n in args.get("by") or [] if str(n).strip()]
            if not by and len(self.present) == 1:  # a 1:1: the one other person decided
                by = [self.names.get(next(iter(self.present)), "someone")]
            settles, unmatched = await self._settles(ids)
            _log(f"call {self.id}: settle ids {ids!r} by {by!r}")
            t.held.append((name, {"readback": text["readback"], "by": by, "settles": settles}))
            if unmatched:
                return (f"recorded the read-back, but no open decision is {', '.join(unmatched)}: say in a "
                        "sentence that it is noted and not yet recorded against an open decision")  # fmt: skip
            return "recorded"
        if name == "leave":
            t.held.append((name, {"why": text["why"]}))
            return LEAVING
        if name == "backlog" and self.sheet:
            self.prepare()  # the call is moving through its queue
            return await self._backlog(text["about"])
        if name == "person" and text["about"]:
            return await self._person(text["about"])
        if name == "open_decisions":
            self.prepare()
            async with await self._connect() as conn:
                found = await decisions(conn, self.project)
            # Settled here, answered only once the call ends: never offered as open again (2026-11-25,
            # a question Tom had settled was raised again from this list).
            settled = {f"- {q['task_id']}/{q['question_id']}:" for d in self.decided for q in d["settles"]}
            return "\n".join(x for x in found.splitlines() if not x.startswith(tuple(settled)))
        return f"not done: {name} needs its arguments"

    async def _do(self, t: Turn, name: str, args: dict[str, Any]) -> None:
        """A held effect, as the turn commits."""
        if name == "ask":
            key = self._key(args["question"])
            if not t.typed:
                self.aloud.add(key)
            if args.get("view"):
                self.views.add(key)
            if key not in self.asked:
                self._ask(args["question"])
        elif name == "post":
            self.posts.put_nowait(Post(t.id, args["text"], True))
        elif name == "settle":
            # Its deciders' lines since Valor last spoke are the ones it settles from: the state's update
            # names none of them again.
            start = next((i + 1 for i in range(t.lines_at - 1, -1, -1) if "] Valor (" in self.lines[i]), 0)
            firsts = {n.split()[0].lower() for n in args["by"] if n.split()}
            self.cited.update(
                n
                for n in range(start + 1, t.lines_at + 1)
                if (who := SPEAKER.match(self.lines[n - 1])) and who[2].split()[0].lower() in firsts
            )
            self._decide(
                t.id, args["readback"], args["by"], args["settles"], f"read back at {_clock(self.now())}"
            )
            self.lead = "note" if len(self.present) == 1 and not t.typed else None
            self.prepare()
        elif name == "leave":
            self._spawn(self._leave_after(t, LEAVES.get(args["why"], "Valor left the call")))

    def _goodbye(self) -> str:
        """Valor's goodbye: to the one other person by their first name, else to everyone."""
        if len(self.present) == 1:
            return f"Goodbye, {self.names.get(next(iter(self.present)), 'everyone').split()[0]}."
        return "Goodbye, everyone."

    def _decide(self, turn: str | None, readback: str, by: list[str], settles: list, said: str) -> None:
        """A decision of the call: in the state at once, a fact of the
        project (`_record`), and its read-back posted."""
        day = self.started_at.astimezone().strftime("%Y-%m-%d")
        decision = {"decision": readback, "by": by, "at": _clock(self.now()), "settles": settles,
                    "source": f"{self.kind} call {self.info['code']} {day}, {said}"}  # fmt: skip
        self.decided.append(decision)
        self._spawn(self._record(decision))
        self.posts.put_nowait(Post(turn, readback, True, settles))

    async def _leave_after(self, t: Turn, reason: str) -> None:
        """Leave once the turn that said goodbye is over, said out: one the
        person cut off is no goodbye they heard (Valor left on Tom's "hold on,
        hold on", call 329141fe28bd, 2026-12-08 03:55 UTC)."""
        while not t.done():
            await asyncio.sleep(0.05)
        if t.reply is not None and t.reply.dropped:
            _log(f"call {self.id}: turn {t.id} was cut off, so Valor stays")
            return
        self.leave(reason)

    async def _quiet_moment(self, still: Callable[[], bool]) -> bool:
        """Until a moment for a turn of Valor's own in a 1:1 (`_lead_when_quiet`, `_view_when_quiet`): he is
        quiet with no turn under way, and no one has spoken for `ACK_AFTER_S` since his last reply ended,
        while `still` holds and the one person is here. False when one of those ends first."""
        while still() and len(self.present) == 1 and not self.leaving.is_set():
            if (
                self.out is None and (self.turn is None or self.turn.done()) and not self.heard
                and self.heard_at is None and self.now() - max(self.last_voice, self.said_at) >= ACK_AFTER_S
            ):  # fmt: skip
                return True
            await asyncio.sleep(0.05)
        return False

    async def _lead_when_quiet(self, reply: Reply) -> None:
        """The next topic opened as a turn of its own (`NOW_LEAD`), once the
        one person here has been quiet after `reply`, said out, with no newer
        turn; it ends the pending lead. A second person ends it too."""
        t = self.turn
        if await self._quiet_moment(lambda: bool(self.lead) and self.turn is t):
            self.lead = None
            self._answer(NOW_LEAD.format(name=self.names.get(reply.to, "someone")), reply.to)
        elif len(self.present) != 1:
            self.lead = None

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
        _log(f"call {self.id}: the worker's answer to {answer[0][:60]!r} is given at a pause")
        now = NOW_VIEW if self._key(answer[0]) in self.views else NOW_ANSWER
        self._answer(now.format(name=self.names.get(who, "someone")), who)

    async def _say_unposted(self) -> None:
        """What the chat failed to post (every post of a call on a
        Mac, 2026-11-18, the recording notice among them), as one turn
        said aloud, once Valor is quiet, so it cuts no answer off."""
        if not self.unposted or self.out is not None or (self.turn is not None and not self.turn.done()):
            return
        now, self.unposted = " ".join(self.unposted), []
        self._answer(now, None)

    # -- speaking --

    async def _audio(self, reply: Reply, data: bytes) -> None:
        """A chunk of Valor's speech: the first requests the reply's
        `meet.say`; each is held until the say is released, and dropped when
        it is refused."""
        if reply.dropped:
            return
        reply.seconds += len(data) / 2 / OUT_RATE
        if reply.said is None:
            reply.over = asyncio.get_running_loop().create_future()
            reply.said = asyncio.create_task(
                self._effect("meet.say", {"turn": reply.id}, f"meet/{reply.id}/say")
            )
            reply.said.add_done_callback(lambda t: self._said(reply, t))
        if reply.released:
            await self._play(data, fresh=False)
        elif data:
            reply.held.append(data)

    def _said(self, reply: Reply, task: asyncio.Task) -> None:
        if task.cancelled() or task.exception() is not None or task.result().kind != "done":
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
            spoken = _cut(reply.text, played / reply.seconds if reply.seconds else 0.0)
        else:
            played, spoken = reply.seconds, " ".join(reply.text.split())
        result = {"spoken_text": spoken, "cut": cut, "played_s": round(played, 2)}
        reply.over.set_result(result)
        self.said_at = self.now()
        # An acknowledgement is no answer of his for what follows to be straight on from: talk to Sam
        # after an "Ok." went to the mind, which spoke its reasoning for 72 s (the live Meet test, 2026-11-28).
        if spoken and not reply.ack:
            self.lines.append(f"[{_clock(self.now())}] Valor (spoke{', cut off' if cut else ''}): {spoken}")
            self.spoke_to = reply.to
            if self.lead and not cut and reply.to is not None:
                self._spawn(self._lead_when_quiet(reply))
        if spoken:
            self.segments.append({"speaker": "Valor Engels", "start": round(reply.started or 0.0, 2),
                                  "end": round(self.now(), 2), "text": spoken, "channel": "mic"})  # fmt: skip

    async def _cut_off(self, reply: Reply) -> None:
        """The person Valor answers spoke over him: he stops, and the rest of
        the turn is not said. Its mind ends the round it is in, unsaid, so a
        `settle` written after the words is still done (`_turn`); the next
        turn waits on none of it (`Turn.done`)."""
        reply.dropped, reply.held = True, []
        await self._finish(reply, cut=True)
        if not reply.ack and reply.to is not None and reply.over is not None and reply.over.done():
            said = len(reply.over.result().get("spoken_text", "").split())
            if rest := " ".join(reply.text.split()[said:]):
                self.resume = (reply, rest)
                self._spawn(self._resume_when_quiet(self.resume))
        t = self.turn
        if t is not None and t.ack is reply and not t.committed and not t.dropped:
            self._drop(t, "they went on over its acknowledgement")
            self.went_on = t.answering

    async def _resume_when_quiet(self, armed: tuple[Reply, str]) -> None:
        """A cut reply resumed once no one has spoken for `RESUME_S` with no
        newer turn; a line heard meanwhile ends it (`_turn_end`)."""
        while self.resume is armed and not self.leaving.is_set():
            if (
                self.out is None and (self.turn is None or self.turn.done())
                and self.now() - self.last_voice >= RESUME_S
            ):  # fmt: skip
                self._resume()
                return
            await asyncio.sleep(0.05)

    def _resume(self) -> None:
        reply, rest = self.resume
        self.resume = None
        _log(f"call {self.id}: resuming reply {reply.id}, cut off")
        self._answer(NOW_RESUME.format(name=self.names.get(reply.to, "someone"), rest=rest), reply.to)

    async def _say(self, payload: dict[str, Any]) -> dict[str, Any]:
        """`meet.say`, released: the reply's held audio plays, and the say
        settles once the reply is over."""
        reply = self.replies.get(payload.get("turn"))
        if reply is None or reply.over is None or reply.over.done():
            raise broker.Failed("stale: the turn was over before it was released")
        if self.out is not None:  # an acknowledgement of a turn since dropped: a reply is waited out (`_commit`)
            self.out.dropped, self.out.held = True, []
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

        model = model or settings.call_mind_model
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
        """The ears' or the voice's usage, as it comes."""
        if (call_id := await self._open(ledger.new_id(), model, 0, 0)) is not None:
            await self._charge(call_id, model, [usage])

    # -- posting --

    async def posts_lane(self) -> None:
        """Each post in the call's chat, then its copy to the thread it was
        asked in, which the thread's bridge sends while the next post goes."""
        while True:
            post = await self.posts.get()
            try:
                await self._send(post)
            finally:
                self.posts.task_done()

    async def _send(self, post: Post) -> None:
        from core import bridge

        turn = post.turn or ledger.new_id()
        done, failed = [], []
        if post.answer and post.aloud:  # said, never posted in the call's chat (`ASKED`); the thread has it
            self.say_next.append(post.answer)
            if len(self.present) == 1:
                self._spawn(self._answer_when_quiet(post.answer))
        for i, part in enumerate(bridge.split_text("meet", post.text) if not post.aloud else []):
            payload = {"text": part, **({"settles": post.settles} if post.settles and i == 0 else {})}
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
        model, usage, began = settings.call_mind_model, [], time.monotonic()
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
            self._decide(None, readback.strip(), [who[2]], [], f"said at {who[1]}")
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
        (`_deaf`) rejoins once, and deaf again leaves."""
        start, alone, down, seen, came, inside = self.clock(), None, None, set(), set(), self.clock()
        rejoined = False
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
            came |= self.present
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
                    first = (p["name"] or "").split()[:1]
                    if first and p["name"] != mine and first[0] not in self.first_names:
                        self.first_names += first
                    async with await self._connect() as conn:
                        await ledger.append(
                            conn, self.id, "call.participant", {"id": p["id"], "name": p["name"]}
                        )
            now = self.clock()
            alone = None if others else alone or now
            if came and alone is not None and now - alone >= EMPTY_S:
                self.leave("everyone else had left")
            elif not came and now - start >= ALONE_S + self.early:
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
    def _here(names: list[str]) -> str:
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
        still answered 120 of 120)."""
        if len(names) == 1:
            return (
                f"Only {names[0]} is here with you: everything they say is to you, so answer it, unless they "
                "are plainly talking to someone else (on another call, or in the room with them): then write "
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
        lane that waits stalls meanwhile (the transcriber's receive loop: no line is
        recorded or spoken), by intent; a database down for longer ends the
        call, as before."""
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
        beside them. None when nothing was heard or the call was stopped;
        `{"error"}` when Gemini failed, and no other model writes one."""
        if self.recording is None:
            return None
        self.recording.close()
        staging, wav = self.staging, self.recording.path
        if self.hard or not self.lines:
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
        segments = sorted(self.segments, key=lambda s: s["start"])
        # Linked in summary.json, which the app rewrites notes.md from; its
        # decisions and actions it escapes, so they stay as they are.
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
        summary = {"summary": linked(notes["summary"], repo, links), "decisions": [d["decision"] for d in decided],
                   "actions": [{k: v for k, v in a.items() if k in ("task", "owner") and v} for a in notes["actions"]]}  # fmt: skip
        files = {
            "meta.json": meta_json(title, self.started_at, datetime.now(UTC), _zone(), segments, self.kind),
            "transcript.json": json.dumps(segments, indent=2, sort_keys=True),
            "transcript.md": transcript_md(title, segments),
            "summary.json": json.dumps(summary),
            "notes.md": notes_md(title, summary),
        }
        doc = re.sub(r"\A\s*# [^\n]*\n?", "", _unescaped(notes["markdown"]))
        files[f"{day} {title}.md"] = (
            f"# {day} {title}\n\n{app(self.kind)} {code}\n\n{linked(doc.strip(), repo, links)}\n"
        )
        for name, text in files.items():
            (staging / name).write_text(text)
        folder = keep(staging, self.store, folder_name(title, self.started_at))
        async with await self._connect() as conn:
            facts = await self._decisions(conn, decided, f"{self.kind} call {code} {day}, {title}")
        return {"path": str(folder / f"{day} {title}.md"), "actions": summary["actions"], "title": title,
                "notes": "\n".join([summary["summary"], *summary["decisions"]]), "decided": facts}  # fmt: skip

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
            for d in todo:
                by = [n.strip() for n in d.get("by") or [] if n.strip()]
                settles = ", ".join(f"{q['task_id']}/{q['question_id']}" for q in d.get("settles") or [])
                claim = d["decision"] + (f" (decided by {', '.join(by)})" if by else "")
                claim += f" (settles {settles})" if settles else ""
                writes.append({"op": "fact", "kind": "decision", "claim": claim, "source": d.get("source") or source,
                               "since": self.started_at.isoformat(), "about": await memory.known(conn, spec, by)})  # fmt: skip
            names = (
                await memory.fact_write(conn, spec, writes, via=f"{self.kind} call, task {self.id}")
                if writes
                else {}
            )
        except (memory.Unavailable, memory.Refused) as exc:
            _log(f"call {self.id}: its decisions are not recorded as facts: {exc}")
            head = f"Decided in the call, not recorded as facts ({exc}); record each with `valor-record fact add --kind decision`:"
            done = [f"- {d['decision']} (fact {d['fact']})" for d in decided if d.get("fact")]
            return [head, *(f"- {d['decision']}" for d in todo), *done]
        for n, d in enumerate(todo, 1):
            d["fact"] = names[str(n)]
        head = (
            "Decided in the call, now facts of the project (kind decision): carry each that changes a backlog "
            "item or an open question to where it lives (its Sheet row, the task waiting on it); an open "
            "question Tom settled is answered as the lines on his read-backs say:"
        )
        return [head, *(f"- {d['decision']} (fact {d['fact']})" for d in decided)]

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
                self.instruction = system(self.project or "", bool(self.sheet), self.kind)
                self._spawn(self._voice_acks())
                lanes += [self._lane(c) for c in (self.listen(), self.mix(), self.watch())]
                await self.leaving.wait()
        except Exception as exc:  # noqa: BLE001  the call ends, saying why
            _log(f"call {self.id}: {''.join(traceback.format_exception(exc)).rstrip()}")
            self.leave(f"Valor's call process failed: {exc!r}")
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
        jobs = [*lanes, *self.jobs]
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        summary = await self.summarise()
        async with await self._connect() as conn:
            if self.decided and not (summary or {}).get(
                "path"
            ):  # no summary: what the call recorded still reports
                summary = {**(summary or {}), "decided": await self._decisions(conn, self.decided, "")}
            await end(conn, self.id, self.reason, late=self.late, unanswered=unanswered, summary=summary)
        return self.reason


def _unescaped(markdown: str) -> str:
    """The document as Markdown: Gemini sent one with its newlines escaped
    inside the JSON string, `\\n` throughout (the live test, 2026-11-05)."""
    return markdown.replace("\\n", "\n") if "\n" not in markdown else markdown


def _zone() -> str:
    """The Mac's time zone's name, as Foundation's `TimeZone.current` gives it."""
    with contextlib.suppress(OSError):
        return os.readlink("/etc/localtime").split("zoneinfo/", 1)[1]
    return "GMT"


def _log(text: str) -> None:
    print(f"{datetime.now(UTC).isoformat(timespec='seconds')} {text}", flush=True)
