"""Tom's one-tap answers to Tom's Desk: `core/desk_answer.py` over a real
ledger and a fake Sheet, and its Slack cards (`bridges/slack/cards.py`)
over a fake wire. Live spend: none."""

import asyncio
import copy
import json
import os
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from aiohttp import web

from bridges.slack import cards as slack_cards
from bridges.slack.wire import Refused, SlackWire
from core import broker, db, desk, desk_answer, gws, ledger, remote, tasks
from core.settings import settings
from tests import bridges
from tests.ports import listen
from tests.test_desk import Google
from tests.test_record import SPEC, _wakes, session_brief

TEAM, TOM = "T1", "U42"
DM = f"{TEAM}/{TOM}"
FAR = "Valor the Bravo"
NEEDED, LINK, HOLD = map(desk.LAPTOP_HEADER.index, ("Needed", "Answer here", "Hold"))


def run(coro):
    return asyncio.run(coro)


def row(key, needed="Approve the copy", rank="2", since="2026-12-28 10:00:00", hold="", **more):
    """An Items card row, rated as Priority `rank` was; on `hold`, an FYI line."""
    urgent, important = desk.RATED[rank]
    r = dict.fromkeys(desk.ITEMS_HEADER, "") | {
        "Key": key, "Urgent": urgent, "Important": important, "Type": "FYI" if hold else "Approve",
        "Title": needed, "Question": needed, "Options": "ship it | Not yet", "Proposed": "ship it",
        "Links": "Thread: https://slack.com/archives/C1/p1", "Project": "a", "Asked since": since,
    }  # fmt: skip
    assert set(more) <= set(r)
    return list((r | more).values())


def sheet(*rows):
    g = Google()
    g.tabs[desk.ITEMS] = [list(desk.ITEMS_HEADER), *map(list, rows)]
    return g


def decision(g, n=2):
    """The words of the answer on the sheet's `n`th line, as the reconcile reads them."""
    r = g.tabs[desk.ITEMS][n - 1]
    item = dict(zip(desk.ITEMS_HEADER, r + [""] * (len(desk.ITEMS_HEADER) - len(r))))
    return desk.answer_words(item) if desk.answered(item) else ""


async def rows(conn, kind):
    return [r["payload"] for r in await ledger.read(conn, desk_answer.STREAM) if r["type"] == kind]


@pytest.fixture
def now(monkeypatch):
    """No time to undo in: an answer is due at once."""
    monkeypatch.setattr(desk_answer, "UNDO_S", 0)


@pytest.fixture
def delivered(monkeypatch):
    got = []

    async def deliver(conn, decided, macs, mine):
        got.append(decided)

    monkeypatch.setattr(desk, "deliver", deliver)
    return got


async def tap(conn, g, key, choice, note=None, source="slack", **kw):
    return await desk_answer.record_desk_answer(conn, key, choice, note, source=source, google=g, **kw)


def test_an_answer_is_logged_written_on_its_row_passed_on_once_and_the_next_item_returned(
    fresh, tmp_path, now, delivered
):
    g = sheet(row("m-test:q:t1:q1", rank="1"), row("m-test:q:t2:q1", "Second", rank="3"),
              row("m-test:q:t3:q1", "Older of the twos", since="2026-12-01 10:00:00"),
              row("m-test:q:t4:q1", "File the US tax return", rank="1"))  # fmt: skip

    async def go():
        async with await db.connect(fresh) as conn:
            first = await tap(conn, g, "m-test:q:t1:q1", "approve")
            again = await tap(conn, g, "m-test:q:t1:q1", "approve", source="pushcut")
            logged = await rows(conn, "desk.answered")
            await desk_answer.settle(conn, g)
            await desk_answer.settle(conn, g)
            after = await tap(conn, g, "m-test:q:t1:q1", "approve", source="pushcut")
            with pytest.raises(desk_answer.Passed):
                await tap(conn, g, "m-test:q:t1:q1", "no")
            return first, again, after, logged, [i["Key"] for i in await desk_answer.open_items(conn, g)]

    with bridges.operator(tmp_path):
        first, again, after, logged, left = run(go())
    assert first.new and first.words == "ship it" and first.next["Key"] == "m-test:q:t3:q1"
    assert not again.new and again.next == first.next and not after.new
    assert len(logged) == 1
    assert (logged[0]["by"], logged[0]["source"], logged[0]["choice"]) == ("tom", "slack", "approve")
    # The pair: the card's words, verbatim, and the button Tom chose, as the row got it (a card posted
    # before the buttons were worded: its Approve the proposal it sat under); nothing in between.
    said = logged[0]["said"]
    assert (said["shown"], said["gave"], said["chose"], said["by"]) == (
        "Approve the copy\n\nValor recommends: ship it\n\nButtons: ship it | Not yet", "ship it", True, "Tom")
    assert logged[0]["text"] == ledger.heard(said) and logged[0]["words"] == "Approved: ship it"
    assert decision(g) == "Approved: ship it" and decision(g, 3) == ""
    first_row = dict(zip(desk.ITEMS_HEADER, g.tabs[desk.ITEMS][1]))
    assert (first_row["Answer"], first_row["Answered by"], first_row["Answered where"]) == (
        "ship it",
        "Tom",
        "Slack",
    )
    assert first_row["Answered at"].endswith("Z") and first_row["Question"] == "Approve the copy"
    assert [list(d) for d in delivered] == [["m-test:q:t1:q1"]]
    assert left == ["m-test:q:t3:q1", "m-test:q:t2:q1"]  # by priority then age; the tax item is left out


def test_a_waiting_session_hears_the_answer_and_the_watch_reading_it_off_the_sheet_says_nothing_more(
    fresh, tmp_path, now
):
    with bridges.operator(tmp_path, operator_slack_ids=(DM,)):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"slack:{DM}"'))

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", DM, tmp_path / "s", channel="slack"))
                await ledger.append(conn, s, "effect.outcome", {"effect_id": "e", "kind": "done", "result": {
                    "sent": [{"channel": "slack", "chat_id": DM, "message_id": "1797000000.1",
                              "thread_ts": "1796900000.1", "conversation": "D9"}]}})  # fmt: skip
                await _wakes(conn, s, "1797000000.1", "Tom: long pages?\nRecommend: yes")
                asked = await desk.asks(conn)
                g = sheet()
                await desk.reconcile_items({settings.machine: asked}, g)
                await tap(conn, g, asked[0][desk.ASK_KEY], "note", "yes, but shorter")
                await desk_answer.settle(conn, g)
                # The watch reads the answer Slack wrote, its ask still live: the same record.
                decided = await desk.reconcile_items({settings.machine: asked}, g)
                await desk.deliver(conn, decided, set(), True)
                heard = [r["payload"] for r in await ledger.read(conn, s) if r["type"] == "child.reported"]
                left = await desk.asks(conn)
            # The incident's own path: work started from a Desk answer names its report, and its Brief
            # holds the pair verbatim and goes no further (the one resolver, `record.answer_pair`).
            from tools import chat_tasks

            async with await db.connect(fresh) as conn:
                start = chat_tasks.TaskStart(await tasks.brief(conn, s), fresh)
            got = await start.perform(broker.Action("task.start", "work", {
                "instruction": "Shorten the pages", "by": "tom", "from": f"report:{heard[0]['about_key']}"}), "k1")  # fmt: skip
            async with await db.connect(fresh) as conn:
                brief = await tasks.brief(conn, got["task_id"])
            return decided, heard, left, brief

        decided, heard, left, brief = run(go())
    assert brief.context.startswith("Decided by Tom, verbatim; this task goes no further than these words:\nShown to Tom")
    assert brief.context.endswith("Tom wrote:\nyes, but shorter\n" + ledger.REACH)
    assert [d["decision"] for d in decided.values()] == ["yes, but shorter"]
    assert len(heard) == 1  # once, by the tap and by the Sheet
    text = heard[0]["text"]
    assert text.startswith("Shown to Tom (Tom's Desk, Slack card, ")
    text, named = text.rsplit("\n", 1)
    assert text.endswith("\nTom: long pages?\n\nValor recommends: yes\n\nButtons: yes | Not yet\nTom wrote:\nyes, but shorter\n" + ledger.REACH)
    assert named == f"Its record, for --from or --answer: report:{heard[0]['about_key']}" and heard[0]["said"]
    assert left == []


def test_an_undo_in_time_leaves_nothing_and_one_too_late_says_so(fresh, tmp_path, monkeypatch, delivered):
    g, key = sheet(row("m-test:q:t1:q1")), "m-test:q:t1:q1"

    async def go():
        async with await db.connect(fresh) as conn:
            await tap(conn, g, key, "approve")
            await desk_answer.settle(conn, g)  # not due yet
            early = list(delivered)
            assert decision(g) == ""  # nothing on the row while it can be taken back
            undone = await desk_answer.undo(conn, key, source="slack")
            open_again = await desk_answer.open_items(conn, g)
            await tap(conn, g, key, "approve")  # the same answer, after an undo, is a new one
            changed = await tap(conn, g, key, "no")
            monkeypatch.setattr(desk_answer, "UNDO_S", 0)
            await desk_answer.settle(conn, g)
            return early, undone, open_again, changed, await desk_answer.undo(conn, key, source="slack")

    with bridges.operator(tmp_path):
        early, undone, open_again, changed, late = run(go())
    assert early == [] and undone and len(open_again) == 1
    assert changed.new and [d[key]["decision"] for d in delivered] == ["Not yet."]
    assert decision(g) == "Not yet." and late is False


def test_later_passes_nothing_on_and_comes_back_the_next_day(fresh, tmp_path, now, delivered, monkeypatch):
    g = sheet(row("m-test:q:t1:q1"))

    async def go():
        async with await db.connect(fresh) as conn:
            got = await tap(conn, g, "m-test:q:t1:q1", "later")
            await desk_answer.settle(conn, g)
            today = await desk_answer.open_items(conn, g)
            real = desk_answer._latest

            async def yesterday(conn):
                return {k: a | {"at": a["at"] - desk_answer.timedelta(days=1)}
                        for k, a in (await real(conn)).items()}  # fmt: skip

            monkeypatch.setattr(desk_answer, "_latest", yesterday)
            return got, today, await desk_answer.open_items(conn, g)

    with bridges.operator(tmp_path):
        got, today, tomorrow = run(go())
    assert got.next is None and today == [] and len(tomorrow) == 1
    assert delivered == [] and decision(g) == ""


def test_an_unknown_a_decided_and_a_reworded_item_record_nothing_and_a_new_wait_is_open(
    fresh, tmp_path, now, delivered
):
    key = "m-test:post:slack:C1:1"
    g = sheet(row(key), row("m-test:q:t2:q1", Answer="typed on the canvas"))

    async def go():
        async with await db.connect(fresh) as conn:
            for k in ("m-test:q:nope:q1", "m-test:q:t2:q1"):
                with pytest.raises(desk_answer.Gone):
                    await tap(conn, g, k, "approve")
            with pytest.raises(desk_answer.Changed) as e:
                await tap(conn, g, key, "approve", seen="what it said before")
            with pytest.raises(ValueError):
                await tap(conn, g, key, "note", " ")
            none = await rows(conn, "desk.answered")
            await tap(conn, g, key, "approve", seen=desk_answer.face(e.value.item))
            await desk_answer.settle(conn, g)
            g.tabs[desk.ITEMS].append(row(f"{key}#2", since="2026-12-29 09:00:00"))  # a nudge set since
            return (
                none,
                await desk_answer.open_items(conn, g),
                (await tap(conn, g, f"{key}#2", "approve")).new,
            )

    with bridges.operator(tmp_path):
        none, reopened, new = run(go())
    assert none == [] and [i["Key"] for i in reopened] == [f"{key}#2"] and new


def test_another_macs_item_goes_to_that_mac_and_waits_for_the_sheet_when_it_cannot_be_reached(
    fresh, tmp_path, now, delivered
):
    up, down = f"{FAR}:q:t1:q1", f"{FAR}:q:t2:q1"
    g = sheet(row(up), row(down))
    sent = []

    async def ssh(host, command, stdin):
        sent.append((host, command, json.loads(stdin)))
        return (0, "") if sent[-1][2]["key"] == up else (remote.NO_ROUTE, "no route")

    async def no_sheet(*a):
        raise gws.Failed("no network")

    async def go():
        async with await db.connect(fresh) as conn:
            await tap(conn, g, up, "approve")
            await tap(conn, g, down, "approve")
            await desk_answer.settle(conn, no_sheet, ssh)
            first = {p["key"]: p for p in await rows(conn, "desk.passed")}
            await desk_answer.settle(conn, g, ssh)
            return first, {p["key"]: p for p in await rows(conn, "desk.passed")}

    with bridges.operator(tmp_path):
        first, passed = run(go())
    assert list(first) == [up]  # neither way took the other: tried again
    assert (passed[down]["sheet"], passed[down]["reached"]) == (True, False)
    assert sent[0][0] == "valor-the-bravo" and sent[0][1].endswith("core desk answered")
    assert delivered == []

    async def far():
        async with await db.connect(fresh) as conn:
            await desk_answer.hand_in(conn, sent[0][2])
            await desk_answer.hand_in(conn, sent[0][2])
            await desk_answer.settle(conn, no_sheet, ssh)
            return len([r for r in await rows(conn, "desk.answered") if "handed" in r])

    with bridges.operator(tmp_path):
        bridges_far = bridges.configure(machine=FAR)
        with bridges_far:
            assert run(far()) == 1
    assert [d[up]["decision"] for d in delivered] == ["Approved: ship it"]
    # The pair goes with it, so that Mac passes on what Tom read and tapped, not words built there.
    assert sent[0][2]["said"]["gave"] == "ship it" and delivered[0][up]["said"] == sent[0][2]["said"]
    # The Mac it could not reach takes it off the Sheet: the row Slack wrote is still his tap, its button.
    written = dict(zip(desk.ITEMS_HEADER, g.tabs[desk.ITEMS][2]))
    assert (written["Answer"], written["Answered where"]) == ("ship it", "Slack")
    off_sheet = desk.said_of(written)
    assert (off_sheet["gave"], off_sheet["chose"], off_sheet["shown"]) == ("ship it", True, sent[0][2]["said"]["shown"])


INCIDENT = {
    "needed": "Decide the client slice's two read grants and two last-page choices",
    "Context": "The proposal's first slice: a start read and a finish read beside each turn.",
    "Proposed": (
        "Grant both read grants for the slice; grade client messages after they go; cover the client "
        "plus Valor's deliveries to Tom."
    ),
}
INCIDENT["Options"] = f"{INCIDENT['Proposed']} | Not yet"


def test_the_incident_card_tapped_passes_on_what_tom_read_and_the_button_and_never_approved_words(
    fresh, tmp_path, now, delivered
):
    """Tom, Slack DM thread 1798619625.579599, 2026-12-30, 08:47 UTC: "the exact words in and out of the
    human that decided at the time". The card of 2026-12-29, replayed: what waits on it hears the card's
    words and the button, never "Approved: <the recommendation>" or the recommendation as Tom's words."""
    key = "m-test:q:t1:q1"
    g = sheet(row(key, **INCIDENT))

    async def go():
        async with await db.connect(fresh) as conn:
            await tap(conn, g, key, "approve")
            await desk_answer.settle(conn, g)

    with bridges.operator(tmp_path):
        run(go())
    (d,) = [x[key] for x in delivered]
    text = ledger.heard(d["said"])
    assert text.startswith("Shown to Tom (Tom's Desk, Slack card, ")
    assert text.endswith(
        f"):\n{INCIDENT['needed']}\n\n{INCIDENT['Context']}\n\nValor recommends: {INCIDENT['Proposed']}\n\n"
        f"Buttons: {INCIDENT['Options']}\n"
        f'Tom chose the button "{INCIDENT["Proposed"]}".\n{ledger.REACH}'
    )
    assert "Approved: " not in text and "Tom wrote:" not in text


def test_a_question_answered_by_a_tap_and_read_again_off_the_sheet_is_answered_once_with_the_pair(
    fresh, tmp_path, now
):
    """The tap and the Sheet bring one answer: the task's question is answered once, with the pair, and no
    report says its ask was gone."""
    from tests.test_board import ask

    async def go():
        async with await db.connect(fresh) as conn:
            task = await tasks.start(conn, tasks.Brief(instruction="work"))
        q = await ask(fresh, task, "Ship it?")
        key = f"{settings.machine}:q:{task}:{q}"
        g = sheet(row(key, "Ship it?"))
        async with await db.connect(fresh) as conn:
            await tap(conn, g, key, "approve")
            await desk_answer.settle(conn, g)
            decided = await desk.reconcile_items({settings.machine: []}, g)
            await desk.deliver(conn, decided, set(), True)
            got = await ledger.read(conn, task)
            # The Sheet's copy is found as the tap's answer, by its identity, so it is not reported as gone.
            (d,) = decided.values()
            gone = not await desk._answered(conn, task, q, d["decision"], d["said"])
        return got, gone

    with bridges.operator(tmp_path):
        rows_, gone = run(go())
    (answered,) = [r["payload"] for r in rows_ if r["type"] == "question.answered"]
    assert answered["said"]["gave"] == "ship it" and answered["text"] == ledger.heard(answered["said"])
    assert answered["provenance"]["via"] == desk.VIA and not gone


def test_a_field_the_card_cut_is_kept_whole_and_the_taps_pair_says_where_it_was_cut(fresh, tmp_path, now, delivered):
    """One renderer (`desk.shown`): the tap and the Sheet keep the same, whole words; the card shows them cut at
    600 characters, and only the tap's pair, the card's, says so."""
    key, long = "m-test:q:t1:q1", "word " * 200
    g = sheet(row(key, Context=long.strip()))
    item = dict(zip(desk.ITEMS_HEADER, g.tabs[desk.ITEMS][1])) | {"row": "2"}

    async def go():
        async with await db.connect(fresh) as conn:
            await desk_answer.record_desk_answer(conn, key, "approve", source="slack", google=g,
                                                 cut=slack_cards.cut(item), cut_at=slack_cards.CUT)  # fmt: skip
            await desk_answer.settle(conn, g)

    with bridges.operator(tmp_path):
        run(go())
    (d,) = [x[key] for x in delivered]
    said = d["said"]
    assert said["shown"] == desk.shown(item) and long.strip() in said["shown"]
    assert said["cut"] == ["Context"] and slack_cards.cut(dict(item, Context="short")) == ()
    assert "The card cut Context at 600 characters; the rest was behind Open the thread." in ledger.heard(said)
    written = dict(zip(desk.ITEMS_HEADER, g.tabs[desk.ITEMS][1]))
    assert desk.said_of(written)["shown"] == said["shown"] and desk.said_of(written)["cut"] == []
    shown = "".join(e["text"] for e in slack_cards.blocks(item, "f")[0]["elements"][0]["elements"] if "text" in e)
    assert shown.startswith("Approve the copy\n") and "…" in shown and len(shown) < len(said["shown"])


# -- the Slack cards ------------------------------------------------------------------------


class Wire:
    team_id = TEAM

    def __init__(self):
        self.shown: dict[str, tuple] = {}  # ts -> (text, blocks)
        self.views = []
        self.up = True
        self.user_id = "UVALOR"
        self.dm: list[dict] = []  # Valor's plain posts in Tom's DM
        self.links: dict[tuple, str] = {}  # (channel, ts) -> the workspace's own link to it
        self.asked: list[tuple] = []
        self.uploads: list[tuple] = []  # (channel, name, bytes, thread_ts)

    async def upload(self, channel, name, data, *, thread_ts):
        self.uploads.append((channel, name, data, thread_ts))
        return f"F{len(self.uploads)}"

    async def message_link(self, channel, ts):
        self.asked.append((channel, ts))
        if (channel, ts) not in self.links:
            raise Refused("channel_not_found")
        return self.links[channel, ts]

    async def connected(self):
        return self.up

    async def history(self, channel, *, oldest):
        return [m for m in self.dm if float(m["ts"]) >= float(oldest)], None

    async def post(self, channel, text, *, thread_ts, metadata):
        self.dm.append({"user": self.user_id, "text": text, "ts": str(time.time())})

    async def open_im(self, user):
        return f"D-{user}"

    async def post_blocks(self, channel, text, blocks):
        ts = f"{1797000000 + len(self.shown)}.0"
        self.shown[ts] = (text, blocks)
        return ts

    async def update(self, channel, ts, text, blocks):
        self.shown[ts] = (text, blocks)

    async def open_view(self, trigger, view):
        self.views.append(view)

    def buttons(self, ts):
        return {b["action_id"].partition(":")[2]: b["value"] for block in self.shown[ts][1]
                if block["type"] == "actions" for b in block["elements"]}  # fmt: skip

    def said(self, ts):
        text = next(b for b in self.shown[ts][1] if b["type"] == "rich_text")
        return "".join(e["text"] for e in text["elements"][0]["elements"])

    def link(self, ts):
        text = next(b for b in self.shown[ts][1] if b["type"] == "rich_text")
        return next((e["url"] for e in text["elements"][0]["elements"] if e["type"] == "link"), "")

    def heading(self, ts):
        return next((b["text"]["text"] for b in self.shown[ts][1] if b["type"] == "header"), "")

    def kinds(self, ts):
        return [b["type"] for b in self.shown[ts][1]]


def board(fresh, g, monkeypatch):
    @asynccontextmanager
    async def conn():
        async with await db.connect(fresh) as c:
            yield c

    for name in ("record_desk_answer", "open_items", "waiting", "settle"):
        real = getattr(desk_answer, name)
        monkeypatch.setattr(desk_answer, name, lambda *a, _r=real, **k: _r(*a, **{"google": g, **k}))
    w = Wire()
    return slack_cards.Cards({TEAM: w}, SimpleNamespace(
        desk=desk_answer, desk_chat=DM, conn=conn, operators=(DM,))), w  # fmt: skip


def press(w, ts, choice, user=TOM):
    return {"type": "block_actions", "user": {"id": user}, "trigger_id": "x",
            "container": {"message_ts": ts, "channel_id": f"D-{TOM}"},
            "actions": [{"action_id": f"desk:{choice}", "value": w.buttons(ts)[choice],
                         "action_ts": "1797000000.0"}]}  # fmt: skip


A, B = "1797000000.0", "1797000001.0"
ALL = {"pick:0", "pick:1", "later", "note"}


def test_a_tap_shows_the_answer_with_undo_posts_the_next_and_then_passes_it_on(
    fresh, tmp_path, monkeypatch, delivered
):
    monkeypatch.setattr(desk_answer, "UNDO_S", 0.3)
    g = sheet(row("m-test:q:t1:q1", "First", rank="1"), row("m-test:q:t2:q1", "Second"))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        await cards.tick()
        assert list(w.shown) == [A] and set(w.buttons(A)) == ALL  # one card at a time
        await cards.tap(w, press(w, A, "pick:0", user="USOMEONE"))
        assert set(w.buttons(A)) == ALL
        tapped = press(w, A, "pick:0")
        first = asyncio.create_task(cards.tap(w, tapped))
        second = asyncio.create_task(cards.tap(w, tapped))  # Slack, or Tom, twice
        while len(w.shown) < 2:
            await asyncio.sleep(0.01)
        assert set(w.buttons(A)) == {"undo"} and "You answered: ship it" in w.said(A)
        assert set(w.buttons(B)) == ALL and w.shown[B][0] == "Second" and delivered == []
        await asyncio.gather(first, second)

    with bridges.operator(tmp_path):
        run(go())
    assert list(w.shown) == [A, B] and w.buttons(A) == {}
    assert [d["m-test:q:t1:q1"]["decision"] for d in delivered] == ["Approved: ship it"]


def test_undo_reopens_the_card_and_closes_the_one_shown_after_it(fresh, tmp_path, monkeypatch, delivered):
    monkeypatch.setattr(desk_answer, "UNDO_S", 0.3)
    g = sheet(row("m-test:q:t1:q1", "First", rank="1"), row("m-test:q:t2:q1", "Second"))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        tapped = asyncio.create_task(cards.tap(w, press(w, A, "pick:1")))
        while len(w.shown) < 2 or "undo" not in w.buttons(A):
            await asyncio.sleep(0.01)
        await cards.tap(w, press(w, A, "undo"))
        await tapped
        assert set(w.buttons(A)) == ALL and w.buttons(B) == {} and delivered == []
        await cards.tap(w, press(w, A, "pick:0"))

    with bridges.operator(tmp_path):
        run(go())
    assert len(w.shown) == 3 and set(w.buttons("1797000002.0")) == ALL
    assert [d["m-test:q:t1:q1"]["decision"] for d in delivered] == ["Approved: ship it"]


def test_an_answer_changed_after_an_undo_never_shows_the_first_and_keeps_its_undo(
    fresh, tmp_path, monkeypatch, delivered
):
    monkeypatch.setattr(desk_answer, "UNDO_S", 1.0)
    g = sheet(row("m-test:q:t1:q1", "First"))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        first = asyncio.create_task(cards.tap(w, press(w, A, "pick:0")))
        while "undo" not in w.buttons(A):
            await asyncio.sleep(0.01)
        await cards.tap(w, press(w, A, "undo"))
        await asyncio.sleep(0.2)
        second = asyncio.create_task(cards.tap(w, press(w, A, "pick:1")))
        while "undo" not in w.buttons(A):  # the no is in, however slow the run
            await asyncio.sleep(0.01)
        assert not first.done()
        await first  # the approve's wait ends while the no can still be taken back
        assert set(w.buttons(A)) == {"undo"} and "You answered: No" in w.said(A)
        assert "Approved" not in w.said(A) and delivered == []
        await second

    with bridges.operator(tmp_path):
        run(go())
    assert w.buttons(A) == {} and "You answered: No" in w.said(A)
    assert [d["m-test:q:t1:q1"]["decision"] for d in delivered] == ["Not yet."]


def test_words_come_through_the_modal_and_an_item_answered_elsewhere_retires_its_card(
    fresh, tmp_path, monkeypatch, now, delivered
):
    g = sheet(row("m-test:q:t1:q1", "First", rank="1"), row("m-test:q:t2:q1", "Second"))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        await cards.tap(w, press(w, A, "note"))
        view = w.views[0]
        await cards.tap(w, {"type": "view_submission", "user": {"id": TOM}, "view": {
            **view, "state": {"values": {"note": {"note": {"value": "only the first half"}}}}}})  # fmt: skip
        g.tabs[desk.ITEMS][2] = [""] * 11  # the second is answered in its thread
        cards._looked = float("-inf")
        await cards.tick()

    with bridges.operator(tmp_path):
        run(go())
    assert [d["m-test:q:t1:q1"]["decision"] for d in delivered] == ["only the first half"]
    assert w.buttons(B) == {} and "No longer waiting on you." in w.said(B)


def test_a_tap_that_could_not_be_recorded_keeps_its_buttons(fresh, tmp_path, monkeypatch):
    cards, w = board(fresh, sheet(row("m-test:q:t1:q1")), monkeypatch)

    async def go():
        await cards.tick()

        async def fails(*a, **k):
            raise gws.Failed("no network")

        monkeypatch.setattr(desk_answer, "record_desk_answer", fails)
        await cards.tap(w, press(w, A, "pick:0"))

    with bridges.operator(tmp_path):
        run(go())
    assert set(w.buttons(A)) == ALL and slack_cards.FAILED in w.said(A)


def test_a_tap_over_the_socket_is_acked_and_recorded(fresh, tmp_path, monkeypatch, now, delivered):
    """The real wire (`slack_sdk`'s Socket Mode client) against a local Slack."""
    calls, acks, sockets = [], [], []

    async def api(request):
        method = request.match_info["method"]
        body = (
            await request.json() if request.content_type == "application/json" else dict(await request.post())
        )
        calls.append((method, body))
        said = {
            "auth.test": {"team_id": TEAM, "user_id": "UVALOR"},
            "apps.connections.open": {"url": f"ws://127.0.0.1:{port}/socket"},
            "conversations.open": {"channel": {"id": "D9"}},
            "chat.postMessage": {"ts": A},
        }
        return web.json_response({"ok": True, **said.get(method, {})})

    async def socket(request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        sockets.append(ws)
        await ws.send_json({"type": "hello"})
        async for m in ws:
            acks.append(json.loads(m.data)["envelope_id"])
        return ws

    port = listen()

    async def go():
        app = web.Application()
        app.router.add_post("/api/{method}", api)
        app.router.add_get("/socket", socket)
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
        cards, _ = board(fresh, sheet(row("m-test:q:t1:q1")), monkeypatch)
        wire = SlackWire("xapp-x", "xoxp-x", team=TEAM, base_url=f"http://127.0.0.1:{port}/api/")
        cards.wires = {TEAM: wire}

        async def ignore(*a):
            pass

        await wire.connect(ignore, lambda: None, lambda p: cards.tap(wire, p))
        try:
            await cards.tick()
            posted = next(b for m, b in calls if m == "chat.postMessage")
            button = next(b for b in posted["blocks"] if b["type"] == "actions")["elements"][0]
            await sockets[0].send_json({"type": "interactive", "envelope_id": "e1", "payload": {
                "type": "block_actions", "user": {"id": TOM}, "container": {"message_ts": A, "channel_id": "D9"}, "trigger_id": "x",
                "actions": [{**button, "action_ts": str(time.time())}]}})  # fmt: skip
            async with asyncio.timeout(5):
                while not delivered:
                    await asyncio.sleep(0.01)
        finally:
            await wire.close()
            await runner.cleanup()

    with bridges.operator(tmp_path):
        run(go())
    assert acks == ["e1"] and next(b for m, b in calls if m == "chat.update")["ts"] == A
    assert [d["m-test:q:t1:q1"]["decision"] for d in delivered] == ["Approved: ship it"]


# -- the bridge down ------------------------------------------------------------------------


def ago(minutes):
    return datetime.now(UTC) - timedelta(minutes=minutes)


@pytest.fixture
def beat(tmp_path, monkeypatch):
    """The file that says when the cards were last up; `beat(minutes)` sets it that long ago."""
    path = tmp_path / "desk-cards-up"
    monkeypatch.setattr(desk_answer, "_up", lambda: path)

    def was(minutes):
        path.touch()
        os.utime(path, (ago(minutes).timestamp(),) * 2)

    return was


async def round_(cards):
    """One tick of the bridge."""
    await cards.beat()
    await cards.tick()


def test_a_card_says_what_an_unheard_tap_looks_like_until_it_is_answered(
    fresh, tmp_path, monkeypatch, delivered
):
    """Slack shows its own warning sign beside a button whose tap reached no socket, and keeps no copy of the
    tap; the card itself says that it has not changed."""
    cards, w = board(fresh, sheet(row("m-test:q:t1:q1")), monkeypatch)
    monkeypatch.setattr(desk_answer, "UNDO_S", 0.1)

    def hints(ts):
        return [b["elements"][0]["text"] for b in w.shown[ts][1] if b["type"] == "context"]

    async def go():
        await cards.tick()
        before = hints(A)
        await cards.tap(w, press(w, A, "pick:0"))
        return before

    with bridges.operator(tmp_path):
        assert run(go()) == [slack_cards.HINT]
    assert hints(A) == []


def test_back_after_a_gap_the_open_card_is_asked_again_once(fresh, tmp_path, monkeypatch, beat):
    g = sheet(row("m-test:q:t1:q1", "First"))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await round_(cards)
        w.up = False
        await round_(cards)
        g.tabs[desk.ITEMS].append(row("m-test:q:t2:q1", "More urgent", rank="1"))
        assert list(w.shown) == [A]
        w.up = True
        await round_(cards)
        await round_(cards)

    with bridges.operator(tmp_path):
        run(go())
    assert list(w.shown) == [A, B] and w.buttons(A) == {} and slack_cards.AGAIN in w.said(A)
    assert w.shown[B][0] == "First" and set(w.buttons(B)) == ALL  # the same item, not the next
    assert w.dm == []  # under 30 minutes: nothing said


def test_a_restart_asks_again_only_when_the_bridge_was_away(fresh, tmp_path, monkeypatch, beat):
    g = sheet(row("m-test:q:t1:q1"))

    async def go(minutes, w=None):
        cards, new = board(fresh, g, monkeypatch)
        if w is not None:
            cards.wires[TEAM] = w
        beat(minutes)
        await round_(cards)
        return w or new

    with bridges.operator(tmp_path):
        w = run(go(0))
        assert len(run(go(1, w)).shown) == 1
        assert len(run(go(10, w)).shown) == 2


@pytest.mark.parametrize("minutes, said", [(29, 0), (31, 1)])
def test_back_after_more_than_thirty_minutes_valor_says_so_once(
    fresh, tmp_path, monkeypatch, beat, minutes, said
):
    cards, w = board(fresh, sheet(), monkeypatch)
    beat(minutes)

    async def go():
        await round_(cards)
        await round_(cards)

    with bridges.operator(tmp_path):
        run(go())
    assert len(w.dm) == said
    if said:
        assert w.dm[0]["text"].startswith(slack_cards.OFF) and "are back now" in w.dm[0]["text"]


def test_the_mac_that_watches_says_the_cards_are_down_once_and_the_one_back_does_not_repeat_it(
    fresh, tmp_path, monkeypatch, beat
):
    """The watching Mac shows no cards itself. The outage stays one outage when the Mac stops answering."""
    far, w = board(fresh, sheet(), monkeypatch)
    far.kernel.desk_chat = None
    down = ago(45)

    async def look(health, unreachable=None):
        async with await db.connect(fresh) as conn:
            await desk_answer.watched(conn, "main", health, unreachable, datetime.now(UTC))
        await round_(far)

    async def go():
        await look(None, ago(90))  # not known to show cards
        await look({"cards": None})
        await look({"cards": ago(1).isoformat()})
        await look({"cards": ago(20).isoformat()})
        assert w.dm == []
        w.up = False
        await look({"cards": down.isoformat()})  # this Mac has no Slack either: kept until it has
        w.up = True
        await round_(far)
        await look({"cards": down.isoformat()})
        await look(None, ago(35))
        assert len(w.dm) == 1 and "until they are back" in w.dm[0]["text"]
        main, _ = board(fresh, sheet(), monkeypatch)
        main.wires[TEAM] = w
        beat(45)
        await round_(main)
        assert len(w.dm) == 1
        await look({"cards": ago(0).isoformat()})
        w.dm.clear()
        await look({"cards": ago(40).isoformat()})  # a new outage
        assert len(w.dm) == 1

    with bridges.operator(tmp_path):
        run(go())


def test_a_tap_the_ledger_cannot_take_or_does_not_know_says_so_on_its_card(
    fresh, tmp_path, monkeypatch, beat
):
    cards, w = board(fresh, sheet(row("m-test:q:t1:q1")), monkeypatch)
    real = cards.kernel.conn

    @asynccontextmanager
    async def none():
        raise OSError("no database")
        yield

    def text(ts):
        return w.shown[ts][1][0]["text"]["text"]

    async def go():
        await round_(cards)
        tapped = press(w, A, "pick:0")
        cards.kernel.conn = none
        await cards.tap(w, tapped)
        assert text(A) == slack_cards.MISSED
        cards.kernel.conn = real
        await round_(cards)
        assert set(w.buttons(B)) == ALL
        tapped["container"]["message_ts"] = "1.0"  # posted, its record lost
        await cards.tap(w, tapped)
        assert text("1.0") == slack_cards.OLD

    with bridges.operator(tmp_path):
        run(go())


# -- the watch rewriting the tab ------------------------------------------------------------


def mine(*rows):
    return {"m-test": [list(r) for r in rows]}


def asked(key, needed="Approve the copy", since="2026-12-28 10:00:00", hold=""):
    """An ask row, as a Mac saves it, for the reconcile to put on Items."""
    r = dict.fromkeys(desk.LAPTOP_HEADER, "") | {
        "Needed": needed, "Recommendation": "ship it", "Project": "a", "Waiting since": since,
        "Answer here": "https://slack.com/archives/C1/p1", "Key": key, "Priority": "2", "Hold": hold,
    }  # fmt: skip
    return list(r.values())


def test_an_answer_tapped_on_the_canvas_while_the_watch_rewrites_its_row_is_kept_and_taken(tmp_path):
    key = "m-test:q:t1:q1"
    g = sheet(row(key))
    answer = desk.ITEMS_HEADER.index("Answer")

    async def typing(service, verb, params, body):
        got = copy.deepcopy(await g(service, verb, params, body))
        if verb == "get":  # Tom taps while the run is between its read and its write
            g.tabs[desk.ITEMS][1][answer] = "ship it"
        return got

    async def go():
        decided = await desk.reconcile_items(mine(asked(key, "Reworded")), typing)
        assert decided == {} and decision(g) == "Approved: ship it"  # A to R written, S kept
        return await desk.reconcile_items(mine(asked(key, "Reworded again")), g)

    with bridges.operator(tmp_path):
        assert run(go())[key] == {
            "needed": "Reworded",
            "since": "2026-12-28 10:00:00",
            "decision": "Approved: ship it",
            "said": desk.said_of(dict(zip(desk.ITEMS_HEADER, g.tabs[desk.ITEMS][1])) | {"row": "2"}),
            "row": "2",
            "answer": "ship it",
            "hand": "",
        }
    assert g.tabs[desk.ITEMS][1][desk.ITEMS_HEADER.index("Question")] == "Reworded"  # answered: the record


def test_no_rewrite_brings_back_an_item_answered_or_sent_to_later(fresh, tmp_path, monkeypatch, delivered):
    """The rows rewritten, blanked and put back, on another row, with the answer still on its way; a nudge
    on the item put off is no reason to ask it again the same day."""
    a, b = "m-test:q:t1:q1", "m-test:post:slack:C1:1"
    g = sheet(row(a, rank="1"), row(b))
    cards, w = board(fresh, g, monkeypatch)
    monkeypatch.setattr(desk_answer, "UNDO_S", 0.1)

    async def go():
        await cards.tick()
        await cards.tap(w, press(w, A, "pick:0"))
        await cards.tap(w, press(w, B, "later"))
        for rows in ([asked(a, "Reworded"), asked(b, since="2026-12-29 11:00:00")], [], [asked(b), asked(a)]):
            await desk.reconcile_items(mine(*rows), g)
            for r in g.tabs[desk.ITEMS][1:]:
                r[desk.WRITES :] = [""] * (
                    len(r) - desk.WRITES
                )  # even with the Sheet's own record of the answer gone
            cards._looked = float("-inf")
            await cards.tick()

    with bridges.operator(tmp_path):
        run(go())
    assert list(w.shown) == [A, B]


def test_an_answer_due_while_the_tab_is_rewritten_waits_for_it_and_lands_on_its_own_row(
    fresh, tmp_path, monkeypatch, delivered
):
    a, b = "m-test:q:t1:q1", "m-test:q:t2:q1"
    g = sheet(row(a), row(b))
    monkeypatch.setattr(desk_answer, "UNDO_S", 0)
    read, go_on = asyncio.Event(), asyncio.Event()

    async def slow(service, verb, params, body):
        got = copy.deepcopy(await g(service, verb, params, body))
        if verb == "get":
            read.set()
            await go_on.wait()
        return got

    async def rewrite():  # as the watch does it: the first row's ask gone, a new one in its place
        async with await db.connect(fresh) as conn, conn.transaction():
            await ledger.lock(conn, desk_answer.TAB)
            await desk.reconcile_items(mine(asked(b), asked("m-test:q:t3:q1", "New")), slow)

    async def go():
        async with await db.connect(fresh) as conn:
            running = asyncio.create_task(rewrite())
            await read.wait()
            await tap(conn, g, a, "approve")  # recorded at once, rewrite or not
            await tap(conn, g, b, "no")
            settling = asyncio.create_task(desk_answer.settle(conn, g))
            await asyncio.sleep(0.2)
            assert not settling.done()
            go_on.set()
            await asyncio.gather(running, settling)
            return {p["key"]: p["sheet"] for p in await rows(conn, "desk.passed")}

    with bridges.operator(tmp_path):
        assert run(go()) == {a: False, b: True}
    assert {k: d["decision"] for x in delivered for k, d in x.items()} == {
        a: "Approved: ship it",
        b: "Not yet.",
    }
    assert decision(g, 2) == "" and decision(g, 3) == "Not yet."  # a's row closed under it, never answered
    assert g.tabs[desk.ITEMS][3][0] == "m-test:q:t3:q1"


def test_an_answer_to_an_earlier_wait_is_not_written_under_a_later_one(fresh, tmp_path, now, delivered):
    key = "m-test:post:slack:C1:1"
    g = sheet(row(key))

    async def go():
        async with await db.connect(fresh) as conn:
            await tap(conn, g, key, "approve")
            g.tabs[desk.ITEMS][1] = row(key, since="2026-12-29 09:00:00")
            await desk_answer.settle(conn, g)

    with bridges.operator(tmp_path):
        run(go())
    assert decision(g) == "" and delivered[0][key]["since"] == "2026-12-28 10:00:00"


# -- on hold --------------------------------------------------------------------------------


def test_a_row_on_hold_has_no_card_and_a_tax_word_without_one_is_logged_once(fresh, tmp_path, caplog):
    g = sheet(row("m-test:q:t1:q1", "Pay the invoice", hold="until March"), row("m-test:q:t2:q1", "File VAT", hold="tax"),
              row("m-test:q:t3:q1", "Fix the tax field on the form"), row("m-test:q:t4:q1", "Taxi copy"))  # fmt: skip

    async def go():
        async with await db.connect(fresh) as conn:
            await desk_answer.open_items(conn, g)
            return await desk_answer.open_items(conn, g), await rows(conn, "desk.hidden")

    with bridges.operator(tmp_path):
        left, hidden = run(go())
    assert [i["Question"] for i in left] == ["Taxi copy"]
    assert [(h["key"], h["word"]) for h in hidden] == [("m-test:q:t3:q1", "tax")]
    assert "Fix the tax field on the form" in caplog.text


def test_a_notes_hold_line_makes_its_row_an_fyi_line_with_no_card(fresh, tmp_path):
    with bridges.operator(tmp_path, operator_slack_ids=(DM,)):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"slack:{DM}"'))

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", DM, tmp_path / "s", channel="slack"))
                await ledger.append(conn, s, "effect.outcome", {"effect_id": "e", "kind": "done", "result": {
                    "sent": [{"channel": "slack", "chat_id": DM, "message_id": "1797000000.1",
                              "thread_ts": "1796900000.1", "conversation": "D9"}]}})  # fmt: skip
                await _wakes(conn, s, "1797000000.1", "Tom: which form?\nRecommend: the short one\nHold: tax")
                return await desk.asks(conn)

        asked = run(go())[0]
        assert asked[HOLD] == "tax" and "Hold" not in asked[NEEDED] + asked[1]
        g = sheet()
        run(desk.reconcile_items({desk.settings.machine: [asked]}, g))
    item = dict(zip(desk.ITEMS_HEADER, g.tabs[desk.ITEMS][1]))
    assert (item["Type"], item["Options"], item["Proposed"]) == ("FYI", "", "")
    assert item["Title"].startswith("On hold: ") and item["Title"].endswith(" (tax)")


# -- one project at a time, nothing empty (Tom, #valor-product, 2026-12-29 05:56 UTC voice note) --


def test_open_items_come_one_project_at_a_time_the_most_urgent_projects_first(fresh, tmp_path):
    """Tom: "it kinda jumps around between ... you need to do a full context switch"."""
    g = sheet(
        row("m-test:q:a2:q1", "a soon", rank="2", since="2026-12-20 10:00:00", Project="a"),
        row("m-test:q:b1:q1", "b now", rank="1", since="2026-12-28 10:00:00", Project="b"),
        row("m-test:q:a3:q1", "a whenever", rank="3", since="2026-12-01 10:00:00", Project="a"),
        row("m-test:q:c2:q1", "c soon", rank="2", since="2026-12-10 10:00:00", Project="c"),
        row("m-test:q:c4:q1", "c soon first", rank="2", since="2026-12-11 10:00:00", Project="c", Order="1"),
        row("m-test:q:b3:q1", "b whenever", rank="3", since="2026-12-02 10:00:00", Project="b"),
        row(
            "m-test:q:a1:q1",
            "a delegate",
            since="2026-12-27 10:00:00",
            Project="a",
            Urgent="Yes",
            Important="No",
        ),
        row("m-test:q:c1:q1", "c held", rank="1", Project="c", hold="until March"),
    )

    async def go():
        async with await db.connect(fresh) as conn:
            return await desk_answer.open_items(conn, g)

    with bridges.operator(tmp_path):
        got = run(go())
    # Within a project: Do now, Delegate, Schedule, Drop, then Order, then oldest; the project whose
    # own first card ranks highest first; the held row is no card.
    assert [i["Question"] for i in got] == [
        "b now", "b whenever", "a delegate", "a soon", "a whenever", "c soon first", "c soon"]  # fmt: skip


def test_a_card_names_its_project_once_at_the_start_of_its_run_and_keeps_it_when_redrawn(
    fresh, tmp_path, monkeypatch, now, delivered
):
    g = sheet(row("m-test:q:t1:q1", "First", rank="1"), row("m-test:q:t2:q1", "Second"),
              row("m-test:q:t3:q1", "Third", Project="b"))  # fmt: skip
    cards, w = board(fresh, g, monkeypatch)
    C = "1797000002.0"

    async def go():
        await cards.tick()
        assert w.heading(A) == "a"
        await cards.tap(w, press(w, A, "pick:0"))  # A closed, redrawn with the answer; B posted
        assert "You answered" in w.said(A) and w.heading(A) == "a" and w.heading(B) == ""
        await cards.tap(w, press(w, B, "pick:1"))
        assert w.heading(C) == "b"
        g.tabs[desk.ITEMS][3][desk.ITEMS_HEADER.index("Question")] = (
            "Third, reworded"  # the watch rewords it under the open card
        )
        await cards.tap(w, press(w, C, "pick:0"))  # refused as changed: redrawn with the new words
        assert w.said(C).startswith("Third, reworded") and w.heading(C) == "b" and set(w.buttons(C)) == ALL

    with bridges.operator(tmp_path):
        run(go())


def test_a_cards_thread_link_is_the_workspaces_own_from_whichever_workspace_knows_it(
    fresh, tmp_path, monkeypatch, now, delivered
):
    """Tom, 2026-12-29: the card's thread link opened a browser; Slack's own link opens in the app.
    A reply's link names its message; Slack's answer adds the thread."""
    reply = "https://slack.com/archives/C7/p1797564900000100?thread_ts=1797564847.985189&cid=C7"
    dm = "https://slack.com/archives/D9/p1797564847985189"  # another person's DM: no workspace gives it
    g = sheet(row("m-test:q:t1:q1", "First", rank="1", Links=f"Thread: {reply}"),
              row("m-test:q:t2:q1", "Second", Links=f"Thread: {dm}"))  # fmt: skip
    cards, w = board(fresh, g, monkeypatch)
    other = Wire()
    own = "https://team-b.slack.com/archives/C7/p1797564900000100?thread_ts=1797564847.985189&cid=C7"
    other.links[("C7", "1797564900.000100")] = own
    cards.wires["T2"] = other

    async def go():
        await cards.tick()
        assert w.link(A) == own
        await cards.tap(w, press(w, A, "pick:0"))  # A redrawn with the answer and Undo; B posted
        assert w.link(A) == own and w.link(B) == dm  # no workspace gave B's: shown as it is
        assert other.asked == w.asked == [("C7", "1797564900.000100"), ("D9", "1797564847.985189")]
        assert (
            g.tabs[desk.ITEMS][1][desk.ITEMS_HEADER.index("Links")] == f"Thread: {reply}"
        )  # the Sheet unchanged

    with bridges.operator(tmp_path):
        run(go())


def test_a_link_that_names_no_message_or_has_its_workspace_already_is_shown_as_it_is():
    w = Wire()
    w.links = dict.fromkeys([("C1", "1797564847.985189"), ("C1", "0.000001")], "https://x.slack.com/p")
    cards = slack_cards.Cards({TEAM: w}, None)
    for url in ("https://yudame.slack.com/archives/D1/p1797564847985189",  # has its workspace
                "https://slack.com/archives/C1",  # the chat, no message
                "https://slack.com/archives/C1/p1",  # too short to be a ts
                "https://t.me/c/123/4", "https://docs.example.com/a.pdf"):  # fmt: skip
        assert run(cards._link(url)) == url
    assert w.asked == []
    assert slack_cards.blocks({**dict.fromkeys(desk.ITEMS_HEADER, ""), "Links": "its chat"}, "f")


def test_an_empty_field_leaves_its_line_out_and_a_recommendation_of_none_stays():
    """Tom: "If the recommendation is none given, it shouldn't say None given ... zero or none could
    be an actual recommendation"."""
    item = dict(zip(desk.ITEMS_HEADER, row("k", "Pick the colour", Proposed="", Options="", Context="",
                                            Links="its chat"), strict=True))  # fmt: skip
    shown = slack_cards.blocks(item, "f")
    text = "".join(e["text"] for e in shown[0]["elements"][0]["elements"])
    assert text == "Pick the colour" and shown[0]["type"] == "rich_text"
    assert desk_answer.words("approve", item, None) == "Approved."
    item |= {"Proposed": "None", "Context": "What it is and why now.\nIf left, the launch slips."}
    text = "".join(e["text"] for e in slack_cards.blocks(item, "f")[0]["elements"][0]["elements"])
    assert "What it is and why now.\nIf left, the launch slips." in text and "Valor recommends: None" in text
    assert desk_answer.words("approve", item, None) == "Approved: None"
    assert desk._row("m", "a", "k", datetime.now(UTC), "x", "", "", "", None)[2] == ""


def test_the_canvas_takes_one_project_at_a_time_and_hides_an_empty_recommendation():
    from pathlib import Path

    prompt = (Path(__file__).parents[1] / "docs/desk-standard-prompt.txt").read_text()
    assert "Cards of one Project (O) always come together" in prompt
    assert "Projects come in the order of their own first card by that same ranking" in prompt
    assert "Label rank: Do now 1, Delegate 2, Schedule 3, Drop 4." in prompt
    assert "An empty field is left out with its label and box" in prompt


def test_toms_canvas_shows_the_at_your_computer_tab_as_written_and_puts_copy_cards_first():
    """The icon and Tom's canvas show one list: the tab `publish_computer` writes, read as is."""
    from pathlib import Path

    prompt = (Path(__file__).parents[1] / "docs/desk-standard-prompt.txt").read_text()
    block = prompt[prompt.index("TOM'S DESK ONLY") : prompt.index("LAYOUT, top to bottom.")]
    columns = ", ".join(f"{c} {h}" for c, h in zip("ABCDEF", desk.COMPUTER_HEADER, strict=True))
    assert f'"{desk.COMPUTER}": every row from row 2 down' in block
    assert f"Columns, by header: {columns}." in block
    assert "never filter, re-sort, add to or count them any other way" in block
    assert f'"{desk.MACS}": columns found by their header names ({", ".join(desk.HEADER)})' in block
    assert "by Key, for its Step and Command" in block
    assert "read-only: the canvas never writes to either" in block and "Nothing in the panel writes" in block
    assert "cards whose Copy (P) has text come first" in block
    assert "a project may show in the Copy group and again after it" in block
    assert "Cards of one Project (O) always come together" in prompt  # the rule for everyone else


# -- starting over --------------------------------------------------------------------------


def test_starting_over_retires_each_card_still_waiting_and_posts_the_top_one_with_its_project(
    fresh, tmp_path, monkeypatch, now, delivered
):
    g = sheet(row("m-test:q:t1:q1", "First", rank="1"), row("m-test:q:t2:q1", "Second"),
              row("m-test:q:t3:q1", "Third"))  # fmt: skip
    cards, w = board(fresh, g, monkeypatch)
    C, D, E = "1797000002.0", "1797000003.0", "1797000004.0"

    async def go():
        await cards.tick()
        await cards.tap(w, press(w, A, "pick:0"))  # answered and passed on: A stays as it is
        await cards.tap(w, press(w, B, "later"))  # closed, but waits on Tom again tomorrow
        monkeypatch.setattr(desk_answer, "_answers", lambda a, i: a is not None and a["choice"] != "later")
        cards._looked = float("-inf")
        await cards.tick()  # C, the third, is open; B's item waits on Tom again
        assert set(w.buttons(C)) == ALL and w.heading(C) == ""
        async with await db.connect(fresh) as conn:
            before = [i["Key"] for i in await desk_answer.open_items(conn, google=g)]
            await desk_answer.restart(conn)
        cards._looked = time.monotonic()  # a restart does not wait for the next look
        await cards.tick()
        await cards.tick()
        async with await db.connect(fresh) as conn:
            after = [i["Key"] for i in await desk_answer.open_items(conn, google=g)]
            return before, after, await rows(conn, "desk.answered"), await desk_answer.restarting(conn)

    with bridges.operator(tmp_path):
        before, after, answered, pending = run(go())
    assert before == after == ["m-test:q:t2:q1", "m-test:q:t3:q1"] and pending is None
    assert "You answered: ship it" in w.said(A)
    for ts in (B, C):
        assert w.shown[ts][0] == slack_cards.REPLACED and w.buttons(ts) == {}
        assert [b["type"] for b in w.shown[ts][1]] == ["section"]
    assert list(w.shown) == [A, B, C, D] and w.shown[D][0] == "Second"
    assert w.heading(D) == "a" and set(w.buttons(D)) == ALL  # the same project as C, named again
    assert w.kinds(D)[0] == "header"  # a restart's first card: no line between projects
    assert [a["choice"] for a in answered] == ["pick", "later"]
    assert [decision(g, n) for n in (2, 3, 4)] == ["Approved: ship it", "", ""]
    assert E not in w.shown and len(delivered) == 1


def test_a_restart_waits_for_slack_and_only_the_newest_one_counts(fresh, tmp_path, monkeypatch):
    g = sheet(row("m-test:q:t1:q1", "First"))
    cards, w = board(fresh, g, monkeypatch)

    async def ask():
        async with await db.connect(fresh) as conn:
            await desk_answer.restart(conn)

    async def go():
        await cards.tick()
        await ask()
        w.up = False
        await cards.tick()
        assert list(w.shown) == [A] and set(w.buttons(A)) == ALL  # still pending
        w.up = True
        await cards.tick()
        assert w.shown[A][0] == slack_cards.REPLACED and set(w.buttons(B)) == ALL
        await cards.tick()
        assert len(w.shown) == 2  # done once
        await ask()
        await cards.tick()
        await cards.tick()

    updates = []
    real = w.update

    async def update(channel, ts, text, blocks):
        updates.append(ts)
        await real(channel, ts, text, blocks)

    w.update = update
    with bridges.operator(tmp_path):
        run(go())
    assert len(w.shown) == 3 and w.shown[B][0] == slack_cards.REPLACED and w.heading("1797000002.0") == "a"
    assert updates == [A, B]  # A, replaced by the first restart, is not written again


def test_a_card_slack_will_not_update_does_not_stop_the_new_one(fresh, tmp_path, monkeypatch):
    g = sheet(row("m-test:q:t1:q1", "First"))
    cards, w = board(fresh, g, monkeypatch)

    async def refuse(channel, ts, text, blocks):
        raise slack_cards.WireError("message_not_found")

    async def go():
        await cards.tick()
        w.update = refuse  # the old card was deleted in Slack
        async with await db.connect(fresh) as conn:
            await desk_answer.restart(conn)
        await cards.tick()
        async with await db.connect(fresh) as conn:
            return await desk_answer.restarting(conn), [
                c["ts"] for c in await desk_answer.cards(conn) if c["open"]
            ]

    with bridges.operator(tmp_path):
        pending, opened = run(go())
    assert pending is None and opened == [B] and w.heading(B) == "a" and set(w.buttons(B)) == ALL


def test_starting_over_with_nothing_waiting_retires_and_posts_nothing(fresh, tmp_path, monkeypatch):
    g = sheet(row("m-test:q:t1:q1", "First"))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        g.tabs[desk.ITEMS][1][desk.ITEMS_HEADER.index("Closed")] = (
            "2026-12-29: settled elsewhere"  # answered in its thread
        )
        async with await db.connect(fresh) as conn:
            await desk_answer.restart(conn)
        await cards.tick()
        async with await db.connect(fresh) as conn:
            return await desk_answer.restarting(conn)

    with bridges.operator(tmp_path):
        assert run(go()) is None
    assert list(w.shown) == [A] and w.shown[A][0] == "No longer waiting on you." and w.buttons(A) == {}


def test_an_answer_still_in_its_undo_time_keeps_its_undo_through_a_restart(
    fresh, tmp_path, monkeypatch, delivered
):
    monkeypatch.setattr(desk_answer, "UNDO_S", 0.4)
    g = sheet(row("m-test:q:t1:q1", "First", rank="1"), row("m-test:q:t2:q1", "Second"))
    cards, w = board(fresh, g, monkeypatch)
    C = "1797000002.0"

    async def go():
        await cards.tick()
        tapped = asyncio.create_task(cards.tap(w, press(w, A, "pick:1")))
        while "undo" not in w.buttons(A) or B not in w.shown:
            await asyncio.sleep(0.01)
        async with await db.connect(fresh) as conn:
            await desk_answer.restart(conn)
        await cards.tick()
        assert set(w.buttons(A)) == {"undo"} and w.shown[B][0] == slack_cards.REPLACED
        assert w.shown[C][0] == "Second" and w.heading(C) == "a"
        await cards.tap(w, press(w, A, "undo"))
        await tapped
        async with await db.connect(fresh) as conn:
            return [c["ts"] for c in await desk_answer.cards(conn) if c["open"]]

    with bridges.operator(tmp_path):
        opened = run(go())
    assert opened == [A] and set(w.buttons(A)) == ALL and delivered == []
    assert "I will ask this again" in w.said(C)


# -- what waits at Tom's computer (Tom, 2026-12-30) ------------------------------------------

COPY = desk.ITEMS_HEADER.index("Copy")


def test_an_item_with_a_command_waits_at_his_computer_and_is_never_offered_even_the_next_day(
    fresh, tmp_path, monkeypatch
):
    """An item with a command to copy gets no card (and so no Later and no
    repeat), a blank or spaces-only Copy is no command, and a plain item is
    offered as before."""
    g = sheet(
        row("m-test:q:t1:q1", "Run the sign-in", rank="1", Copy="cd ~/src/ai && make login"),
        row("m-test:q:t2:q1", "Approve the copy", Copy="  "),
    )
    real = desk_answer._latest

    async def go():
        async with await db.connect(fresh) as conn:
            items, computer = await desk_answer.waiting(conn, g)

            async def tomorrow(conn):
                return {k: a | {"at": a["at"] - timedelta(days=1)} for k, a in (await real(conn)).items()}

            monkeypatch.setattr(desk_answer, "_latest", tomorrow)
            return items, computer, await desk_answer.open_items(conn, g)

    with bridges.operator(tmp_path):
        items, computer, later = run(go())
    assert [i["Key"] for i in items] == ["m-test:q:t2:q1"] == [i["Key"] for i in later]
    assert computer == {"m-test:q:t1:q1"}


def test_a_card_whose_item_now_needs_his_computer_says_so_and_one_answered_elsewhere_does_not(
    fresh, tmp_path, monkeypatch, now, delivered
):
    """The card posted is judged by its item's row now, not by the item as
    it was posted (its Copy blank then)."""
    g = sheet(row("m-test:q:t1:q1", "First", rank="1"), row("m-test:q:t2:q1", "Second"))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        g.tabs[desk.ITEMS][1][COPY] = "open System Settings > Privacy"  # the reconcile wrote a command
        cards._looked = float("-inf")
        await cards.tick()
        g.tabs[desk.ITEMS][2][desk.ITEMS_HEADER.index("Closed")] = "2026-12-30: settled elsewhere"
        cards._looked = float("-inf")
        await cards.tick()
        async with await db.connect(fresh) as conn:
            return await desk_answer.card(conn, A)

    with bridges.operator(tmp_path):
        first = run(go())
    assert slack_cards.AT_COMPUTER in w.said(A) and w.buttons(A) == {}
    assert first["item"]["Copy"] == ""  # the stored item is the one posted
    assert "No longer waiting on you." in w.said(B) and w.buttons(B) == {}
    assert list(w.shown) == [A, B]  # nothing else posted: the first never comes back as a card


def test_starting_over_tells_a_card_its_item_now_waits_at_his_computer(fresh, tmp_path, monkeypatch):
    g = sheet(row("m-test:q:t1:q1", "First"))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        g.tabs[desk.ITEMS][1][COPY] = "make login"
        async with await db.connect(fresh) as conn:
            await desk_answer.restart(conn)
        await cards.tick()

    with bridges.operator(tmp_path):
        run(go())
    assert list(w.shown) == [A] and w.shown[A][0] == slack_cards.AT_COMPUTER and w.buttons(A) == {}


def mac_row(key, mac="Valor the Alpha", why="Chrome is closed", added="2026-12-27", status="to do", ctx=""):
    return [mac, "open Google Chrome", "", why, status, added, "", ctx, key]


def test_the_list_holds_open_commands_and_mac_steps_oldest_first_by_day_with_their_links():
    """What Yudame Tools reads: open cards with a command and open Macs
    rows, one day key for both (the Items row of 12-28 sits between the
    Macs rows of 12-27 and 12-29); answered, closed, held, tax, plain and
    done rows are not on it."""
    from tests.test_desk import Google

    g = Google([
        mac_row("hand:1", ctx="https://slack.com/archives/C9/p1797000000000100"),
        mac_row("Valor the Bravo:login", mac="Valor the Bravo", why="", added="2026-12-29"),
        mac_row("hand:2", added="2026-12-20", status="done"),
    ])  # fmt: skip
    g.tabs[desk.ITEMS] += [
        row("m-test:q:t1:q1", "Sign in", since="2026-12-28 09:00:00", Copy="make login", Title="Sign in"),
        row("m-test:q:t2:q1", "No link", since="2026-12-28 11:00:00", Copy="ls",
            Links="Tom's DM on Slack\nFile: https://drive.example.com/f/1"),  # a file is never the thread
        row("m-test:q:t3:q1", "Answered", Copy="ls", Answer="Done"),
        row("m-test:q:t4:q1", "Closed", Copy="ls", Closed="2026-12-29: settled"),
        row("m-test:q:t5:q1", "Held", Copy="ls", hold="tax"),
        row("m-test:q:t6:q1", "Pay the VAT", Copy="open the portal"),
        row("m-test:q:t7:q1", "Plain"),
    ]
    assert desk.COMPUTER not in g.tabs
    assert run(desk_answer.publish_computer(g)) is True
    assert g.tabs[desk.COMPUTER] == [
        desk.COMPUTER_HEADER,
        ["hand:1", "On Valor the Alpha: Chrome is closed", "", "Valor the Alpha",
         "https://slack.com/archives/C9/p1797000000000100", "2026-12-27"],
        ["m-test:q:t1:q1", "Sign in", "a", "Your computer", "https://slack.com/archives/C1/p1", "2026-12-28"],
        ["m-test:q:t2:q1", "No link", "a", "Your computer", desk.URL, "2026-12-28"],
        ["Valor the Bravo:login", "On Valor the Bravo: open Google Chrome", "", "Valor the Bravo", desk.URL,
         "2026-12-29"],
    ]  # fmt: skip
    writes = len(g.writes)
    assert run(desk_answer.publish_computer(g)) is False and len(g.writes) == writes  # unchanged: no write
    g.tabs[desk.ITEMS][1][desk.ITEMS_HEADER.index("Answer")] = "Done"  # answered on the canvas
    g.values[1][desk.STATUS] = "done"
    assert run(desk_answer.publish_computer(g)) is True
    listed = [r[0] for r in g.tabs[desk.COMPUTER] if any(r)]
    assert listed == ["Key", "m-test:q:t2:q1", "Valor the Bravo:login"]


def test_the_watch_lists_what_waits_at_his_computer_after_the_items_on_tom_s_desk_only(monkeypatch):
    """The main Mac's reconcile of Tom's Desk writes the list from the
    Items it just wrote; no one else's desk Sheet is read or written."""
    from routines.watch import runner as watch
    from tests.test_desk import Google

    g = Google()
    seen = []
    real = g.__call__

    async def google(resource, method, params, body):
        seen.append(params["spreadsheetId"])
        return await real(resource, method, params, body)

    mine = [""] * len(desk.LAPTOP_HEADER)
    for name, value in (("Needed", "Run it"), ("Command", "make it"), ("Key", "m-test:q:t1:q1"),
                        ("Waiting since", "2026-12-29 10:00:00"), ("Project", "a")):  # fmt: skip
        mine[desk.LAPTOP_HEADER.index(name)] = value
    assert run(desk_answer.reconcile({"m-test": [mine]}, google)) == {}
    assert [r[0] for r in g.tabs[desk.COMPUTER] if any(r)] == ["Key", "m-test:q:t1:q1"]
    assert set(seen) == {desk.SHEET}
    assert watch.runner.__kwdefaults__["laptop"] is desk_answer.reconcile


# -- between projects, and a card's file (Tom's Desk, 2026-12-31) ---------------------------


def test_the_first_card_of_the_next_project_opens_with_the_line_between_them_and_a_divider(
    fresh, tmp_path, monkeypatch, now, delivered
):
    """Tom: "Use option C with a line between projects"."""
    g = sheet(row("m-test:q:t1:q1", "First", rank="1"), row("m-test:q:t2:q1", "Second", Project="b"),
              row("m-test:q:t3:q1", "Third", Project="b"))  # fmt: skip
    cards, w = board(fresh, g, monkeypatch)
    C = "1797000002.0"
    line = "a done · next: b, 2 waiting · 2 left in all"  # the card posted counted in both

    async def go():
        await cards.tick()
        assert w.kinds(A) == ["header", "rich_text", "actions", "context"]  # the first card: no line
        await cards.tap(w, press(w, A, "pick:0"))
        assert w.kinds(B) == ["context", "divider", "header", "rich_text", "actions", "context"]
        assert w.shown[B][1][0]["elements"][0]["text"] == line and w.heading(B) == "b"
        g.tabs[desk.ITEMS][2][desk.ITEMS_HEADER.index("Question")] = "Second, reworded"
        await cards.tap(w, press(w, B, "pick:0"))  # refused as changed: redrawn, the line kept
        assert w.said(B).startswith("Second, reworded") and w.shown[B][1][0]["elements"][0]["text"] == line
        await cards.tap(w, press(w, B, "pick:1"))
        assert w.kinds(B)[:3] == ["context", "divider", "header"]  # kept once answered
        assert w.kinds(C)[0] == "rich_text"  # the same project: no line, no heading

    with bridges.operator(tmp_path):
        run(go())


def test_the_line_says_a_project_is_done_only_when_none_of_its_items_is_open():
    item = {"Key": "k2", "Project": "b"}
    assert slack_cards._between("a", item, [{"Key": "k1", "Project": "a"}, item]) == (
        "next: b, 1 waiting · 2 left in all"
    )
    assert slack_cards._between("a", item, []) == "a done · next: b, 1 waiting · 1 left in all"


def test_a_file_link_shows_beside_the_thread_and_is_never_the_thread(fresh, tmp_path, monkeypatch, now):
    drive = "https://drive.example.com/file/d/1"
    g = sheet(row("m-test:q:t1:q1", "First", Links=f"Thread: https://slack.com/archives/C1/p1\nFile: {drive}"))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()

    with bridges.operator(tmp_path):
        run(go())
    links = [e for e in w.shown[A][1][1]["elements"][0]["elements"] if e["type"] == "link"]
    assert [(e["text"], e["url"]) for e in links] == [
        ("Open the thread", "https://slack.com/archives/C1/p1"), ("Open the file", drive)]  # fmt: skip
    assert w.uploads == []
    assert desk.thread(f"File: {drive}\nThread: https://t.example/1") == "https://t.example/1"
    assert desk.thread(f"File: {drive}") == "" and desk.filed("Thread: https://t.example/1") == ""


def _look(cards):
    cards._looked = float("-inf")
    return cards.tick()


def test_a_file_goes_into_the_cards_thread_once_and_the_card_says_so(fresh, tmp_path, monkeypatch, now):
    monkeypatch.setattr(slack_cards.core_settings, "VALOR_FOLDER", tmp_path / "Valor")
    (tmp_path / "Valor" / "projects").mkdir(parents=True)
    (tmp_path / "Valor" / "projects" / "plan.pdf").write_bytes(b"%PDF")
    g = sheet(row("m-test:q:t1:q1", "First", Links="Thread: https://slack.com/archives/C1/p1\nFile: projects/plan.pdf"))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        await _look(cards)
        async with await db.connect(fresh) as conn:
            return await desk_answer.card(conn)

    with bridges.operator(tmp_path):
        card = run(go())
    assert w.uploads == [(f"D-{TOM}", "plan.pdf", b"%PDF", A)]  # once, into the card's own thread
    assert w.said(A).endswith(slack_cards.IN_THREAD) and "image" not in w.kinds(A)
    assert card["ts"] == A and card["item"]["Filed"] == "F1"


def test_an_image_shows_on_the_card_once_slack_takes_it_and_stays_when_redrawn(
    fresh, tmp_path, monkeypatch, now, delivered
):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "Desktop" / "Valor").mkdir(parents=True)
    (tmp_path / "Desktop" / "Valor" / "flow.png").write_bytes(b"png")
    g = sheet(row("m-test:q:t1:q1", "First", Links="Thread: https://slack.com/archives/C1/p1\nFile: ~/Desktop/Valor/flow.png"))
    cards, w = board(fresh, g, monkeypatch)
    real, refused = w.update, []

    async def update(channel, ts, text, blocks):
        if any(b["type"] == "image" for b in blocks) and not refused:
            refused.append(ts)
            raise Refused("invalid_blocks")  # still processing the file
        await real(channel, ts, text, blocks)

    w.update = update

    async def shown():
        async with await db.connect(fresh) as conn:
            return (await desk_answer.card(conn))["item"].get("Shown")

    async def go():
        await cards.tick()
        assert refused == [A] and "image" not in w.kinds(A) and w.said(A).endswith(slack_cards.IN_THREAD)
        assert await shown() is None
        await cards.tick()  # no look yet: no retry
        assert w.kinds(A).count("image") == 0
        await _look(cards)
        assert w.kinds(A) == ["header", "rich_text", "image", "actions", "context"]
        assert w.shown[A][1][2]["slack_file"] == {"id": "F1"} and await shown() == "yes"
        await cards.tap(w, press(w, A, "pick:0"))
        assert "image" in w.kinds(A) and "You answered" in w.said(A)

    with bridges.operator(tmp_path):
        run(go())
    assert len(w.uploads) == 1


def test_an_upload_slack_refuses_leaves_the_card_answerable_and_the_next_look_tries_again(
    fresh, tmp_path, monkeypatch, now, delivered
):
    (tmp_path / "plan.pdf").write_bytes(b"%PDF")
    g = sheet(row("m-test:q:t1:q1", "First", Links=f"Thread: https://slack.com/archives/C1/p1\nFile: {tmp_path}/plan.pdf"))
    cards, w = board(fresh, g, monkeypatch)
    real = w.upload

    async def down(*a, **k):
        raise slack_cards.WireError("upload answered 500")

    async def go():
        w.upload = down
        await cards.tick()
        await cards.tick()
        assert list(w.shown) == [A] and slack_cards.IN_THREAD not in w.said(A)
        w.upload = real
        await _look(cards)
        assert w.said(A).endswith(slack_cards.IN_THREAD)
        await cards.tap(w, press(w, A, "pick:0"))
        assert "You answered" in w.said(A)  # recorded all along: not out of date

    with bridges.operator(tmp_path):
        run(go())
    assert len(w.uploads) == 1


def test_a_file_not_on_this_mac_yet_is_said_so_and_uploaded_at_the_look_after_it_arrives(
    fresh, tmp_path, monkeypatch, now
):
    later = tmp_path / "later.pdf"
    g = sheet(row("m-test:q:t1:q1", "First", Links=f"Thread: https://slack.com/archives/C1/p1\nFile: {later}"))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        assert w.said(A).endswith("The file later.pdf is not on this Mac yet.") and w.uploads == []
        later.write_bytes(b"%PDF")
        await cards.tick()
        assert w.uploads == []  # waits for a look
        await _look(cards)
        await _look(cards)

    with bridges.operator(tmp_path):
        run(go())
    assert len(w.uploads) == 1 and w.said(A).endswith(slack_cards.IN_THREAD) and "not on this Mac" not in w.said(A)


def test_a_card_s_file_is_found_by_home_relative_and_absolute_path(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(slack_cards.core_settings, "VALOR_FOLDER", tmp_path / "Desktop" / "Valor")
    assert slack_cards._path("~/Desktop/Valor/x.pdf") == tmp_path / "Desktop" / "Valor" / "x.pdf"
    assert slack_cards._path("projects/x.pdf") == tmp_path / "Desktop" / "Valor" / "projects" / "x.pdf"
    assert slack_cards._path("/tmp/x.pdf") == slack_cards.Path("/tmp/x.pdf")


def test_a_notes_file_line_goes_to_the_links_after_the_thread_and_not_the_context():
    note = "Approve the launch post\nIt goes out Friday.\nFile: projects/post.png\nRecommend: Approve it"
    first, rest, recommend, _, _ = desk._lines(note)
    assert (first, rest, recommend) == ("Approve the launch post", "It goes out Friday.", "Approve it")
    when = datetime(2026, 12, 31, tzinfo=UTC)
    got = desk._row("m", "a", "k", when, first, rest, recommend, "", "https://slack.com/archives/C1/p1", note=note)
    plain = desk._row("m", "a", "k", when, first, rest, recommend, "", "https://slack.com/archives/C1/p1")
    assert len(got) == len(plain) == len(desk.LAPTOP_HEADER)
    links = desk.card(got, when.date())[desk.ITEMS_HEADER.index("Links")]
    assert links == "Thread: https://slack.com/archives/C1/p1\nFile: projects/post.png"
    assert desk.card(plain, when.date())[desk.ITEMS_HEADER.index("Links")] == "Thread: https://slack.com/archives/C1/p1"
    assert desk.filed(links) == "projects/post.png" and desk.thread(links) == "https://slack.com/archives/C1/p1"


GUARD = {"Question": "Decide whether to add a guard", "Options": "Accept the risk, no guard | Build the guard",
         "Proposed": "Accept the risk, no guard"}  # fmt: skip


def labels(w, ts):
    return [(b["action_id"], b["text"]["text"]) for block in w.shown[ts][1] if block["type"] == "actions"
            for b in block["elements"]]  # fmt: skip


def test_a_card_s_buttons_are_its_recommendation_and_alternative_and_a_tap_records_those_words(
    fresh, tmp_path, monkeypatch, delivered
):
    """Tom, 2027-01-01, #valor-dev: "Is approve button approving the recommendation? Or approving the fix? This
    cannot be left ambiguous for future cards." Each button is the card's own words, and a tap records them:
    the recommendation tapped, then the alternative before the time to undo is over, is the alternative."""
    monkeypatch.setattr(desk_answer, "UNDO_S", 0.3)
    key = "m-test:q:t1:q1"
    g = sheet(row(key, **GUARD))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        shown = labels(w, A)
        tapped = asyncio.create_task(cards.tap(w, press(w, A, "pick:0")))
        while "undo" not in w.buttons(A):
            await asyncio.sleep(0.01)
        first = w.said(A)
        await cards.tap(w, press(w, A, "undo"))
        await tapped
        await cards.tap(w, press(w, A, "pick:1"))
        async with await db.connect(fresh) as conn:
            answered = await rows(conn, "desk.answered")
        await asyncio.sleep(0.4)
        async with await db.connect(fresh) as conn:
            await desk_answer.settle(conn)
        return shown, first, answered

    with bridges.operator(tmp_path):
        shown, first, answered = run(go())
    assert shown == [
        ("desk:pick:0", "Accept the risk, no guard"), ("desk:pick:1", "Build the guard"),
        ("desk:later", "Later"), ("desk:note", "Answer in words"),
    ]  # fmt: skip
    assert "You answered: Accept the risk, no guard" in first
    last = answered[-1]
    assert (last["choice"], last["answer"], last["said"]["gave"], last["words"]) == (
        "pick", "Build the guard", "Build the guard", "Build the guard")
    assert "Buttons: Accept the risk, no guard | Build the guard" in last["said"]["shown"]
    written = dict(zip(desk.ITEMS_HEADER, g.tabs[desk.ITEMS][1]))
    assert written["Answer"] == "Build the guard" and desk.said_of(written)["gave"] == "Build the guard"
    assert desk.said_of(written)["shown"] == last["said"]["shown"]
    assert [d[key]["decision"] for d in delivered] == ["Build the guard"]  # never "Approved: Build the guard"


def test_the_recommendation_tapped_is_approved_in_its_words_and_tapping_the_other_button_replaces_it(fresh, tmp_path):
    key = "m-test:q:t1:q1"
    g = sheet(row(key, **GUARD))
    rec, alt = (0, desk.tag("Accept the risk, no guard")), (1, desk.tag("Build the guard"))

    async def go():
        async with await db.connect(fresh) as conn:
            first = await tap(conn, g, key, "pick", pick=rec)
            same = await tap(conn, g, key, "pick", pick=rec)
            other = await tap(conn, g, key, "pick", pick=alt)
            return first, same, other, await rows(conn, "desk.answered")

    with bridges.operator(tmp_path):
        first, same, other, answered = run(go())
    assert first.new and not same.new and other.new and other.words == "Build the guard"
    assert [a["words"] for a in answered] == ["Approved: Accept the risk, no guard", "Build the guard"]


@pytest.mark.parametrize(
    ("cells", "worded"),
    [
        ({"Options": "ship it | Not yet"}, ["ship it", "Not yet"]),  # no alternative stated
        ({"Type": "Choose", "Options": "Blue | Green | Red", "Proposed": "Green"}, ["Blue", "Green", "Red"]),
        ({"Proposed": "Dismiss"}, ["ship it", "Not yet", "Dismiss"]),  # a Drop card
        ({"Type": "Input", "Options": "", "Proposed": ""}, []),
        ({"Type": "Input", "Options": "", "Proposed": "Dismiss"}, ["Dismiss"]),
    ],
    ids=["not-yet", "choose", "drop", "input", "input-drop"],
)
def test_each_worded_button_has_its_own_id_and_records_its_own_words(fresh, tmp_path, monkeypatch, cells, worded):
    key = "m-test:q:t1:q1"
    g = sheet(row(key, **cells))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        got = labels(w, A), [b["elements"][0]["text"] for b in w.shown[A][1] if b["type"] == "context"]
        if worded:
            await cards.tap(w, press(w, A, f"pick:{len(worded) - 1}"))
        async with await db.connect(fresh) as conn:
            return got, await rows(conn, "desk.answered")

    with bridges.operator(tmp_path):
        (got, hints), answered = run(go())
    ids = [i for i, _ in got]
    assert len(set(ids)) == len(ids)  # Slack refuses two alike in one block
    assert got == [*((f"desk:pick:{n}", t) for n, t in enumerate(worded)),
                   ("desk:later", "Later"), ("desk:note", "Answer in words")]  # fmt: skip
    assert hints == [slack_cards.HINT]
    if worded:
        assert [(a["answer"], a["said"]["gave"]) for a in answered] == [(worded[-1], worded[-1])]


def test_a_tap_on_words_the_card_no_longer_has_records_nothing_and_redraws_it(fresh, tmp_path, monkeypatch):
    key = "m-test:q:t1:q1"
    g = sheet(row(key, **GUARD))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        tapped = press(w, A, "pick:1")
        g.tabs[desk.ITEMS][1][desk.ITEMS_HEADER.index("Options")] = "Accept the risk, no guard | Build it later"
        await cards.tap(w, tapped)
        async with await db.connect(fresh) as conn:
            with pytest.raises(desk_answer.Changed):
                await tap(conn, g, key, "pick", pick=(5, desk.tag("Build the guard")))
            return await rows(conn, "desk.answered")

    with bridges.operator(tmp_path):
        answered = run(go())
    assert answered == [] and ("desk:pick:1", "Build it later") in labels(w, A)


def test_a_long_button_is_cut_on_the_card_shown_whole_in_its_text_and_recorded_whole(
    fresh, tmp_path, monkeypatch
):
    long = "Grant the read " + "and the write " * 105  # about 1,500 characters
    long = long.strip()
    key = "m-test:q:t1:q1"
    g = sheet(row(key, Options=f"{long} | Not yet", Proposed=long))
    cards, w = board(fresh, g, monkeypatch)

    async def go():
        await cards.tick()
        await cards.tap(w, press(w, A, "pick:0"))
        async with await db.connect(fresh) as conn:
            return await rows(conn, "desk.answered")

    with bridges.operator(tmp_path):
        answered = run(go())
    values = [b["value"] for block in w.shown[A][1] if block["type"] == "actions" for b in block["elements"]]
    (a,) = answered
    assert a["said"]["gave"] == long and a["answer"] == long
    assert all(len(v) < 200 for v in values)


def test_a_card_s_label_over_slack_s_limit_is_cut_and_its_words_shown_in_full():
    long = "Accept the risk and write no guard, since nothing like it has happened in a year of running"
    item = dict(zip(desk.ITEMS_HEADER, row("k", Options=f"{long} | Build the guard", Proposed=long)))
    shown = slack_cards.blocks(item, "face")
    (actions,) = [b for b in shown if b["type"] == "actions"]
    first = actions["elements"][0]["text"]["text"]
    assert len(first) <= slack_cards.LABEL and first.endswith("…")
    text = "".join(e["text"] for e in shown[0]["elements"][0]["elements"] if e["type"] == "text")
    assert f"Buttons: {long} | Build the guard" in text


def test_a_no_on_a_card_posted_before_the_worded_buttons_records_not_yet_as_its_row_does(fresh, tmp_path):
    key = "m-test:q:t1:q1"
    g = sheet(row(key))

    async def go():
        async with await db.connect(fresh) as conn:
            await tap(conn, g, key, "no")
            return await rows(conn, "desk.answered")

    with bridges.operator(tmp_path):
        (a,) = run(go())
    written = dict(zip(desk.ITEMS_HEADER, row(key))) | {"Answer": a["answer"], "Answered where": "Slack"}
    assert a["said"]["gave"] == "Not yet" == desk.said_of(written)["gave"] and a["words"] == "Not yet."
