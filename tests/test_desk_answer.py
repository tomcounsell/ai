"""Tom's one-tap answers to Tom's Desk: `core/desk_answer.py` over a real
ledger and a fake Sheet, and its Slack cards (`bridges/slack/cards.py`)
over a fake wire. Live spend: none."""

import asyncio
import json
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from aiohttp import web

from bridges.slack import cards as slack_cards
from bridges.slack.wire import SlackWire
from core import db, desk, desk_answer, gws, ledger, remote, tasks
from tests import bridges
from tests.ports import listen
from tests.test_desk import Google
from tests.test_record import SPEC, _wakes, session_brief

TEAM, TOM = "T1", "U42"
DM = f"{TEAM}/{TOM}"
FAR = "Valor the Bravo"


def run(coro):
    return asyncio.run(coro)


def row(key, needed="Approve the copy", rank="2", since="2026-12-28 10:00:00", **more):
    r = dict.fromkeys(desk.LAPTOP_HEADER, "") | {
        "Needed": needed, "Recommendation": "ship it", "Project": "a", "Waiting since": since,
        "Answer here": "https://slack.com/archives/C1/p1", "Key": key, "Priority": rank,
    }  # fmt: skip
    return list((r | more).values())


def sheet(*rows):
    return Google(laptop=[desk.LAPTOP_HEADER, *rows])


def decision(g, n=2):
    return (g.tabs[desk.LAPTOP][n - 1] + [""] * 10)[desk.DECISION]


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
    assert first.new and first.words == "Approved: ship it" and first.next["Key"] == "m-test:q:t3:q1"
    assert not again.new and again.next == first.next and not after.new
    assert len(logged) == 1
    assert (logged[0]["by"], logged[0]["source"], logged[0]["choice"]) == ("tom", "slack", "approve")
    assert decision(g) == "Approved: ship it" and decision(g, 3) == ""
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
                g = sheet(asked[0] + [""])
                await tap(conn, g, asked[0][desk.ASK_KEY], "note", "yes, but shorter")
                await desk_answer.settle(conn, g)
                placed = desk._placed(g.tabs[desk.LAPTOP][1:])
                decided, _ = await desk.reconcile_laptop({}, g, placed)
                await desk.deliver(conn, decided, set(), True)
                heard = [r["payload"] for r in await ledger.read(conn, s) if r["type"] == "child.reported"]
                return decided, heard, await desk.asks(conn)

        decided, heard, left = run(go())
    assert [d["decision"] for d in decided.values()] == ["yes, but shorter"]
    assert [h["text"] for h in heard] == ['On "Tom: long pages?", Tom decided: yes, but shorter']
    assert left == []


def test_an_undo_in_time_leaves_nothing_and_one_too_late_says_so(fresh, tmp_path, monkeypatch, delivered):
    g, key = sheet(row("m-test:q:t1:q1")), "m-test:q:t1:q1"

    async def go():
        async with await db.connect(fresh) as conn:
            await tap(conn, g, key, "approve")
            await desk_answer.settle(conn, g)  # not due yet
            early = list(delivered)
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
    assert changed.new and [d[key]["decision"] for d in delivered] == ["No."]
    assert decision(g) == "No." and late is False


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
    g = sheet(row(key), row("m-test:q:t2:q1", Decision="typed on the canvas"))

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
            g.tabs[desk.LAPTOP][1] = row(key, since="2026-12-29 09:00:00")  # a nudge set since
            return none, await desk_answer.open_items(conn, g), (await tap(conn, g, key, "approve")).new

    with bridges.operator(tmp_path):
        none, reopened, new = run(go())
    assert none == [] and [i["Key"] for i in reopened] == [key] and new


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


# -- the Slack cards ------------------------------------------------------------------------


class Wire:
    team_id = TEAM

    def __init__(self):
        self.shown: dict[str, tuple] = {}  # ts -> (text, blocks)
        self.views = []

    async def connected(self):
        return True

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
        return "".join(e["text"] for e in self.shown[ts][1][0]["elements"][0]["elements"])


def board(fresh, g, monkeypatch):
    @asynccontextmanager
    async def conn():
        async with await db.connect(fresh) as c:
            yield c

    for name in ("record_desk_answer", "open_items", "settle"):
        real = getattr(desk_answer, name)
        monkeypatch.setattr(desk_answer, name, lambda *a, _r=real, **k: _r(*a, **{"google": g, **k}))
    w = Wire()
    return slack_cards.Cards({TEAM: w}, SimpleNamespace(
        desk=desk_answer, desk_chat=DM, conn=conn, operators=(DM,))), w  # fmt: skip


def press(w, ts, choice, user=TOM):
    return {"type": "block_actions", "user": {"id": user}, "trigger_id": "x", "container": {"message_ts": ts},
            "actions": [{"action_id": f"desk:{choice}", "value": w.buttons(ts)[choice],
                         "action_ts": "1797000000.0"}]}  # fmt: skip


A, B = "1797000000.0", "1797000001.0"
ALL = {"approve", "no", "later", "note"}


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
        await cards.tap(w, press(w, A, "approve", user="USOMEONE"))
        assert set(w.buttons(A)) == ALL
        tapped = press(w, A, "approve")
        first = asyncio.create_task(cards.tap(w, tapped))
        second = asyncio.create_task(cards.tap(w, tapped))  # Slack, or Tom, twice
        while len(w.shown) < 2:
            await asyncio.sleep(0.01)
        assert set(w.buttons(A)) == {"undo"} and "You answered: Approved: ship it" in w.said(A)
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
        tapped = asyncio.create_task(cards.tap(w, press(w, A, "no")))
        while len(w.shown) < 2 or "undo" not in w.buttons(A):
            await asyncio.sleep(0.01)
        await cards.tap(w, press(w, A, "undo"))
        await tapped
        assert set(w.buttons(A)) == ALL and w.buttons(B) == {} and delivered == []
        await cards.tap(w, press(w, A, "approve"))

    with bridges.operator(tmp_path):
        run(go())
    assert len(w.shown) == 3 and set(w.buttons("1797000002.0")) == ALL
    assert [d["m-test:q:t1:q1"]["decision"] for d in delivered] == ["Approved: ship it"]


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
        g.tabs[desk.LAPTOP][2] = [""] * 10  # the second is answered in its thread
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
        await cards.tap(w, press(w, A, "approve"))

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
            button = posted["blocks"][1]["elements"][0]
            await sockets[0].send_json({"type": "interactive", "envelope_id": "e1", "payload": {
                "type": "block_actions", "user": {"id": TOM}, "container": {"message_ts": A}, "trigger_id": "x",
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
