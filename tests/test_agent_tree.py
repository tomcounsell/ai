"""Each turn's agent tree on `turn.ended` (docs/plans/agent-tree.md): who
started whom, depth, type, model, steps, tokens and cost, from Claude
Code's meta files and the transcript's own call ids, and nothing of the
sessions' content."""

import asyncio
import io
import json

from core import db, ledger, runs, spending, tasks, transcripts
from tools import valor_record

SID = "5e55-0001"
SECRET = "PLANTED-CONTENT"  # in every prompt, output, tool input, result, description and name


def usage(i, o, w=0, r=0):
    return {
        "input_tokens": i,
        "output_tokens": o,
        "cache_creation_input_tokens": w,
        "cache_read_input_tokens": r,
    }


def user(at, text=SECRET):
    return {"type": "user", "timestamp": at, "message": {"role": "user", "content": f"{text} prompt"}}


def said(at, mid, model, used, *blocks):
    content = list(blocks) or [{"type": "text", "text": f"{SECRET} reply"}]
    return {"type": "assistant", "timestamp": at, "message": {"id": mid, "model": model, "usage": used, "content": content}}  # fmt: skip


def calls(tool_use_id):
    return {"type": "tool_use", "id": tool_use_id, "name": "Agent",
            "input": {"prompt": f"{SECRET} task", "description": f"{SECRET} desc", "name": f"{SECRET} name"}}  # fmt: skip


def result(at, tool_use_id):
    return {"type": "user", "timestamp": at, "toolUseResult": {"content": f"{SECRET} result", "agentId": "x"},
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_use_id,
                                                     "content": f"{SECRET} result"}]}}  # fmt: skip


SYNTH = "<synthetic>"
OPUS, HAIKU = "claude-opus-5-5", "claude-haiku-5-5"


class Session:
    def __init__(self, tmp_path):
        self.anchor = tmp_path / "anchor"
        self.dir = self.anchor / "claude" / "projects" / "p"
        self.sub = self.dir / SID / "subagents"
        self.sub.mkdir(parents=True)
        self.t = transcripts.Transcript(str(self.anchor), "claude", SID)

    def write(self, who, *rows):
        path = self.dir / f"{SID}.jsonl" if who == "main" else self.sub / f"agent-{who}.jsonl"
        with path.open("a") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)

    def meta(self, who, **m):
        (self.sub / f"agent-{who}.meta.json").write_text(
            json.dumps({"description": f"{SECRET} desc", "name": f"{SECRET} name", "isBuiltIn": True, **m})
        )


def first_turn(s):
    """Main starts A at its step 2 and B at its step 3; A starts C at its step 1."""
    s.write("main", user("2026-12-30T01:00:00Z"),
            said("2026-12-30T01:00:01Z", "m1", OPUS, usage(10, 5, 100, 1000)),
            said("2026-12-30T01:00:02Z", "m2", OPUS, usage(3, 7), {"type": "text", "text": SECRET}),
            said("2026-12-30T01:00:02Z", "m2", OPUS, usage(3, 7), calls("tuA")),  # one step, two rows
            said("2026-12-30T01:00:03Z", "m3", OPUS, usage(4, 8), calls("tuB")),
            said("2026-12-30T01:00:04Z", "s1", SYNTH, usage(0, 0)),  # Claude Code's own row: no step
            result("2026-12-30T01:01:00Z", "tuA"), result("2026-12-30T01:01:01Z", "tuB"))  # fmt: skip
    s.meta("A", agentType="Explore", spawnDepth=1, toolUseId="tuA", finished=True)  # no model named
    s.write("A", user("2026-12-30T01:00:02.500Z"),
            said("2026-12-30T01:00:05Z", "a1", OPUS, usage(20, 2), calls("tuC")),
            said("2026-12-30T01:00:30Z", "a2", OPUS, usage(30, 3)))  # fmt: skip
    s.meta("B", agentType="valor:web", spawnDepth=1, toolUseId="tuB", model=HAIKU, finished=True)
    s.write("B", user("2026-12-30T01:00:03.500Z"), said("2026-12-30T01:00:06Z", "b1", HAIKU, usage(9, 1)))
    s.meta("C", agentType="general-purpose", spawnDepth=2, toolUseId="tuC", model=None, finished=True)
    s.write("C", user("2026-12-30T01:00:06Z"), said("2026-12-30T01:00:07Z", "c1", HAIKU, usage(1, 1)))


async def ended_turn(conn, task, turn_id, s):
    p = await transcripts.copy(conn, task, turn_id, s.t)
    p.update(await transcripts.agents(conn, task, s.t, p["transcript"]["files"]))
    await ledger.append(conn, task, "turn.ended", {"turn_id": turn_id, "outcome": "done", "result": {}, **p})
    return p


def test_a_turn_with_nested_subagents_records_the_whole_tree_and_none_of_its_content(fresh, tmp_path):
    s = Session(tmp_path)
    first_turn(s)

    async def go():
        async with await db.connect(fresh) as conn:
            task = await tasks.start(conn, tasks.Brief(instruction="nest"))
            return await ended_turn(conn, task, "t1", s)

    p = asyncio.run(go())
    by = {a["id"]: a for a in p["agents"]}
    assert [a["id"] for a in p["agents"]] == ["main", "A", "B", "C"] and "agents_skipped" not in p
    assert {k: (a["parent"], a["depth"], a["parent_step"], a["type"]) for k, a in by.items()} == {
        "main": (None, 0, None, None),
        "A": ("main", 1, 2, "Explore"),
        "B": ("main", 1, 3, "valor:web"),
        "C": ("A", 2, 1, "general-purpose"),
    }
    # Repeated rows of one message are one step; Claude Code's own rows are none.
    assert {k: a["steps"] for k, a in by.items()} == {"main": 3, "A": 2, "B": 1, "C": 1}
    assert by["main"]["model"] == OPUS and by["main"]["tokens"] == {
        "input": 17, "cache_write": 100, "cache_read": 1000, "output": 20,
    }  # fmt: skip
    # A meta naming no model takes the agent's own calls' model.
    assert by["A"]["model"] == OPUS and by["C"]["model"] == HAIKU and by["B"]["model"] == HAIKU
    # Started at the agent's first row of any kind, not its first reply.
    assert by["A"]["started"] == "2026-12-30T01:00:02.500Z" and by["A"]["ended"] == "2026-12-30T01:00:30Z"
    assert by["A"]["finished"] is True
    # Each step priced at its own model, the gateway's formula.
    price = spending.charge_prices(OPUS)[0]
    assert by["A"]["usd_micros"] == spending.cost(usage(20, 2), price) + spending.cost(usage(30, 3), price)
    assert not by["A"]["unpriced"]
    stored = json.dumps(p["agents"])
    assert (
        SECRET not in stored and "Agent" not in stored and not any(u in stored for u in ("tuA", "tuB", "tuC"))
    )


def test_a_second_turn_counts_only_its_own_rows_and_a_continued_agent_keeps_its_parent(fresh, tmp_path):
    s = Session(tmp_path)
    first_turn(s)

    async def go():
        async with await db.connect(fresh) as conn:
            task = await tasks.start(conn, tasks.Brief(instruction="resume"))
            await ended_turn(conn, task, "t1", s)
            # Turn 2: main makes two calls, the second starting D; A is continued (its
            # spawning row is in turn 1); B and C do nothing.
            s.write("main", user("2026-12-30T02:00:00Z"),
                    said("2026-12-30T02:00:01Z", "m4", OPUS, usage(1, 1)),
                    said("2026-12-30T02:00:02Z", "m5", OPUS, usage(1, 1), calls("tuD")))  # fmt: skip
            s.write("A", user("2026-12-30T02:00:03Z"), said("2026-12-30T02:00:04Z", "a3", OPUS, usage(1, 1)))
            s.meta("D", agentType="Plan", spawnDepth=1, toolUseId="tuD", model=OPUS, finished=False)
            s.write("D", user("2026-12-30T02:00:03Z"), said("2026-12-30T02:00:05Z", "d1", OPUS, usage(1, 1)))
            return await ended_turn(conn, task, "t2", s)

    p = asyncio.run(go())
    by = {a["id"]: a for a in p["agents"]}
    assert set(by) == {"main", "A", "D"}
    assert by["main"]["steps"] == 2 and by["A"]["steps"] == 1
    assert (by["D"]["parent"], by["D"]["parent_step"], by["D"]["finished"]) == ("main", 2, False)
    assert (by["A"]["parent"], by["A"]["parent_step"], by["A"]["started_in"]) == ("main", 2, "t1")


def test_a_continued_agent_with_no_earlier_record_is_placed_by_its_call_id(fresh, tmp_path):
    """A session older than the tree: the parent comes from the files' older
    part, its step unknown; one no file names is kept, its parent unknown."""
    s = Session(tmp_path)
    first_turn(s)

    async def go():
        async with await db.connect(fresh) as conn:
            task = await tasks.start(conn, tasks.Brief(instruction="old"))
            p = await transcripts.copy(conn, task, "t1", s.t)  # a copy with no tree, as before this change
            await ledger.append(
                conn, task, "turn.ended", {"turn_id": "t1", "outcome": "done", "result": {}, **p}
            )
            s.write("C", said("2026-12-30T02:00:04Z", "c2", HAIKU, usage(1, 1)))
            s.meta("E", agentType="Explore", spawnDepth=1, toolUseId="tuNowhere")
            s.write("E", said("2026-12-30T02:00:05Z", "e1", HAIKU, usage(1, 1)))
            return await ended_turn(conn, task, "t2", s)

    p = asyncio.run(go())
    by = {a["id"]: a for a in p["agents"]}
    assert (by["C"]["parent"], by["C"]["parent_step"], by["C"]["depth"]) == ("A", None, 2)
    assert by["E"]["parent"] is None and p["agents_skipped"] == [
        {"id": "E", "why": "no row names the call that started it"}
    ]


def test_an_agent_without_a_meta_file_or_a_cut_row_loses_only_itself(fresh, tmp_path):
    s = Session(tmp_path)
    first_turn(s)
    (s.sub / "agent-B.meta.json").unlink()
    (s.sub / "agent-C.meta.json").write_text("{not json")
    with (s.dir / f"{SID}.jsonl").open("a") as f:
        f.write('{"type": "assistant", "timestamp": "2026-12-30T01:09')  # a killed turn's half row

    async def go():
        async with await db.connect(fresh) as conn:
            task = await tasks.start(conn, tasks.Brief(instruction="gaps"))
            return await ended_turn(conn, task, "t1", s)

    p = asyncio.run(go())
    by = {a["id"]: a for a in p["agents"]}
    assert (by["B"]["type"], by["B"]["depth"], by["B"]["steps"]) == (None, None, 1)
    assert by["C"]["type"] is None and by["A"]["parent"] == "main" and by["main"]["steps"] == 3
    assert {x["id"]: x["why"].split(":")[0] for x in p["agents_skipped"]} == {
        "B": "no meta file",
        "C": "meta",
    }


def test_an_unreadable_session_gives_no_agents_and_the_live_page_reads_the_same_meta(fresh, tmp_path):
    async def go():
        async with await db.connect(fresh) as conn:
            task = await tasks.start(conn, tasks.Brief(instruction="none"))
            gone = transcripts.Transcript(str(tmp_path / "missing"), "claude", SID)
            return await transcripts.agents(conn, task, gone, [])

    assert asyncio.run(go())["no_agents"].startswith("FileNotFoundError")
    assert transcripts.agent_meta({"agentType": "Explore", "toolUseId": "tu1"}) == {
        "type": "Explore", "depth": 1, "finished": False, "tool_use_id": "tu1", "model": None,
    }  # fmt: skip


def test_the_record_prints_a_short_tree_per_turn_and_the_modal_sums_it(fresh, tmp_path, capsys, monkeypatch):
    s = Session(tmp_path)
    first_turn(s)

    async def go():
        async with await db.connect(fresh) as conn:
            task = await tasks.start(conn, tasks.Brief(instruction="show"))
            await ledger.append(conn, task, "turn.started", {"turn_id": "t1", "state": "build", "argv": []})
            p = await ended_turn(conn, task, "t1", s)
            return p, await ledger.read(conn, task)

    p, rows = asyncio.run(go())
    lines = valor_record.agent_lines(p["agents"])
    assert lines[0].startswith("    main claude-opus-5-5, 3 steps, 1.1K in / 20 out, $")
    assert lines[1].startswith("      └ A Explore claude-opus-5-5, from step 2 of main, 2 steps")
    assert lines[2].startswith("        └ C general-purpose claude-haiku-5-5, from step 1 of A, 1 step,")
    assert lines[3].startswith("      └ B valor:web") and lines[1].endswith(", 28s")
    # The command prints the tree under its row and leaves it out of the row's JSON.
    out = [
        {
            "id": 1,
            "at": "2026-12-30T01:00:00+00:00",
            "type": "turn.ended",
            "payload": {"outcome": "done", **p},
        }
    ]

    class Answer(io.BytesIO):
        def __enter__(self):
            return self

    monkeypatch.setenv("VALOR_RECORD_URL", "http://record")
    monkeypatch.setattr(
        valor_record.urllib.request, "urlopen", lambda *a, **k: Answer(json.dumps(out).encode())
    )
    assert valor_record.main(["task", "x"]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert '"agents"' not in printed[0] and '"outcome": "done"' in printed[0] and printed[1:] == lines
    assert SECRET not in "\n".join(printed)
    turn = runs.turns(rows)[-1]
    subs = [a for a in p["agents"] if a["id"] != "main"]
    assert turn["agents"] == {"subagents": 3, "deepest": 2, "usd_micros": sum(a["usd_micros"] for a in subs)}


def test_a_claude_code_turn_ends_with_its_tree_and_a_codex_turn_with_none(fresh, tmp_path):
    """Through `runs.run_turn`: the files are in place when the turn ends."""
    import os
    import sys

    from tests import bridges
    from tests.bridges import configure

    s = Session(tmp_path)
    first_turn(s)

    def build(layout):
        t = s.t if layout == "claude_code" else transcripts.Transcript(str(s.anchor), "claude", SID, "codex")
        return lambda url, brief, turn_id, news="", subagent="": runs.TurnCommand(
            argv=[sys.executable, "-c", "pass"], env={"PATH": os.environ["PATH"]},
            cwd=str(tmp_path), harness="h", parse=lambda out: {"session_id": SID}, transcript=t,
        )  # fmt: skip

    async def go():
        async with await db.connect(fresh) as conn:
            task = await tasks.start(conn, tasks.Brief(instruction="end"))
        gateway = await bridges.gateway(fresh)
        try:
            with configure(work_dir=str(tmp_path / "work")):
                claude = await runs.run_turn(gateway, task, build("claude_code"), dsn=fresh)
                codex = await runs.run_turn(gateway, task, build("codex"), dsn=fresh)
        finally:
            await gateway.close()
        async with await db.connect(fresh) as conn:
            rows = [r["payload"] for r in await ledger.read(conn, task) if r["type"] == "turn.ended"]
        return claude, codex, rows

    claude, codex, rows = asyncio.run(go())
    assert [a["id"] for a in claude["agents"]] == ["main", "A", "B", "C"] and rows[0]["agents"] == claude[
        "agents"
    ]
    assert not {"agents", "no_agents"} & set(codex) and "agents" not in rows[1]
