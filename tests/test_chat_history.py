"""A turn reads and searches a chat's history through its running bridge:
`core.bridge.reads` over each bridge's `read`, `valor-telegram read` and
`valor-slack read` (`tools/valor_read.py`), and the per-turn install and
`VALOR_CHAT` (`core/__main__.py` `_turn_for`)."""

import asyncio
import json
import shutil
import socket
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from bridges.slack import __main__ as slack_main
from bridges.slack.bridge import SlackBridge
from bridges.slack.wire import Refused as SlackRefused
from bridges.telegram import gap
from bridges.telegram.bridge import TelegramBridge
from bridges.telegram.wire import Refused, TelethonWire
from core import bridge, workspace
from tests import bridges
from tests.telegram_emulator import EmulatorWire
from tools import valor_read

pytestmark = pytest.mark.spend(usd=0)

GROUP = -1_000_000_900_001


def get(port: int, **query) -> tuple[int, dict]:
    url = f"http://127.0.0.1:{port}/history?" + "&".join(f"{k}={v}" for k, v in query.items())
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


async def served(reader):
    runner = await bridge.reads(reader, 0)
    return runner, runner.addresses[0][1]


# -- Telegram, over the emulator ---------------------------------------------


async def telegram(emu):
    wire = EmulatorWire(emu.url)
    await wire.connect()
    runner, port = await served(TelegramBridge(wire, SimpleNamespace(split_text=None)))
    return wire, runner, port


def test_telegram_latest_newest_first_with_sender_time_id_and_reply(emu):
    emu.control(chats=[{"id": GROUP, "kind": "supergroup"}])
    first = emu.inject(GROUP, "the deploy plan", sender_id=7, sender_name="Tom", live=False)
    emu.inject(GROUP, "", service=True, live=False)
    emu.call("inject", chat=GROUP, text="", live=False, media={"kind": "photo", "name": "a.jpg"})
    mine = emu.call("inject", chat=GROUP, text="on it", out=True, sender_id=1000, reply_to=first, live=False)

    async def go():
        wire, runner, port = await telegram(emu)
        try:
            status, out = await asyncio.to_thread(get, port, chat=GROUP)
        finally:
            await runner.cleanup()
            await wire.close()
        assert status == 200
        got = out["messages"]
        assert [m["id"] for m in got] == [mine["id"], first + 2, first]  # the service message is left out
        assert got[0] | {"sent_at": None} == {
            "id": mine["id"], "sent_at": None, "sender_id": 1000, "sender_name": "Someone",
            "out": True, "reply_to": first, "text": "on it", "media": None,
        }  # fmt: skip
        assert got[1]["media"] == {"kind": "photo", "name": "a.jpg"}
        assert got[2]["sender_name"] == "Tom" and got[2]["sent_at"].endswith("+00:00")

    asyncio.run(go())


def test_telegram_search_paging_limit_and_empty_chat(emu):
    emu.control(chats=[{"id": GROUP, "kind": "supergroup"}, {"id": GROUP - 1, "kind": "supergroup"}])
    ids = [emu.inject(GROUP, f"note {i}" + (" Deploy" if i % 2 else ""), live=False) for i in range(105)]

    async def go():
        wire, runner, port = await telegram(emu)
        try:
            return [
                await asyncio.to_thread(get, port, **q)
                for q in (
                    {"chat": GROUP, "q": "deploy", "limit": 3},
                    {"chat": GROUP, "before": ids[10], "limit": 5},
                    {"chat": GROUP, "limit": 500},
                    {"chat": GROUP - 1},
                )
            ]
        finally:
            await runner.cleanup()
            await wire.close()

    (s1, found), (s2, older), (s3, clamped), (s4, empty) = asyncio.run(go())
    assert [m["id"] for m in found["messages"]] == [ids[103], ids[101], ids[99]]
    assert [m["id"] for m in older["messages"]] == ids[5:10][::-1]
    assert len(clamped["messages"]) == 100
    assert empty == {"messages": []} and {s1, s2, s3, s4} == {200}


def test_telegram_disconnected_is_503_and_bad_chat_400(emu):
    async def go():
        wire, runner, port = await telegram(emu)
        try:
            await wire.disconnect()
            down = await asyncio.to_thread(get, port, chat=GROUP)
            bad = await asyncio.to_thread(get, port, chat="the-team")
            none = await asyncio.to_thread(get, port, q="x")
        finally:
            await runner.cleanup()
            await wire.close()
        return down, bad, none

    down, bad, none = asyncio.run(go())
    assert down == (503, {"error": "not connected"})
    assert bad == (400, {"error": "a Telegram chat and message are named by number"})
    assert none[0] == 400


# -- Telegram chats and members: metadata to pick a chat -----------------------


def getp(port: int, path: str, **query) -> tuple[int, dict]:
    url = f"http://127.0.0.1:{port}/{path}?" + urllib.parse.urlencode(query)
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


class Untouched:
    """A kernel that records every use, to show a listing makes none."""

    split_text = None  # read by the bridge's construction

    def __init__(self):
        self.used = []

    def __getattr__(self, name):
        self.used.append(name)
        raise AttributeError(name)


def listing(emu, tmp_path, *queries):
    async def go():
        wire = EmulatorWire(emu.url)
        await wire.connect()
        kernel = Untouched()
        reader = TelegramBridge(wire, kernel, seen=tmp_path / "seen.json", sends=tmp_path / "sends.json")
        runner, port = await served(reader)
        try:
            out = [await asyncio.to_thread(getp, port, path, **q) for path, q in queries]
            await wire.disconnect()
            out.append(await asyncio.to_thread(getp, port, "chats"))
            return out, kernel.used
        finally:
            await runner.cleanup()
            await wire.close()

    return asyncio.run(go())


def test_telegram_chats_lists_every_kind_newest_active_first_and_records_nothing(emu, tmp_path):
    DM, BASIC, SUPER, CHANNEL = 7, -4_000_000_001, GROUP, -1_000_000_900_002
    emu.control(
        chats=[
            {"id": DM, "kind": "dm", "title": "Tom Counsell"},
            {"id": BASIC, "kind": "group", "title": "Care Team"},
            {"id": SUPER, "kind": "supergroup", "title": "The care rota"},
            {"id": CHANNEL, "kind": "channel", "title": "Announcements"},
        ]
    )
    for chat, at in (
        (CHANNEL, "2026-12-01"),
        (DM, "2026-12-10"),
        (SUPER, "2026-12-20"),
        (BASIC, "2026-12-29"),
    ):
        emu.inject(chat, "hello", date=f"{at}T09:00:00+00:00", live=False)
    before = {c: emu.messages(c) for c in (DM, BASIC, SUPER, CHANNEL)}

    (everything, care, two, clamped, down), used = listing(
        emu,
        tmp_path,
        ("chats", {}),
        ("chats", {"q": "CARE"}),
        ("chats", {"limit": 2}),
        ("chats", {"limit": 5000}),
    )
    assert everything == (200, {"chats": [
        {"id": BASIC, "title": "Care Team", "kind": "group", "last_active": "2026-12-29T09:00:00+00:00"},
        {"id": SUPER, "title": "The care rota", "kind": "group", "last_active": "2026-12-20T09:00:00+00:00"},
        {"id": DM, "title": "Tom Counsell", "kind": "dm", "last_active": "2026-12-10T09:00:00+00:00"},
        {"id": CHANNEL, "title": "Announcements", "kind": "channel", "last_active": "2026-12-01T09:00:00+00:00"},
    ]})  # fmt: skip
    assert [c["id"] for c in care[1]["chats"]] == [BASIC, SUPER]  # the filter runs before the limit
    assert [c["id"] for c in two[1]["chats"]] == [BASIC, SUPER]
    assert len(clamped[1]["chats"]) == 4
    assert down == (503, {"error": "not connected"})
    # No chat is owned by any project here, and nothing reached the kernel, the seen file or Telegram.
    assert used == [] and not (tmp_path / "seen.json").exists()
    assert {c: emu.messages(c) for c in before} == before and emu.call("state")["reads"] == {}


def test_telegram_members_names_ids_search_bad_chat_and_refusal(emu, tmp_path):
    people = [
        {"id": 7, "name": "Tom Counsell", "username": "tomc"},
        {"id": 1000, "name": "Valor Engels", "username": "valorengels"},
        {"id": 55, "name": "Rota Bot", "bot": True},
    ]
    emu.control(
        chats=[
            {"id": GROUP, "kind": "supergroup", "title": "Team", "members": people},
            {"id": GROUP - 1, "kind": "channel", "refuse": "ChatAdminRequiredError: admin required"},
        ]
    )
    (everyone, tom, one, bad, none, refused, _), used = listing(
        emu, tmp_path,
        ("members", {"chat": GROUP}), ("members", {"chat": GROUP, "q": "tom"}),
        ("members", {"chat": GROUP, "limit": 1}), ("members", {"chat": "the-team"}),
        ("members", {}), ("members", {"chat": GROUP - 1}),
    )  # fmt: skip
    assert everyone == (200, {"members": [
        {"id": 7, "name": "Tom Counsell", "username": "tomc", "bot": False},
        {"id": 1000, "name": "Valor Engels", "username": "valorengels", "bot": False},
        {"id": 55, "name": "Rota Bot", "username": None, "bot": True},
    ]})  # fmt: skip
    assert [m["id"] for m in tom[1]["members"]] == [7] and [m["id"] for m in one[1]["members"]] == [7]
    assert bad == (400, {"error": "a Telegram chat is named by number"})
    assert none == (400, {"error": "name the chat: ?chat=<id>"})
    assert refused == (503, {"error": "ChatAdminRequiredError: admin required"})
    assert used == []


def test_gap_fill_reads_history_without_a_search():
    calls = []

    class Wire:
        async def history(self, chat_id, **kw):
            calls.append(kw)
            return []

    async def recorded(ids):
        return set()

    asyncio.run(gap.missing(Wire(), GROUP, stop_id=0, recorded=recorded))
    assert calls == [{"offset_id": 0, "limit": gap.PAGE}]


def test_gap_fill_skips_a_chat_telegram_refuses_and_fills_the_rest():
    """A spec'd chat the account is not in (a Mac, 2026-10-22) dropped
    the connection on every pass, so no chat of that Mac was answered."""
    other = GROUP - 1

    class Wire:
        dropped = False

        def on_message(self, handler):
            pass

        async def history(self, chat_id, **kw):
            if chat_id == GROUP:
                raise Refused("Could not find the input entity for PeerChannel")
            return [SimpleNamespace(id=42)]

        async def disconnect(self):
            self.dropped = True

    class Kernel:
        split_text = None

        def owned(self, channel):
            return [str(GROUP), str(other)]

        @asynccontextmanager
        async def conn(self):
            yield None

        async def lowest(self, conn, channel, chat):
            return None

    wire = Wire()
    bridge = TelegramBridge(wire, Kernel())
    assert asyncio.run(bridge.fill())
    assert not wire.dropped
    assert bridge._seen.get(str(other)) == 42


def test_a_chat_telethon_cannot_resolve_is_refused():
    wire = object.__new__(TelethonWire)
    wire.client = SimpleNamespace(is_connected=lambda: True)

    async def unreachable():
        raise ValueError("Could not find the input entity for PeerChannel(channel_id=3794218389)")

    with pytest.raises(Refused):
        asyncio.run(wire._call(unreachable()))


# -- Slack, over a fake wire --------------------------------------------------


class SlackFake:
    team_id, user_id = "T0ABC", "UVALOR"

    def __init__(self, matches=(), refuse=None):
        self.calls = []
        self.matches = list(matches)
        self.refuse = refuse

    async def open_im(self, user):
        return "D0TOM"

    async def user_name(self, user):
        return {"UTOM": "Tom Counsell", "UVALOR": "Valor Engels"}.get(user, "")

    async def history(self, channel, *, latest=None, limit):
        self.calls.append(("history", channel, latest, limit))
        return [
            {"ts": "1792000002.000200", "user": "UVALOR", "text": "done", "thread_ts": "1792000001.000100"},
            {"ts": "1792000001.000100", "user": "UTOM", "text": "ship it", "files": [{"name": "spec.pdf"}]},
        ], None

    async def search(self, query, *, count):
        self.calls.append(("search", query, count))
        if self.refuse:
            raise SlackRefused(self.refuse)
        return self.matches


def slack_read(fake, **query):
    async def go():
        runner, port = await served(SlackBridge(fake, SimpleNamespace(split_text=None)))
        try:
            return await asyncio.to_thread(get, port, **query)
        finally:
            await runner.cleanup()

    return asyncio.run(go())


def test_slack_history_shape_and_before_pages_strictly_older():
    fake = SlackFake()
    status, out = slack_read(fake, chat="T0ABC/C0TEAM", before="1792000009.000000", limit=2)
    assert status == 200 and fake.calls == [("history", "C0TEAM", "1792000009.000000", 2)]
    reply, root = out["messages"]
    assert reply == {
        "id": "1792000002.000200", "sent_at": "2026-10-14T17:46:42.000200+00:00", "sender_id": "UVALOR",
        "sender_name": "Valor Engels", "out": True, "reply_to": "1792000001.000100", "text": "done",
        "media": None,
    }  # fmt: skip
    assert root["reply_to"] is None and root["media"] == {"kind": "document", "name": "spec.pdf"}
    assert root["sender_name"] == "Tom Counsell" and root["out"] is False


def test_slack_search_in_the_channel_only_and_in_a_dm():
    link = "https://x.slack.com/archives/C0TEAM/p1792000003000300?thread_ts=1792000001.000100"
    matches = [
        {"ts": "1792000003.000300", "user": "UTOM", "text": "the deploy", "channel": {"id": "C0TEAM"}, "permalink": link},
        {"ts": "1792000004.000400", "user": "UTOM", "text": "deploy elsewhere", "channel": {"id": "C0OTHER"}},
    ]  # fmt: skip
    fake = SlackFake(matches)
    status, out = slack_read(fake, chat="T0ABC/C0TEAM", q="deploy", limit=20)
    assert status == 200 and fake.calls == [("search", "deploy in:<#C0TEAM>", 20)]
    assert [(m["id"], m["reply_to"]) for m in out["messages"]] == [("1792000003.000300", "1792000001.000100")]

    dm = SlackFake([{**matches[0], "channel": {"id": "D0TOM"}}])
    status, out = slack_read(dm, chat="T0ABC/UTOM", q="deploy")
    assert dm.calls == [("search", "deploy in:<@UTOM>", 50)] and len(out["messages"]) == 1


def test_slack_search_without_scope_is_503_and_before_with_search_400():
    assert slack_read(SlackFake(refuse="missing_scope"), chat="T0ABC/C0TEAM", q="x") == (
        503,
        {"error": "missing_scope"},
    )
    status, out = slack_read(SlackFake(), chat="T0ABC/C0TEAM", q="x", before="1.0")
    assert (status, out) == (400, {"error": "before does not apply to a Slack search"})
    assert "search:read" in slack_main.manifest()["oauth_config"]["scopes"]["user"]


def test_slack_reads_only_history():
    async def go():
        runner, port = await served(SlackBridge(SlackFake(), SimpleNamespace(split_text=None)))
        try:
            with pytest.raises(urllib.error.HTTPError) as e:
                await asyncio.to_thread(urllib.request.urlopen, f"http://127.0.0.1:{port}/chats", timeout=10)
            return e.value.code, await asyncio.to_thread(get, port, chat="T0ABC/C0TEAM")
        finally:
            await runner.cleanup()

    missing, (status, _) = asyncio.run(go())
    assert (missing, status) == (404, 200)


# -- the command --------------------------------------------------------------


class Stub:
    """A read endpoint on a free port in a thread of its own, answering
    one Telegram chat's two messages, two chats, and two members."""

    def __init__(self):
        self.asked = []
        self.loop = asyncio.new_event_loop()
        ready = threading.Event()

        async def read(chat, q, limit, before):
            self.asked.append((chat, q, limit, before))
            return [
                {"id": 12, "sent_at": "2026-10-16T10:05:00+00:00", "sender_name": "Valor", "out": True,
                 "reply_to": 11, "text": "yes", "media": None},
                {"id": 11, "sent_at": "2026-10-16T10:00:00+00:00", "sender_name": "Tom", "out": False,
                 "reply_to": None, "text": "can we ship\nthis?", "media": {"kind": "photo", "name": "x.png"}},
            ]  # fmt: skip

        async def chats(q, limit):
            self.asked.append(("chats", q, limit))
            return [
                {"id": -1009503296801, "title": "The Team", "kind": "group", "last_active": "2026-12-29T10:02:00+00:00"},
                {"id": 77, "title": "", "kind": "dm", "last_active": None},
            ]  # fmt: skip

        async def members(chat, q, limit):
            self.asked.append(("members", chat, q, limit))
            return [
                {"id": 7, "name": "Tom", "username": "tom", "bot": False},
                {"id": 9, "name": "Helper", "username": None, "bot": True},
            ]

        self.read, self.chats, self.members = read, chats, members

        async def start():
            self.runner, self.port = await served(self)
            ready.set()

        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        asyncio.run_coroutine_threadsafe(start(), self.loop)
        ready.wait(10)

    def stop(self):
        asyncio.run_coroutine_threadsafe(self.runner.cleanup(), self.loop).result(10)
        self.loop.call_soon_threadsafe(self.loop.stop)


@pytest.fixture
def stub():
    s = Stub()
    yield s
    s.stop()


def test_cli_prints_oldest_first_for_the_turns_chat(stub, monkeypatch, capsys):
    monkeypatch.setenv("VALOR_TELEGRAM_READ_PORT", str(stub.port))
    monkeypatch.setenv("VALOR_CHAT", "telegram:-1009503296801")
    assert valor_read.main(["read", "--search", "ship", "-n", "5"], "/x/bin/valor-telegram") == 0
    assert stub.asked == [("-1009503296801", "ship", 5, None)]
    assert capsys.readouterr().out.splitlines() == [
        "[2026-10-16 10:00 UTC] Tom (message 11): can we ship",
        "this? [photo: x.png]",
        "[2026-10-16 10:05 UTC] Valor (you) (message 12, replying to 11): yes",
    ]


def test_cli_names_what_is_missing(monkeypatch, capsys):
    monkeypatch.setenv("VALOR_CHAT", "slack:T0ABC/C0TEAM")
    assert valor_read.main(["read"], "valor-telegram") == 2
    assert "name the chat; this turn's own chat is slack:T0ABC/C0TEAM" in capsys.readouterr().err
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setenv("VALOR_TELEGRAM_READ_PORT", str(port))
    assert valor_read.main(["read", "-100"], "valor-telegram") == 1
    assert f"the telegram bridge is not answering on 127.0.0.1:{port}" in capsys.readouterr().err


def test_cli_lists_chats_and_members(stub, monkeypatch, capsys):
    monkeypatch.setenv("VALOR_TELEGRAM_READ_PORT", str(stub.port))
    monkeypatch.setenv("VALOR_CHAT", "telegram:-1009503296801")
    assert valor_read.main(["chats", "-s", "team", "-n", "5"], "valor-telegram") == 0
    assert capsys.readouterr().out.splitlines() == [
        "-1009503296801  group  2026-12-29 10:02 UTC  The Team",
        "77  dm  never  (no title)",
    ]
    assert valor_read.main(["members"], "valor-telegram") == 0
    assert capsys.readouterr().out.splitlines() == ["7  Tom (@tom)", "9  Helper [bot]"]
    assert valor_read.main(["members", "telegram:-100555", "--json", "-s", "he"], "valor-telegram") == 0
    assert json.loads(capsys.readouterr().out)[1] == {
        "id": 9,
        "name": "Helper",
        "username": None,
        "bot": True,
    }
    assert stub.asked == [
        ("chats", "team", 5),
        ("members", "-1009503296801", None, 100),
        ("members", "-100555", "he", 100),
    ]


def test_cli_chats_and_members_are_telegrams_only(monkeypatch, capsys):
    with pytest.raises(SystemExit) as e:
        valor_read.main(["chats"], "valor-slack")
    assert e.value.code == 2
    monkeypatch.setenv("VALOR_CHAT", "slack:T0ABC/C0TEAM")
    assert valor_read.main(["members"], "valor-telegram") == 2
    assert "name the chat; this turn's own chat is slack:T0ABC/C0TEAM" in capsys.readouterr().err


def test_cli_runs_on_the_turns_python3(stub, tmp_path):
    """As installed, under the `python3` a turn's PATH finds (3.9 on macOS)."""
    workspace.install_tools(tmp_path)
    out = subprocess.run(
        [shutil.which("python3"), str(tmp_path / "valor-telegram"), "read", "-100", "--json"],
        env={"VALOR_TELEGRAM_READ_PORT": str(stub.port), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert [m["id"] for m in json.loads(out.stdout)] == [12, 11]
    out = subprocess.run(
        [shutil.which("python3"), str(tmp_path / "valor-telegram"), "chats"],
        env={"VALOR_TELEGRAM_READ_PORT": str(stub.port), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.splitlines()[0] == "-1009503296801  group  2026-12-29 10:02 UTC  The Team"


# -- every turn gets the tools and its chat ----------------------------------


def turn_env(tmp_path, **brief):
    from core import __main__, tasks

    profile = workspace.check_harness(workspace.Layout(tmp_path), workspace.fresh_dir(tmp_path / "c"), [], {})
    b = tasks.Brief(instruction="x", harness={"sandbox_profile": profile["sandbox_profile"]}, **brief)
    return __main__._turn_for("p", None, b)("http://h:1", "b", "t").env


def test_each_turn_installs_the_tools_and_names_its_chat(tmp_path, monkeypatch):
    # A turn's own chat (the suite run inside a task) is no chat of these.
    monkeypatch.delenv("VALOR_CHAT", raising=False)
    (tmp_path / "bin").mkdir()
    mirror = str(tmp_path / "t" / "kernel.git")
    projects = tmp_path / "projects"
    projects.mkdir()
    (projects / "flowers.toml").write_text(
        bridges.VALOR_SPEC.replace("valor", "flowers") + 'chats = ["slack:T0ABC/C0F", "telegram:-1005"]\n'
    )
    (projects / "bare.toml").write_text(bridges.VALOR_SPEC.replace("valor", "bare"))
    with bridges.configure(
        projects_dir=str(projects), telegram_read_port=9101, call_voice="Kore", tts_model_dir="~/k"
    ):
        session = turn_env(tmp_path, mirror=mirror, chat={"channel": "telegram", "chat_id": "-1009"})
        task = turn_env(tmp_path, mirror=mirror, project={"name": "flowers"})
        bare = turn_env(tmp_path, mirror=mirror, project={"name": "bare"})
        unprovisioned = turn_env(tmp_path, project={"name": "flowers"})
    assert session["VALOR_CHAT"] == "telegram:-1009" and session["VALOR_TELEGRAM_READ_PORT"] == "9101"
    # One voice: a voice note or video speaks in the call's (P-044).
    assert session["YUDAME_TTS_VOICE"] == task["YUDAME_TTS_VOICE"] == "Kore"
    assert session["KOKORO_MODELS_DIR"] == str(Path.home() / "k")
    assert task["VALOR_CHAT"] == "slack:T0ABC/C0F"
    assert "VALOR_CHAT" not in bare and "VALOR_CHAT" not in unprovisioned
    for name in workspace.WORKSPACE_TOOLS:
        assert (tmp_path / "bin" / name).stat().st_mode & 0o111
    assert sorted(p.name for p in (tmp_path / "bin").iterdir()) == sorted(workspace.WORKSPACE_TOOLS)


def test_a_clients_turns_also_carry_its_own_1password_token(tmp_path, monkeypatch):
    """`op-token.<client>` beside `claude-token` is
    `OP_SERVICE_ACCOUNT_TOKEN_<CLIENT>` in every turn of that client's
    projects, and Valor's `OP_SERVICE_ACCOUNT_TOKEN` stays; another
    client's, no client's, and a spec that cannot be read get no client
    token, nor the client's with no file. A shell started as Claude Code
    starts one (zsh, which reads ~/.zshenv, here one sourcing the vault
    `.env`) still has both."""
    monkeypatch.setenv("OP_SERVICE_ACCOUNT_TOKEN", "valor-op")
    (tmp_path / "bin").mkdir()
    mirror = str(tmp_path / "t" / "kernel.git")
    projects, keys, home = tmp_path / "projects", tmp_path / "keys", tmp_path / "home"
    for d in (projects, keys, home):
        d.mkdir()
    for name, client in (("acme", "acme-co"), ("acme-be", "acme-co"), ("other", "globex"), ("bare", None)):
        text = bridges.VALOR_SPEC.replace("valor", name)
        (projects / f"{name}.toml").write_text(text + (f'client = "{client}"\n' if client else ""))

    def env(project=None, **brief):
        with bridges.configure(projects_dir=str(projects), pg_passfile=str(keys / "pgpass")):
            return turn_env(tmp_path, **({"project": {"name": project}} if project else {}), **brief)

    def clients(e):
        return {k: v for k, v in e.items() if k.startswith("OP_SERVICE_ACCOUNT_TOKEN_")}

    assert clients(env("acme", mirror=mirror)) == {}  # no file yet
    (keys / "op-token.acme-co").write_text("acme-op\n")
    own = {"OP_SERVICE_ACCOUNT_TOKEN_ACME_CO": "acme-op"}
    task, chat = env("acme", mirror=mirror), env("acme-be", chat={"channel": "slack", "chat_id": "T0ABC/C0F"})
    assert clients(task) == clients(chat) == own
    assert task["OP_SERVICE_ACCOUNT_TOKEN"] == chat["OP_SERVICE_ACCOUNT_TOKEN"] == "valor-op"
    for other in (env("other", mirror=mirror), env("bare", mirror=mirror), env("gone", mirror=mirror),
                  env(mirror=mirror)):  # fmt: skip
        assert clients(other) == {} and other["OP_SERVICE_ACCOUNT_TOKEN"] == "valor-op"
    (home / "vault.env").write_text("OP_SERVICE_ACCOUNT_TOKEN=valor-op\n")
    (home / ".zshenv").write_text(f"set -a; source {home / 'vault.env'}; set +a\n")
    seen = subprocess.run(
        ["/bin/zsh", "-c", 'echo "$OP_SERVICE_ACCOUNT_TOKEN $OP_SERVICE_ACCOUNT_TOKEN_ACME_CO"'],
        env={**task, "ZDOTDIR": str(home)}, capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert seen.stdout == "valor-op acme-op\n"


def test_two_installs_at_once_both_succeed(tmp_path):
    errors = []

    def install():
        try:
            for _ in range(20):
                workspace.install_tools(tmp_path)
        except Exception as e:  # noqa: BLE001  collected for the assertion
            errors.append(e)

    threads = [threading.Thread(target=install) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    source = Path(workspace.TOOLS_DIR / "valor_read.py").read_bytes()
    assert (tmp_path / "valor-slack").read_bytes() == source
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(workspace.WORKSPACE_TOOLS)
