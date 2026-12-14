"""The "At the office" Sheet (docs/plans/94981094-at-the-office.md): what
needs Tom at a Mac, collected where he sees it at the office, not in chat
messages read on the go (Tom, 2026-12-14). Owned by Valor's own Google
account, shared with Tom; his own Claude reads it to walk him through it.

One row per item, `HEADER`: the Mac, the step (a command or a System
Settings path), why, `to do` or `done`, the day added and the day done, a
link to the Slack thread with the context, and a key. The watch's rows are
keyed `<Mac>:<need>` (`core/health.py` `needs`, each `<why>: <step>`) and
`reconcile` adds and closes them; a row a session adds (`python -m core
office add`) is keyed `hand:<n>` and closed by `office done` or by Tom.
Done rows are kept with their day. Each change also rewrites the open list
under `MARK` in the weekly restart event's description (`restart.EVENT`,
the slot Tom is at the Macs), the text above `MARK` kept as it is."""

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any

from core import gws, restart
from core.settings import settings

SHEET = "1tBSX_WRBUatqHqEhC7UvxoxqQAoztHzjPNRKk1y_F04"
URL = f"https://docs.google.com/spreadsheets/d/{SHEET}/edit"
HEADER = ["Mac", "Step", "Why", "Status", "Added", "Done", "Context", "Key"]
MAC, STEP, WHY, STATUS, DONE, KEY = map(HEADER.index, ("Mac", "Step", "Why", "Status", "Done", "Key"))
TODO, CLOSED = "to do", "done"
HAND = "hand:"
MARK = "AT THE OFFICE (open items on the Sheet, kept current by Valor):"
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


async def read(google: Google = own) -> list[list[str]]:
    """The rows under the header, each padded to `HEADER`'s width."""
    got = await google(VALUES, "get", {"spreadsheetId": SHEET, "range": "A2:H"}, None)
    return [[str(c) for c in r] + [""] * (len(HEADER) - len(r)) for r in got.get("values") or []]


async def write(rows: list[list[str]], google: Google = own) -> None:
    await google(VALUES, "update", {"spreadsheetId": SHEET, "range": "A1", "valueInputOption": "RAW"},
                 {"values": [HEADER, *rows]})  # fmt: skip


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
    rows = await read(google)
    changed = False
    for r in rows:
        mac, _, need = r[KEY].partition(":")
        if _open(r) and mac in needs and need not in needs[mac]:
            r[STATUS], r[DONE], changed = CLOSED, today.isoformat(), True
    held = {r[KEY] for r in rows if _open(r)}
    for mac, items in needs.items():
        for need in items:
            if f"{mac}:{need}" not in held:
                why, step = split(need)
                rows.append([mac, step, why, TODO, today.isoformat(), "", "", f"{mac}:{need}"])
                changed = True
    if changed:
        await write(rows, google)
    await publish(rows, google)


async def add(mac: str, step: str, why: str, link: str, today: date, google: Google = own) -> str:
    """A row a session adds, with the Slack thread that raised it; its key."""
    rows = await read(google)
    used = [
        int(r[KEY][len(HAND) :]) for r in rows if r[KEY].startswith(HAND) and r[KEY][len(HAND) :].isdigit()
    ]
    key = f"{HAND}{max(used, default=0) + 1}"
    rows.append([mac, step, why, TODO, today.isoformat(), "", link, key])
    await write(rows, google)
    await publish(rows, google)
    return key


async def done(key: str, today: date, google: Google = own) -> bool:
    """The open row of `key` marked done; False when none is open."""
    rows = await read(google)
    found = [r for r in rows if r[KEY] == key and _open(r)]
    for r in found:
        r[STATUS], r[DONE] = CLOSED, today.isoformat()
    if found:
        await write(rows, google)
        await publish(rows, google)
    return bool(found)
