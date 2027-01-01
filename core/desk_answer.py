"""Tom's one-tap answers to Tom's Desk (docs/plans/desk-one-tap.md).

`record_desk_answer` is what every front end calls. An answer is a
`desk.answered` row on the `desk` stream: the item's key, the choice, its
words, who, the source, and the row's `at`. For `UNDO_S` it can be taken
back (`undo`, a `desk.undone` row); then `settle` passes it to what waits
on it (`desk.deliver`), writes it on its Items row as the canvas would
(Answer, Note, Answered by Tom, at, where `Slack`), and marks it
`desk.passed`. An item another Mac owns goes to that Mac's ledger over ssh
(`core desk answered`), and that Mac's bridge settles it there. A Mac that
cannot be reached takes it from the Sheet, as it takes an answer tapped on
the canvas (`desk.reconcile_items`); both build its words the same way
(`desk.answer_words`), so one passed both ways is heard once.

`later` is no decision: nothing is written on the Sheet or passed on, and
the item is offered again the next day (Tom's zone), a nudge that day or not.

A row on hold is an FYI line (`desk.card`), so it is not offered. Nor is a
card whose words are about tax; each is a `desk.hidden` row. Nor is one
that waits at Tom's computer (`desk.at_computer`): those are listed on the
`desk.COMPUTER` tab (`publish_computer`), and a card posted before its item
did says where it went.

The Mac that shows cards notes each time its Slack is up (`seen_up`). The
Mac that watches it reads that in its health, and keeps on its own ledger
when the cards went down (`desk.reach`), for its bridge to tell Tom."""

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from core import desk, gws, ledger, remote
from core.settings import settings

log = logging.getLogger("valor.desk")

STREAM = "desk"
CHOICES = ("pick", "approve", "no", "later", "note")  # approve and no: the buttons of a card posted before they were worded
UNDO_S = 10
TAB = "desk:tab"  # the lock of whoever reads the laptop tab to write it
DOWN = timedelta(minutes=30)  # Tom, 2026-12-29: longer than this, Valor says so once
# Tom, 2026-12-29: "Skip every tax item. No reminders about them." Only for a row not marked `Hold`.
TAX = re.compile(r"\b(tax|taxes|VAT|IRS|HMRC)\b", re.IGNORECASE)

Item = dict[str, str]  # an Items row by `desk.ITEMS_HEADER`, with its sheet `row`


class Gone(LookupError):
    """No open item has this key: answered elsewhere, or no longer asked."""


class Changed(LookupError):
    """The item says something else now than what Tom read; `item` is it."""

    def __init__(self, item: Item):
        super().__init__(item["Key"])
        self.item = item


class Passed(LookupError):
    """Another answer to this item was already passed on."""


@dataclass(frozen=True)
class Recorded:
    new: bool  # False: the same answer was already there
    words: str  # what Tom gave: the button's label, or his words
    next: Item | None  # the next open item
    items: tuple[Item, ...] = ()  # every open item, `next` among them


def face(item: Item) -> str:
    """What Tom reads on the item, as a digest: his answer is to this."""
    return hashlib.sha256(f"{item['Question']}\n{item['Proposed']}".encode()).hexdigest()[:16]


def cells(choice: str, item: Item, note: str | None, picked: str = "") -> tuple[str, str]:
    """A tap as the row's Answer and Note, as the canvas would write them:
    a pick is the button's words (`picked`), approve the proposal, no
    "Not yet", words "Other" and the note. `later` writes nothing."""
    if choice == "pick":
        return picked, ""
    if choice == "note":
        return "Other", (note or "").strip()
    if choice == "approve":
        first = next((o.strip() for o in item["Options"].split("|") if o.strip()), "")
        return item["Proposed"].strip() or first or "Approve", ""
    return ("Not yet", "") if choice == "no" else ("", "")


def pair(
    choice: str, item: Item, note: str | None, picked: str = "", *, cut: tuple[str, ...] = (), cut_at: int = 0
) -> dict[str, Any]:
    """The tap's record (`ledger.said`): the card's words (`desk.shown`),
    uncut, the fields the card `cut`, and the button's words, as its row
    gets them (a card before the worded buttons: its Approve the proposal it
    sat under, its No "Not yet"), or Tom's words."""
    s, t = cells(choice, item, note, picked)
    written = item | {"Answer": s, "Note": t, "Hand to": ""}
    gave = (note or "").strip() if choice == "note" else "Later" if choice == "later" else s
    return ledger.said(
        desk.shown(item), gave, chose=choice != "note",
        by="Tom", via=f"{desk.VIA}, Slack card", at=datetime.now(UTC), cut=cut, cut_at=cut_at,
        identity=desk.identity(written),
    )  # fmt: skip


def words(choice: str, item: Item, note: str | None, picked: str = "") -> str:
    """The answer as the waiting task reads it: the same words the
    reconcile reads off the row (`desk.answer_words`)."""
    if choice == "later":
        return "Later."
    s, t = cells(choice, item, note, picked)
    return desk.answer_words(item | {"Answer": s, "Note": t, "Hand to": ""})


async def _items(google: desk.Google) -> list[Item]:
    return [i for i in await desk.read_items(google) if i["Key"]]


async def _latest(conn) -> dict[str, dict[str, Any]]:
    """Each key's latest answer that was not taken back, with its row's
    `id` and `at`, and whether it was `passed`."""
    rows = await (
        await conn.execute(
            "SELECT DISTINCT ON (payload->>'key') id, type, payload, at, EXISTS (SELECT 1 FROM events p "
            "WHERE p.task_id = e.task_id AND p.type = 'desk.passed' AND p.payload @> jsonb_build_object('answer', e.id)) "
            "FROM events e WHERE task_id = %s AND type IN ('desk.answered', 'desk.undone') "
            "ORDER BY payload->>'key', id DESC",
            (STREAM,),
        )
    ).fetchall()
    return {
        p["key"]: {**p, "id": n, "at": at, "passed": passed}
        for n, kind, p, at, passed in rows
        if kind == "desk.answered"
    }


def _answers(a: dict[str, Any] | None, item: Item) -> bool:
    """Whether `a` still answers `item`: it was to this wait, not one set
    since; a `later`, all of the day Tom said it."""
    from core.record import TZ

    if a is None:
        return False
    if a["choice"] == "later":
        return a["at"].astimezone(TZ).date() == datetime.now(TZ).date()
    return a["since"] == item["Asked since"]


async def _has(conn, kind: str, payload: dict[str, Any]) -> bool:
    found = await conn.execute(
        "SELECT 1 FROM events WHERE task_id = %s AND type = %s AND payload @> %s LIMIT 1",
        (STREAM, kind, Jsonb(payload)),
    )
    return await found.fetchone() is not None


def _tax(item: Item) -> re.Match | None:
    return TAX.search(f"{item['Question']} {item['Context']} {item['Project']}")


def _open(items: list[Item], latest: dict[str, dict[str, Any]], computer: bool = False) -> list[Item]:
    """The open cards, or with `computer` the open items that wait at Tom's computer instead."""
    found = [
        i
        for i in items
        if i["Type"] in desk.CARDS
        and desk.at_computer(i) == computer
        and not desk.answered(i)
        and not i["Closed"].strip()
        and not _answers(latest.get(i["Key"]), i)
        and not _tax(i)
    ]
    found.sort(key=desk.rank)
    # One project's items together (Tom, 2026-12-29: each switch is a full context switch), the
    # project of the top card first.
    first: dict[str, int] = {}
    for n, i in enumerate(found):
        first.setdefault(i["Project"], n)
    return sorted(found, key=lambda i: first[i["Project"]])


async def open_items(conn, google: desk.Google = desk.own) -> list[Item]:
    """The cards waiting on Tom's answer, one project at a time: the
    project of the top card first, and within each by label (Do now,
    Delegate, Schedule, Drop), then Order, then oldest. An item that waits
    at his computer (`desk.at_computer`) is none of them."""
    return (await waiting(conn, google=google))[0]


async def waiting(conn, google: desk.Google = desk.own) -> tuple[list[Item], set[str]]:
    """`open_items`, and the keys of the open items that wait at Tom's
    computer, from one read of the Sheet."""
    items = await _items(google)
    for i in items:
        if i["Type"] in desk.CARDS and (word := _tax(i)):
            await _hidden(conn, i, word[0])
    latest = await _latest(conn)
    return _open(items, latest), {i["Key"] for i in _open(items, latest, computer=True)}


HERE = "Your computer"


async def publish_computer(google: desk.Google = desk.own) -> bool:
    """The `desk.COMPUTER` tab to what waits on Tom at a computer, for
    Yudame Tools' menu bar to read: each open card with a command to copy,
    its link its thread (`desk.thread`), and each open row of the Macs tab, its
    link its Context; else the Sheet. Since is a day for both, oldest
    first. Written only when it differs, the tab added when missing.
    Whether it wrote."""
    listed = [
        [
            i["Key"],
            i["Title"] or i["Question"],
            i["Project"],
            HERE,
            desk.thread(i["Links"]) or desk.URL,
            i["Asked since"][:10],
        ]
        for i in _open(await _items(google), {}, computer=True)
    ]
    macs, _ = await desk.read(google)
    added, context = desk.HEADER.index("Added"), desk.HEADER.index("Context")
    listed += [
        [r[desk.KEY], f"On {r[desk.MAC]}: {r[desk.WHY] or r[desk.STEP]}", "", r[desk.MAC],
         r[context] if r[context].startswith("http") else desk.URL, r[added][:10]]
        for r in macs if desk._open(r)
    ]  # fmt: skip
    listed.sort(key=lambda r: (r[5], r[0]))
    try:
        got, current = await desk._table(desk.COMPUTER, desk.COMPUTER_HEADER, google)
    except gws.Failed:  # no such tab yet
        await google(("sheets", "spreadsheets"), "batchUpdate", {"spreadsheetId": desk.SHEET},
                     {"requests": [{"addSheet": {"properties": {"title": desk.COMPUTER}}}]})  # fmt: skip
        got, current = [], False
    if current and [r for r in got if any(r)] == listed:
        return False
    await desk._put(desk.COMPUTER, desk.COMPUTER_HEADER, listed, len(got), google)
    return True


async def reconcile(
    macs: dict[str, list[list[str]]], google: desk.Google = desk.own
) -> dict[str, dict[str, str]]:
    """The Items tab to every Mac's asks (`desk.reconcile_items`), then the
    `desk.COMPUTER` tab from it; the answers to deliver."""
    decided = await desk.reconcile_items(macs, google)
    await publish_computer(google)
    return decided


async def _hidden(conn, item: Item, word: str) -> None:
    """Record, once per wait, an item no one marked `Hold` that a word hid."""
    row = {"key": item["Key"], "since": item["Asked since"], "needed": item["Question"], "word": word}
    if not await _has(conn, "desk.hidden", row):
        await ledger.append(conn, STREAM, "desk.hidden", row)
        log.warning("no card for %s (%s): it says %r and has no Hold", item["Key"], item["Question"], word)


async def record_desk_answer(
    conn,
    key: str,
    choice: str,
    note: str | None = None,
    *,
    source: str,
    seen: str | None = None,
    cut: tuple[str, ...] = (),
    cut_at: int = 0,
    pick: tuple[int, str] | None = None,
    google: desk.Google = desk.own,
) -> Recorded:
    """Tom's answer to the open item `key`, from the front end `source`.
    The same choice again is a no-op; another choice replaces one not yet
    passed on. `seen` is the `face` of the item he read; `cut`, the fields
    its card cut at `cut_at` characters; `pick`, for the choice `pick`, the
    button's place among the item's worded buttons (`desk.choices`) and
    its words' `desk.tag`. Its row holds the pair (`said`),
    its `text` the pair as read (`ledger.heard`), its `words` the row's
    words, which tell one answer from another. Raises `Gone`, `Changed` or
    `Passed`, with nothing recorded."""
    if choice not in CHOICES:
        raise ValueError(f"a choice is one of {', '.join(CHOICES)}")
    if choice == "note" and not (note or "").strip():
        raise ValueError("a note has words")
    items = await _items(google)
    item = next((i for i in items if i["Key"] == key), None)
    worded = desk.choices(item) if item is not None else []
    n, tagged = pick or (-1, "")
    picked = worded[n] if choice == "pick" and 0 <= n < len(worded) and desk.tag(worded[n]) == tagged else ""
    async with conn.transaction():
        await ledger.lock(conn, f"desk:{key}")
        latest = await _latest(conn)
        was = latest.get(key)
        standing = was if was and (item is None or _answers(was, item)) else None
        # The same answer: the same choice, and the same words on the row (a pick of another button is not).
        same = item is None or (standing or {}).get("answer", "") == cells(choice, item, note, picked)[0]
        if standing and standing["choice"] == choice and same:
            left = _open(items, latest)
            return Recorded(False, gave(standing), next(iter(left), None), tuple(left))
        if standing and standing["passed"]:
            raise Passed(key)
        if item is None or desk.answered(item) or item["Closed"].strip():
            raise Gone(key)
        if (seen is not None and seen != face(item)) or (choice == "pick" and not picked):
            raise Changed(item)
        said = pair(choice, item, note, picked, cut=cut, cut_at=cut_at)
        cell, noted = cells(choice, item, note, picked)
        answer = {
            "key": key,
            "choice": choice,
            "text": ledger.heard(said),
            "words": words(choice, item, note, picked),
            "said": said,
            "by": "tom",
            "source": source,
            "needed": item["Question"],
            "since": item["Asked since"],
            "answer": cell,
            "note": noted,
        }
        await ledger.append(conn, STREAM, "desk.answered", answer)
        latest = await _latest(conn)
    left = _open(items, latest)
    return Recorded(True, said["gave"], next(iter(left), None), tuple(left))


def gave(a: dict[str, Any]) -> str:
    """What Tom gave on a recorded answer; one recorded before the pair was kept, its words."""
    return (a.get("said") or {}).get("gave") or a.get("words") or a["text"]


async def standing(conn, key: str) -> dict[str, Any] | None:
    """The answer to `key` that was not taken back, if any."""
    return (await _latest(conn)).get(key)


async def undo(conn, key: str, *, source: str) -> bool:
    """Take back the answer to `key`; False once it was passed on."""
    async with conn.transaction():
        await ledger.lock(conn, f"desk:{key}")
        a = (await _latest(conn)).get(key)
        if a is None or a["passed"]:
            return False
        await ledger.append(conn, STREAM, "desk.undone", {"key": key, "by": "tom", "source": source})
    return True


async def hand_in(conn, answer: dict[str, Any]) -> None:
    """An answer the main Mac sent for an item of this Mac's, once."""
    async with conn.transaction():
        await ledger.lock(conn, f"desk:{answer['key']}")
        was = (await _latest(conn)).get(answer["key"])
        if was is None or was.get("handed") != answer["handed"]:
            await ledger.append(conn, STREAM, "desk.answered", answer)


async def settle(conn, google: desk.Google = desk.own, ssh=remote.ssh) -> None:
    """Pass on every answer whose time to be taken back is over. One that
    fails is tried again at the next call."""
    for key, a in (await _latest(conn)).items():
        if not _due(a):
            continue
        try:
            async with conn.transaction():
                await ledger.lock(conn, f"desk:{key}")
                a = (await _latest(conn)).get(key)
                if a is not None and _due(a):
                    how = await _pass_on(conn, a, google, ssh)
                    await ledger.append(conn, STREAM, "desk.passed", {"key": key, "answer": a["id"], **how})
        except Exception:
            log.exception("the answer to %s was not passed on; the next pass tries again", key)


def _due(a: dict[str, Any]) -> bool:
    return (
        a["choice"] != "later"
        and not a["passed"]
        and ("handed" in a or datetime.now(UTC) - a["at"] >= timedelta(seconds=UNDO_S))
    )


async def _pass_on(conn, a: dict[str, Any], google: desk.Google, ssh) -> dict[str, bool]:
    """What waits on the answer, here or on the Mac whose item it is, then
    its Items row. Whether each was reached."""
    key = a["key"]
    mac, _, rest = key.partition(":")
    if mac == settings.machine or not rest.startswith(("q:", "post:", "fact:")):
        decided = {"needed": a["needed"], "since": a["since"], "decision": a.get("words") or a["text"],
                   **({"said": a["said"]} if a.get("said") else {})}  # fmt: skip
        await desk.deliver(conn, {key: decided}, set(), True)
        return {"sheet": "handed" in a or await _write(conn, a, google), "reached": True}
    sent = {k: a[k] for k in ("key", "choice", "text", "by", "source", "needed", "since", "answer", "note",
                              "words", "said") if k in a}  # fmt: skip
    sent["handed"] = f"{settings.machine}:{a['id']}"
    status, out = await ssh(remote.host(mac), f"{remote.KERNEL} desk answered", json.dumps(sent).encode())
    written = await _write(conn, a, google)
    if status != 0:
        log.warning("%s did not take the answer to %s (%s)", mac, key, out.strip()[-200:])
        if not written:
            raise gws.Failed(f"neither {mac} nor the Sheet took the answer to {key}")
    return {"sheet": written, "reached": status == 0}


async def _write(conn, a: dict[str, Any], google: desk.Google) -> bool:
    """The answer on its Items row, found by Key: Answer and Note, then
    Answered by, at and where (`Slack`); False when the row has gone, is of
    a later wait, is answered or closed, or the Sheet did not take it. The
    watch's write of the tab never runs between the read and the write
    (`TAB`)."""
    await ledger.lock(conn, TAB)
    try:
        row = next((i for i in await _items(google) if i["Key"] == a["key"]), None)
        if row is None or row["Asked since"] != a["since"] or desk.answered(row) or row["Closed"].strip():
            return False
        n, at = row["row"], a["at"].astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        data = [
            {"range": f"'{desk.ITEMS}'!S{n}:T{n}", "values": [[a["answer"], a["note"]]]},
            {"range": f"'{desk.ITEMS}'!W{n}:Y{n}", "values": [["Tom", at, "Slack"]]},
        ]
        await google(desk.VALUES, "batchUpdate", {"spreadsheetId": desk.SHEET},
                     {"valueInputOption": "RAW", "data": data})  # fmt: skip
    except gws.Failed as e:
        log.warning("the Sheet did not take the answer to %s: %s", a["key"], e)
        return False
    return True


async def card(conn, ts: str | None = None) -> dict[str, Any] | None:
    """The card at `ts` as it last stood, else the open one: its `key`,
    `item`, `channel`, `ts`, and whether it is `open`."""
    row = await (
        await conn.execute(
            "SELECT payload FROM (SELECT DISTINCT ON (payload->>'ts') id, payload FROM events "
            "WHERE task_id = %s AND type = 'desk.card' ORDER BY payload->>'ts', id DESC) c "
            "WHERE CASE WHEN %s::text IS NULL THEN payload->>'open' = 'true' ELSE payload->>'ts' = %s END "
            "ORDER BY id DESC LIMIT 1",
            (STREAM, ts, ts),
        )
    ).fetchone()
    return row and row[0]


async def carded(
    conn, item: Item, channel: str, ts: str, opened: bool, heading: str = "", *, replaced: bool = False
) -> None:
    """Record how the card for `item` stands, with the project `heading` it
    was posted under, and whether a restart `replaced` it."""
    card = {
        "key": item["Key"],
        "channel": channel,
        "ts": ts,
        "item": item,
        "open": opened,
        "heading": heading,
        "replaced": replaced,
    }
    await ledger.append(conn, STREAM, "desk.card", card)


async def posted(conn) -> dict[str, Any] | None:
    """The card posted last, as it was posted, open or closed since."""
    row = await (
        await conn.execute(
            "SELECT payload FROM events e WHERE task_id = %s AND type = 'desk.card' AND NOT EXISTS "
            "(SELECT 1 FROM events p WHERE p.task_id = e.task_id AND p.type = 'desk.card' "
            "AND p.payload->>'ts' = e.payload->>'ts' AND p.id < e.id) ORDER BY id DESC LIMIT 1",
            (STREAM,),
        )
    ).fetchone()
    return row and row[0]


async def cards(conn) -> list[dict[str, Any]]:
    """Every card posted, each as it last stood, oldest first."""
    rows = await (
        await conn.execute(
            "SELECT payload FROM (SELECT DISTINCT ON (payload->>'ts') id, payload FROM events "
            "WHERE task_id = %s AND type = 'desk.card' ORDER BY payload->>'ts', id DESC) c ORDER BY id",
            (STREAM,),
        )
    ).fetchall()
    return [r[0] for r in rows]


async def restart(conn) -> None:
    """Ask the bridge that shows cards to retire them and start again from
    the top (Tom, 2026-12-29: "let's start over with the new improved card
    style")."""
    await ledger.append(conn, STREAM, "desk.restart", {})


async def restarting(conn) -> int | None:
    """The newest restart, unless it was carried out."""
    row = await (
        await conn.execute(
            "SELECT id FROM events WHERE task_id = %s AND type = 'desk.restart' ORDER BY id DESC LIMIT 1",
            (STREAM,),
        )
    ).fetchone()
    return row[0] if row and not await _has(conn, "desk.restarted", {"restart": row[0]}) else None


async def restarted(conn, restart: int) -> None:
    await ledger.append(conn, STREAM, "desk.restarted", {"restart": restart})


def _up() -> Path:
    return Path(settings.pg_passfile).expanduser().parent / "desk-cards-up"


def seen_up() -> None:
    """The cards' Slack is connected now. A file, so health reads it with
    the database down."""
    _up().touch()


def last_up() -> datetime | None:
    """When this Mac's cards were last connected; None where none are shown."""
    try:
        return datetime.fromtimestamp(_up().stat().st_mtime, UTC)
    except OSError:
        return None


def clock(at: datetime) -> str:
    """`at` as Tom reads it, in his zone."""
    from core.record import TZ

    return f"{at.astimezone(TZ):%H:%M on %B %-d}"


async def _reach(conn) -> dict[str, dict[str, Any]]:
    """Each watched Mac's latest `desk.reach`, with its row's `id`."""
    rows = await (
        await conn.execute(
            "SELECT DISTINCT ON (payload->>'host') id, payload FROM events "
            "WHERE task_id = %s AND type = 'desk.reach' ORDER BY payload->>'host', id DESC",
            (STREAM,),
        )
    ).fetchall()
    return {p["host"]: {**p, "id": n} for n, p in rows}


async def watched(
    conn, host: str, health: dict[str, Any] | None, unreachable: datetime | None, now: datetime
) -> None:
    """Record whether the cards `host` shows are up, when that changed.
    `health` is its report, None when it did not answer, since
    `unreachable`. A Mac never seen to show cards is left out."""
    was = (await _reach(conn)).get(host)
    if health is None:
        up = unreachable if was else None
    else:
        up = datetime.fromisoformat(health["cards"]) if health.get("cards") else None
    if up is None:
        return
    down = now - up > DOWN
    if was is None or was["up"] == down:
        await ledger.append(
            conn, STREAM, "desk.reach", {"host": host, "up": not down, "since": up.isoformat()}
        )


async def outage(conn) -> tuple[int, datetime] | None:
    """Cards of another Mac that are down and Tom was not told of: the row's
    id, and since when."""
    for r in (await _reach(conn)).values():
        if not r["up"] and not await _has(conn, "desk.told", {"reach": r["id"]}):
            return r["id"], datetime.fromisoformat(r["since"])
    return None


async def told(conn, reach: int) -> None:
    await ledger.append(conn, STREAM, "desk.told", {"reach": reach})
