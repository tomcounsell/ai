"""The "At Valor's Macs" Sheet (docs/plans/94981094-at-the-office.md,
docs/plans/2cbe0709-laptop-board.md): Tom's to-do list in two tabs, owned
by Valor's own Google account and shared with Tom; his own Claude reads it
to walk him through it.

`MACS`, what needs someone at one of Valor's Macs (Tom, 2026-12-14: read on
the go, it is forgotten by the time he is there; 2026-12-18: "at-valors-macs
because that's actually the distinction"). One row per item, `HEADER`: the
Mac, the step (a command or a System Settings path), its command ready to
copy (the step's first backticked span), why, `to do` or `done`, the day
added and the day done, a link to the thread with the context, and a key.
The watch's rows are keyed `<Mac>:<need>` (`core/health.py` `needs`, each
`<why>: <step>`) and `reconcile` adds and closes them; a row a session adds
(`python -m core todo add`) is keyed `hand:<n>` and closed by `todo done`
or by Tom. Done rows are kept with their day. Columns are read by the
header row's names, so rows written before a column was added carry over.
Each change also rewrites the open list under `MARK` in the weekly restart
event's description (`restart.EVENT`, the slot Tom is at the Macs), the
text above `MARK` kept as it is.

`LAPTOP`, what Tom can settle from his laptop (Tom, 2026-12-18: "I can't
find all the threads to act on unless the list is in one place"): each wait
on him that `record.waits` finds, one row each (`LAPTOP_HEADER`), in plain
words with no bare ids (Tom: "see all the context without listing naked id
numbers"): what is needed, the context, Valor's recommendation, a command
to copy, the project, since when, and a link to where he answers. Every
Mac's watch writes its own (`asks`) to `<settings.asks_dir>/<Mac>.json`
(the synced Valor folder: specs cannot be read over ssh), and the main
Mac's `reconcile_laptop` puts them all on the tab: a row whose ask is gone
(answered anywhere: the question answered, the wake dropped or spent) is
deleted. A post's row goes when its wake does: on a reply to the post or in
its thread, or once a turn spends it; a reply in the chat that does not
reply to it leaves the row until the wake is due (`session.wakes`)."""

import json
import re
from collections.abc import Awaitable, Callable
from datetime import date
from pathlib import Path
from typing import Any

from core import gws, restart
from core.settings import settings

SHEET = "1tBSX_WRBUatqHqEhC7UvxoxqQAoztHzjPNRKk1y_F04"
URL = f"https://docs.google.com/spreadsheets/d/{SHEET}/edit"
MACS, LAPTOP = "At Valor's Macs", "At my laptop"
HEADER = ["Mac", "Step", "Command", "Why", "Status", "Added", "Done", "Context", "Key"]
MAC, STEP, COMMAND, WHY, STATUS, DONE, KEY = map(
    HEADER.index, ("Mac", "Step", "Command", "Why", "Status", "Done", "Key")
)
LAPTOP_HEADER = [
    "Needed",
    "Context",
    "Recommendation",
    "Command",
    "Project",
    "Waiting since",
    "Answer here",
    "Key",
]
SINCE, ASK_KEY = LAPTOP_HEADER.index("Waiting since"), LAPTOP_HEADER.index("Key")
TODO, CLOSED = "to do", "done"
HAND = "hand:"
MARK = "AT VALOR'S MACS (open items on the Sheet, kept current by Valor):"

VALUES = ("sheets", "spreadsheets", "values")
EVENTS = ("calendar", "events")

Google = Callable[[tuple[str, ...], str, dict[str, Any], dict[str, Any] | None], Awaitable[dict]]


async def own(resource: tuple[str, ...], method: str, params: dict, body: dict | None = None) -> dict:
    """gws as Valor's own Google account."""
    from bridges.meet.google import Account

    return await gws.call(settings.gws, resource, method, params, body, Account.own().env)


def split(need: str) -> tuple[str, str]:
    """A health need's why and step: it is written `<why>: <step>`."""
    why, _, step = need.partition(": ")
    return why, step.removeprefix("at the Mac, ")


def _open(r: list[str]) -> bool:
    return r[STATUS].strip().lower() != CLOSED and bool(r[STEP] or r[WHY])


def command(step: str) -> str:
    """The step's command, ready to copy: its first backticked span."""
    m = re.search(r"`([^`]+)`", step)
    return m[1] if m else ""


async def _table(tab: str, header: list[str], google: Google) -> tuple[list[list[str]], bool]:
    """The tab's rows, each in `header`'s order by the tab's own header row,
    and whether that row is `header` already."""
    got = (await google(VALUES, "get", {"spreadsheetId": SHEET, "range": f"'{tab}'!A1:Z"}, None)).get(
        "values"
    )
    if not got:
        return [], False
    names = [str(c) for c in got[0]]
    rows = [[str(c) for c in r] + [""] * (len(names) - len(r)) for r in got[1:]]
    return [[r[names.index(h)] if h in names else "" for h in header] for r in rows], names == header


async def _put(tab: str, header: list[str], rows: list[list[str]], was: int, google: Google) -> None:
    """The tab as `header` and `rows`, blank rows over any of the `was` it
    held beyond them, so a dropped row leaves no cells behind."""
    blank = [[""] * len(header)] * max(0, was - len(rows))
    await google(VALUES, "update", {"spreadsheetId": SHEET, "range": f"'{tab}'!A1", "valueInputOption": "RAW"},
                 {"values": [header, *rows, *blank]})  # fmt: skip


async def read(google: Google = own) -> tuple[list[list[str]], bool]:
    """The Macs tab's rows, in `HEADER`'s order, a row with no command
    taking its step's; and whether the tab is current (its header `HEADER`,
    no command filled here)."""
    rows, current = await _table(MACS, HEADER, google)
    for r in rows:
        current = current and bool(r[COMMAND] or not command(r[STEP]))
        r[COMMAND] = r[COMMAND] or command(r[STEP])
    return rows, current


async def write(rows: list[list[str]], was: int, google: Google = own) -> None:
    await _put(MACS, HEADER, rows, was, google)


def describe(rows: list[list[str]], kept: str) -> str:
    """The event's description: `kept`, then the open rows grouped by Mac."""
    lines = [MARK, URL]
    macs: dict[str, list[list[str]]] = {}
    for r in filter(_open, rows):
        macs.setdefault(r[MAC], []).append(r)
    for mac, items in macs.items():
        lines += ["", f"{mac}:", *(f"- {r[STEP]} ({r[WHY]})" for r in items)]
    if not macs:
        lines += ["", "Nothing open."]
    return (f"{kept.rstrip()}\n\n" if kept.strip() else "") + "\n".join(lines)


async def publish(rows: list[list[str]], google: Google = own) -> None:
    """The open list into the restart event's description, when it differs."""
    ids = {"calendarId": "primary", "eventId": restart.EVENT}
    now = (await google(EVENTS, "get", ids, None)).get("description") or ""
    text = describe(rows, now.split(MARK)[0])
    if text != now:
        await google(EVENTS, "patch", {**ids, "sendUpdates": "none"}, {"description": text})


async def reconcile(needs: dict[str, list[str]], today: date, google: Google = own) -> None:
    """The watch's rows to `needs`, each read Mac's health needs: one open
    row per need, an open row of a passed Mac whose need is gone closed;
    a Mac not passed (not read) keeps its rows. Then `publish`."""
    rows, current = await read(google)
    was, changed = len(rows), not current
    for r in rows:
        mac, _, need = r[KEY].partition(":")
        if _open(r) and mac in needs and need not in needs[mac]:
            r[STATUS], r[DONE], changed = CLOSED, today.isoformat(), True
    held = {r[KEY] for r in rows if _open(r)}
    for mac, items in needs.items():
        for need in items:
            if f"{mac}:{need}" not in held:
                why, step = split(need)
                rows.append([mac, step, command(step), why, TODO, today.isoformat(), "", "", f"{mac}:{need}"])
                changed = True
    if changed:
        await write(rows, was, google)
    await publish(rows, google)


async def add(
    mac: str, step: str, why: str, link: str, today: date, google: Google = own, cmd: str = ""
) -> str:
    """A row a session adds, with the thread that raised it and the command
    to copy (else the step's own); its key."""
    rows, _ = await read(google)
    used = [
        int(r[KEY][len(HAND) :]) for r in rows if r[KEY].startswith(HAND) and r[KEY][len(HAND) :].isdigit()
    ]
    key = f"{HAND}{max(used, default=0) + 1}"
    rows.append([mac, step, cmd or command(step), why, TODO, today.isoformat(), "", link, key])
    await write(rows, len(rows) - 1, google)
    await publish(rows, google)
    return key


async def done(key: str, today: date, google: Google = own) -> bool:
    """The open row of `key` marked done; False when none is open."""
    rows, _ = await read(google)
    found = [r for r in rows if r[KEY] == key and _open(r)]
    for r in found:
        r[STATUS], r[DONE] = CLOSED, today.isoformat()
    if found:
        await write(rows, len(rows), google)
        await publish(rows, google)
    return bool(found)


# -- At my laptop ---------------------------------------------------------------------------

# A bare id in a note or question: a task's or turn's (12 hex) or a Slack
# message's ts. Ids belong in links and commands only.
IDS = re.compile(r"\s*\(?\b(?:(?:task|turn|post|message) )?(?:[0-9a-f]{12}|\d{10}\.\d{6})\b\)?")
# A question's lines that carry Valor's recommendation or stated default.
RECOMMENDS = re.compile(r"(?i)\b(recommend|default|i'll assume|i will assume|i'd go|my pick)\b")
CELL = 2000  # a Context cell's most characters: the rest is in the thread


def toms(chat: str) -> bool:
    """Whether `chat` (`<channel>:<id>`) is Tom's own: the operator chat or
    one of his DMs."""
    channel, _, ident = chat.partition(":")
    if channel == settings.operator_channel and ident == settings.operator_chat:
        return True
    return ident in {
        "telegram": (settings.operator_telegram_id,),
        "slack": settings.operator_slack_ids,
        "imessage": settings.operator_imessage,
        "whatsapp": settings.operator_whatsapp,
    }.get(channel, ())


def _plain(text: str | None) -> str:
    return re.sub(r"[ \t]{2,}", " ", IDS.sub("", text or "")).strip()


def _lines(note: str | None) -> tuple[str, str, str, str]:
    """A wake note as Tom's row: its first line, the rest, and its
    `Recommend:` and `Command:` lines."""
    rest, said = [], {"recommend": "", "command": ""}
    for line in (note or "").splitlines():
        label, _, value = line.partition(":")
        if label.strip().lower() in said and value.strip():
            said[label.strip().lower()] = value.strip().strip("`")
        elif line.strip():
            rest.append(line.strip())
    first = rest.pop(0) if rest else ""
    return first, "\n".join(rest), said["recommend"], said["command"]


def _where(chat: str, room: str | None) -> str:
    """Where Tom answers when there is no link: the chat as he knows it."""
    channel = chat.partition(":")[0].capitalize()
    return f"Tom's DM on {channel}" if toms(chat) else (room or f"a {channel} chat")


def _row(machine: str, project: str, key: str, since, needed: str, context: str, recommend: str, cmd: str,
         where: str | None) -> list[str]:  # fmt: skip
    from core.record import TZ

    return [
        _plain(needed), _plain(context)[:CELL], _plain(recommend) or "In the thread", cmd, project,
        since.astimezone(TZ).strftime("%Y-%m-%d %H:%M"), where or "", f"{machine}:{key}",
    ]  # fmt: skip


def _mentions_tom(note: str | None) -> bool:
    return re.search(r"\bTom\b", note or "") is not None


async def asks(conn) -> list[list[str]]:
    """This Mac's waits on Tom (`record.waits` of each project placed here),
    one `LAPTOP_HEADER` row each, oldest first, each once: a task's open
    question, unless the post relaying it waits on someone else; a post a
    session awaits a reply to in Tom's own chat or whose note names him.
    A question links to its board post when there is one, else to the post
    relaying it, else to its chat; a post to itself."""
    from core import board, notices, record, workspace

    found: dict[str, list[str]] = {}
    for spec in workspace.Spec.here():
        tasks = await record.reach(conn, spec)
        posts: dict[str, str] = {}
        if spec.board:
            posts = await board._posts(conn, spec.board.partition(":")[2])
        for w in await record.waits(conn, spec, tasks, {}):
            if w["kind"] == "question":
                r = w["relayed"]
                if r and not (toms(r["chat"]) or _mentions_tom(r.get("note"))):
                    continue
                ts = posts.get(f"question:{w['question_id']}")
                if ts:
                    where = record.link(spec.board, ts)
                elif r:
                    where = r.get("link") or _where(r["chat"], r["room"])
                else:
                    where = record.link(w["asked_in"]) or _where(w["asked_in"], w["room"])
                first, rest, recommend, cmd = _lines((r or {}).get("note"))
                question = str(w["question"] or "")
                recommend = recommend or " ".join(s for s in question.splitlines() if RECOMMENDS.search(s))
                needed = first or f"Decide: {notices.short(_plain(w['blocks']), 150) or 'a task'}"
                context = "\n\n".join(x for x in (rest, question, f"It holds up: {w['blocks'] or ''}") if x)
                key = f"q:{w['task_id']}:{w.get('question_id')}"
            elif (
                w["kind"] == "post"
                and w["status"] != "gone"
                and (toms(w["chat"]) or _mentions_tom(w["note"]))
            ):
                needed, context, recommend, cmd = _lines(w["note"])
                where = w.get("link") or _where(w["chat"], w["room"])
                key = f"post:{w['chat']}:{w['post']}"
            else:
                continue
            found.setdefault(key, _row(settings.machine, spec.name, key, w["since"], needed, context, recommend,
                                       cmd, where))  # fmt: skip
    return sorted(found.values(), key=lambda r: r[SINCE])


def save(rows: list[list[str]], folder: Path) -> bool:
    """This Mac's asks to `<folder>/<Mac>.json`, when they changed; whether
    it wrote."""
    path = folder / f"{settings.machine}.json"
    try:
        if json.loads(path.read_text()) == rows:
            return False
    except OSError, ValueError:
        pass
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=1))
    return True


def load(folder: Path) -> dict[str, list[list[str]]]:
    """Every Mac's saved asks, by Mac; a file that does not read is left out
    (its Mac's rows stand)."""
    found = {}
    for path in sorted(folder.glob("*.json")):
        try:
            found[path.stem] = [[str(c) for c in r] for r in json.loads(path.read_text())]
        except OSError, ValueError:
            continue
    return found


async def reconcile_laptop(macs: dict[str, list[list[str]]], google: Google = own) -> None:
    """The laptop tab to `macs`, each Mac's asks: a passed Mac's rows are
    its asks now (a gone ask's row deleted, a changed one rewritten); a Mac
    not passed, and a row with no Mac in its key (Tom's own), keep theirs.
    Oldest first; written only when it differs."""
    rows, current = await _table(LAPTOP, LAPTOP_HEADER, google)
    kept = [r for r in rows if r[ASK_KEY].partition(":")[0] not in macs]
    new = sorted(kept + [r for items in macs.values() for r in items], key=lambda r: r[SINCE])
    if new != rows or not current:
        await _put(LAPTOP, LAPTOP_HEADER, new, len(rows), google)
