"""Anyone's Slack DM or group DM, by workspace (Tom, 2026-11-03; group DMs
2026-12-01): a spec's `slack:<team>/*` takes every DM and group DM in that
workspace that no spec lists by id, on the Mac the spec is placed on, and
never a channel. Made-up teams and people."""

from __future__ import annotations

import asyncio
import json
import pathlib
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from bridges.slack import gap
from bridges.slack import inbound as slack_inbound
from bridges.slack.bridge import SlackBridge
from core import db, intake, ledger, tasks, workspace
from tests import bridges
from tests.test_slack_workspaces import Wire, connect_all
from tests.test_slack_workspaces import kernel as fake_kernel

TA, TB = "T0AAA", "T0BBB"
TOM_A, TOM_B = f"{TA}/U0TOM", f"{TB}/U0TOMB"
KIM_A, LEE_B = f"{TA}/U0KIM", f"{TB}/W0LEE"
KEPT = f"{TA}/U0KEPT"  # listed by id in a spec on another Mac
BASE = 'repo = "unused"\nkind = "plain"\nsuite = "true"\n'
YU_ROOM = "A 1:1 direct message with a teammate in the A workspace; answer every message."
MA_ROOM = "A 1:1 direct message with a teammate in the B workspace."


def run(coro):
    return asyncio.run(coro)


def specs(root: pathlib.Path) -> None:
    root.mkdir(exist_ok=True)
    (root / "valor.toml").write_text(
        f'name = "valor"\n{BASE}machine = "Cowboy"\nchats = ["slack:{TOM_A}", "slack:{TA}/C0GENERAL"]\n'
    )
    (root / "yu.toml").write_text(
        f'name = "yu"\n{BASE}machine = "Pirate"\nchats = ["slack:{TA}/C0YUDEV", "slack:{TA.lower()}/*"]\n'
        f'rooms."slack:{TA}/*" = "{YU_ROOM}"\nchat_roles."slack:{TA}/*" = "teammate"\n'
    )
    (root / "ma.toml").write_text(
        f'name = "ma"\n{BASE}machine = "Captain"\nchats = ["slack:{TB}/C0CRM", "slack:{TB}/*"]\n'
        f'rooms."slack:{TB}/*" = "{MA_ROOM}"\nchat_roles."slack:{TB}/*" = "teammate"\n'
    )
    (root / "other.toml").write_text(f'name = "other"\n{BASE}machine = "Bald"\nchats = ["slack:{KEPT}"]\n')
    (root / "paused.toml.paused").write_text(
        f'name = "paused"\n{BASE}machine = "Bald"\nchats = ["slack:{TA}/U0PAUSED"]\n'
    )
    (root / "broken.toml").write_text(
        f'name = "broken"\n{BASE}machine = "Bald"\nchats = ["slack:{TA}/U0BROKE"]\nnope = 1\n'
    )


@contextmanager
def on(mac: str, root: pathlib.Path, tmp_path: pathlib.Path):
    with bridges.configure(
        projects_dir=str(root), work_dir=str(tmp_path / "work"), machine=mac, default_machine="Cowboy",
        operator_slack_ids=(TOM_A, TOM_B), operator_channel="telegram", operator_chat="1000",
    ):  # fmt: skip
        yield


@pytest.fixture
def root(tmp_path):
    specs(tmp_path / "projects")
    return tmp_path / "projects"


def test_a_workspace_entry_loads_and_takes_only_that_workspaces_chats(root):
    yu = workspace.Spec.load(str(root / "yu.toml"))
    assert f"slack:{TA}/*" in yu.chats and yu.rooms[f"slack:{TA}/*"] == YU_ROOM
    for unlisted in (KIM_A, f"{TA}/W0X", f"{TA}/C0MPIM", f"{TA}/G0MPIM"):
        assert yu.takes(f"slack:{unlisted}") == f"slack:{TA}/*"
    assert yu.takes(f"slack:{TA}/C0YUDEV") == f"slack:{TA}/C0YUDEV"
    for elsewhere in (f"slack:{TB}/U0KIM", f"slack:{TA}/", "telegram:U0KIM"):
        assert yu.takes(elsewhere) is None
    with pytest.raises(workspace.Refused):
        workspace.Spec.from_dict({"name": "x", **_base(), "chats": [f"slack:{TA}/*X"]})


def _base():
    return {"repo": "unused", "kind": "plain", "suite": "true"}


def test_each_dm_is_owned_by_one_mac_and_no_listed_dm_is_caught(root, tmp_path):
    owns = {}
    for mac in ("Cowboy", "Pirate", "Captain", "Bald"):
        with on(mac, root, tmp_path):
            owns[mac] = {c for c in (TOM_A, KIM_A, f"{TA}/W0X", KEPT, TOM_B, LEE_B, f"{TA}/C0GENERAL")
                         if intake.owns("slack", c, catchable=True)}  # fmt: skip
            assert not any(c.endswith("*") for c in intake.owned("slack"))
    assert owns["Cowboy"] == {TOM_A, f"{TA}/C0GENERAL"}
    assert owns["Pirate"] == {KIM_A, f"{TA}/W0X"}
    assert owns["Captain"] == {TOM_B, LEE_B}
    assert owns["Bald"] == {KEPT}


def test_a_dm_listed_only_in_a_spec_that_does_not_load_is_caught(root, tmp_path):
    with on("Pirate", root, tmp_path):
        assert intake.owns("slack", f"{TA}/U0PAUSED", catchable=True)
        assert intake.owns("slack", f"{TA}/U0BROKE", catchable=True)


def test_a_caught_dm_has_the_workspace_entrys_room_and_role_and_a_listed_one_keeps_its_own(root, tmp_path):
    with on("Pirate", root, tmp_path):
        assert intake.role("slack", KIM_A) == "teammate" and intake.room("slack", KIM_A) == YU_ROOM
        assert (
            intake.team_spec({"channel": "slack", "chat_id": KIM_A, "chat_kind": "dm", "verified": True}).name
            == "yu"
        )
    with on("Cowboy", root, tmp_path):
        assert intake.role("slack", TOM_A) is None and intake.room("slack", TOM_A) == intake.TOMS_OWN_ROOM


async def dm(dsn, chat, text, ts, *, sender=None, name="Kim", **kw) -> dict:
    inbound = intake.Inbound(
        channel="slack", chat_id=chat, chat_kind="dm", message_id=ts, sender_id=sender or chat,
        sender_name=name, sent_at="2026-11-03T09:30:00Z", text=text, **kw,
    )  # fmt: skip
    async with await db.connect(dsn) as conn:
        got = await intake.receive(conn, inbound)
        await intake.bind(conn)
    (bound,) = await bridges.of_type(dsn, "message.bound", received_id=got.received_id)
    return bound


async def brief(dsn, task_id):
    async with await db.connect(dsn) as conn:
        return await tasks.brief(conn, task_id), await ledger.read(conn, task_id)


def test_every_message_in_a_caught_dm_wakes_its_teammate_session(dsn, root, tmp_path):
    with on("Pirate", root, tmp_path):

        async def go():
            first = await dm(dsn, KIM_A, "hi there", "1793700000.000100")
            second = await dm(dsn, KIM_A, "no mention here either", "1793700000.000200")
            return first, second, await brief(dsn, first["task_id"])

        first, second, (b, _) = run(go())
    assert (first["as"], second["as"]) == ("steer", "steer") and first["task_id"] == second["task_id"]
    assert b.project == {"name": "yu"} and b.chat == {"channel": "slack", "chat_id": KIM_A}
    assert b.instruction.startswith(
        f"You are in a direct message with Kim on Slack (chat id {KIM_A}), not Tom;"
    )


def test_toms_dm_in_a_caught_workspace_is_a_teammate_dm_by_tom_and_his_listed_dm_stays_his_own(
    dsn, root, tmp_path
):
    async def go():
        with on("Captain", root, tmp_path):
            caught = await dm(dsn, TOM_B, "hi", "1793700001.000100", name="Tom")
            b, rows = await brief(dsn, caught["task_id"])
        with on("Cowboy", root, tmp_path):
            own = await dm(dsn, TOM_A, "hi", "1793700001.000200", name="Tom")
            ob, _ = await brief(dsn, own["task_id"])
        return caught, b, rows, own, ob

    caught, b, rows, own, ob = run(go())
    assert caught["as"] == "steer" and b.project == {"name": "ma"}
    assert b.instruction.startswith(f"You are in a direct message with Tom on Slack (chat id {TOM_B});")
    (steered,) = bridges.typed(rows, "message.steered")
    assert steered["provenance"]["by"] == "tom"
    assert own["as"] == "steer" and ob.project == {"name": "valor"} and "Tom's own chat" in ob.instruction


def test_toms_reaction_in_his_caught_dm_steers_its_session_and_starts_nothing(dsn, root, tmp_path):
    with on("Captain", root, tmp_path):

        async def go():
            first = await dm(dsn, TOM_B, "hi", "1793700002.000100", name="Tom")
            react = await dm(dsn, TOM_B, ":+1:", "1793700002.000500/+1", name="Tom",
                             kind="reaction", reply_to="1793700002.000500", topic_id="1793700002.000500")  # fmt: skip
            async with await db.connect(dsn) as conn:
                n = (await (await conn.execute(
                    "SELECT count(*) FROM documents WHERE kind = 'task' AND body->>'instruction' LIKE '%:+1:%'"
                )).fetchone())[0]  # fmt: skip
            return first, react, n

        first, react, n = run(go())
    assert react["task_id"] == first["task_id"] and react["as"] in ("steer", "heard") and n == 0


def test_a_report_to_a_caught_dm_opens_its_session_under_the_workspace_entrys_spec(dsn, root, tmp_path):
    with on("Captain", root, tmp_path):

        async def go():
            async with await db.connect(dsn) as conn:
                task_id = await intake.session_for(conn, "slack", LEE_B)
                return await tasks.brief(conn, task_id)

        b = run(go())
    assert b.project == {"name": "ma"} and b.chat == {"channel": "slack", "chat_id": LEE_B}


def test_slackbot_is_no_person_and_its_dm_is_neither_caught_nor_recorded(root, tmp_path):
    assert not slack_inbound.wanted({"user": "USLACKBOT", "text": "Reminder: stand-up"}, "UVALOR")
    assert slack_inbound.wanted({"user": "U0KIM", "text": "hi"}, "UVALOR")


def test_the_bridge_receives_a_caught_dm_live(root, tmp_path):
    got = []
    with on("Captain", root, tmp_path):
        k = SimpleNamespace(**{**vars(fake_kernel(got=got)), "owns": intake.owns, "owned": intake.owned})
        wa, wb = Wire(TA, "UVALORA"), Wire(TB, "UVALORB")
        b = SlackBridge([wa, wb], k, seen=tmp_path / "seen.json")
        connect_all(b)
        im = {
            "type": "message",
            "channel_type": "im",
            "channel": "D0X",
            "ts": "1793700003.000100",
            "text": "hey",
        }
        run(wb.on_message("E1", {**im, "user": "W0LEE"}))
        run(wa.on_message("E2", {**im, "user": "U0KIM"}))  # no A entry on this Mac
        run(wb.on_message("E3", {**im, "user": "USLACKBOT", "ts": "1793700003.000200"}))
    assert [m.chat_id for m in got] == [LEE_B]
    assert (wb.acked, wa.acked) == (["E1", "E3"], ["E2"])


# -- gap fill of caught chats ---------------------------------------------------

MARK = "1793700000.000000"


def said(user, ts, text="hey"):
    return {"type": "message", "user": user, "ts": ts, "text": text}


class Dms(Wire):
    """A workspace whose `conversations.list` pages are `pages` and whose
    chats hold `msgs`, by Slack channel id."""

    def __init__(self, team, user, pages, msgs):
        super().__init__(team, user)
        self.pages, self.msgs = pages, msgs

    async def conversations(self, cursor=None):
        i = int(cursor or 0)
        self.calls.append(("list", i))
        return self.pages[i], (str(i + 1) if i + 1 < len(self.pages) else None)

    async def history(self, channel, *, oldest=None, inclusive=False, cursor=None, limit=None, latest=None):
        if latest is not None and oldest is None:
            return [], None
        self.calls.append(("history", channel))
        ms = self.msgs.get(channel, [])
        if oldest is not None:
            ms = [m for m in ms if m["ts"] > oldest or (inclusive and m["ts"] == oldest)]
        return sorted(ms, key=lambda m: m["ts"], reverse=True)[: limit or None], None


def im(channel, user, **kw):
    return {"id": channel, "is_im": True, "user": user, **kw}


def caught(root, tmp_path, mac, wire, got, *, lowest=None, seen=None):
    """The bridge on `mac` over `wire`, with the real owns, owned and catching."""
    async def lowest_ts(conn, channel, chat):
        return lowest

    k = SimpleNamespace(**{**vars(fake_kernel(got=got)), "owns": intake.owns, "owned": intake.owned,
                           "catching": intake.catching, "lowest_ts": lowest_ts})  # fmt: skip
    path = tmp_path / "seen.json"
    if seen is not None:
        path.write_text(json.dumps(seen))
    b = SlackBridge([wire], k, seen=path)
    connect_all(b)
    return b


@pytest.mark.parametrize("lowest", [None, "1793600000.000000"])
def test_gap_fill_takes_a_caught_dm_and_group_dm_from_the_workspaces_catch_mark(root, tmp_path, lowest):
    """A DM sent while the bridge was down is taken from the mark, whether
    the ledger has the chat's earlier rows or none; a message before the
    mark that the ledger lacks is not; Valor's own, Slackbot's and a
    deleted person's DMs are not read."""
    got = []
    w = Dms(TB, "UVALORB", [[im("D0LEE", "W0LEE"), im("D0SELF", "UVALORB")],
                            [im("D0BOT", "USLACKBOT"), im("D0GONE", "U0GONE", is_user_deleted=True),
                             {"id": "C0MPIM", "is_mpim": True}]],
            {"D0LEE": [said("W0LEE", "1793690000.000100", "old"), said("W0LEE", "1793700005.000100", "new")],
             "C0MPIM": [said("W0LEE", "1793700006.000100", "group")],
             "D0SELF": [said("U0SELF", "1793700007.000100")], "D0BOT": [said("U0X", "1793700007.000100")],
             "D0GONE": [said("U0GONE", "1793700007.000100")]})  # fmt: skip
    with on("Captain", root, tmp_path):
        b = caught(root, tmp_path, "Captain", w, got, lowest=lowest, seen={f"{TB}/*": {"ts": MARK, "inclusive": False}})
        run(b.tick())
    assert [(m.chat_id, m.chat_kind, m.text) for m in got] == [
        (LEE_B, "dm", "new"),
        (f"{TB}/C0MPIM", "group", "group"),
    ]
    read = [c[1] for c in w.calls if c[0] == "history"]
    assert read == ["C0CRM", "D0LEE", "C0MPIM"]  # the listed channel first
    assert b._seen.get(LEE_B) == ("1793700005.000100", False)


def test_the_first_catch_round_sets_the_mark_to_now_and_takes_nothing_older(root, tmp_path):
    got = []
    w = Dms(TB, "UVALORB", [[im("D0LEE", "W0LEE")]], {"D0LEE": [said("W0LEE", "1793700005.000100")]})
    with on("Captain", root, tmp_path):
        b = caught(root, tmp_path, "Captain", w, got)
        run(b.tick())
    assert got == []
    assert float(b._seen.get(f"{TB}/*")[0]) > float("1793700005.000100")


def test_a_dm_listed_by_id_on_any_mac_and_a_workspace_with_no_entry_are_not_caught(root, tmp_path):
    """On the Pirate (A's entry): Tom's DM listed on the Cowboy and one
    listed on the Bald are left to them; the Cowboy, with no entry, lists
    no conversations."""
    got = []
    msgs = {c: [said("U0X", "1793700005.000100")] for c in ("D0TOM", "D0KEPT", "D0KIM")}
    pages = [[im("D0TOM", "U0TOM"), im("D0KEPT", "U0KEPT"), im("D0KIM", "U0KIM")]]
    w = Dms(TA, "UVALORA", pages, msgs)
    with on("Pirate", root, tmp_path):
        b = caught(root, tmp_path, "Pirate", w, got, seen={f"{TA}/*": {"ts": MARK, "inclusive": False}})
        run(b.tick())
    assert [m.chat_id for m in got] == [KIM_A]
    w = Dms(TA, "UVALORA", pages, msgs)
    with on("Cowboy", root, tmp_path / "c"):
        (tmp_path / "c").mkdir()
        b = caught(root, tmp_path / "c", "Cowboy", w, [])
        run(b.tick())
    assert not any(c[0] == "list" for c in w.calls if c != "connect")


def test_a_round_out_of_budget_resumes_with_the_dms_it_had_not_filled(root, tmp_path):
    got = []
    pages = [[im(f"D0P{i}", f"U0P{i}") for i in range(3)]]
    w = Dms(TB, "UVALORB", pages, {f"D0P{i}": [said(f"U0P{i}", f"179370000{i + 1}.000100")] for i in range(3)})
    with on("Captain", root, tmp_path):
        b = caught(root, tmp_path, "Captain", w, got, seen={f"{TB}/*": {"ts": MARK, "inclusive": False}})
        for _ in range(3):
            b.budgets[TB] = gap.Budget(calls=2)  # the listed channel and one DM a tick
            run(b.tick())
    read = [c[1] for c in w.calls if c != "connect" and c[0] == "history"]
    assert read == ["C0CRM", "D0P0", "C0CRM", "D0P1", "C0CRM", "D0P2"]
    assert [m.chat_id for m in got] == [f"{TB}/U0P{i}" for i in range(3)]
    assert [c for c in w.calls if c != "connect" and c[0] == "list"] == [("list", 0)]


def test_an_unlisted_chat_is_caught_only_when_the_bridge_says_it_is_a_dm_or_group_dm(root, tmp_path):
    with on("Pirate", root, tmp_path):
        assert intake.owns("slack", f"{TA}/C0MPIM", catchable=True) and intake.owns("slack", KIM_A, catchable=True)
        assert not intake.owns("slack", f"{TA}/C0MPIM") and not intake.owns("slack", KIM_A)
        assert intake.owns("slack", f"{TA}/C0YUDEV")
        assert not intake.owns("slack", f"{TA}/C0GENERAL", catchable=True)  # listed on the Cowboy
        assert intake.role("slack", f"{TA}/C0MPIM") == "teammate"
        assert intake.room("slack", f"{TA}/C0MPIM") == YU_ROOM


def test_the_bridge_receives_an_unlisted_group_dm_and_no_unlisted_channel(root, tmp_path):
    got = []
    with on("Captain", root, tmp_path):
        k = SimpleNamespace(**{**vars(fake_kernel(got=got)), "owns": intake.owns, "owned": intake.owned})
        wa, wb = Wire(TA, "UVALORA"), Wire(TB, "UVALORB")
        b = SlackBridge([wa, wb], k, seen=tmp_path / "seen.json")
        connect_all(b)
        msg = {"type": "message", "user": "W0LEE", "text": "hey"}
        run(wb.on_message("E1", {**msg, "channel_type": "mpim", "channel": "C0MPIM", "ts": "1793700004.000100"}))
        run(wb.on_message("E2", {**msg, "channel_type": "channel", "channel": "C0RANDOM", "ts": "1793700004.000200"}))
        run(wb.on_message("E3", {**msg, "channel_type": "group", "channel": "C0PRIVATE", "ts": "1793700004.000300"}))
        run(b.tick())
    assert [(m.chat_id, m.chat_kind) for m in got] == [(f"{TB}/C0MPIM", "group")]
    assert wb.acked == ["E1", "E2", "E3"]
