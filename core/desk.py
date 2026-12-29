"""Tom's Desk (docs/plans/94981094-at-the-office.md,
docs/plans/2cbe0709-laptop-board.md, docs/plans/6aaf3f4b-toms-desk.md):
Tom's decision and action board, a Sheet in two tabs and a canvas tab over
them (made with Gemini in Sheets: one card at a time, his decision written
on the card; `skills/valor/skills/toms-desk`), owned by Valor's own Google
account and shared with Tom.

`MACS`, what needs someone at one of Valor's Macs (Tom, 2026-12-14: read on
the go, it is forgotten by the time he is there; 2026-12-18: "at-valors-macs
because that's actually the distinction"). One row per item, `HEADER`: the
Mac, the step (a command or a System Settings path), its command ready to
copy (the step's first backticked span), why, `to do` or `done`, the day
added and the day done, a link to the thread with the context, and a key.
The watch's rows are keyed `<Mac>:<need>` (`core/health.py` `needs`, each
`<why>: <step>`) and `reconcile` adds and closes them; a row a session adds
(`python -m core desk add`) is keyed `hand:<n>` and closed by `desk done`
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
cleared. A post's row goes when its wake does: on a reply to the post or in
its thread, or once a turn spends it; a reply in the chat that does not
reply to it leaves the row until the wake is due (`session.wakes`).

A laptop row also has a `Hold`, why it is on hold, from the note's `Hold:`
line (an item on hold gets no card, `core/desk_answer.py`), a `Priority`
(1 now, 2 soon, 3 whenever) and a `Decision`, which Tom writes on the card.
The reconcile never writes the Decision column and never moves a live row (a card open in the canvas
writes onto the row it was made on): a row is updated in place by its key,
a new one takes the first blank row, a gone one is blanked. A Decision is
taken only on a row holding the key the last run left there (`PLACED`),
else cleared. It returns the filled Decisions, which the main Mac saves to `DECIDED` in the asks folder;
each Mac then `deliver`s its own: a question's is its answer, a post's goes
to every session waiting in that thread as a `desk` report, and its row's
post waits set before it are no longer asks. One it cannot place (the ask
gone first, or a row Tom added himself) goes to the chat it came from, else
the operator chat's session, so none is lost.

A person's desk (Tom, 2026-12-26: "keep a sheet of items on someone's
'desk' like you do for me"): the same `asks` for anyone else, one Sheet per
person per client (`clients`), its id a `desk` fact about them, owned by
the project's Google account (`account`) and shared with them; only what
was written for them (a `Desk:` line) is on it, and `keep` rewrites each
when it differs. Read-only for them: no canvas, no Decision."""

import json
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from core import gws, restart
from core.settings import settings

SHEET = "1tBSX_WRBUatqHqEhC7UvxoxqQAoztHzjPNRKk1y_F04"
URL = f"https://docs.google.com/spreadsheets/d/{SHEET}/edit"
MACS, LAPTOP = "At Valor's Macs", "At Tom's laptop"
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
    "Priority",
    "Decision",
    "Hold",
]
NEEDED, SINCE, LINK, ASK_KEY, DECISION, HOLD = map(
    LAPTOP_HEADER.index, ("Needed", "Waiting since", "Answer here", "Key", "Decision", "Hold")
)
WRITTEN = "I"  # the last column the reconcile writes on a live row but Hold: never Decision
DECIDED = "desk/decisions.json"  # in the asks folder; a subfolder, so `load` never reads it as a Mac's
PLACED = "desk/rows.json"  # the key the main Mac's last run left at each row number
VIA = "Tom's Desk"
TODO, CLOSED = "to do", "done"
HAND = "hand:"
MARK = "AT VALOR'S MACS (open items on the Sheet, kept current by Valor):"

VALUES = ("sheets", "spreadsheets", "values")
EVENTS = ("calendar", "events")

Google = Callable[[tuple[str, ...], str, dict[str, Any], dict[str, Any] | None], Awaitable[dict]]


async def own(resource: tuple[str, ...], method: str, params: dict, body: dict | None = None) -> dict:
    """gws as Valor's own Google account."""
    return await account(None)(resource, method, params, body)


def account(project: str | None) -> Google:
    """gws as the Google account `project`'s spec names (`Account.of`), else Valor's own."""

    async def call(resource: tuple[str, ...], method: str, params: dict, body: dict | None = None) -> dict:
        from bridges.meet.google import Account

        return await gws.call(settings.gws, resource, method, params, body, Account.of(project).env)

    return call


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


async def _table(
    tab: str, header: list[str], google: Google, sheet: str = SHEET
) -> tuple[list[list[str]], bool]:
    """The tab's rows, each in `header`'s order by the tab's own header row,
    and whether that row is `header` already."""
    got = (await google(VALUES, "get", {"spreadsheetId": sheet, "range": f"'{tab}'!A1:Z"}, None)).get(
        "values"
    )
    if not got:
        return [], False
    names = [str(c) for c in got[0]]
    rows = [[str(c) for c in r] + [""] * (len(names) - len(r)) for r in got[1:]]
    return [[r[names.index(h)] if h in names else "" for h in header] for r in rows], names == header


async def _put(
    tab: str, header: list[str], rows: list[list[str]], was: int, google: Google, sheet: str = SHEET
) -> None:
    """The tab as `header` and `rows`, blank rows over any of the `was` it
    held beyond them, so a dropped row leaves no cells behind."""
    blank = [[""] * len(header)] * max(0, was - len(rows))
    await google(VALUES, "update", {"spreadsheetId": sheet, "range": f"'{tab}'!A1", "valueInputOption": "RAW"},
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


# -- At Tom's laptop ------------------------------------------------------------------------

# A bare id in a note or question: a task's or turn's (12 hex) or a Slack
# message's ts. Ids belong in links and commands only.
IDS = re.compile(r"\s*\(?\b(?:(?:task|turn|post|message) )?(?:[0-9a-f]{12}|\d{10}\.\d{6})\b\)?")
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


def _lines(note: str | None) -> tuple[str, str, str, str, str]:
    """A wake note as Tom's row: its first line, the rest, and its
    `Recommend:`, `Command:` and `Priority:` lines."""
    rest, said = [], {"recommend": "", "command": "", "priority": ""}
    for line in (note or "").splitlines():
        label, _, value = line.partition(":")
        if label.strip().lower() in said and value.strip():
            said[label.strip().lower()] = value.strip().strip("`")
        elif label.strip().lower() in LABELS and value.strip():
            continue
        elif line.strip():
            rest.append(line.strip())
    first = rest.pop(0) if rest else ""
    return first, "\n".join(rest), said["recommend"], said["command"], said["priority"]


# a note's `Desk: <person>`, `Fact: <fact name>` and `Hold: <why>` lines
LABELS = ("desk", "fact", "hold")


def _labelled(text: str | None, label: str) -> list[str]:
    """The values of `text`'s `<label>: <value>` lines."""
    found = []
    for line in (text or "").splitlines():
        name, _, value = line.partition(":")
        if name.strip().lower() == label and value.strip():
            found.append(value.strip().strip("`"))
    return found


def _fold(name: str) -> str:
    return " ".join(str(name).split()).casefold()


def _for(text: str | None, names: set[str]) -> bool:
    """Whether `text` has a `Desk:` line naming one of `names` (folded)."""
    return any(_fold(v) in names for v in _labelled(text, "desk"))


def priority(said: Any) -> str:
    """1 (now), 2 (soon) or 3 (whenever), from the first digit `said` has;
    2 when it has none of them."""
    m = re.search(r"[123]", str(said or ""))
    return m[0] if m else "2"


def _where(chat: str, room: str | None) -> str:
    """Where Tom answers when there is no post's link: the chat's own link,
    else the chat as he knows it, a room by the first phrase of its
    description (a whole description is not a place, Tom's Desk 2026-12-29)."""
    from core import record

    channel = chat.partition(":")[0].capitalize() or "chat"
    if toms(chat):
        return f"Tom's DM on {channel}"
    return record.link(chat) or re.split(r"[:;.(\n]", room or "", maxsplit=1)[0].strip() or "its chat"


def _row(machine: str, project: str, key: str, since, needed: str, context: str, recommend: str, cmd: str,
         where: str | None, rank: str = "2", hold: str = "") -> list[str]:  # fmt: skip
    from core.record import TZ

    return [
        _plain(needed), _plain(context)[:CELL], _plain(recommend), cmd, project,
        since.astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S"), where or "", f"{machine}:{key}", priority(rank),
        "", hold,
    ]  # fmt: skip


def _mentions_tom(note: str | None) -> bool:
    return re.search(r"\bTom\b", note or "") is not None


def _sentence(text: str | None) -> str:
    """The first sentence of `text`'s first line with words on it."""
    line = next((s.strip(" -*#>") for s in (text or "").splitlines() if s.strip(" -*#>")), "")
    return re.split(r"(?<=[.?!])\s", line, maxsplit=1)[0][:200]


# The one call that words an ask as Tom's row (light seat, no tools): the
# text a task or session wrote is rarely a line he can act on.
WORDING = (
    "You turn one item waiting on Tom (the CEO) into a card on his desk. He meets it cold, between items "
    "from other projects, and decides from the card alone. "
    'Reply with JSON only: {"ask": true or false, "needed": "...", "context": "...", "recommendation": "...", '
    '"command": "...", "priority": 1, 2 or 3}. '
    "ask: true only when Tom himself must decide, approve, answer, or do something; false when it waits on "
    "someone else or on an event, says there is no question, is a note the writer keeps for itself, or what "
    "Tom has said since already answers it. "
    "Every field in Tom's terms: never a bare id, number or letter that points at something he cannot see "
    "(a backlog row like P-097, Q1, item 4, option b, a task, turn or ticket number, a timestamp, a file "
    "name); name the thing in words instead, and keep an id only beside its words, e.g. 'the weekly goal "
    "count (P-062)', never alone, not even after it was named once. Nothing the card already shows (the "
    "project, the link, where to answer, how long it has waited, a 'Valor recommends' label). "
    "needed: one line under 120 characters, starting with a verb, saying what Tom must decide or do and what "
    "it unblocks. "
    "context: two or three short sentences, one per line, that bring Tom up to speed without opening "
    "anything: what is being decided and why it matters now, then what happens if he does nothing. When the "
    "item rests on something these sentences cannot carry, name the event that raised it, who, when and "
    "where (e.g. 'raised in the product room on 17 Dec'), so the link on the card brings back the rest. "
    "No markdown. "
    "recommendation: Valor's recommendation or stated default as the text gives it anywhere (a "
    "'Recommend:' line, the question, a later nudge, a 'Default:' or 'default if you leave it open' line, "
    "a 'thumbs-up for X'), in one or two plain sentences, its meaning unchanged; \"\" when the text gives "
    "none. Never write that there is none. command: the exact command Tom is to run, when his part is to "
    'run one; else "". priority: 1 when it blocks work now or has a date within a day, 3 when nothing '
    "waits on it, else 2."
)

Word = Callable[[str], Awaitable[dict[str, Any]]]


def _raised(since: datetime, chat: str, room: str | None) -> str:
    """When and where an item was raised, for the wording call to name."""
    from core.record import TZ

    place = "Tom's DM" if toms(chat) else (room or f"a {chat.partition(':')[0] or 'chat'} chat")
    return f"Raised on {since.astimezone(TZ):%d %b %Y} in {place}."


async def _worded(text: str, word: Word | None, words: dict[str, Any], used: dict[str, Any]) -> dict | None:
    """`text` worded as Tom's row, once per digest (`words`, `used`); None
    when it is not and `word` fails or is not given."""
    said = used.get(digest(text)) or words.get(digest(text))
    if said is None and word is not None:
        try:
            said = parse(await word(text))
        except Exception:  # noqa: BLE001 - unworded, the row still shows
            said = None
    if said is not None:
        used[digest(text)] = said
    return said


def parse(said: str) -> dict[str, Any]:
    """The wording call's JSON reply; ValueError when it is not one."""
    start = min((i for i in (said.find("{"), said.find("[")) if i >= 0), default=-1)
    got = json.loads(said[start : max(said.rfind("}"), said.rfind("]")) + 1]) if start >= 0 else None
    got = got[0] if isinstance(got, list) and got else got
    if not isinstance(got, dict) or "ask" not in got:
        raise ValueError(f"not a row: {said[:200]!r}")
    said = {k: got.get(k) or "" for k in ("needed", "context", "recommendation", "command")}
    return said | {"ask": bool(got["ask"]), "priority": priority(got.get("priority"))}


def digest(text: str) -> str:
    import hashlib

    # The prompt is in it: a changed prompt words each ask again.
    return hashlib.sha256((WORDING + text).encode()).hexdigest()[:24]


# Where someone answers a row with no link, unless their desk's `ANSWER` fact (its claim the text) says.
REPLY = "Reply to Valor in our chat"
ANSWER = "desk-answer"


async def asks(
    conn,
    word: Word | None = None,
    words: dict[str, Any] | None = None,
    used: dict[str, Any] | None = None,
    person: str | None = None,
    specs: list | None = None,
    reply: str = REPLY,
) -> list[list[str]]:
    """This Mac's waits on Tom (`record.waits` of each project placed here),
    one `LAPTOP_HEADER` row each, oldest first, each once: a task's open
    question, unless the post relaying it waits on someone else; a sent post
    a session awaits a reply to in Tom's own chat or whose note names him.
    A post wait shows while its wake is pending: the nightly review
    (`routines/review`) closes a settled one and hands on an ended
    session's; posts in one thread are one row,
    the latest. Each is worded by `word` (`WORDING`: a card that stands
    alone, Tom's Desk 2026-12-29), with when and where it was raised, kept
    in `words` by its text's digest so it is worded once (each one used
    this time also in `used`), and left out when that says it asks Tom
    nothing; a note's own `Command:` is kept as written. When `word` fails,
    a note a session wrote as his row (a `Recommend:` line and context) is
    the row; any other is its first sentence. A question
    links to its board post, else the post relaying it, else the first post
    its session sent after it was asked, else its chat; a post to itself.
    A post wait set before a decision on its row was delivered (`deliver`)
    is no longer an ask.

    Held questions are rows too: each live `question` fact about Tom in
    the project (`_dossier`), keyed `fact:<project>:<fact>`, worded the
    same way and kept whatever the wording says, until it is
    superseded or a decision on it is delivered; a wait whose note has a
    `Fact: <fact name>` line stands for it instead. With memory off or
    unreachable there are none, and the waits' rows stand.

    `person` (a name; None is Tom) makes it that person's desk, of `specs`
    (default this Mac's): a post wait whose note has a `Desk: <name>`
    line naming them (their name or an alias), and a `question` fact about
    them whose claim has one, each its own lines unworded (`_lines`), its
    Answer here the post's link or the fact's http source, else `reply`
    (how they answer Valor: `desks`):
    opted in, since they read it, so no note or private fact written
    before reaches them."""
    from core import board, record, workspace

    words, used = words or {}, {} if used is None else used
    found: dict[str, list[str]] = {}
    decided = await _decided(conn)
    held: list[tuple[Any, dict[str, Any], set[str]]] = []  # each spec's facts about them, and their names
    cited: set[str] = set()  # the facts a wait stands for
    for spec in workspace.Spec.here() if specs is None else specs:
        dossier = await _dossier(conn, spec, person)
        names = {_fold(person)} if person else set()
        if dossier is not None:
            names |= {_fold(n) for n in (dossier["name"], *dossier["aliases"])}
            held.append((spec, dossier, names))
        tasks = await record.reach(conn, spec)
        posts: dict[str, str] = {}
        if spec.board:
            posts = await board._posts(conn, spec.board.partition(":")[2])
        for w in await record.waits(conn, spec, tasks, {}):
            cited |= set(_labelled(w.get("note"), "fact")) | set(
                _labelled((w.get("relayed") or {}).get("note"), "fact")
            )
            if person is not None:
                if w["kind"] != "post" or w["status"] != "sent" or not _for(w["note"], names):
                    continue
                first, rest, recommend, cmd, rank = _lines(w["note"])
                key = post_key(w)
                found[key] = _row(settings.machine, spec.name, key, w["since"], first, rest, recommend, cmd,
                                  w.get("link") or reply, rank)  # fmt: skip
                continue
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
                    where = w["link"] or _where(w["asked_in"], w["room"])
                note, question = (r or {}).get("note") or "", str(w["question"] or "")
                context = "\n\n".join(x for x in (question, f"It holds up: {w['blocks'] or ''}") if x)
                key = f"q:{w['task_id']}:{w.get('question_id')}"
            elif (
                w["kind"] == "post"
                and w["status"] == "sent"
                and (toms(w["chat"]) or _mentions_tom(w["note"]))
            ):
                note, question, context = w["note"] or "", "", ""
                where = w.get("link") or _where(w["chat"], w["room"])
                key = post_key(w)
                if w["since"] <= decided.get(f"{settings.machine}:{key}", w["since"] - timedelta(1)):
                    continue
            else:
                continue
            if key in found and not key.startswith("post:"):
                continue
            first, rest, recommend, cmd, rank = _lines(note)
            said_text = (r or {}).get("text") if w["kind"] == "question" else w.get("text")
            posted = f"What was posted to Tom:\n{said_text}" if said_text else ""
            since = ((r or {}) if w["kind"] == "question" else w).get("tom_since") or []
            if since:
                posted += "\n\nWhat Tom has said there since:\n" + "\n---\n".join(since)
            # A task's question in his own chat is his to answer: worded as one (review, 2026-12-18).
            stopped = (
                "This task is stopped until Tom answers this question; it is an ask."
                if w["kind"] == "question" and toms(w["asked_in"])
                else ""
            )
            chat = (r["chat"] if r else w["asked_in"]) if w["kind"] == "question" else w["chat"]
            raised = _raised(w["since"], chat, ((r or w) if w["kind"] == "question" else w).get("room"))
            text = "\n\n".join(
                x for x in (f"Project: {spec.name}", raised, stopped, note, posted, context) if x
            )
            said = await _worded(text, word, words, used)
            # A task's question in Tom's own chat waits on him until it is answered; a note a session
            # wrote as his row (a `Recommend:` line and context) is his by its writer's word.
            mine = (w["kind"] == "question" and toms(w["asked_in"])) or bool(recommend and rest)
            if said is not None and not said["ask"] and not mine:
                continue
            context = "\n\n".join(x for x in (rest, context) if x) if note else context
            if said is not None:
                # Each field the call wrote; the raw text only where it wrote none. A note's own
                # command is kept as written; its recommendation the call words, as Approve passes it on.
                first = said["needed"] or _sentence(question or note)
                recommend, cmd = said["recommendation"] or recommend, cmd or said["command"]
                context = said["context"] or context
                rank = rank or said.get("priority") or ""
            elif not (recommend and rest):
                first = _sentence(question or note)
            found[key] = _row(
                settings.machine,
                spec.name,
                key,
                w["since"],
                first,
                context,
                recommend,
                cmd,
                where,
                rank,
                "; ".join(_labelled(f"{note}\n{question}", "hold")),
            )
    seen: set[str] = set()
    for spec, dossier, names in held:
        for f in dossier["facts"]:
            name = f["fact"]
            if _fold(f["kind"]) != "question" or name in cited or name in seen:
                continue
            if person is not None and not _for(f["claim"], names):
                continue
            key = f"fact:{spec.name}:{name}"
            if f"{settings.machine}:{key}" in decided:
                continue
            seen.add(name)
            first, rest, recommend, cmd, rank = _lines(f["claim"])
            when = _day(f["since"])
            if person is None:
                # Held for Tom: his until it is superseded, whatever the call says of it.
                room = spec.rooms.get(spec.product_room or "")
                text = "\n\n".join((f"Project: {spec.name}", _raised(when, spec.product_room or "", room),
                                     "A question held for Tom; it waits on his answer.", f["claim"]))  # fmt: skip
                said = await _worded(text, word, words, used)
                if said is not None:
                    first, rest = said["needed"] or first, said["context"] or rest
                    recommend, cmd = said["recommendation"] or recommend, cmd or said["command"]
                    rank = rank or said.get("priority") or ""
            source = str(f.get("source") or "")
            if source.startswith("http"):
                where = source
            elif person is not None:
                where = reply
            else:
                where = _where(spec.product_room or "", spec.rooms.get(spec.product_room or ""))
            found[key] = _row(settings.machine, spec.name, key, when, first, rest, recommend, cmd,
                              where, rank, "; ".join(_labelled(f["claim"], "hold")))  # fmt: skip
    return sorted(found.values(), key=lambda r: r[SINCE])


async def _dossier(conn, spec, person: str | None) -> dict[str, Any] | None:
    """`person`'s dossier in `spec`'s project (Tom's for None), by exact
    name or alias; None when they have none there or memory is off or
    unreachable."""
    from core import memory, persona

    if not memory.on():
        return None
    who = person or persona.identity(settings.persona_dir)["operator"]
    got = await _recall(memory.people(conn, spec, who))
    if got is None:
        return None
    return next(
        (d for d in got["people"] if _fold(who) in {_fold(n) for n in (d["name"], *d["aliases"])}), None
    )


async def _recall(read: Awaitable[dict[str, Any]]) -> dict[str, Any] | None:
    """A memory read's answer; None when the store cannot be reached, or
    has no tables yet (nothing was ever written to it: a new Mac's)."""
    from psycopg.errors import UndefinedTable

    from core import memory

    try:
        return await read
    except memory.Unavailable, UndefinedTable:
        return None


def _day(text: str) -> datetime:
    """A fact's date (`YYYY-MM-DD`, or with `HH:MM UTC`) as a time."""
    return datetime.fromisoformat(str(text).removesuffix(" UTC")).replace(tzinfo=UTC)


def post_key(w: dict[str, Any]) -> str:
    """A post wait's row key: nudges in one thread are one ask, the latest
    standing for it."""
    where = w.get("link") or _where(w["chat"], w["room"])
    thread = re.search(r"thread_ts=([\d.]+)", where or "")
    return f"post:{w['chat']}:{thread[1] if thread else w['post']}"


def _until(since: str | None) -> datetime | None:
    """The last moment a row's Waiting since stands for: the end of its
    second, or of its minute in the format before seconds."""
    from core.record import TZ

    for fmt, span in (
        ("%Y-%m-%d %H:%M:%S", timedelta(seconds=0.999999)),
        ("%Y-%m-%d %H:%M", timedelta(seconds=59.999999)),
    ):
        try:
            return datetime.strptime(str(since), fmt).replace(tzinfo=TZ) + span
        except ValueError:
            continue
    return None


async def _decided(conn) -> dict[str, datetime]:
    """Each row key a decision was delivered on (`deliver`'s `desk`
    reports), with when it last was."""
    got = await (
        await conn.execute(
            "SELECT payload->>'about_key', at FROM events WHERE type = 'child.reported' AND payload @> %s",
            (Jsonb({"kind": "desk"}),),
        )
    ).fetchall()
    found: dict[str, datetime] = {}
    for said, at in got:
        key = str(said).removeprefix("desk:").rpartition(":")[0]
        found[key] = max(at, found.get(key, at))
    return found


def save(rows: list[list[str]], folder: Path, words: dict[str, Any] | None = None) -> bool:
    """This Mac's asks to `<folder>/<Mac>.json`, with the wordings it used,
    when they changed; whether it wrote."""
    path = folder / f"{settings.machine}.json"
    body = {"rows": rows, "words": words or {}}
    try:
        if json.loads(path.read_text()) == body:
            return False
    except OSError, ValueError:
        pass
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body, indent=1))
    return True


def _read(path: Path) -> dict[str, Any]:
    got = json.loads(path.read_text())
    return got if isinstance(got, dict) else {"rows": got, "words": {}}


def words(folder: Path) -> dict[str, Any]:
    """This Mac's saved wordings, by digest."""
    try:
        return dict(_read(folder / f"{settings.machine}.json").get("words") or {})
    except OSError, ValueError:
        return {}


def load(folder: Path) -> dict[str, list[list[str]]]:
    """Every Mac's saved asks, by Mac; a file that does not read is left out
    (its Mac's rows stand)."""
    found = {}
    for path in sorted(folder.glob("*.json")):
        try:
            found[path.stem] = [[str(c) for c in r] for r in _read(path)["rows"]]
        except OSError, ValueError, KeyError, TypeError:
            continue
    return found


def _thread(link: str) -> str:
    """The thread a link opens: its `thread_ts`, else the link itself."""
    m = re.search(r"thread_ts=([\d.]+)", link)
    return m[1] if m else link


async def reconcile_laptop(
    macs: dict[str, list[list[str]]], google: Google = own, placed: dict[str, str] | None = None
) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    """The laptop tab to `macs`, each Mac's asks: a passed Mac's rows are
    its asks now (a gone ask's row blanked, a changed one rewritten in
    place, a new one in the first blank row); a Mac not passed, and a row
    with no Mac in its key (Tom's own), keep theirs, but a row added by
    hand goes once a Mac's row links its thread. No live row moves and
    the Decision column is written only to blank a row, so a card's edit
    lands on its row (the canvas orders the cards). A tab in an older
    layout is rewritten whole, oldest first. Written only where it differs.

    A Decision is bound to its row's key (else Needed) by `placed`, the key
    the last run left at each row number: it is taken only where that key
    is still the row's. One under another key (the row moved or was
    refilled beneath it, as the code before the Decision column did on
    2026-12-18), on a row with neither, or on any row when no run's is known
    (`placed` None) is cleared, never taken; one on a row no run placed
    (Tom's own, typed since) waits a run, until it is. The filled Decisions
    taken, by key, with each row's Needed and Waiting since; and this run's
    keys by row number, the next run's `placed`."""
    macs = {m: [r + [""] * (len(LAPTOP_HEADER) - len(r)) for r in items] for m, items in macs.items()}
    got, current = await _table(LAPTOP, LAPTOP_HEADER, google)
    data = []
    if not current and (await _table(LAPTOP, LAPTOP_HEADER[:HOLD], google))[1]:
        # The layout before Hold: only its header cell is new, so every row stays where it is.
        current = True
        data.append({"range": f"'{LAPTOP}'!K1:K1", "values": [["Hold"]]})
    rows = [list(r) for r in got]
    decided = {}
    for n, r in enumerate(rows, start=2):
        key = r[ASK_KEY] or r[NEEDED]
        if not r[DECISION].strip():
            continue
        if key and placed is not None and placed.get(str(n)) == key:
            decided[key] = {"needed": r[NEEDED], "since": r[SINCE], "decision": r[DECISION].strip()}
        elif placed is None or str(n) in placed or not key:
            r[DECISION] = ""
    wanted = {r[ASK_KEY]: r for items in macs.values() for r in items}
    # A row added by hand goes once a Mac's row answers in the same thread: one ask, one row.
    threads = {_thread(r[LINK]) for r in wanted.values() if r[LINK].startswith("http")}
    if not current:
        kept = [
            r
            for r in rows
            if any(r)
            and r[ASK_KEY].partition(":")[0] not in macs
            and not (r[ASK_KEY].startswith(HAND) and _thread(r[LINK]) in threads)
        ]
        new = sorted([*kept, *wanted.values()], key=lambda r: r[SINCE])
        await _put(LAPTOP, LAPTOP_HEADER, new, len(got), google)
        return decided, _placed(new)
    new = [list(r) for r in rows]
    for r in new:
        if r[ASK_KEY] in wanted:
            now = wanted.pop(r[ASK_KEY])
            # A later wait on the card (a nudge): the Decision was for the one before (returned
            # above with its time), not this one. To the minute, as the column was before seconds.
            if r[DECISION] and now[SINCE][:16] != r[SINCE][:16]:
                r[DECISION] = ""
            r[:DECISION], r[HOLD] = now[:DECISION], now[HOLD]
        elif any(r) and (
            r[ASK_KEY].partition(":")[0] in macs
            or r[ASK_KEY].startswith(HAND)
            and _thread(r[LINK]) in threads
            # A row Tom added by hand, decided: returned once, then gone (`deliver` reports it).
            or not r[ASK_KEY].partition(":")[2].startswith(("q:", "post:", "fact:"))
            and (r[ASK_KEY] or r[NEEDED]) in decided
        ):
            r[:] = [""] * len(LAPTOP_HEADER)
    for r in sorted(wanted.values(), key=lambda r: r[SINCE]):
        slot = next((x for x in new if not any(x)), None)
        if slot is None:
            new.append(slot := [""] * len(LAPTOP_HEADER))
        slot[:DECISION], slot[HOLD] = r[:DECISION], r[HOLD]
    for n, (r, was) in enumerate(zip(new, [*got, *[None] * (len(new) - len(got))], strict=True), start=2):
        if r == was:
            continue
        # A row blanked, or filled by another ask, writes its Decision cell too (blank:
        # a gone ask's Decision never stands under the next one's key); a live row never.
        whole = (
            was is None
            or not any(r)
            or not any(was)
            or r[ASK_KEY] != was[ASK_KEY]
            or r[DECISION] != was[DECISION]
        )
        last = "K" if whole else WRITTEN
        data.append({"range": f"'{LAPTOP}'!A{n}:{last}{n}", "values": [r if whole else r[:DECISION]]})
        if not whole and r[HOLD] != was[HOLD]:
            data.append({"range": f"'{LAPTOP}'!K{n}:K{n}", "values": [[r[HOLD]]]})
    if data:
        await google(VALUES, "batchUpdate", {"spreadsheetId": SHEET},
                     {"valueInputOption": "RAW", "data": data})  # fmt: skip
    return decided, _placed(new)


def _placed(rows: list[list[str]]) -> dict[str, str]:
    """Each row's key (else Needed) by its row number on the tab."""
    return {str(n): r[ASK_KEY] or r[NEEDED] for n, r in enumerate(rows, start=2) if r[ASK_KEY] or r[NEEDED]}


def save_placed(placed: dict[str, str], folder: Path) -> None:
    path = folder / PLACED
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(placed, indent=1))


def read_placed(folder: Path) -> dict[str, str] | None:
    """The keys the last run left on the tab, by row number; None when no run's is known."""
    try:
        got = json.loads((folder / PLACED).read_text())
    except OSError, ValueError:
        return None
    return got if isinstance(got, dict) else None


def save_decided(decided: dict[str, dict[str, str]], folder: Path, live: set[str] | None = None) -> None:
    """The filled Decisions, for every Mac to `deliver` its own; one saved
    before whose row is still an ask (`live`) stays until another replaces
    it, so a Decision taken off a card by a later wait still reaches a Mac
    that has not read it yet."""
    if live is not None:
        decided = {k: v for k, v in read_decided(folder).items() if k in live} | decided
    path = folder / DECIDED
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(decided, indent=1))


def read_decided(folder: Path) -> dict[str, dict[str, str]]:
    try:
        got = json.loads((folder / DECIDED).read_text())
    except OSError, ValueError:
        return {}
    return got if isinstance(got, dict) else {}


UNPLACED = (
    "Its ask was gone before it reached it (answered elsewhere, or the wait ended), so act on it or tell Tom."
)


async def deliver(conn, decided: dict[str, dict[str, str]], macs: set[str], mine: bool) -> None:
    """This Mac's Decisions to what waits on them, each once: a question
    row's is its task's answer (by Tom, via Tom's Desk); a post row's is a
    `desk` report to each session with a post wait in that thread (`asks`
    then drops them); a held question's (`fact:`) is a `desk` report to its
    project's product room session, else the operator chat's (`asks` then
    drops it). One with nothing left to take it, and on the main
    Mac (`mine`) a row of no Mac in `macs`, is a `desk` report to its chat's
    session, else the operator chat's (`notices.request` makes each report once)."""
    from core import intake, notices, session

    waits: dict[str, list[tuple[str, datetime]]] | None = None
    for full, d in decided.items():
        text = str(d.get("decision") or "").strip()
        mac, _, key = full.partition(":")
        if not text or (mac != settings.machine and (mac in macs or not mine)):
            continue
        # Once per wait: the words and the wait they answer, by its set time (a later wait in
        # the thread is another, even worded the same; the same file read again is not).
        wait = f"{d.get('needed') or ''}\n{d.get('since') or ''}"
        about = f"desk:{full}:{digest(wait + chr(10) + text)}"
        said = f'On "{d.get("needed") or full}", Tom decided: {text}'
        hearer = None
        if mac == settings.machine and key.startswith("q:"):
            _, task_id, qid = key.split(":", 2)
            try:
                await session.answer(conn, task_id, text, by="tom", via=VIA, question_id=qid)
                continue
            except LookupError:
                if await _answered(conn, task_id, qid, text):
                    continue
            hearer = await notices.hears(conn, task_id, "question")
        elif mac == settings.machine and key.startswith("fact:"):
            # A held question: to the session that keeps the project's backlog, which supersedes the fact.
            room = _product_room(key.split(":", 2)[1])
            channel, _, chat_id = (room or "").partition(":")
            hearer = (
                room and await intake.chat_session(conn, channel, chat_id)
            ) or await intake.operator_session(conn)
            if hearer is not None:
                await notices.request(conn, hearer, kind="desk", about_key=about, text=said, session=hearer)
            continue
        elif mac == settings.machine and key.startswith("post:"):
            waits = await _post_waits(conn) if waits is None else waits
            # The waits the card stood for when Tom wrote on it: none set after its time.
            cut = _until(d.get("since"))
            takers = sorted({s for s, at in waits.get(key, ()) if cut is None or at <= cut})
            for s in takers:
                await notices.request(conn, s, kind="desk", about_key=about, text=said, session=s)
            # Taken, now or by an earlier run reading the same file (a gone row's Decision is
            # saved the run it is blanked, its time maybe written again): never reported as gone.
            last = (await _decided(conn)).get(full)
            if takers or (last is not None and (cut is None or last >= cut - timedelta(minutes=1))):
                continue
            channel, _, chat_id = key.removeprefix("post:").rpartition(":")[0].partition(":")
            hearer = await intake.chat_session(conn, channel, chat_id)
        hearer = hearer or await intake.operator_session(conn)
        if hearer is not None:
            await notices.request(conn, hearer, kind="desk", about_key=about, text=f"{said}\n{UNPLACED}",
                                  session=hearer)  # fmt: skip


def _product_room(project: str) -> str | None:
    from core import workspace

    try:
        return workspace.Spec.load(project).product_room
    except workspace.Refused:
        return None


async def _answered(conn, task_id: str, question_id: str, text: str) -> bool:
    """Whether this Decision answered that question already."""
    got = await (
        await conn.execute(
            "SELECT 1 FROM events WHERE task_id = %s AND type = 'question.answered' AND payload @> %s LIMIT 1",
            (task_id, Jsonb({"question_id": question_id, "text": text, "provenance": {"via": VIA}})),
        )
    ).fetchone()
    return got is not None


async def _post_waits(conn) -> dict[str, list[tuple[str, datetime]]]:
    """Each post row key of this Mac's waits, each session waiting and when
    its wait was set: the waits its card stands for (`asks`), not one a
    decision already took."""
    from core import record, workspace

    found: dict[str, list[tuple[str, datetime]]] = {}
    decided = await _decided(conn)
    for spec in workspace.Spec.here():
        for w in await record.waits(conn, spec, await record.reach(conn, spec), {}):
            key = post_key(w) if w["kind"] == "post" else ""
            if key and w["since"] > decided.get(f"{settings.machine}:{key}", w["since"] - timedelta(1)):
                found.setdefault(key, []).append((w["session"], w["since"]))
    return found


# -- A person's desk ------------------------------------------------------------------------

PERSON_TAB = "Desk"
PERSON_HEADER = ["Needed", "Context", "Recommendation", "Priority", "Waiting since", "Answer here"]
SHOWN = [LAPTOP_HEADER.index(h) for h in PERSON_HEADER]


def clients(specs: list) -> list[list]:
    """`specs` grouped by client (a spec with none is its own): a desk
    covers one group, so it never holds another client's rows."""
    found: dict[str, list] = {}
    for s in specs:
        found.setdefault(f"client:{s.client}" if s.client else f"project:{s.name}", []).append(s)
    return list(found.values())


async def desks(conn, specs: list) -> list[tuple[str, str, list, str]]:
    """Each person's desk among `specs`: their name, its Sheet (a live
    `desk` fact about them, its claim the Sheet's id), the client's specs
    it covers, and how they answer (the latest live `ANSWER` fact about
    them in those specs, else `REPLY`); none with memory off or
    unreachable."""
    from core import memory

    if not memory.on():
        return []
    found: dict[tuple[int, str], tuple[str, str, list]] = {}
    said: dict[tuple[int, str], tuple[str, str]] = {}  # each desk's latest route: its day, its text
    for n, group in enumerate(clients(specs)):
        for spec in group:
            got = await _recall(memory.facts_read(conn, spec, {"kind": "desk"}))
            routes = await _recall(memory.facts_read(conn, spec, {"kind": ANSWER}))
            if got is None or routes is None:
                return []
            for f in got["facts"]:
                for who in f["about"]:
                    found.setdefault((n, _fold(who)), (who, f["claim"].strip(), group))
            for f in routes["facts"]:
                for who in f["about"]:
                    if str(f["since"]) >= said.get((n, _fold(who)), ("", ""))[0]:
                        said[(n, _fold(who))] = (str(f["since"]), f["claim"].strip())
    return [(*d, said.get(k, ("", REPLY))[1]) for k, d in found.items()]


WIDTHS = (260, 420, 300, 95, 95, 220)  # px, `PERSON_HEADER`'s columns: wide enough to read, wrapped


async def write_desk(sheet: str, rows: list[list[str]], google: Google) -> bool:
    """A desk's tab to `rows` (`asks`' rows), shown as `PERSON_HEADER`,
    most urgent first then oldest, each waiting since its day (the time is
    Tom's zone, not theirs); written only when it differs, then formatted
    to read: `WIDTHS`, wrapped and top-aligned, a bold grey frozen header,
    each row as tall as its text. Whether it wrote."""
    shown = [
        [*r[:4], r[4][:10], r[5]]
        for r in sorted(([r[i] for i in SHOWN] for r in rows), key=lambda r: (r[3], r[4]))
    ]
    got, current = await _table(PERSON_TAB, PERSON_HEADER, google, sheet)
    if current and [r for r in got if any(r)] == shown:
        return False
    await _put(PERSON_TAB, PERSON_HEADER, shown, len(got), google, sheet)
    tabs = await google(
        ("sheets", "spreadsheets"), "get", {"spreadsheetId": sheet, "fields": "sheets.properties"}, None
    )
    tab = next(t["properties"]["sheetId"] for t in tabs["sheets"] if t["properties"]["title"] == PERSON_TAB)
    cols = {"sheetId": tab, "startColumnIndex": 0, "endColumnIndex": len(PERSON_HEADER)}
    await google(("sheets", "spreadsheets"), "batchUpdate", {"spreadsheetId": sheet}, {"requests": [
        *({"updateDimensionProperties": {
            "range": {"sheetId": tab, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
            "properties": {"pixelSize": w}, "fields": "pixelSize"}} for i, w in enumerate(WIDTHS)),
        {"repeatCell": {"range": cols, "cell": {"userEnteredFormat": {"wrapStrategy": "WRAP", "verticalAlignment": "TOP"}},
                        "fields": "userEnteredFormat(wrapStrategy,verticalAlignment)"}},
        {"repeatCell": {"range": {**cols, "startRowIndex": 0, "endRowIndex": 1}, "cell": {"userEnteredFormat": {
            "textFormat": {"bold": True}, "backgroundColor": {"red": 0.9, "green": 0.9, "blue": 0.9}}},
            "fields": "userEnteredFormat(textFormat.bold,backgroundColor)"}},
        {"updateSheetProperties": {"properties": {"sheetId": tab, "gridProperties": {"frozenRowCount": 1}},
                                   "fields": "gridProperties.frozenRowCount"}},
        {"autoResizeDimensions": {"dimensions": {"sheetId": tab, "dimension": "ROWS", "startIndex": 0,
                                                 "endIndex": 1 + max(len(got), len(shown))}}},
    ]})  # fmt: skip
    return True


async def keep(conn, specs: list | None = None, google: Callable[[str], Google] = account) -> None:
    """Every desk of `specs` (default this Mac's) to what waits on its
    person now, as its client's project's Google account (`google`)."""
    from core import workspace

    for who, sheet, group, reply in await desks(conn, workspace.Spec.here() if specs is None else specs):
        await write_desk(sheet, await asks(conn, person=who, specs=group, reply=reply), google(group[0].name))


def _group(project: str) -> list:
    from core import workspace

    spec = workspace.Spec.load(project)
    return next(
        g for g in clients([spec, *(s for s in workspace.Spec.all() if s.name != spec.name)]) if spec in g
    )


async def _live(conn, group: list, person: str) -> tuple[str, str] | None:
    """`person`'s desk in `group`, by their name or an alias in a dossier
    there: its Sheet and how they answer; None when they have none."""
    names = {_fold(person)}
    for spec in group:
        if (d := await _dossier(conn, spec, person)) is not None:
            names |= {_fold(n) for n in (d["name"], *d["aliases"])}
    return next(((sheet, reply) for who, sheet, _, reply in await desks(conn, group) if _fold(who) in names), None)  # fmt: skip


async def rows(conn, project: str, person: str) -> list[list[str]]:
    """What `person`'s desk shows now, across `project`'s client; writes nothing."""
    group = _group(project)
    live = await _live(conn, group, person)
    return await asks(conn, person=person, specs=group, reply=live[1] if live else REPLY)


async def open_desk(
    conn, project: str, person: str, folder: str, email: str | None, today: date,
    google: Callable[[str], Google] = account, answer: str | None = None,
) -> str:  # fmt: skip
    """`person`'s desk Sheet across `project`'s client: the live one, else
    a new "<Name>'s desk" in `folder` as the project's Google account,
    shared with `email` as a commenter, recorded as a `desk` fact about
    them in each of the client's projects they are in, and filled. Its id.
    `answer` is how they answer Valor (the Answer here of a row with no
    link, `REPLY` unless given): an `ANSWER` fact about them in each of
    those projects, superseding the one there, on a live desk too, which
    the watch's next pass (`keep`) rewrites."""
    from core import memory

    group = _group(project)
    live = await _live(conn, group, person)
    if live is not None and not answer:
        return live[0]
    held = [(s, d) for s in group if (d := await _dossier(conn, s, person)) is not None]
    if not held:
        raise LookupError(f"no dossier for {person!r} in {project}'s client (or memory is off)")
    name, g = held[0][1]["name"], google(project)
    if answer:
        for s, d in held:
            got = await memory.facts_read(conn, s, {"kind": ANSWER})
            old = next((f for f in got["facts"] if d["name"] in f["about"]), None)
            if old is not None and old["claim"].strip() == answer:
                continue
            write = {"op": "fact", "kind": ANSWER, "claim": answer, "about": [d["name"]], "since": today.isoformat(),
                     "source": f"python -m core desk open --answer, {today.isoformat()}"}  # fmt: skip
            if old is not None:
                write.update(op="supersede", old=old["fact"], reason="how they answer their desk changed")
            await memory.fact_write(conn, s, [write], via="python -m core desk open")
    if live is not None:
        return live[0]
    made = await g(("drive", "files"), "create", {"supportsAllDrives": True}, {
        "name": f"{name}'s desk", "mimeType": "application/vnd.google-apps.spreadsheet", "parents": [folder]})  # fmt: skip
    sheet = made["id"]
    await g(("sheets", "spreadsheets"), "batchUpdate", {"spreadsheetId": sheet}, {"requests": [
        {"updateSheetProperties": {"properties": {"sheetId": 0, "title": PERSON_TAB}, "fields": "title"}}]})  # fmt: skip
    if email:
        await g(("drive", "permissions"), "create",
                {"fileId": sheet, "sendNotificationEmail": False, "supportsAllDrives": True},
                {"role": "commenter", "type": "user", "emailAddress": email})  # fmt: skip
    for s, d in held:
        await memory.fact_write(conn, s, [{
            "op": "fact", "kind": "desk", "claim": sheet, "about": [d["name"]], "since": today.isoformat(),
            "source": f"https://docs.google.com/spreadsheets/d/{sheet}/edit"}], via="python -m core desk open")  # fmt: skip
    await write_desk(sheet, await asks(conn, person=name, specs=group, reply=answer or REPLY), g)
    return sheet
