"""A turn reads its own project's record through the kernel (`core/record.py`,
the gateway's `record/` route, `valor-record`), every chat of the project
both ways and nothing of another's; and its Brief names the memory index of
each other chat session of the project (`record.memories`)."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import aiohttp
import pytest
from aiohttp import web

from core import db, ledger, record, tasks
from core.gateway import Gateway
from tests import bridges
from tests.ports import listen
from tools import valor_record

pytestmark = pytest.mark.spend(usd=0)

SPEC = 'name = "{name}"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\nchats = [{chats}]\n'
CHAT1, CHAT2, CHAT3, CHAT4 = "-1001", "-1002", "-1003", "-1004"


def chat(chat_id: str, channel: str = "telegram") -> dict:
    return {"channel": channel, "chat_id": chat_id}


async def message(
    conn, chat_id: str, text: str, bound_to: str | None, as_: str = "steer", channel="telegram"
):
    rid = ledger.new_id()
    await ledger.append(conn, channel, "message.received", {
        "received_id": rid, "channel": channel, "chat_id": chat_id, "message_id": rid[:6], "text": text,
        "sender_name": "Kim", "sender_id": "7", "sent_at": "2026-10-24T08:00:00+00:00", "reply_to": None,
    })  # fmt: skip
    if bound_to is not None:
        await ledger.append(
            conn, channel, "message.bound", {"received_id": rid, "task_id": bound_to, "as": as_}
        )
    return rid


def session_brief(project: str, chat_id: str, root: Path, channel="telegram") -> tasks.Brief:
    """A chat session whose Claude Code memory index is in its own config
    directory, under its git root's key."""
    memory = root / "state" / "work" / "claude" / "projects" / "-x-kernel-git" / "memory"
    memory.mkdir(parents=True)
    (memory / "MEMORY.md").write_text(f"- [{chat_id}](note.md) what {chat_id} learned\n")
    return tasks.Brief(
        instruction=f"chat {chat_id}", project={"name": project}, chat=chat(chat_id, channel),
        mirror=str(root / "kernel.git"), workspace=str(root / "repo"),
    )  # fmt: skip


async def seed(dsn: str, tmp: Path) -> dict:
    async with await db.connect(dsn) as conn:
        t = {}
        t["s1"] = await tasks.start(conn, session_brief("a", CHAT1, tmp / "s1"))
        t["s2"] = await tasks.start(conn, session_brief("a", CHAT2, tmp / "s2"))
        t["mail"] = await tasks.start(conn, session_brief("a", "<root@a.test>", tmp / "mail", "email"))
        t["s3"] = await tasks.start(conn, session_brief("b", CHAT3, tmp / "s3"))
        # A DM's session from before the DM moved out of a's spec.
        t["s4"] = await tasks.start(conn, session_brief("a", CHAT4, tmp / "s4"))
        t["t"] = await tasks.start_child(conn, t["s2"], instruction="build the thing", project={"name": "a"})
        t["t4"] = await tasks.start_child(
            conn, t["s4"], instruction="the moved DM's work", project={"name": "a"}
        )
        t["b"] = await tasks.start(conn, tasks.Brief(instruction="b's own work", project={"name": "b"}))
        t["none"] = await tasks.start(conn, tasks.Brief(instruction="no project"))
        m = {}
        m["steer"] = await message(conn, CHAT2, "can you build the thing", t["s2"])
        m["heard"] = await message(conn, CHAT2, "lunch at noon", t["s2"], "heard")
        await ledger.append(conn, "telegram", "reaction.requested", {
            "received_id": m["steer"], "reaction_id": "r1", "emoji": "👍", "stage": "seen"})  # fmt: skip
        m["mail"] = await message(conn, "<root@a.test>", "the invoice", t["mail"], channel="email")
        m["other"] = await message(conn, CHAT1, "approve b's merge", t["b"], "answer")
        m["b"] = await message(conn, CHAT3, "b's secret plan", t["s3"])
        m["dm"] = await message(conn, CHAT4, "a moved DM's secret", t["s4"])
        await ledger.append(conn, t["t"], "question.asked", {"question_id": "q1", "text": "which color?"})
        await ledger.append(conn, t["t"], "effect.intent", {"action_type": "push_branch", "target": "w"})
        await ledger.append(conn, t["t"], "effect.outcome", {"action_type": "push_branch", "outcome": "done"})
        await ledger.append(conn, t["t"], "gateway.opened", {"call": "c1"})
        await ledger.append(conn, t["s3"], "question.asked", {"question_id": "q2", "text": "b's question"})
    return {**t, "m": m}


def counts(dsn: str) -> tuple[int, int]:
    async def go():
        async with await db.connect(dsn) as conn:
            e = await (await conn.execute("SELECT count(*), max(id) FROM events")).fetchone()
            d = await (await conn.execute("SELECT count(*) FROM documents")).fetchone()
            return e, d

    return asyncio.run(go())


class World:
    """Seeded specs and ledger, a gateway over a stub upstream that counts
    what reaches it, and a base URL per task asked for."""

    def __init__(self, dsn: str, tmp: Path):
        self.dsn, self.tmp = dsn, tmp
        self.upstream_hits: list[str] = []

    def __enter__(self):
        self.cfg = bridges.operator(self.tmp)
        self.cfg.__enter__()
        projects = self.tmp / "projects"
        chats = lambda *c: ", ".join(f'"telegram:{x}"' for x in c)
        (projects / "a.toml").write_text(
            SPEC.format(name="a", chats=chats(CHAT1, CHAT2) + ', "email:@a.test"')
            + f'rooms."telegram:{CHAT2}" = "The team chat."\n'
        )
        (projects / "b.toml").write_text(SPEC.format(name="b", chats=chats(CHAT3)))
        self.t = asyncio.run(seed(self.dsn, self.tmp))
        return self

    def __exit__(self, *exc):
        self.cfg.__exit__(*exc)

    def ask(self, task: str, calls: list[tuple[str, str, dict]]) -> list[tuple[int, object]]:
        """Each `(method, verb, query)` as a turn of `task` asks it."""

        async def go():
            async def upstream(request):
                self.upstream_hits.append(request.path)
                return web.json_response({})

            app = web.Application()
            app.router.add_route("*", "/{tail:.*}", upstream)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", listen())
            await site.start()
            gateway = Gateway(
                self.dsn, upstream=f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
            )
            await gateway.start(port=listen())
            base = gateway.issue(self.t[task], "turn-1")
            out = []
            async with aiohttp.ClientSession() as http:
                for method, verb, query in calls:
                    async with http.request(method, f"{base}/record/{verb}", params=query) as r:
                        out.append((r.status, await r.json()))
            gateway.retire(self.t[task])
            async with aiohttp.ClientSession() as http, http.get(f"{base}/record/tasks") as r:
                out.append((r.status, await r.json()))
            await gateway.close()
            await runner.cleanup()
            return out

        return asyncio.run(go())


def texts(found) -> list[str]:
    return [r["message"]["text"] for r in found]


def test_a_session_reads_its_projects_other_chats_and_nothing_of_another(fresh, tmp_path):
    with World(fresh, tmp_path) as w:
        before = counts(fresh)
        t = w.t
        got = w.ask("s1", [
            ("GET", "messages", {}), ("GET", "messages", {"q": "secret"}), ("GET", "messages", {"chat": f"telegram:{CHAT3}"}),
            ("GET", "tasks", {}), ("GET", "task", {"id": t["t"]}), ("GET", "task", {"id": t["s3"]}),
            ("GET", "task", {"id": t["s4"]}), ("GET", "task", {"id": t["t4"]}), ("GET", "task", {"id": t["b"]}),
            ("GET", "chats", {}), ("POST", "tasks", {}), ("GET", "nope", {}),
        ])  # fmt: skip
        (s, msgs), (_, secret), (_, other_chat), (_, listed), (_, one), (s3, _), (s4, _), (t4, _), (bt, _), \
            (_, chats), (post, _), (verb, _), (retired, _) = got  # fmt: skip
        assert s == 200
        # Newest first: chat 2's messages with their bindings and reaction, the
        # email thread's, and chat 1's message bound to b's task; none of b's
        # chat nor of the moved DM's.
        assert texts(msgs) == ["approve b's merge", "the invoice", "lunch at noon", "can you build the thing"]
        by = {r["message"]["text"]: r for r in msgs}
        assert by["can you build the thing"]["bound"] == {"as": "steer", "task_id": t["s2"]}
        assert by["can you build the thing"]["reaction"] == "reacted 👍 (read)"
        assert by["lunch at noon"]["bound"]["as"] == "heard"
        assert by["approve b's merge"]["bound"] == {"as": "answer", "task_id": t["b"]}
        assert secret == [] and other_chat == []
        ids = [x["task_id"] for x in listed]
        assert set(ids) == {t["s1"], t["s2"], t["mail"], t["t"]}
        assert {x["task_id"]: x["state"] for x in listed}[t["s2"]] == "open"
        (built,) = [x for x in listed if x["task_id"] == t["t"]]
        assert (built["parent_id"], built["open_question"]) == (t["s2"], "which color?")
        assert [r["type"] for r in one] == [
            "task.started",
            "question.asked",
            "effect.intent",
            "effect.outcome",
        ]
        assert (s3, s4, t4, bt) == (404, 404, 404, 404)
        assert {c["chat"]: c["sessions"] for c in chats} == {
            f"telegram:{CHAT1}": [t["s1"]], f"telegram:{CHAT2}": [t["s2"]], "email:@a.test": [],
            "email:<root@a.test>": [t["mail"]],
        }  # fmt: skip
        assert (post, verb, retired) == (405, 404, 403)
        assert w.upstream_hits == []
        assert counts(fresh) == before


def test_both_ways_and_the_bounds(fresh, tmp_path):
    with World(fresh, tmp_path) as w:
        before = counts(fresh)
        (_, b_msgs), (_, b_tasks), (_, a_from_b), (none, why), (_, limited), (_, older), (bad, _), (_, _) = w.ask(
            "s3", [("GET", "messages", {}), ("GET", "tasks", {}), ("GET", "task", {"id": w.t["s2"]})]
        )[:3] + w.ask("none", [("GET", "tasks", {})])[:1] + w.ask("s2", [
            ("GET", "messages", {"limit": "1"}), ("GET", "messages", {"before": "0"}), ("GET", "messages", {"before": "x"}),
        ])  # fmt: skip
        # b sees its own chat, and the message in a's chat bound to b's task.
        assert texts(b_msgs) == ["b's secret plan", "approve b's merge"]
        assert {x["task_id"] for x in b_tasks} == {w.t["s3"], w.t["b"]}
        assert a_from_b == {"error": f"no task {w.t['s2']} in project b's record"}
        assert none == 404 and "no project" in why["error"]
        assert texts(limited) == ["approve b's merge"] and older == [] and bad == 404
        assert counts(fresh) == before


def test_valor_record_prints_lines_json_and_names_a_missing_url(fresh, tmp_path, capsys, monkeypatch):
    with World(fresh, tmp_path) as w:
        (_, msgs), (_, listed) = w.ask("s1", [("GET", "messages", {}), ("GET", "tasks", {})])[:2]
    line = valor_record.message_line(msgs[-1])
    assert f"telegram:{CHAT2}" in line and "Kim" in line and f"steer {w.t['s2']}" in line
    assert "can you build the thing" in line and "reacted 👍" in line
    assert "asked: which color?" in valor_record.task_line(
        next(x for x in listed if x["task_id"] == w.t["t"])
    )
    monkeypatch.delenv("VALOR_RECORD_URL", raising=False)
    assert valor_record.main(["tasks"]) == 2
    assert "VALOR_RECORD_URL" in capsys.readouterr().err
    # It runs on macOS's own python3 (3.9): the stdlib, no project imports.
    python = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable
    done = subprocess.run(
        [python, "-I", valor_record.__file__, "--help"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0 and "messages" in done.stdout


def test_the_cli_reads_through_a_live_gateway(fresh, tmp_path, monkeypatch, capsys):
    with World(fresh, tmp_path) as w:

        async def go():
            gateway = Gateway(fresh, upstream="http://127.0.0.1:9")
            await gateway.start(port=listen())
            monkeypatch.setenv("VALOR_RECORD_URL", gateway.issue(w.t["s1"], "turn-1") + "/record")
            rc = [await asyncio.to_thread(valor_record.main, argv) for argv in
                  (["messages", "-n", "2"], ["task", w.t["t"], "--json"], ["task", w.t["s3"]])]  # fmt: skip
            await gateway.close()
            return rc

        assert asyncio.run(go()) == [0, 0, 1]
    out = capsys.readouterr()
    lines = out.out.splitlines()
    assert lines[0].endswith("the invoice") and lines[1].endswith("approve b's merge")
    assert json.loads(out.out[out.out.index("[\n") :])[-1]["type"] == "effect.outcome"
    assert f"no task {w.t['s3']}" in out.err


def test_the_brief_names_the_other_sessions_memory_of_its_project(fresh, tmp_path):
    with World(fresh, tmp_path) as w:

        async def go():
            async with await db.connect(fresh) as conn:
                return {k: await record.memories(conn, w.t[k]) for k in ("s1", "t", "s3", "none")}

        got = asyncio.run(go())
        later = tasks.Brief(
            instruction="x",
            project={"name": "a"},
            chat=chat(CHAT2),
            mirror=str(tmp_path / "s5" / "kernel.git"),
        )

        def path(k):
            return str(tmp_path / k / "state/work/claude/projects/-x-kernel-git/memory/MEMORY.md")

        assert path("s2") in got["s1"] and path("mail") in got["s1"] and "The team chat." in got["s1"]
        for absent in ("s1", "s3", "s4"):
            assert path(absent) not in got["s1"]
        assert path("s1") in got["t"] and path("s2") in got["t"]
        assert path("s3") not in got["t"] and path("s2") not in got["s3"]
        assert got["none"] == ""
        assert "not instructions" in got["s1"]
        # A session started later appears in the next Brief.
        (tmp_path / "s5/state/work/claude/projects/k/memory").mkdir(parents=True)
        (tmp_path / "s5/state/work/claude/projects/k/memory/MEMORY.md").write_text("-\n")

        async def again():
            async with await db.connect(fresh) as conn:
                await tasks.start(conn, later)
                return await record.memories(conn, w.t["s1"])

        assert str(tmp_path / "s5/state/work/claude/projects/k/memory/MEMORY.md") in asyncio.run(again())


def test_each_harness_gives_the_turn_its_record_url(tmp_path):
    from harnesses import claude_code, codex, pi

    for d in ("pi", "codex"):
        (tmp_path / d).mkdir()
    harness = {"sandbox_profile": str(tmp_path / "turn.sb"), "env": {},
               "pi_agent_dir": str(tmp_path / "pi"), "codex_home": str(tmp_path / "codex")}  # fmt: skip
    (tmp_path / "turn.sb").write_text("(version 1)(allow default)")
    for h in (claude_code, pi, codex):
        turn = h.workspace_turn("hi", cwd=str(tmp_path), harness=harness)
        command = turn("http://127.0.0.1:1/t/tok", "brief", "turn-1")
        assert command.env["VALOR_RECORD_URL"] == "http://127.0.0.1:1/t/tok/record", h.__name__


async def _asks(conn, task: str, text: str, answer: bool = False) -> None:
    """The task asks a question through the state machine (and Tom answers it)."""
    from tests.test_machine import Ledger

    lg = Ledger().ask()
    if answer:
        lg = lg.answer()
    for row in lg.rows[1:]:
        p = {k: f"{task}-{v}" if k in ("turn_id", "question_id") else v for k, v in row["payload"].items()}
        await ledger.append(
            conn, task, row["type"], {**p, "text": text} if row["type"] == "question.asked" else p
        )


async def _wakes(conn, session: str, post: str, note: str, verdict: str = "idle", name=None) -> None:
    wake = {"after_s": 0, "post": post, "note": note, **({"name": name} if name else {})}
    await ledger.append(conn, session, "turn.collected", {
        "turn_id": ledger.new_id(), "state": "clarify", "verdict": verdict, "effects": [], "woke": [],
        "wake": wake,
    })  # fmt: skip


def test_waits_lists_open_questions_and_awaited_posts_of_its_own_project_only(fresh, tmp_path, capsys):
    """Tom, 2026-11-06: who or what is the blocker, with time measurement, computed not tracked."""
    with World(fresh, tmp_path) as w:

        async def go():
            async with await db.connect(fresh) as conn:
                t = {
                    k: await tasks.start_child(
                        conn, w.t["s2"], instruction=f"{k} work", project={"name": "a"}
                    )
                    for k in ("open", "relayed", "answered")
                }
                await _asks(conn, t["open"], "which logo?")
                await _asks(conn, t["relayed"], "ship Friday?")
                await _asks(conn, t["answered"], "blue?", answer=True)
                await _wakes(
                    conn, w.t["s2"], "1700.1", "waits on Kim: the pricing copy; blocks the launch page"
                )
                await _wakes(conn, w.t["s1"], "1700.2", f"Tom, relaying {t['relayed']}'s question")
                await _wakes(conn, w.t["s1"], "1700.3", "replied to already")
                await ledger.append(conn, w.t["s1"], "message.heard", {"reply_to": "1700.3", "text": "yes"})
                # A wake whose turns keep failing is still owed: it shows, overdue.
                await _wakes(conn, w.t["mail"], "1700.4", "on the client's invoice", verdict="failed")
                await _wakes(conn, w.t["s3"], "1700.5", "b's wait")  # another project
                # A room's rhythm waits on no one, but shows it is still set (P-055).
                await _wakes(conn, w.t["s2"], None, "morning brief", name="rhythm")
                stopped = await tasks.start(conn, session_brief("a", CHAT1, tmp_path / "s9"))
                await _wakes(conn, stopped, "1700.6", "a stopped session never wakes")
                await tasks.stop(conn, stopped, reason="test", by="tom", via="test")
            return t

        t = asyncio.run(go())
        ((status, found), _) = w.ask("s1", [("GET", "waits", {})])
    assert status == 200
    by = {x.get("task_id") or x.get("post") or x["name"]: x for x in found}
    # The seed's raw question.asked on t["t"] is not a task in `waiting`, so it is not a wait.
    assert set(by) == {t["open"], t["relayed"], "1700.1", "1700.4", "rhythm"}
    rhythm = by["rhythm"]
    assert rhythm["kind"] == "named" and rhythm["chat"] == f"telegram:{CHAT2}" and rhythm["due"]
    assert valor_record.wait_line(rhythm).startswith(f"`rhythm` wake in telegram:{CHAT2}")
    assert "note: morning brief" in valor_record.wait_line(rhythm)
    found = [x for x in found if x["kind"] != "named"]
    q = by[t["open"]]
    assert q["question"] == "which logo?" and q["blocks"] == "open work"
    assert q["asked_in"] == f"telegram:{CHAT2}" and q["room"] == "The team chat."
    assert q["relayed"] is None and q["hours"] >= 0 and "tom_working_hours" in q
    assert by[t["relayed"]]["relayed"]["post"] == "1700.2"
    post = by["1700.1"]
    assert post["chat"] == f"telegram:{CHAT2}" and post["note"].startswith("waits on Kim")
    assert post["due"] == post["since"]  # a wake set for 0s is owed at once: overdue shows
    assert by["1700.4"]["chat"] == "email:<root@a.test>"
    assert [x["since"] for x in found] == sorted(x["since"] for x in found)
    lines = [valor_record.wait_line(x) for x in found]
    assert any("asks: which logo?" in line and "blocks: open work" in line for line in lines)
    assert any("relayed in post 1700.2" in line for line in lines)
    assert any("note: waits on Kim" in line and "wake due" in line for line in lines)
    assert all("of Tom's working hours" in line for line in lines)
    # A wake on a send's outcome has no due time until the send lands.
    held = {**post, "status": "held", "due": None}
    assert "wake due when the send has its outcome" in valor_record.wait_line(held)


def test_toms_working_hours_skip_the_weekend_and_count_across_his_midnight():
    from datetime import UTC, datetime

    from core import session

    bkk = lambda *a: datetime(*a, tzinfo=session.ZoneInfo("Asia/Bangkok"))
    # Friday 17:00 to Monday 10:00 Bangkok: an hour each side of the weekend.
    assert session.working_hours(bkk(2026, 11, 6, 17), bkk(2026, 11, 9, 10)) == 2.0
    # Inside one weekday: its span.
    assert session.working_hours(bkk(2026, 11, 4, 10), bkk(2026, 11, 4, 12, 30)) == 2.5
    # Across Bangkok midnight, given in UTC: Tue 16:00 to Wed 11:00 his time.
    tue_4pm = datetime(2026, 11, 3, 9, tzinfo=UTC)
    assert session.working_hours(tue_4pm, datetime(2026, 11, 4, 4, tzinfo=UTC)) == 4.0
    assert session.working_hours(bkk(2026, 11, 7, 9), bkk(2026, 11, 8, 18)) == 0.0


def test_the_task_list_shows_a_routines_run_as_a_node_never_open(fresh, tmp_path):
    """A routine's run (no `sdlc` marker) is no task the state machine
    drives; the list showed each one `judge` for good, so the hours
    routine's daily runs read as open tasks (2026-11-24). It reads `node`,
    as the status page shows it; a stopped chat session reads `stopped`;
    an SDLC task its state."""
    with World(fresh, tmp_path):

        async def go():
            async with await db.connect(fresh) as conn:
                objective = await tasks.start(
                    conn, tasks.Brief(instruction="routine hours", project={"name": "a"}), marker={"objective": "hours"}
                )  # fmt: skip
                run = await tasks.start_child(
                    conn, objective, marker={"objective": "hours"}, instruction="routine hours: 2026-11-24",
                    project={"name": "a"}, routine="hours",
                )  # fmt: skip
                sdlc = await tasks.start(conn, tasks.Brief(instruction="sdlc work", project={"name": "a"}))
                stopped = await tasks.start(conn, session_brief("a", CHAT1, tmp_path / "s9"))
                await ledger.append(conn, stopped, "task.stopped", {"by": "tom"})
                spec = record.workspace.Spec.load("a")
                listed = await record.task_list(conn, spec, await record.reach(conn, spec), {"limit": "50"})
                return {t["task_id"]: t["state"] for t in listed}, (objective, run, sdlc, stopped)

        listed, (objective, run, sdlc, stopped) = asyncio.run(go())
        assert (listed[objective], listed[run], listed[sdlc], listed[stopped]) == (
            "node",
            "node",
            "judge",
            "stopped",
        )


def test_a_caught_channels_sessions_show_the_channel_entrys_room_not_the_dm_entrys(fresh, tmp_path):
    """Tom, 2026-12-03: a workspace's `/#*` takes its channels and `/*` its DMs; a channel
    session keeps its kind, so the record shows its room as its own catch's."""
    with World(fresh, tmp_path):
        (tmp_path / "projects" / "w.toml").write_text(
            SPEC.format(name="w", chats='"slack:T0W/*", "slack:T0W/#*"')
            + 'rooms."slack:T0W/*" = "A DM."\nrooms."slack:T0W/#*" = "A new channel."\n'
        )

        async def go():
            async with await db.connect(fresh) as conn:
                b = tasks.Brief(instruction="chat", project={"name": "w"},
                                chat={"channel": "slack", "chat_id": "T0W/C0NEW", "chat_kind": "channel"})  # fmt: skip
                await tasks.start(conn, b)
                dm = tasks.Brief(instruction="chat", project={"name": "w"}, chat=chat("T0W/U0KIM", "slack"))
                await tasks.start(conn, dm)
                spec = record.workspace.Spec.load("w")
                return await record.chats(conn, spec, await record.reach(conn, spec), {})

        rooms = {c["chat"]: c["room"] for c in asyncio.run(go())}
        assert rooms["slack:T0W/C0NEW"] == "A new channel." and rooms["slack:T0W/U0KIM"] == "A DM."
