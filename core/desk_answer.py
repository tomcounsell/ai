"""Tom's one-tap answers to Tom's Desk (docs/plans/desk-one-tap.md).

`record_desk_answer` is what every front end calls. An answer is a
`desk.answered` row on the `desk` stream: the item's key, the choice, its
words, who, the source, and the row's `at`. For `UNDO_S` it can be taken
back (`undo`, a `desk.undone` row); then `settle` writes its words in the
row's Decision cell, passes it to what waits on it (`desk.deliver`), and
marks it `desk.passed`. An item another Mac owns goes to that Mac's ledger
over ssh (`core desk answered`), and that Mac's bridge settles it there. A
Mac that cannot be reached takes it from the Sheet, as it takes a Decision
typed on the canvas (`desk.reconcile_laptop`); one passed both ways is
heard once.

`later` is no decision: nothing is written on the Sheet or passed on, and
the item is offered again the next day (Tom's zone)."""

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from core import desk, gws, ledger, remote
from core.settings import settings

log = logging.getLogger("valor.desk")

STREAM = "desk"
CHOICES = ("approve", "no", "later", "note")
UNDO_S = 10
# Tom, 2026-12-29: "Skip every tax item. No reminders about them."
TAX = re.compile(r"\b(tax|taxes|VAT|IRS|HMRC)\b", re.IGNORECASE)

Item = dict[str, str]  # a laptop row by `desk.LAPTOP_HEADER`, with its sheet `row`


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
    words: str
    next: Item | None  # the next open item


def face(item: Item) -> str:
    """What Tom reads on the item, as a digest: his answer is to this."""
    return hashlib.sha256(f"{item['Needed']}\n{item['Recommendation']}".encode()).hexdigest()[:16]


def words(choice: str, item: Item, note: str | None) -> str:
    """The answer as the waiting task reads it."""
    if choice == "note":
        return (note or "").strip()
    if choice == "approve":
        advice = item["Recommendation"]
        return "Approved." if advice in ("", "None given") else f"Approved: {advice}"
    return "No." if choice == "no" else "Later."


async def _items(google: desk.Google) -> list[Item]:
    rows, _ = await desk._table(desk.LAPTOP, desk.LAPTOP_HEADER, google)
    return [
        dict(zip(desk.LAPTOP_HEADER, r, strict=True)) | {"row": str(n)}
        for n, r in enumerate(rows, start=2)
        if r[desk.ASK_KEY]
    ]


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
    since, and a `later` only on the day Tom said it."""
    from core.record import TZ

    if a is None or a["since"] != item["Waiting since"]:
        return False
    return a["choice"] != "later" or a["at"].astimezone(TZ).date() == datetime.now(TZ).date()


def _open(items: list[Item], latest: dict[str, dict[str, Any]]) -> list[Item]:
    found = [
        i
        for i in items
        if not i["Decision"].strip()
        and not _answers(latest.get(i["Key"]), i)
        and not TAX.search(f"{i['Needed']} {i['Context']} {i['Project']}")
    ]
    return sorted(found, key=lambda i: (desk.priority(i["Priority"]), i["Waiting since"]))


async def open_items(conn, google: desk.Google = desk.own) -> list[Item]:
    """The items waiting on Tom's answer, most urgent first, then oldest."""
    return _open(await _items(google), await _latest(conn))


async def record_desk_answer(
    conn,
    key: str,
    choice: str,
    note: str | None = None,
    *,
    source: str,
    seen: str | None = None,
    google: desk.Google = desk.own,
) -> Recorded:
    """Tom's answer to the open item `key`, from the front end `source`.
    The same choice again is a no-op; another choice replaces one not yet
    passed on. `seen` is the `face` of the item he read. Raises `Gone`,
    `Changed` or `Passed`, with nothing recorded."""
    if choice not in CHOICES:
        raise ValueError(f"a choice is one of {', '.join(CHOICES)}")
    if choice == "note" and not (note or "").strip():
        raise ValueError("a note has words")
    items = await _items(google)
    item = next((i for i in items if i["Key"] == key), None)
    async with conn.transaction():
        await ledger.lock(conn, f"desk:{key}")
        latest = await _latest(conn)
        was = latest.get(key)
        standing = was if was and (item is None or _answers(was, item)) else None
        if standing and standing["choice"] == choice:
            return Recorded(False, standing["text"], next(iter(_open(items, latest)), None))
        if standing and standing["passed"]:
            raise Passed(key)
        if item is None or item["Decision"].strip():
            raise Gone(key)
        if seen is not None and seen != face(item):
            raise Changed(item)
        said = words(choice, item, note)
        answer = {
            "key": key,
            "choice": choice,
            "text": said,
            "by": "tom",
            "source": source,
            "needed": item["Needed"],
            "since": item["Waiting since"],
        }
        await ledger.append(conn, STREAM, "desk.answered", answer)
        latest = await _latest(conn)
    return Recorded(True, said, next(iter(_open(items, latest)), None))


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
    """The Decision cell, then what waits on the answer: here, or on the Mac
    whose item it is. Whether each was reached."""
    key = a["key"]
    mac, _, rest = key.partition(":")
    written = "handed" in a or await _write(a, google)
    if mac == settings.machine or not rest.startswith(("q:", "post:", "fact:")):
        decided = {"needed": a["needed"], "since": a["since"], "decision": a["text"]}
        await desk.deliver(conn, {key: decided}, set(), True)
        return {"sheet": written, "reached": True}
    sent = {k: a[k] for k in ("key", "choice", "text", "by", "source", "needed", "since")}
    sent["handed"] = f"{settings.machine}:{a['id']}"
    status, out = await ssh(remote.host(mac), f"{remote.KERNEL} desk answered", json.dumps(sent).encode())
    if status != 0:
        log.warning("%s did not take the answer to %s (%s)", mac, key, out.strip()[-200:])
        if not written:
            raise gws.Failed(f"neither {mac} nor the Sheet took the answer to {key}")
    return {"sheet": written, "reached": status == 0}


async def _write(a: dict[str, Any], google: desk.Google) -> bool:
    """The answer's words in its row's Decision cell; False when the row has
    gone, holds a Decision, or the Sheet did not take it."""
    try:
        row = next((i for i in await _items(google) if i["Key"] == a["key"]), None)
        if row is None or row["Decision"].strip():
            return False
        cell = f"'{desk.LAPTOP}'!J{row['row']}:J{row['row']}"
        await google(desk.VALUES, "batchUpdate", {"spreadsheetId": desk.SHEET},
                     {"valueInputOption": "RAW", "data": [{"range": cell, "values": [[a["text"]]]}]})  # fmt: skip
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


async def carded(conn, item: Item, channel: str, ts: str, opened: bool) -> None:
    """Record how the card for `item` stands."""
    card = {"key": item["Key"], "channel": channel, "ts": ts, "item": item, "open": opened}
    await ledger.append(conn, STREAM, "desk.card", card)
