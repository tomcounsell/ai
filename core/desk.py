"""Tom's Desk (docs/plans/94981094-at-the-office.md,
docs/plans/2cbe0709-laptop-board.md, docs/plans/6aaf3f4b-toms-desk.md,
docs/plans/6d424f45-desks-to-the-standard.md):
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

`ITEMS`, what Tom can settle from his laptop (Tom, 2026-12-18: "I can't
find all the threads to act on unless the list is in one place"), in the
desk standard's layout (`docs/desk-standard.md`, Tom 2026-12-29): each wait
on him that `record.waits` finds, one row each, in plain words with no bare
ids (Tom: "see all the context without listing naked id numbers"). Every
Mac's watch writes its own (`asks`, rows of `LAPTOP_HEADER`) to
`<settings.asks_dir>/<Mac>.json` (the synced Valor folder: specs cannot be
read over ssh), and the main Mac's `reconcile_items` puts them all on the
tab as cards (`card`): rated urgent and important (`_rated`), which sets
the label and what the card proposes. A post's ask goes when its wake does:
on a reply to the post or in its thread, or once a turn spends it; a reply
in the chat that does not reply to it leaves it until the wake is due
(`session.wakes`). A note's `Hold:` line makes the row an FYI line, no card.
A card with a command to copy waits on Tom at a computer (`at_computer`,
Tom 2026-12-30: not "repeatedly popping up until I'm ready"): it has no
Slack card, and it and every open Macs row are listed on the `COMPUTER`
tab, which Yudame Tools reads for its menu bar
(`desk_answer.publish_computer`).

Tom answers on the canvas (Answer to Answered where, S to Y) or in his
Slack DM (`core/desk_answer.py`); the reconcile writes only A to R, by Key,
and never blanks, moves or reuses a row. It returns the answers, which the
main Mac saves to `DECIDED` in the asks folder; each Mac then `deliver`s
its own: a question's is its answer, a post's goes to every session waiting
in that thread as a `desk` report, and its row's post waits set before it
are no longer asks. One it cannot place (the ask gone first) goes to the
chat it came from, else the operator chat's session, so none is lost.

A person's desk (Tom, 2026-12-26: "keep a sheet of items on someone's
'desk' like you do for me"): the same `asks` for anyone else, one Sheet per
person per client (`clients`), its id a `desk` fact about them, owned by
the project's Google account (`account`) and shared with them; only what
was written for them (a `Desk:` line) is on it, an Input card unless its
line says (`_typed`). It is on the desk standard as Tom's is (Tom,
2026-12-30: they "act directly on the cards on the canvas"): an Items tab
(`items_tab`) that `keep` reconciles by Key, A to R only, with a canvas
over it, and each answer they give is delivered naming them; on a held
question it is closed in the record (`_close`). Its rows come only from
the record: one typed onto the tab is no Mac's, never rewritten or
delivered.

A client's board: a desk-standard Sheet a client's person answers on its
own canvas (docs/desk-standard.md), its id a `board` fact about them, its
since when its answers start counting. Read and written only as the
project's Google account, on the client's Mac. `pass_on` reads its Items
(never writing them) and gives each answer on a card since then, once, to
the client's product room session as a `desk` report: its keys are the
board's own, so no wait in the ledger stands for a row."""

import hashlib
import json
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from core import gws, restart
from core.settings import settings

log = logging.getLogger("valor.desk")

SHEET = "1tBSX_WRBUatqHqEhC7UvxoxqQAoztHzjPNRKk1y_F04"
URL = f"https://docs.google.com/spreadsheets/d/{SHEET}/edit"
MACS = "At Valor's Macs"
HEADER = ["Mac", "Step", "Command", "Why", "Status", "Added", "Done", "Context", "Key"]
MAC, STEP, COMMAND, WHY, STATUS, DONE, KEY = map(
    HEADER.index, ("Mac", "Step", "Command", "Why", "Status", "Done", "Key")
)
LAPTOP_HEADER = [  # an ask's row, as each Mac saves it; the layout of the old laptop tab, then the card's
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
    "Type",
    "Title",
    "Options",
    "Then",
    "Urgent",
    "Important",
]
SINCE, ASK_KEY = map(LAPTOP_HEADER.index, ("Waiting since", "Key"))
ITEMS = "Items"  # docs/desk-standard.md: Valor writes A to R, the person S to Y, Z to AC are formulas
ITEMS_HEADER = [
    "Key", "Card", "Updated", "Urgent", "Important", "Order", "Type", "Title", "Question", "Context",
    "Options", "Proposed", "Then", "Links", "Project", "Copy", "Asked since", "Closed", "Answer", "Note",
    "Done", "Hand to", "Answered by", "Answered at", "Answered where", "Label", "Section", "Status",
    "Open tasks",
]  # fmt: skip
WRITES = ITEMS_HEADER.index("Answer")  # Valor's columns, A to R
UPDATED, KIND, ASKED = map(ITEMS_HEADER.index, ("Updated", "Type", "Asked since"))
CARDS = ("Approve", "Choose", "Do", "Input")
COMPUTER = "At your computer"  # what waits on Tom at a computer, for Yudame Tools' menu bar to read
COMPUTER_HEADER = ["Key", "Title", "Project", "Where", "Link", "Since"]
RATED = {"1": ("Yes", "Yes"), "2": ("No", "Yes"), "3": ("No", "No")}  # Priority as Urgent, Important
KEPT = 3  # days an answer on a row whose ask is gone is still delivered (to a Mac that missed a run)
DECIDED = "desk/decisions.json"  # in the asks folder; a subfolder, so `load` never reads it as a Mac's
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
    tab: str,
    header: list[str],
    google: Google,
    sheet: str = SHEET,
    last: str = "Z",
    render: str | None = None,
) -> tuple[list[list[str]], bool]:
    """The tab's rows, each in `header`'s order by the tab's own header row,
    and whether that row is `header` already; `render`, the values'
    `valueRenderOption` when not Sheets' formatted default."""
    params = {"spreadsheetId": sheet, "range": f"'{tab}'!A1:{last}"} | (
        {"valueRenderOption": render} if render else {}
    )
    got = (await google(VALUES, "get", params, None)).get("values")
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


# a note's `Desk: <person>`, `Fact: <fact name>`, `Hold: <why>`, `Urgent:`, `Important:`, `File:`
# (`thread`), and on a person's desk `Type:` and `Options:` lines
LABELS = ("desk", "fact", "hold", "urgent", "important", "type", "options", "again", "file", "alternative")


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


def _soon(due: str, today: date) -> bool:
    """Whether `due` (YYYY-MM-DD) is within one working day of `today`, or past."""
    try:
        day = date.fromisoformat(due.strip())
    except ValueError:
        return False
    nxt = today + timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += timedelta(days=1)
    return day <= nxt


def _rated(rank: str, said: dict[str, Any] | None, note: str, today: date) -> tuple[str, str]:
    """Urgent and Important: a note's `Priority:` line, else the wording's
    blocking and important, else No and Yes; urgent too once the wording's
    due date is within a working day (worked out each run, outside the saved
    wording); a note's `Urgent:` and `Important:` lines over all of it."""
    if rank:
        urgent, important = (v == "Yes" for v in RATED[priority(rank)])
    elif said is not None:
        urgent, important = bool(said.get("blocking")), said.get("important") is not False
    else:
        urgent, important = False, True
    urgent = urgent or (said is not None and _soon(str(said.get("due") or ""), today))
    for name in ("urgent", "important"):
        if got := _labelled(note, name):
            yes = got[0].lower().startswith("y")
            urgent, important = (yes, important) if name == "urgent" else (urgent, yes)
    return "Yes" if urgent else "No", "Yes" if important else "No"


def _row(machine: str, project: str, key: str, since, needed: str, context: str, recommend: str, cmd: str,
         where: str | None, rank: str = "", hold: str = "", said: dict[str, Any] | None = None,
         note: str = "", today: date | None = None) -> list[str]:  # fmt: skip
    """An ask's row (`LAPTOP_HEADER`); its Priority from its ratings, for a person's desk."""
    from core.record import TZ

    urgent, important = _rated(rank, said, note, today or datetime.now(TZ).date())
    s = said or {}
    # The card's two buttons (Tom, 2027-01-01: "This cannot be left ambiguous"): the recommendation and
    # the alternative its writer states, the note's own line first, else the wording call's.
    other = next(iter(_labelled(note, "alternative")), "") or s.get("alternative") or ""
    options = _plain(s.get("options"))
    if not options and recommend.strip() and other.strip():
        options = " | ".join(_plain(x).replace("|", "/") for x in (recommend, other))
    where = "\n".join(x for x in (where or "", *(f"{FILE} {f}" for f in _labelled(note, "file")[:1])) if x)
    return [
        _plain(needed), _plain("\n".join(x for x in (again(note), context) if x))[:CELL], _plain(recommend), cmd, project,
        since.astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S"), where, f"{machine}:{key}",
        "1" if urgent == "Yes" else "2" if important == "Yes" else "3", "", hold,
        s.get("type") or "", _plain(s.get("title")), options, _plain(s.get("then")),
        urgent, important,
    ]  # fmt: skip


def again(note: str | None) -> str:
    """A re-ask's first Context line, from its note's `Again: <the gap> | <link to the earlier ask>`:
    an answer that did not cover the work, asked again (Tom, 2026-12-30, 09:21 UTC: "looking forward to
    see if it causes thrashing of questioning"), so every desk shows each re-ask and links the one before."""
    got = _labelled(note, "again")
    if not got:
        return ""
    gap, _, link = got[0].partition("|")
    return f"Asked again: {gap.strip()}" + (f" (earlier: {link.strip()})" if link.strip() else "")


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
    "from other projects, and decides from the card alone, with one tap. "
    'Reply with JSON only: {"ask": true or false, "type": "Approve", "Choose", "Do" or "Input", "title": '
    '"...", "needed": "...", "context": "...", "recommendation": "...", "alternative": "...", "options": "...", "then": "...", '
    '"command": "...", "blocking": true or false, "due": "YYYY-MM-DD" or "", "important": true or false}. '
    "ask: true only when Tom himself must decide, approve, answer, or do something; false when it waits on "
    "someone else or on an event, says there is no question, is a note the writer keeps for itself, or what "
    "Tom has said since already answers it. "
    "Every field in Tom's terms: never a bare id, number or letter that points at something he cannot see "
    "(a backlog row like P-097, Q1, item 4, option b, a task, turn or ticket number, a timestamp, a file "
    "name); name the thing in words instead, and keep an id only beside its words, e.g. 'the weekly goal "
    "count (P-062)', never alone, not even after it was named once. Nothing the card already shows (the "
    "project, the link, where to answer, how long it has waited, a 'Valor recommends' label). "
    "type: Approve when Tom says yes or not yet to one recommended action; Choose when he picks one of two "
    "to four named options; Do when his part is an action he does himself (run a command, sign in, pay); "
    "Input when he must write something only he knows. "
    "title: two to five words naming the item. "
    "needed: one line under 120 characters, starting with a verb, saying what Tom must decide or do and what "
    "it unblocks. "
    "context: two or three short sentences, one per line, that bring Tom up to speed without opening "
    "anything: what is being decided and why it matters now, then what happens if he does nothing. When the "
    "item rests on something these sentences cannot carry, name the event that raised it, who, when and "
    "where (e.g. 'raised in the product room on 17 Dec'), so the link on the card brings back the rest. "
    "No markdown. "
    "recommendation: Valor's recommendation or stated default as the text gives it anywhere (a "
    "'Recommend:' line, the question, a later nudge, a 'Default:' or 'default if you leave it open' line, "
    "a 'thumbs-up for X'), its meaning unchanged, worded as the button Tom taps to take it: a short "
    "imperative, e.g. 'Grant both read grants', never a bare date or number ('Launch on March 3', not "
    "'March 3'); \"\" when the text gives none. Never write that there is none. "
    "alternative: the other answer the text itself states beside the recommendation (an 'Alternative:' "
    "line, or the option the recommendation argues against, e.g. 'Build the guard' beside 'Accept the "
    "risk, no guard'), worded the same way, as the second button; \"\" when the text states none. Never "
    "invent one, and never 'Not yet' or a bare 'No'. "
    "options: for Choose, the buttons, two to four, separated by ' | ', the recommendation word for word "
    'one of them, each worded the same way; else "". '
    "then: one short sentence on what happens once Tom answers. "
    "command: what Tom does at a computer, ready to copy or follow: the exact command when his part is to "
    'run one, else the page to sign in or pay on, or the settings path; "" when a phone will do, since an '
    "item with a command waits for his computer and never reaches his phone. "
    "blocking: true when work or a person is stopped on Tom's answer now. "
    'due: the date it must be settled by, when the text gives one; else "". '
    "important: false only when it is routine, easy to undo and Valor's default would do; true when it "
    "moves a goal or dated commitment, touches a client, money, people, security or data, or is hard to undo."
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
    keys = ("needed", "context", "recommendation", "alternative", "command", "type", "title", "options", "then",
            "due")
    said = {k: str(got.get(k) or "") for k in keys}
    important = got.get("important")
    return said | {
        "ask": bool(got["ask"]),
        "blocking": got.get("blocking") is True,
        "important": important is not False,
    }


def digest(text: str) -> str:
    # The prompt is in it: a changed prompt words each ask again.
    return hashlib.sha256((WORDING + text).encode()).hexdigest()[:24]


# Where someone answers a row with no link, unless their desk's `ANSWER` fact (its claim the text) says:
# on the card (Tom, 2026-12-30: "Answer on this card" is the expectation for every desk).
REPLY = "Answer on this card"
ANSWER = "desk-answer"


async def asks(
    conn,
    word: Word | None = None,
    words: dict[str, Any] | None = None,
    used: dict[str, Any] | None = None,
    person: str | None = None,
    specs: list | None = None,
    reply: str = REPLY,
    today: date | None = None,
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
    (how they answer Valor: `desks`), an Input card unless a `Type:` line
    says (`_typed`), a fact's row there while the fact is live:
    opted in, since they read it, so no note or private fact written
    before reaches them."""
    from core import board, record, workspace

    words, used = words or {}, {} if used is None else used
    found: dict[str, list[str]] = {}
    decided = await _decided(conn)
    held: list[tuple[Any, dict[str, Any], set[str]]] = []  # each spec's facts about them, and their names
    cited: set[str] = set()  # the facts a wait stands for
    specs = workspace.Spec.here() if specs is None else specs
    if person is not None:
        person, theirs = await _person(conn, specs, person)
    for spec in specs:
        dossier = await _dossier(conn, spec, None) if person is None else theirs.get(spec.name)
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
                found[key] = _typed(_row(settings.machine, spec.name, key, w["since"], first, rest, recommend,
                                         cmd, w.get("link") or reply, rank, note=w["note"] or "", today=today),
                                    w["note"])  # fmt: skip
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
                said,
                note,
                today,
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
            # Tom's held question goes once his decision is delivered; a person's while its fact is
            # live, so one they deferred or handed on stays as its answered row.
            if person is None and f"{settings.machine}:{key}" in decided:
                continue
            seen.add(name)
            first, rest, recommend, cmd, rank = _lines(f["claim"])
            when, said = _day(f["since"]), None
            if person is None:
                # Held for Tom: his until it is superseded, whatever the call says of it.
                room = spec.rooms.get(spec.product_room or "")
                text = "\n\n".join((f"Project: {spec.name}", _raised(when, spec.product_room or "", room),
                                     "A question held for Tom; it waits on his answer.", f["claim"]))  # fmt: skip
                said = await _worded(text, word, words, used)
                if said is not None:
                    first, rest = said["needed"] or first, said["context"] or rest
                    recommend, cmd = said["recommendation"] or recommend, cmd or said["command"]
            source = str(f.get("source") or "")
            if source.startswith("http"):
                where = source
            elif person is not None:
                where = reply
            else:
                where = _where(spec.product_room or "", spec.rooms.get(spec.product_room or ""))
            found[key] = _row(settings.machine, spec.name, key, when, first, rest, recommend, cmd,
                              where, rank, "; ".join(_labelled(f["claim"], "hold")), said, f["claim"], today)  # fmt: skip
            if person is not None:
                _typed(found[key], f["claim"])
    return sorted(found.values(), key=lambda r: r[SINCE])


TYPE, OPTIONS = map(LAPTOP_HEADER.index, ("Type", "Options"))


def _typed(row: list[str], text: str | None) -> list[str]:
    """A person's row as its card type: its note's or claim's `Type:` and
    `Options:` lines; else Approve between its recommendation and stated
    alternative, else Input, so they answer in their own words."""
    types = {c.lower(): c for c in CARDS}
    row[OPTIONS] = _plain(" | ".join(_labelled(text, "options"))) or row[OPTIONS]
    plain = "Approve" if row[OPTIONS] else "Input"
    row[TYPE] = next((types[t.lower()] for t in _labelled(text, "type") if t.lower() in types), plain)
    return row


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


async def _person(conn, specs: list, asked: str) -> tuple[str, dict[str, dict[str, Any]]]:
    """Who `asked` names among `specs`' people (one client's): one person
    across them all, by their exact name anywhere, else by an exact alias,
    else by every word asked (`memory.facts._words`) in their name or an
    alias, as `valor-record person` finds them; their name and dossier by
    spec name. A name outranks an alias: one project's "Jo" is the "Jo"
    another project knows as an alias of "Jo Park" (observed 2026-12-29),
    whose dossier there is theirs too. No one (or only filler words
    asked): `asked` itself and none. Several at the first rank that finds
    any: a `LookupError` naming each."""
    from core import memory
    from memory.facts import _words

    if not memory.on():
        return asked, {}
    named: dict[str, dict[str, dict[str, Any]]] = {}  # folded name: spec name: dossier
    alias: dict[str, dict[str, dict[str, Any]]] = {}
    part: dict[str, dict[str, dict[str, Any]]] = {}
    words = _words(asked)
    for spec in specs:
        got = await _recall(memory.people(conn, spec, asked))
        for d in got["people"] if got else []:
            names = (d["name"], *d["aliases"])
            if _fold(asked) == _fold(d["name"]):
                named.setdefault(_fold(d["name"]), {})[spec.name] = d
            elif _fold(asked) in {_fold(n) for n in d["aliases"]}:
                alias.setdefault(_fold(d["name"]), {})[spec.name] = d
            elif words and words <= {w for n in names for w in _words(n)}:
                part.setdefault(_fold(d["name"]), {})[spec.name] = d
    found = named or alias or part
    if not found:
        return asked, {}
    if len(found) > 1:
        who = sorted(next(iter(d.values()))["name"] for d in found.values())
        raise LookupError(f"{asked!r} fits more than one person: {', '.join(who)}; name one")
    name = next(iter(next(iter(found.values())).values()))["name"]
    theirs = {}
    for spec in specs:  # each project's dossier of theirs, though `asked` ranked others above them there
        if (d := await _dossier(conn, spec, name)) is not None:
            theirs[spec.name] = d
    return name, theirs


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


def base(key: str) -> str:
    """An Items Key without its `#n`: the ask a later wait's row stands for."""
    return re.sub(r"#\d+$", "", key)


def _n(key: str) -> int:
    """Which wait of its ask an Items Key is: `<key>` 1, `<key>#2` 2; 0 for none."""
    m = re.search(r"#(\d+)$", key)
    return int(m[1]) if m else 1 if key else 0


def label(urgent: str, important: str) -> str:
    """The Eisenhower quadrant's label (`docs/desk-standard.md`): blank
    Urgent counts as No, blank Important as Yes, as the Label formula does."""
    if urgent == "Yes":
        return "Delegate" if important == "No" else "Do now"
    return "Drop" if important == "No" else "Schedule"


RANKS = {"Do now": 0, "Delegate": 1, "Schedule": 2, "Drop": 3}


def rank(item: dict[str, str]) -> tuple:
    """An Items card's place within its project: label, then Order (a
    number; blank after numbers), then Asked since, oldest first."""
    try:
        order = (0, float(item["Order"]))
    except ValueError:
        order = (1, 0.0)
    return RANKS[label(item["Urgent"], item["Important"])], order, item["Asked since"]


def _buttons(a: dict[str, str], quadrant: str) -> tuple[str, str, str]:
    """An ask's Type, Options and Proposed: an Approve card's recommended
    action is its own button, so the answer says what was approved; a Drop
    card proposes Dismiss. An Approve card with nothing recommended has
    nothing to approve, so it is answered in words (Input)."""
    kind = a["Type"] if a["Type"] in CARDS else "Approve" if a["Recommendation"].strip() else "Do"
    advice = a["Recommendation"].replace("|", "/").strip()
    said = [o.strip() for o in a["Options"].split("|") if o.strip()] if kind != "Input" else []
    if kind == "Choose" and len(said) < 2:
        kind, said = "Approve", []
    if kind == "Approve" and not said and not advice:
        kind = "Input"
    elif kind == "Approve" and not said:
        said = [advice, "Not yet"]
    elif kind == "Do" and not said:
        said = ["Done", "Not yet"]
    if quadrant == "Drop":
        proposed = "Dismiss"
    elif advice in said:
        proposed = advice
    else:
        proposed = said[0] if kind in ("Approve", "Do") else ""
    return kind, " | ".join(said), proposed


def card(r: list[str], today: date) -> list[str]:
    """An ask row (`LAPTOP_HEADER`) as its Items row, A to R. A row from a
    Mac before the ratings is rated from its Priority. A row on hold is an
    FYI line, so it is no card anywhere. An Input card has no button for
    the recommendation, so it is in the Context, word for word."""
    a = dict(zip(LAPTOP_HEADER, [*r, *[""] * (len(LAPTOP_HEADER) - len(r))], strict=True))
    urgent, important = (a["Urgent"], a["Important"]) if a["Urgent"] else RATED[priority(a["Priority"])]
    kind, options, proposed = _buttons(a, label(urgent, important))
    if kind == "Input" and a["Recommendation"].strip():
        a["Context"] = "\n\n".join(
            x for x in (a["Context"], f"Recommendation: {a['Recommendation'].strip()}") if x
        )
    title = a["Title"] or _sentence(a["Needed"])[:60]
    if a["Hold"].strip():
        kind, title, urgent, important = "FYI", f"On hold: {title} ({a['Hold'].strip()})", "", ""
        options = proposed = ""
    where = a["Answer here"]
    links = f"Thread: {where}" if where.startswith("http") else where
    return [a["Key"], "", today.isoformat(), urgent, important, "", kind, title, a["Needed"], a["Context"],
            options, proposed, a["Then"], links, a["Project"], a["Command"], a["Waiting since"], ""]  # fmt: skip


FILE = "File:"  # a note's file for the card (the toms-desk skill), its own line of the Links after the thread
URLS = re.compile(r"https?://\S+")


def thread(links: str) -> str:
    """The thread of an item's Links: its first link not on the `File:` line."""
    return next((m[0] for line in links.splitlines() if not line.strip().startswith(FILE)
                 if (m := URLS.search(line))), "")  # fmt: skip


def filed(links: str) -> str:
    """The file an item's Links name on their `File:` line, a link or a path; "" for none."""
    return next((line.strip()[len(FILE):].strip() for line in links.splitlines()
                 if line.strip().startswith(FILE)), "")  # fmt: skip


def at_computer(item: dict[str, str]) -> bool:
    """Whether the Items row waits on Tom at a computer: it has a command to
    copy (`docs/desk-standard.md`, Copy), so it gets no card on his phone."""
    return bool(item["Copy"].strip())


def answered(item: dict[str, str]) -> bool:
    """Whether the person answered the Items row, or handed it on."""
    return bool(item["Answer"].strip() or item["Hand to"].strip())


def answer_words(item: dict[str, str]) -> str:
    """An answered Items row's words, as what waits on it reads them."""
    s, note, to = item["Answer"].strip(), item["Note"].strip(), item["Hand to"].strip()
    if s == "Other":
        text, note = note, ""
    elif s == "Dismiss":
        text = "Dismissed."
    elif s == "Not yet":
        text = "Not yet."
    elif s == "Approve":
        text = "Approved."
    elif s and item["Type"] == "Approve" and s == item["Proposed"].strip():
        text = f"Approved: {s}"
    else:
        text = s
    if to:
        text = "\n".join(x for x in (text, f"Not mine: ask {to}.") if x)
    return "\n".join(x for x in (text, note and f"Note: {note}") if x)


SHOWN = (("Question", ""), ("Context", ""), ("Proposed", "Valor recommends: "))


def shown_parts(item: dict[str, str]) -> list[tuple[str, str]]:
    """What Tom reads on an item's Slack card, by field: its Question, its
    Context and Valor's recommendation; an empty field is left out. The card
    draws from these (`cards.blocks`); the canvas shows more (`canvas_shown`)."""
    return [(f, f"{lead}{item[f].strip()}") for f, lead in SHOWN if item.get(f, "").strip()]


def shown(item: dict[str, str]) -> str:
    """`shown_parts` as one text, uncut, and the card's worded buttons (`choices`): the words a tap is an
    answer to."""
    worded = choices(item)
    return "\n\n".join([*(t for _, t in shown_parts(item)), *(["Buttons: " + " | ".join(worded)] if worded else [])])


def choices(item: dict[str, str]) -> list[str]:
    """The worded buttons of an item's Slack card, in order, each the words a tap on it records: its
    Options (with none, an Approve card's Proposed, or Done, then Not yet), then its Proposed when it is
    none of them (a Drop card's Dismiss); an Input card's only that Proposed."""
    kind, proposed = item.get("Type", "").strip(), item.get("Proposed", "").strip()
    said = [o.strip() for o in item.get("Options", "").split("|") if o.strip()] if kind != "Input" else []
    if not said and kind == "Do":
        said = ["Done", "Not yet"]
    elif not said and kind == "Approve" and proposed:
        said = [proposed, "Not yet"]
    return said + ([proposed] if proposed and proposed not in said else [])


def tag(words: str) -> str:
    """A button's words as a short digest, which its tap carries to be matched with the row's."""
    return hashlib.sha256(words.encode()).hexdigest()[:12]


DEFAULTS = {"Approve": ["Approve", "Not yet"], "Do": ["Done", "Not yet"], "Choose": [], "Input": []}


def canvas_shown(item: dict[str, str]) -> str:
    """What a desk's canvas shows on an item (docs/desk-standard-prompt.txt, The card): its Title, Question,
    Context and Copy, its buttons (the one Proposed tagged so), and its Then; an empty field left out."""
    kind = item.get("Type", "").strip()
    options = [o.strip() for o in item.get("Options", "").split("|") if o.strip()]
    buttons = (options or DEFAULTS.get(kind, [])) if kind != "Input" else []
    proposed = item.get("Proposed", "").strip()
    named = [f"{b} (Proposed)" if b == proposed else b for b in [*buttons, "Other", "Dismiss"]]
    parts = [
        item.get("Title", "").strip(), item.get("Question", "").strip(), item.get("Context", "").strip(),
        item.get("Copy", "").strip(),
        "Your answer: a text box, or Other | Dismiss" if kind == "Input" else "Buttons: " + " | ".join(named),
        f"Then: {item['Then'].strip()}" if item.get("Then", "").strip() else "",
    ]  # fmt: skip
    return "\n\n".join(x for x in parts if x)


def identity(item: dict[str, str]) -> str:
    """One answer, whichever path brings it (a tap, the Sheet, another Mac):
    its ask, its wait and its words on the row (`answer_words`)."""
    return digest(f"{base(item['Key'])}\n{item['Asked since']}\n{answer_words(item)}")


def given(item: dict[str, str]) -> tuple[str, bool, str]:
    """What the person gave on an answered row, verbatim, whether it was a
    button, and a Note written beside a button: a button (on the canvas, or
    in Slack, whose buttons are the row's words) is its words; Other is their
    Note; Hand to is their words for it."""
    a, note, to = item["Answer"].strip(), item["Note"].strip(), item["Hand to"].strip()
    if to:
        return "\n".join(x for x in (f"Not mine: ask {to}.", note) if x), False, ""
    if a == "Other" or not a:
        return note, False, ""
    return a, True, note


def said_of(item: dict[str, str], by: str | None = None, via: str = "") -> dict[str, Any]:
    """An answered row's record (`ledger.said`): the words its person read
    on it and what they gave, by `by` (else its Answered by, else Tom)."""
    from core import ledger

    gave, chose, note = given(item)
    where = item.get("Answered where", "").strip()
    # Each path's own words: a tap is to the Slack card (`shown`), anything else to the canvas.
    words = shown(item) if where.lower() == "slack" else canvas_shown(item)
    where = {"slack": "Slack card", "desk": "canvas"}.get(where.lower(), where)
    return ledger.said(
        words, gave, chose=chose, by=by or item.get("Answered by", "").strip() or "Tom",
        via=via or (f"{VIA}, {where}" if where else VIA), at=item.get("Answered at", "").strip(),
        identity=identity(item), note=note,
    )  # fmt: skip


def answer(item: dict[str, str]) -> tuple[str, dict[str, str]]:
    """The one record of an answered row, by every path (the reconcile,
    Slack, another Mac): its ask's key and what `deliver` takes."""
    return base(item["Key"]), {
        "needed": item["Question"],
        "since": item["Asked since"],
        "decision": answer_words(item),
        "said": said_of(item),
    }


def _bare(cells: list[str]) -> list[str]:
    """A row's A to R but Key and Updated: what a rewrite compares."""
    return cells[1:UPDATED] + cells[UPDATED + 1 :]


def _recent(at: str, today: date) -> bool:
    try:
        return (today - datetime.fromisoformat(at.strip()).date()).days <= KEPT
    except ValueError:
        return False


async def read_items(
    google: Google = own, sheet: str = SHEET, render: str | None = None
) -> list[dict[str, str]]:
    """The Items tab's rows by `ITEMS_HEADER`, each with its sheet `row`."""
    got, _ = await _table(ITEMS, ITEMS_HEADER, google, sheet, last="AC", render=render)
    return [dict(zip(ITEMS_HEADER, r, strict=True)) | {"row": str(n)} for n, r in enumerate(got, start=2)]


async def reconcile_items(
    macs: dict[str, list[list[str]]], google: Google = own, today: date | None = None, sheet: str = SHEET
) -> dict[str, dict[str, str]]:
    """The Items tab of `sheet` (Tom's Desk, or a person's) to `macs`, each Mac's asks, in A to R only: the person's
    S to Y and the formulas are never written, and no row is blanked, moved
    or reused, so every write finds its row by Key. A live ask's row (the
    latest of `<key>`, `<key>#2`, ...) is rewritten in place while it is
    unanswered and only when a cell other than Updated differs; once
    answered it is the record, and a later wait (Asked since another
    minute) is a new `#n` row. A new ask takes the first blank row. A
    passed Mac's gone ask, unanswered, is closed (R); a Mac not passed
    keeps its rows. Returns the answers to deliver, by their ask's key:
    each answered card row not closed whose ask is live or was answered
    within `KEPT` days, the latest wait's where two are, with its sheet
    `row` and its Answer and Hand to as written (`answer`, `hand`)."""
    today = today or datetime.now(UTC).date()
    rows = await read_items(google, sheet)
    wanted = {r[ASK_KEY]: card(r, today) for asked in macs.values() for r in asked}
    # Each ask's latest wait is its highest `#n`, wherever its row sits (Tom may sort the tab).
    latest: dict[str, dict[str, str]] = {}
    for r in rows:
        if r["Key"] and _n(r["Key"]) >= _n(latest.get(base(r["Key"]), {}).get("Key", "")):
            latest[base(r["Key"])] = r
    data, new = [], []
    for key, c in wanted.items():
        r = latest.get(key)
        if r is None:
            new.append(c)
        elif answered(r):
            if r["Asked since"][:16] != c[ASKED][:16]:
                new.append([f"{key}#{_n(r['Key']) + 1}", *c[1:]])
        elif _bare([r[h] for h in ITEMS_HEADER[:WRITES]]) != _bare(c):
            data.append({"range": f"'{ITEMS}'!A{r['row']}:R{r['row']}", "values": [[r["Key"], *c[1:]]]})
    for key, r in latest.items():
        if key in wanted or key.partition(":")[0] not in macs or answered(r) or r["Closed"].strip():
            continue
        was = [r[h] for h in ITEMS_HEADER[:WRITES]]
        # A gone FYI line leaves the FYI list for Decided: the Status formula puts FYI before Closed.
        was[UPDATED], was[-1] = today.isoformat(), f"{today}: settled elsewhere"
        was[KIND] = "" if was[KIND] == "FYI" else was[KIND]
        data.append({"range": f"'{ITEMS}'!A{r['row']}:R{r['row']}", "values": [was]})
    free = (int(r["row"]) for r in rows if not any(r[h] for h in ITEMS_HEADER[:WRITES]))
    end = len(rows) + 2
    for c in sorted(new, key=lambda c: c[ASKED]):
        n = next(free, None)
        if n is None:
            n, end = end, end + 1
        data.append({"range": f"'{ITEMS}'!A{n}:R{n}", "values": [c]})
    if data:
        await google(VALUES, "batchUpdate", {"spreadsheetId": sheet},
                     {"valueInputOption": "RAW", "data": data})  # fmt: skip
    decided: dict[str, dict[str, str]] = {}
    for r in rows:
        if r["Type"] not in CARDS or r["Closed"].strip() or not answered(r):
            continue
        key, d = answer(r)
        if (key in wanted or _recent(r["Answered at"], today)) and d["since"] >= decided.get(key, d)["since"]:
            decided[key] = d | {"row": r["row"], "answer": r["Answer"].strip(), "hand": r["Hand to"].strip()}
    return decided


def save_decided(decided: dict[str, dict[str, str]], folder: Path, live: set[str] | None = None) -> None:
    """The answers taken off the tab, for every Mac to `deliver` its own; one saved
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


# How a session names a desk answer's pair to start, steer, answer or record from (`record.answer_pair`).
FROM = "Its record, for --from or --answer: report:{about}"
UNPLACED = (
    "Its ask was gone before it reached it (answered elsewhere, or the wait ended), so act on it or tell Tom."
)


async def deliver(
    conn, decided: dict[str, dict[str, str]], macs: set[str], mine: bool, by: str | None = None
) -> None:
    """This Mac's answers (by their ask's key: a `#n` row's is its ask's) to
    what waits on them, each once: a question
    row's is its task's answer (by Tom, via Tom's Desk); a post row's is a
    `desk` report to each session with a post wait in that thread (`asks`
    then drops them); a held question's (`fact:`) is a `desk` report to its
    project's product room session, else the operator chat's (`asks` then
    drops it). One with nothing left to take it, and on the main
    Mac (`mine`) a row of no Mac in `macs`, is a `desk` report to its chat's
    session, else the operator chat's (`notices.request` makes each report once).
    `by` is whose desk it is (None: Tom's); a person's answer on a held
    question is closed in the record here (`_close`) and the report says so."""
    from core import intake, ledger, notices, session

    waits: dict[str, list[tuple[str, datetime]]] | None = None
    for full, d in decided.items():
        full, text = base(full), str(d.get("decision") or "").strip()
        pair = d.get("said")
        if pair and by:  # a person's desk: theirs, not Tom's
            pair = {**pair, "by": by, "via": pair["via"].replace(VIA, f"{by}'s desk", 1)}
        mac, _, key = full.partition(":")
        if not text or (mac != settings.machine and (mac in macs or not mine)):
            continue
        # Once per wait: the words and the wait they answer, by its set time (a later wait in
        # the thread is another, even worded the same; the same file read again is not).
        wait = f"{d.get('needed') or ''}\n{d.get('since') or ''}"
        about = f"desk:{full}:{digest(wait + chr(10) + text)}"
        # The pair, verbatim, is what reaches the waiting work (Tom, 2026-12-30, 08:47 UTC); `text`, the
        # row's words, only tells one answer from another. An answer saved before the pair was kept
        # (a decisions file of 2026-12-30) is said as it was.
        said = ledger.heard(pair) if pair else f'On "{d.get("needed") or full}", {by or "Tom"} decided: {text}'
        heard, said = said, said + (f"\n{FROM.format(about=about)}" if pair else "")  # a report names its record
        hearer = None
        if mac == settings.machine and key.startswith("q:"):
            _, task_id, qid = key.split(":", 2)
            try:
                await session.answer(conn, task_id, heard if pair else text, by="tom", via=VIA, question_id=qid,
                                     said=pair or None)  # fmt: skip
                continue
            except LookupError:
                if await _answered(conn, task_id, qid, text, pair):
                    continue
            hearer = await notices.hears(conn, task_id, "question")
        elif mac == settings.machine and key.startswith("fact:"):
            # A held question: to the session that keeps the project's backlog, which supersedes the fact.
            room = _product_room(key.split(":", 2)[1])
            if by is not None:
                said = "\n".join(x for x in (said, await _close(conn, key, by, d | {"said": pair} if pair else d)) if x)
            channel, _, chat_id = (room or "").partition(":")
            hearer = (
                room and await intake.chat_session(conn, channel, chat_id)
            ) or await intake.operator_session(conn)
            if hearer is not None:
                await notices.request(conn, hearer, kind="desk", about_key=about, text=said, session=hearer, said=pair)
            continue
        elif mac == settings.machine and key.startswith("post:"):
            waits = await _post_waits(conn) if waits is None else waits
            # The waits the card stood for when Tom wrote on it: none set after its time.
            cut = _until(d.get("since"))
            takers = sorted({s for s, at in waits.get(key, ()) if cut is None or at <= cut})
            for s in takers:
                await notices.request(conn, s, kind="desk", about_key=about, text=said, session=s, said=pair)
            # Taken, now or by an earlier run reading the same file (a gone row's Decision is
            # saved the run it is blanked, its time maybe written again): never reported as gone.
            last = (await _decided(conn)).get(full)
            if takers or (last is not None and (cut is None or last >= cut - timedelta(minutes=1))):
                continue
            channel, _, chat_id = key.removeprefix("post:").rpartition(":")[0].partition(":")
            hearer = await intake.chat_session(conn, channel, chat_id)
        hearer = hearer or await intake.operator_session(conn)
        if hearer is not None:
            await notices.request(conn, hearer, kind="desk", about_key=about, text=f"{said}\n{UNPLACED}", said=pair,
                                  session=hearer)  # fmt: skip


async def _close(conn, key: str, who: str, d: dict[str, str]) -> str:
    """A person's answer on their desk to a held question (`fact:<project>:<fact>`) in the record:
    the question, while live, superseded by a `decision` fact about them citing its row (`link`),
    unless the answer is Not yet or handed on, which leave it theirs to ask again or hand on. The
    report's line naming that fact, or nothing."""
    from core import memory, workspace

    _, project, name = key.split(":", 2)
    if d.get("answer") in ("", "Not yet") or d.get("hand"):
        return ""
    spec = workspace.Spec.load(project)
    live = await _recall(memory.facts_read(conn, spec, {"kind": "question"}))
    if live is None or not any(f["fact"] == name for f in live["facts"]):
        return ""
    from core import ledger

    needed = d.get("needed") or name
    # Only what the person read and gave is their decision (Tom, 2026-12-30, 08:47 UTC).
    if d.get("said"):
        claim = ledger.heard({**d["said"], "by": who})
    elif d.get("answer") == "Dismiss":
        claim = f'{who} dismissed "{needed}"'
    else:
        claim = f'On "{needed}", {who} decided: {d.get("decision")}'
    got = await memory.fact_write(conn, spec, [{
        "op": "supersede", "old": name, "kind": "decision", "claim": claim, "about": [who],
        "since": datetime.now(UTC).isoformat(timespec="seconds"), "source": d.get("link") or "",
        "reason": f"{who} answered it on their desk"}], via="the desk")  # fmt: skip
    made = next(iter(got.values()), "")
    return (
        f"Recorded as decision fact {made}, superseding question {name}: the record is done, "
        "so act on the decision and do not supersede it again."
    )


def _product_room(project: str) -> str | None:
    from core import workspace

    try:
        return workspace.Spec.load(project).product_room
    except workspace.Refused:
        return None


async def _answered(conn, task_id: str, question_id: str, text: str, pair: dict[str, Any] | None = None) -> bool:
    """Whether this Decision answered that question already: by its pair's
    identity, whichever path brought it, else by its words."""
    same = {"said": {"identity": pair["identity"]}} if pair and pair.get("identity") else {"text": text}
    got = await (
        await conn.execute(
            "SELECT 1 FROM events WHERE task_id = %s AND type = 'question.answered' AND payload @> %s LIMIT 1",
            (task_id, Jsonb({"question_id": question_id, "provenance": {"via": VIA}} | same)),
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


# docs/desk-standard.md's Z1 to AC1: one formula each, in the header row, over whole columns
FORMULAS = [
    '=ARRAYFORMULA(IF(ROW(A:A)=1,"Label",IF(A:A="","",IF((G:G="Record")+(G:G="FYI")+(G:G="Task"),"",IF(D:D="Yes",IF(E:E="No","Delegate","Do now"),IF(E:E="No","Drop","Schedule"))))))',
    '=ARRAYFORMULA(IF(ROW(A:A)=1,"Section",IF(A:A="","",IF(G:G="FYI","FYI",IF((Z:Z="Do now")+(Z:Z="Delegate"),"Now",IF(Z:Z="Schedule","Coming next",IF(Z:Z="Drop","Bench","")))))))',
    '=ARRAYFORMULA(IF(ROW(A:A)=1,"Status",IF(A:A="","",IF(G:G="FYI","FYI",IF(R:R<>"","Closed",IF(S:S="Dismiss","Dismissed",IF(G:G="Task",IF(U:U=TRUE,"Done","Open"),IF(S:S<>"",IF(AC:AC>0,"Waiting on tasks","Answered"),IF(V:V<>"","Handed","Open")))))))))',
    '=ARRAYFORMULA(IF(ROW(A:A)=1,"Open tasks",IF(A:A="","",IF(G:G="Task","",COUNTIFS(B:B,A:A,G:G,"Task",U:U,"<>TRUE",S:S,"<>Dismiss")))))',
]  # fmt: skip
TYPES = ("Approve", "Choose", "Do", "Input", "Record", "FYI", "Task")
GRID = 1000  # the tab's rows: the canvas binds to the grid as it is when built


async def items_tab(sheet: str, google: Google) -> int:
    """`sheet`'s Items tab id, the tab made first as the standard has it
    when there is none: its header with Z1 to AC1's formulas, D and E
    Yes/No, G a type, U a checkbox, row 1 frozen, `GRID` rows."""
    got = await google(
        ("sheets", "spreadsheets"), "get", {"spreadsheetId": sheet, "fields": "sheets.properties"}, None
    )
    tab = next((t["properties"]["sheetId"] for t in got["sheets"] if t["properties"]["title"] == ITEMS), None)
    if tab is not None:
        return tab
    made = await google(("sheets", "spreadsheets"), "batchUpdate", {"spreadsheetId": sheet}, {"requests": [{"addSheet": {
        "properties": {"title": ITEMS, "index": 0, "gridProperties": {
            "rowCount": GRID, "columnCount": len(ITEMS_HEADER), "frozenRowCount": 1}}}}]})  # fmt: skip
    tab = made["replies"][0]["addSheet"]["properties"]["sheetId"]
    await google(VALUES, "update", {"spreadsheetId": sheet, "range": f"'{ITEMS}'!A1", "valueInputOption": "USER_ENTERED"},
                 {"values": [[*ITEMS_HEADER[: -len(FORMULAS)], *FORMULAS]]})  # fmt: skip

    def rule(col: str, condition: dict) -> dict:
        n = ITEMS_HEADER.index(col)
        return {"setDataValidation": {"range": {"sheetId": tab, "startRowIndex": 1, "endRowIndex": GRID,
                                                "startColumnIndex": n, "endColumnIndex": n + 1},
                                      "rule": {"condition": condition, "strict": True}}}  # fmt: skip

    def listed(values) -> dict:
        return {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": v} for v in values]}

    await google(("sheets", "spreadsheets"), "batchUpdate", {"spreadsheetId": sheet}, {"requests": [
        rule("Urgent", listed(("Yes", "No"))), rule("Important", listed(("Yes", "No"))),
        rule("Type", listed(TYPES)), rule("Done", {"type": "BOOLEAN"})]})  # fmt: skip
    return tab


CANVAS, OLD = "Desk", " (old)"  # the canvas's name, as on Tom's Desk; a tab kept from before the standard


async def front(sheet: str, google: Google) -> None:
    """`sheet`'s canvas named `CANVAS` and first, so it is what its person
    sees on opening it (Tom, #valor-dev, 2026-12-30: "everyone's by default
    when you set up and adjust people's desk sheets"): the tab that is not
    a grid titled `CANVAS`, else the only one not kept as `OLD` (Gemini
    names it itself). A grid tab holding the name (a desk's data from
    before the standard) is renamed to `OLD` first. Every `OLD` tab is
    hidden, never deleted, so the person sees only Desk and Items (Tom,
    2026-12-30: old tabs hidden is "the expectation for all stakeholder,
    desks and canvases"). Nothing is sent when it is right or there is no
    canvas."""
    got = await google(("sheets", "spreadsheets"), "get", {"spreadsheetId": sheet, "fields": "sheets.properties"}, None)  # fmt: skip
    tabs = [t["properties"] for t in got["sheets"]]
    canvases = [t for t in tabs if t.get("sheetType", "GRID") != "GRID"]
    new = [t for t in canvases if not t["title"].endswith(OLD)]
    canvas = next((t for t in canvases if t["title"] == CANVAS), new[0] if len(new) == 1 else None)
    if canvas is None:
        return
    title = lambda t, name: {"updateSheetProperties": {"properties": {"sheetId": t["sheetId"], "title": name}, "fields": "title"}}  # fmt: skip
    requests = []
    if canvas["title"] != CANVAS:
        requests += [title(t, CANVAS + OLD) for t in tabs if t["title"] == CANVAS]
        requests.append(title(canvas, CANVAS))
    hide = {t["sheetId"] for t in tabs if t["title"].endswith(OLD) and not t.get("hidden")}
    if canvas["title"] != CANVAS:
        hide |= {t["sheetId"] for t in tabs if t["title"] == CANVAS}
    requests += [{"updateSheetProperties": {"properties": {"sheetId": n, "hidden": True}, "fields": "hidden"}} for n in sorted(hide)]  # fmt: skip
    if canvas.get("index", 0) != 0:
        requests.append({"updateSheetProperties": {"properties": {"sheetId": canvas["sheetId"], "index": 0}, "fields": "index"}})  # fmt: skip
    if requests:
        await google(
            ("sheets", "spreadsheets"), "batchUpdate", {"spreadsheetId": sheet}, {"requests": requests}
        )


def row_link(sheet: str, tab: int, row: str) -> str:
    return f"https://docs.google.com/spreadsheets/d/{sheet}/edit#gid={tab}&range=A{row}"


async def write_items(conn, sheet: str, who: str, rows: list[list[str]], google: Google) -> None:
    """A person's desk to `rows` (`asks`' rows) the way Tom's Desk is kept:
    its Items tab (`items_tab`) reconciled by Key, A to R only
    (`reconcile_items`), and each answer on one of `rows` delivered naming
    them, its row's link carried for the record (`deliver`); its canvas
    first (`front`). An answer on any other row (one they typed, whatever
    its Key) is delivered nowhere."""
    tab = await items_tab(sheet, google)
    await front(sheet, google)
    decided = await reconcile_items({settings.machine: rows}, google, sheet=sheet)
    mine = {r[ASK_KEY] for r in rows}
    decided = {k: d | {"link": row_link(sheet, tab, d["row"])} for k, d in decided.items() if k in mine}
    await deliver(conn, decided, set(), False, by=who)


async def keep(conn, specs: list | None = None, google: Callable[[str], Google] = account) -> None:
    """Every desk of `specs` (default this Mac's) to what waits on its
    person now (`write_items`), as its client's project's Google account
    (`google`); a desk that fails is logged and the rest are kept."""
    from core import workspace

    for who, sheet, group, reply in await desks(conn, workspace.Spec.here() if specs is None else specs):
        try:
            await write_items(
                conn, sheet, who, await asks(conn, person=who, specs=group, reply=reply), google(group[0].name)
            )
        except Exception:  # one desk's failure holds up no other's, nor the rest of the pass
            log.exception("%s's desk %s was not kept; the next pass tries again", who, sheet)


async def boards(conn, specs: list) -> list[tuple[str, str, list, datetime]]:
    """Each client board among `specs`: its person, its Sheet (a live
    `board` fact about them), the client's specs, and the fact's since;
    none with memory off or unreachable."""
    from core import memory

    if not memory.on():
        return []
    found: dict[tuple[int, str], tuple[str, str, list, datetime]] = {}
    for n, group in enumerate(clients(specs)):
        for spec in group:
            got = await _recall(memory.facts_read(conn, spec, {"kind": "board"}))
            if got is None:
                return []
            for f in got["facts"]:
                since = _moment(str(f["since"]), UTC)
                for who in f["about"]:
                    if since is not None:
                        found.setdefault((n, f["claim"].strip()), (who, f["claim"].strip(), group, since))
    return list(found.values())


SERIAL = datetime(1899, 12, 30, tzinfo=UTC)  # Sheets' day 0, read as a wall time


def _moment(text: str, zone) -> datetime | None:
    """A board time as UTC: an ISO time (a trailing note, `Z` or ` UTC`
    allowed; no zone is UTC), or a Sheets serial day in `zone`; None when
    it is neither."""
    text = text.strip()
    try:
        return (SERIAL + timedelta(days=float(text))).replace(tzinfo=zone).astimezone(UTC)
    except ValueError, OverflowError:
        pass
    for n in (19, 16, 10):
        try:
            t = datetime.fromisoformat(text[:n].replace(" ", "T") if n > 10 else text[:n])
        except ValueError:
            continue
        return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)
    return None


async def pass_on(conn, specs: list | None = None, google: Callable[[str], Google] = account) -> None:
    """Each client board's answers since its fact's since (`boards`), read
    as the client's project's Google account, to the product room session
    of the client's first project naming one, else the operator chat's, each once
    (a changed answer is another). A blank time is a row carried over from
    before the board was read; a time that is not one is passed on."""
    from zoneinfo import ZoneInfo

    from core import intake, ledger, notices, workspace

    for who, sheet, group, since in await boards(conn, workspace.Spec.here() if specs is None else specs):
        g = google(group[0].name)
        props = await g(
            ("sheets", "spreadsheets"), "get", {"spreadsheetId": sheet, "fields": "properties.timeZone"}, None
        )
        zone = ZoneInfo(props.get("properties", {}).get("timeZone") or "UTC")
        new = []
        for r in await read_items(g, sheet, render="UNFORMATTED_VALUE"):
            at = r["Answered at"].strip()
            if r["Type"] not in CARDS or r["Closed"].strip() or not answered(r) or not at:
                continue
            if (t := _moment(at, zone)) is None or t >= since:
                new.append(r)
        if not new:
            continue
        room = next(
            (s.product_room for s in group if s.product_room), None
        )  # the client's, as `board.covering`
        channel, _, chat_id = (room or "").partition(":")
        hearer = (
            room and await intake.chat_session(conn, channel, chat_id)
        ) or await intake.operator_session(conn)
        for r in new if hearer else ():
            at, words = r["Answered at"].strip(), answer_words(r)
            pair = said_of(r, who, via="their board")
            about = f"desk-board:{sheet}:{base(r['Key'])}:{digest(words + chr(10) + at)}"
            text = f"{ledger.heard(pair)}\nhttps://docs.google.com/spreadsheets/d/{sheet}/edit\n{FROM.format(about=about)}"
            await notices.request(conn, hearer, kind="desk", about_key=about, text=text, session=hearer, said=pair)


def _group(project: str) -> list:
    from core import workspace

    spec = workspace.Spec.load(project)
    return next(
        g for g in clients([spec, *(s for s in workspace.Spec.all() if s.name != spec.name)]) if spec in g
    )


async def _live(conn, group: list, person: str, theirs: dict[str, dict[str, Any]]) -> tuple[str, str] | None:
    """`person`'s desk in `group`, by their name or an alias in their
    dossiers there (`theirs`): its Sheet and how they answer; None when
    they have none."""
    names = {_fold(person)}
    for d in theirs.values():
        names |= {_fold(n) for n in (d["name"], *d["aliases"])}
    return next(((sheet, reply) for who, sheet, _, reply in await desks(conn, group) if _fold(who) in names), None)  # fmt: skip


async def rows(conn, project: str, person: str) -> list[list[str]]:
    """What `person`'s desk shows now, across `project`'s client (any
    whole part of their name finds them: `_person`); writes nothing."""
    group = _group(project)
    person, theirs = await _person(conn, group, person)
    live = await _live(conn, group, person, theirs)
    return await asks(conn, person=person, specs=group, reply=live[1] if live else REPLY)


async def open_desk(
    conn, project: str, person: str, folder: str, email: str | None, today: date,
    google: Callable[[str], Google] = account, answer: str | None = None,
) -> str:  # fmt: skip
    """`person`'s desk Sheet across `project`'s client (any whole part of
    their name finds them: `_person`): the live one, shared with `email`
    (`_share`), else
    a new "<Name>'s desk" in `folder` as the project's Google account,
    its Items tab first (`items_tab`), shared with `email` as a writer (the
    canvas writes need edit access) with no email from Drive, recorded as a `desk` fact about
    them in each of the client's projects they are in, and filled. Its id.
    `answer` is how they answer Valor (the Answer here of a row with no
    link, `REPLY` unless given): an `ANSWER` fact about them in each of
    those projects, superseding the one there, on a live desk too, which
    the watch's next pass (`keep`) rewrites."""
    from core import memory

    group = _group(project)
    person, theirs = await _person(conn, group, person)
    live = await _live(conn, group, person, theirs)
    held = [(s, theirs[s.name]) for s in group if s.name in theirs]
    if live is not None and not answer:
        await _share(live[0], email, google(project))
        return live[0]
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
                     "source": f"valor-record desk open --answer, {today.isoformat()}"}  # fmt: skip
            if old is not None:
                write.update(op="supersede", old=old["fact"], reason="how they answer their desk changed")
            await memory.fact_write(conn, s, [write], via="valor-record desk open")
    if live is not None:
        await _share(live[0], email, g)
        return live[0]
    made = await g(("drive", "files"), "create", {"supportsAllDrives": True}, {
        "name": f"{name}'s desk", "mimeType": "application/vnd.google-apps.spreadsheet", "parents": [folder]})  # fmt: skip
    sheet = made["id"]
    await items_tab(sheet, g)
    await g(("sheets", "spreadsheets"), "batchUpdate", {"spreadsheetId": sheet},
            {"requests": [{"deleteSheet": {"sheetId": 0}}]})  # fmt: skip
    await _share(sheet, email, g)
    for s, d in held:
        await memory.fact_write(conn, s, [{
            "op": "fact", "kind": "desk", "claim": sheet, "about": [d["name"]], "since": today.isoformat(),
            "source": f"https://docs.google.com/spreadsheets/d/{sheet}/edit"}], via="valor-record desk open")  # fmt: skip
    await write_items(conn, sheet, name, await asks(conn, person=name, specs=group, reply=answer or REPLY), g)
    return sheet


async def _share(sheet: str, email: str | None, google: Google) -> None:
    """`sheet` shared with `email` as a writer (the canvas writes need edit
    access), with no email from Drive: added when that address (in any
    case) holds no role on it, raised from commenter or reader, and left
    as it is when it is a writer or the owner."""
    if not email:
        return
    got = await google(("drive", "permissions"), "list", {"fileId": sheet, "supportsAllDrives": True,
                       "fields": "permissions(id,emailAddress,role)"}, None)  # fmt: skip
    held = next(
        (p for p in got.get("permissions", []) if _fold(p.get("emailAddress", "")) == _fold(email)), None
    )
    if held is None:
        await google(("drive", "permissions"), "create",
                     {"fileId": sheet, "sendNotificationEmail": False, "supportsAllDrives": True},
                     {"role": "writer", "type": "user", "emailAddress": email})  # fmt: skip
    elif held["role"] in ("commenter", "reader"):
        await google(("drive", "permissions"), "update",
                     {"fileId": sheet, "permissionId": held["id"], "supportsAllDrives": True}, {"role": "writer"})  # fmt: skip
