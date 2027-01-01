"""The Delegation page's read model (`core/delegation.py`), its command, the
page (`/delegation`), and `remote.ssh`'s timeout."""

import asyncio
import json
import sys
from datetime import UTC, date, datetime
from types import SimpleNamespace

import psycopg
import pytest
from psycopg.types.json import Jsonb

from core import __main__, db, delegation, remote, tasks, workspace
from core.settings import settings
from tests.bridges import configure
from tests.test_ui import _get
from ui.app import bounds

pytestmark = pytest.mark.spend(usd=0)

SECRET = "PLANTED-CONTENT-7f3a"


def at(text: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-{text}").replace(tzinfo=UTC)


def agent(id, parent, depth, type, steps, started, ended, parent_step=None):
    return {
        "id": id, "parent": parent, "depth": depth, "type": type, "model": "claude-haiku-5-5",
        "steps": steps, "tokens": {"input": 10, "cache_write": 0, "cache_read": 5, "output": 1},
        "usd_micros": 1000, "parent_step": parent_step, "finished": True,
        "started": f"2026-12-20T{started}Z", "ended": f"2026-12-20T{ended}Z", "description": SECRET,
    }  # fmt: skip


MAIN = agent("main", None, 0, None, 30, "10:00:00", "10:06:00")
TREE = [
    MAIN,
    agent("agent-a1", "main", 1, "Explore", 11, "10:00:00", "10:05:00", parent_step=2),
    agent("agent-a2", "main", 1, "valor:web", 10, "10:01:00", "10:03:00", parent_step=3),
    agent("agent-a3", "agent-a1", 2, "valor:web", 3, "10:02:00", "10:04:00", parent_step=10),
    agent("agent-a4", "agent-a1", 2, "valor:web", 2, "10:04:00", "10:04:30", parent_step=11),
]


async def turn(conn, task_id, turn_id, start, end, agents=None, usd=0):
    started = {"turn_id": turn_id, "argv": ["claude", "-p", SECRET], "dispatched": SECRET}
    ended = {"turn_id": turn_id, "outcome": "done", "metered_usd_micros": usd, "result": {"result": SECRET}}
    if agents is not None:
        ended["agents"] = agents
    for kind, payload, when in (("turn.started", started, start), ("turn.ended", ended, end)):
        await conn.execute(
            "INSERT INTO events (task_id, type, payload, at) VALUES (%s, %s, %s, %s)",
            (task_id, kind, Jsonb(payload), when),
        )


async def record(conn) -> dict[str, str]:
    """A chat session that started a task with a child task, and a routine's
    run: the task's turn ran four subagents, two of them under a subagent."""
    chat = await tasks.start(
        conn,
        tasks.Brief(
            instruction=SECRET, chat={"channel": "slack", "chat_id": "C1"}, project={"name": "alpha"}
        ),
    )
    task = await tasks.start_child(conn, chat, instruction=SECRET)
    child = await tasks.start_child(conn, task, instruction=SECRET)
    run = await tasks.start(
        conn, tasks.Brief(instruction=SECRET, routine="nightly", project={"name": "beta"})
    )
    await conn.execute(
        "UPDATE documents SET body = jsonb_set(body, '{project}', %s) WHERE id IN (%s, %s)",
        (Jsonb({"name": "alpha"}), task, child),
    )
    await conn.execute("UPDATE documents SET created_at = %s WHERE kind = 'task'", (at("01T00:00:00"),))
    await turn(conn, chat, "c1", at("20T09:00:00"), at("20T09:01:00"), usd=500)
    await turn(conn, task, "t1", at("20T10:00:00"), at("20T10:06:00"), TREE, usd=9000)
    await turn(conn, child, "u1", at("20T10:10:00"), at("20T10:12:00"), [MAIN], usd=100)
    await turn(conn, run, "r1", at("21T03:00:00"), at("21T03:01:00"), [MAIN], usd=50)
    return {"chat": chat, "task": task, "child": child, "run": run}  # fmt: skip


def owner(dsn: str) -> str:
    """The test database's owner, who may date rows and change a document."""
    return settings.dsn(owner=True, database=psycopg.conninfo.conninfo_to_dict(dsn)["dbname"])


def read(dsn, since=date(2026, 12, 1), until=date(2026, 12, 29)) -> tuple[dict, dict]:
    async def go():
        async with await db.connect(owner(dsn)) as conn:
            ids = await record(conn)
        async with await db.connect(dsn) as conn:
            return ids, await delegation.facts(conn, *bounds(since, until))

    return asyncio.run(go())


def test_a_window_aggregates_turns_trees_and_requests(fresh):
    _ids, facts = read(fresh)
    s = delegation.summary([facts])
    assert s["turns"] == 4 and s["treed_turns"] == 3
    # The task's turn: 4 subagents, 2 deep, at most 2 under one agent, 3 running at 10:02.
    assert s["turn"]["subagents"] == {"n": 3, "none": 2 / 3, "median": 0, "p90": 4, "max": 4}
    assert s["turn"]["depth"]["max"] == 2 and s["turn"]["breadth"]["max"] == 2
    assert s["turn"]["at_once"]["max"] == 3
    assert s["turn_depths"] == {0: 2, 2: 1}
    # Requests: the chat's task with its child (2 tasks, depth 0 + 2), and the routine's run.
    assert s["requests"] == 2 and s["from_chat"] == 1 and s["request_none"] == 1 / 2
    assert s["request"]["tasks"]["max"] == 2 and s["request"]["depth"]["max"] == 2
    assert s["request"]["breadth"]["max"] == 1
    assert s["usd_micros"] == {"metered": 9650, "main": 3000, "subagents": 4000}
    assert s["tokens"]["subagents"]["input"] == 40 and s["tokens"]["untreed"] == dict.fromkeys(
        delegation.TOKENS, 0
    )
    assert list(s["by_type"]) == ["valor:web", "Explore"] and s["by_type"]["valor:web"]["deepest"] == 2
    assert s["by_project"]["alpha"]["requests"] == 1 and s["by_project"]["alpha"]["child_tasks"] == 1
    assert s["tree_since"] == {settings.machine: "2026-12-20T10:06:00+00:00"}


def test_the_tenth_step_counts_each_subagents_own_steps(fresh):
    _, facts = read(fresh)
    t = delegation.summary([facts])["tenth"]
    # a2 with 10 steps stays within, a1 with 11 passes it.
    assert t["within"]["subagents"] == 3 and t["past"]["subagents"] == 1
    assert t["past"]["usd_micros"] == 1000 and t["past"]["tokens"] == 16
    # a3 started at a1's step 10 is before, a4 at its step 11 after; main's children are neither.
    assert t["started_by_subagent"] == {"before": 1, "after": 1, "unknown": 0}
    assert delegation.summary([facts], steps="past")["turn"]["subagents"]["max"] == 1
    assert delegation.summary([facts], steps="within")["turn"]["subagents"]["max"] == 3


def test_each_filter_counts_its_own_subset(fresh):
    _, facts = read(fresh)
    chat = delegation.summary([facts], kind="chat")
    assert (
        chat["turns"] == 1 and chat["treed_turns"] == 0 and chat["requests"] == 1 and chat["from_chat"] == 1
    )
    routine = delegation.summary([facts], kind="routine")
    assert routine["turns"] == 1 and routine["requests"] == 1 and routine["from_chat"] == 0
    assert delegation.summary([facts], kind="task")["turns"] == 2
    beta = delegation.summary([facts], project="beta")
    assert beta["turns"] == 1 and list(beta["by_project"]) == ["beta"]
    web = delegation.summary([facts], type="valor:web")
    assert web["turn"]["subagents"]["max"] == 3 and list(web["by_type"]) == ["valor:web"]
    assert web["tenth"]["started_by_subagent"] == {"before": 1, "after": 1, "unknown": 0}
    other = {**facts, "machine": "Valor the Other"}
    assert delegation.summary([facts, other])["turns"] == 8
    assert delegation.summary([facts, other], mac="Valor the Other")["turns"] == 4
    assert delegation.summary([facts, other])["options"]["mac"] == sorted(
        [settings.machine, "Valor the Other"]
    )


def test_the_named_window_takes_all_of_29_december_and_not_30(fresh):
    async def go():
        async with await db.connect(owner(fresh)) as conn:
            ids = await record(conn)
            await turn(conn, ids["task"], "late", at("29T23:59:00"), at("29T23:59:30"))
            await turn(conn, ids["task"], "next", at("30T00:00:00"), at("30T00:01:00"), [MAIN])
        async with await db.connect(fresh) as conn:
            return await delegation.facts(conn, *bounds(date(2026, 11, 1), date(2026, 12, 29)))

    facts = asyncio.run(go())
    starts = [t["started"] for t in facts["turns"]]
    assert "2026-12-29T23:59:00+00:00" in starts and "2026-12-30T00:00:00+00:00" not in starts


def test_the_facts_hold_no_content_and_no_task_id(fresh):
    ids, facts = read(fresh)
    text = json.dumps(facts)
    assert SECRET not in text and "agent-a1" not in text
    assert not any(i in text for i in ids.values())
    assert [a["parent"] for a in facts["turns"][1]["agents"]] == [None, 0, 0, 1, 1]


def test_every_mac_the_specs_name_is_read_and_one_not_reached_is_named(fresh, monkeypatch):
    _, facts = read(fresh)
    specs = [SimpleNamespace(machine=m) for m in ("Valor the Peer", "Valor the Gone", None)]
    monkeypatch.setattr(workspace.Spec, "all", classmethod(lambda cls: specs))
    asked = []

    async def ssh(host, command, timeout):
        asked.append((host, command, timeout))
        if host == "valor-the-gone":
            return remote.NO_ROUTE, "ssh: connect to host valor-the-gone port 22: Operation timed out"
        return 0, "a warning first\n" + json.dumps({**facts, "machine": "Valor the Peer"})

    async def go():
        async with await db.connect(fresh) as conn:
            return await delegation.gather(conn, *bounds(date(2026, 12, 1), date(2026, 12, 29)), ssh=ssh)

    got = asyncio.run(go())
    assert {h for h, _, _ in asked} == {"valor-the-peer", "valor-the-gone"}
    assert all("delegation --since 2026-12-01" in c and t == delegation.PEER_TIMEOUT_S for _, c, t in asked)
    assert [m["machine"] for m in got["macs"]] == [settings.machine, "Valor the Peer"]
    assert [u["machine"] for u in got["unreached"]] == ["Valor the Gone"]
    assert "timed out" in got["unreached"][0]["why"]


def test_a_peer_slower_than_the_timeout_is_killed_and_reaped(monkeypatch):
    monkeypatch.setattr(remote, "SSH", ("/bin/sh", "-c", "sleep 30", "sh"))
    made = []
    real = asyncio.create_subprocess_exec

    async def spy(*args, **kw):
        made.append(await real(*args, **kw))
        return made[-1]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    status, out = asyncio.run(remote.ssh("valor-the-slow", "true", timeout=0.5))
    assert status == remote.NO_ROUTE and "0.5 s" in out
    assert made[0].returncode is not None


def test_the_command_prints_the_facts_with_no_spec_readable(fresh, monkeypatch, tmp_path):
    read(fresh)
    shut = tmp_path / "projects"
    shut.mkdir(mode=0)
    connect = db.connect
    monkeypatch.setattr(db, "connect", lambda d=None, **kw: connect(d or fresh, **kw))
    since, until = "2026-12-01T00:00:00+00:00", "2026-12-30T00:00:00+00:00"
    monkeypatch.setattr(sys, "argv", ["core", "delegation", "--since", since, "--until", until])
    printed: list[str] = []
    monkeypatch.setattr("builtins.print", lambda *a, **k: printed.append(" ".join(map(str, a))))
    try:
        with configure(projects_dir=str(shut)):
            __main__.main()
    finally:
        shut.chmod(0o700)
    got = json.loads(printed[-1])
    assert got["machine"] == settings.machine and len(got["turns"]) == 4


def test_the_page_shows_the_stats_and_both_notes(fresh, monkeypatch):
    read(fresh)
    monkeypatch.setattr(delegation, "machines", lambda: [settings.machine])

    async def go():
        async with await db.connect(owner(fresh)) as conn:
            await conn.execute(
                "UPDATE documents SET body = jsonb_set(body, '{project}', %s) WHERE body->>'routine' = 'nightly'",
                (Jsonb({"name": "<b>beta"}),),
            )
        return await _get(
            fresh,
            "/delegation?since=2026-12-01&until=2026-12-29",
            "/delegation?since=2026-12-01&until=2026-12-29&kind=chat&steps=past&type=valor:web",
            "/delegation?since=2026-11-01&until=2026-11-30",
            "/delegation?since=bad",
        )

    page, filtered, empty, bad = asyncio.run(go())
    assert f"Showing this Mac only: {settings.machine}" in page
    assert "Subagent data starts on the day each Mac began recording" in page
    assert "20 Dec 2026 10:06 UTC" in page and "Earlier runs show tasks only" in page
    assert "Turns by depth" in page and "<svg class=bars" in page and "valor:web" in page
    assert "&lt;b&gt;beta" in page and "<b>beta" not in page
    assert "project=%3Cb%3Ebeta" in page  # a filter value is URL-encoded in its link
    assert SECRET not in page
    assert "aria-current=true>chat<" in filtered and "aria-current=true>past step 10<" in filtered
    assert "None in this window." in empty and "No subagent in this window." in empty
    assert "<h2>Delegation" in bad
