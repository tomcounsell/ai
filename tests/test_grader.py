"""The grader's first slice (docs/plans/c1e44ed9-grader-first-slice.md):
notes reach the main agent under their own heading, never with a steer's
standing; they are quiet rows the fold never reads; a turn takes a note
mid-turn or at its next prompt, once; which chats are graded and with
which reads is their spec's `graded`; the start read fires once, at the
main agent's third tool call in a task and its first in a chat; the finish
read follows a chat's done sends only, and in a `deliveries` chat only a
relayed report; a note counts as its guard's firing. The read itself
(claude) is stubbed: these test what the kernel does around it."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from core import db, grader, guards, intake, ledger, machine, routines, runs, session, tasks, workspace
from core.workspace import Refused
from tests import bridges
from tests.test_kernel import new_task
from tests.test_steering import given, hook, last_id, logged, rows_of, said, steer, stepper, turn

pytestmark = pytest.mark.spend(usd=0)
SB = {"sandbox_profile": "/operator/turn.sb"}  # a profile outside the work dir is used as named
run = asyncio.run


def note(text, read="start", for_turn="t1"):
    return ("grader.noted", {"guard_id": grader.GUARDS[read], "read": read, "read_id": "r", "for_turn": for_turn,
                             "text": text, "quiet": True})  # fmt: skip


# -- the hook ---------------------------------------------------------------------------------


def test_a_note_reaches_the_main_agent_only_under_the_grader_heading(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "7.advice.md").write_text("the request names the screenshot only")
    out = json.loads(hook(inbox, {"hook_event_name": "PostToolUse"}))["hookSpecificOutput"]["additionalContext"]
    assert out.startswith("Valor grader: advice, the turn decides") and "Valor steering" not in out
    assert "screenshot only" in out
    assert hook(inbox, {"hook_event_name": "PostToolUse", "agent_id": "a1"}) == ""
    assert hook(inbox, {"hook_event_name": "PostToolUse"}) == ""
    assert runs._taken(inbox) == {7}


def test_a_mixed_inbox_gives_each_its_own_heading_and_subagents_only_the_steer(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "3.md").write_text("Tom wrote while you worked:\n- use the blue one")
    (inbox / "4.advice.md").write_text("check the other Macs' versions")
    main = json.loads(hook(inbox, {"hook_event_name": "PostToolUse"}))["hookSpecificOutput"]["additionalContext"]
    head, rest = main.split("Valor grader: advice, the turn decides", 1)
    assert head.startswith("Valor steering") and "blue one" in head and "other Macs" not in head
    assert "other Macs" in rest and "blue one" not in rest
    sub = json.loads(hook(inbox, {"hook_event_name": "PostToolUse", "agent_id": "a1"}))["hookSpecificOutput"]
    assert "blue one" in sub["additionalContext"] and "Valor grader" not in sub["additionalContext"]
    lines = [json.loads(x) for x in (inbox / "taken.jsonl").read_text().splitlines()]
    assert sorted((r["agent"], r["id"]) for r in lines) == [("a1", 3), ("main", 3), ("main", 4)]


# -- the runner -------------------------------------------------------------------------------


async def noted(dsn, task, text) -> int:
    async with await db.connect(dsn) as conn:
        return await ledger.append(conn, task, *note(text))


def test_a_note_written_mid_turn_reaches_the_inbox_with_no_steer_and_its_receipt_is_its_own(dsn, tmp_path):
    async def go():
        with bridges.configure(work_dir=str(tmp_path / "work")):
            task = await new_task(dsn)
            upto = await last_id(dsn, task)
            gateway = await bridges.gateway(dsn)
            build, log = stepper(tmp_path, steps=6, pause=0.5)
            t = asyncio.create_task(runs.run_turn(
                gateway, task, build, dsn=dsn, state="build", read_upto=upto,
                steering=lambda rows: session.mid_turn(rows, upto, False),
                advising=lambda rows: grader.owed(rows, upto),
            ))  # fmt: skip
            await logged(log, t, lambda r: r["step"] == 0 and r["agent"] == "sub1")
            n = await noted(dsn, task, "one reading of two")
            await logged(log, t, lambda r: r["agent"] == "main" and "one reading" in r["out"])
            s = await steer(dsn, task, "and make it bigger")
            ended = await t
            await gateway.close()
            async with await db.connect(dsn) as conn:
                rows = await ledger.read(conn, task)
                prompt, _, _ = await session.next_prompt(conn, task)
            return n, s, ended, rows, given(log), prompt

    n, s, ended, rows, got, prompt = run(go())
    main = [text for _, agent, text in got if agent == "main"]
    assert any(t.startswith("Valor grader: advice") and "one reading" in t for t in main)
    assert not any("one reading" in text for _, agent, text in got if agent == "sub1")
    assert [r["payload"] for r in rows if r["type"] == "grader.taken"] == [{"note_id": n, "turn_id": ended["turn_id"]}]
    assert [r["payload"]["steered_id"] for r in rows if r["type"] == "message.delivered"] == [s]
    assert "one reading" not in prompt


# -- the fold, wakes and the next prompt ---------------------------------------------------------


def test_grader_rows_leave_the_fold_and_a_chats_heard_messages_as_they_were():
    s, e = turn("t1", state="clarify", read_upto=1)
    base = (said("message.steered", "1", "hi"), s, said("message.heard", "2", "an aside"))
    with_notes = (*base, note("the reader is Robin"), ("grader.taken", {"note_id": 4, "turn_id": "t1"}), e)
    rows, plain = rows_of(*with_notes), rows_of(*base, e)
    f, g = machine.fold(rows), machine.fold(plain)
    assert (f.state, f.steer_since, f.spent, f.steering, f.taken) == (g.state, g.steer_since, g.spent, g.steering, g.taken)
    assert "an aside" in session.chat_prompt(rows) and session.chat_prompt(rows) == session.chat_prompt(plain)


def test_a_note_wakes_no_session():
    s, e = turn("t1", state="clarify", read_upto=0)
    rows = rows_of(s, e, note("claim not shown"))
    assert all(ledger.quiet(r) for r in rows if r["type"].startswith("grader."))
    assert not session.chat_waiting(rows)
    assert not any(r["type"] in session.TASK_WAKES for r in rows)


def test_an_untaken_note_opens_the_next_prompt_once():
    s, e = turn("t1", read_upto=0)
    rows = rows_of(s, note("the reader is Robin"), e)
    text, ids = grader.shown(rows, read_upto=3)
    assert text.startswith(grader.NOTES_HEAD) and "the reader is Robin" in text and ids == [2]
    assert grader.owed(rows, 3) == [] and grader.owed(rows, 1) == [(2, "the reader is Robin")]
    taken = rows + [{"id": 4, "type": "grader.taken", "payload": {"note_id": 2, "turn_id": "t2", "via": "prompt"}}]
    assert grader.shown(taken, 4) == ("", []) and grader.owed(taken, 1) == []


# -- who is graded --------------------------------------------------------------------------------

CLIENT, DEV = "slack:T1/C1", "slack:T2/C2"


def spec(tmp_path, name, chats, graded):
    lines = [f'name = "{name}"', 'repo = "unused"', 'kind = "plain"', 'suite = "true"', f"chats = {json.dumps(chats)}"]
    lines += [f"graded.{json.dumps(k)} = {json.dumps(v)}" for k, v in graded.items()]
    (Path(tmp_path) / "projects" / f"{name}.toml").write_text("\n".join(lines) + "\n")


def test_graded_is_per_chat_with_a_catch_all_and_absent_means_none(tmp_path):
    with bridges.operator(tmp_path):
        spec(tmp_path, "client", [CLIENT, "slack:T1/C9"], {"*": ["start", "finish"]})
        spec(tmp_path, "valor", [DEV, "slack:T2/C3"], {DEV: ["deliveries"]})
        assert intake.graded("slack", "T1/C9") == {"start", "finish"}
        assert intake.graded("slack", "T2/C2") == {"deliveries"}
        assert intake.graded("slack", "T2/C3") == frozenset() and intake.graded("slack", "T7/C7") == frozenset()
    with pytest.raises(Refused, match="graded"):
        workspace.Spec.from_dict({"name": "x", "repo": "r", "kind": "plain", "suite": "s", "graded": {"*": ["hold"]}})


def test_a_task_is_graded_by_its_chat_so_a_dev_room_task_gets_no_start_read(dsn, tmp_path):
    async def go():
        with bridges.operator(tmp_path):
            spec(tmp_path, "valor", [DEV], {DEV: ["deliveries"]})
            spec(tmp_path, "client", [CLIENT], {CLIENT: ["start", "finish"]})
            async with await db.connect(dsn) as conn:
                found = {}
                for name, (channel, chat_id) in (("dev", ("slack", "T2/C2")), ("client", ("slack", "T1/C1"))):
                    chat = await tasks.start(conn, tasks.Brief(instruction="chat", chat={"channel": channel, "chat_id": chat_id}))
                    child = await tasks.start(conn, tasks.Brief(instruction="work", parent_id=chat))
                    found[name] = await grader.reads(conn, await tasks.brief(conn, child))
                lone = await grader.reads(conn, await tasks.brief(conn, await new_task(dsn)))
                return found, lone

    found, lone = run(go())
    assert found == {"dev": {"deliveries"}, "client": {"start", "finish"}} and lone == frozenset()


def test_only_a_new_ask_gets_a_start_read():
    task, chat = tasks.Brief(instruction="x"), tasks.Brief(instruction="x", chat={"channel": "slack", "chat_id": "T/C"})
    assert grader.new_ask(rows_of(), task, 0)
    s, e = turn("t1", read_upto=0)
    assert not grader.new_ask(rows_of(s, e), task, 2)  # "Continue."
    fresh = ("turn.started", {"turn_id": "r", "fresh": True})
    assert grader.new_ask(rows_of(fresh), task, 1)
    s, e = turn("t1", state="clarify", read_upto=1)
    heard = rows_of(said("message.steered", "1", "hi"), s, e, said("message.heard", "4", "and this"))
    assert grader.new_ask(heard, chat, 4) and not grader.new_ask(heard[:4], chat, 3)
    assert not grader.new_ask(rows_of(s, e, ("child.reported", {"child_id": "c", "text": "x"})), chat, 3)


# -- the start read ---------------------------------------------------------------------------------


def calls(n):
    use = {"type": "assistant", "message": {"content": [{"type": "text", "text": "reading"},
                                                         {"type": "tool_use", "name": "Read", "input": {"p": "x"}}]}}  # fmt: skip
    side = {**use, "isSidechain": True}
    return "".join(json.dumps(e) + "\n" for e in [side, *[use] * n])


def test_the_start_read_fires_once_at_the_third_tool_call_of_a_task_and_the_first_of_a_chat(tmp_path, monkeypatch):
    started = []

    async def read(gateway, dsn, task_id, kind, for_turn, inputs, cwd, profile, add_dirs=()):
        started.append((kind, for_turn, inputs))

    monkeypatch.setattr(grader, "_read", read)
    monkeypatch.setattr(grader, "POLL_S", 0.01)

    async def standing(dsn):
        return "corrections"

    monkeypatch.setattr(grader, "_standing", standing)

    async def watched(b, before, steps):
        config = tmp_path / b.id / "claude"
        path = config / "projects" / "d" / "s1.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(before)
        command = runs.TurnCommand(argv=[], env={}, cwd=".", harness="h",
                                   transcript=runs.Transcript(str(config.parent), "claude", "s1"))  # fmt: skip
        watch = asyncio.create_task(grader.start_watch(None, "dsn", b.id, b, "the ask")("turn", command))
        for n in steps:
            await asyncio.sleep(0.05)
            with path.open("a") as f:
                f.write(calls(n))
        await asyncio.sleep(0.05)
        done = watch.done()
        watch.cancel()
        await asyncio.gather(*grader._running, watch, return_exceptions=True)
        return done

    task = tasks.Brief(instruction="x", harness=SB)
    assert run(watched(task, "", [1, 1])) is False and started == []
    assert run(watched(tasks.Brief(instruction="x", harness=SB), "", [1, 1, 1, 1])) is True
    assert len(started) == 1 and started[0][0] == "start" and "the ask" in started[0][2]
    chat = tasks.Brief(instruction="x", harness=SB, chat={"channel": "slack", "chat_id": "T/C"})
    # The resumed session's earlier turns are not this turn's calls.
    assert run(watched(chat, calls(5), [0])) is False and len(started) == 1
    assert run(watched(tasks.Brief(instruction="x", harness=SB, chat=chat.chat), calls(5), [0, 1])) is True
    assert len(started) == 2


def test_the_runner_cancels_the_watch_when_the_turn_ends(dsn, tmp_path):
    async def go():
        with bridges.configure(work_dir=str(tmp_path / "work")):
            task = await new_task(dsn)
            gateway = await bridges.gateway(dsn)
            build, _ = stepper(tmp_path, steps=1, pause=0.1)
            seen = {}

            async def beside(turn_id, command):
                seen["turn"] = turn_id
                try:
                    await asyncio.sleep(60)
                except asyncio.CancelledError:
                    seen["cancelled"] = True
                    raise

            ended = await runs.run_turn(gateway, task, build, dsn=dsn, state="build", beside=beside)
            await gateway.close()
            return ended, seen

    ended, seen = run(go())
    assert seen == {"turn": ended["turn_id"], "cancelled": True}


# -- the finish read -----------------------------------------------------------------------------


def sends(*outcomes):
    rows = []
    for i, kind in enumerate(outcomes):
        eid = ledger.new_id()
        rows.append(("effect.intent", {"effect_id": eid, "action_type": "slack.send_message", "target": "T/C",
                                       "payload": {"text": f"message {i}"}}))  # fmt: skip
        if kind:
            rows.append(("effect.outcome", {"effect_id": eid, "kind": kind}))
    return rows


def test_the_finish_read_follows_done_sends_only_and_a_deliveries_chat_only_a_relayed_report(dsn, monkeypatch):
    started = []

    def spawn(coro):
        started.append(coro.cr_frame.f_locals["inputs"])
        coro.close()

    monkeypatch.setattr(grader, "_spawn", spawn)
    chat = {"channel": "slack", "chat_id": "T/C"}

    async def go(graded, *specs, read_upto_after_report=False):
        async with await db.connect(dsn) as conn:
            task = await tasks.start(conn, tasks.Brief(instruction="chat", chat=chat, harness=SB))
            child = await tasks.start(conn, tasks.Brief(instruction="deck", parent_id=task))
            report = ("child.reported", {"child_id": child, "kind": "ended", "text": "PDF at /x.pdf"})
            pre = [said("message.steered", "1", "valor, the deck?"), *([report] if read_upto_after_report else [])]
            for t, p in pre:
                await ledger.append(conn, task, t, p)
            upto = await last_id(dsn, task)
            tid = ledger.new_id()
            await ledger.append(conn, task, "turn.started", {"turn_id": tid, "state": "clarify", "read_upto": upto})
            for t, p in specs:
                await ledger.append(conn, task, t, p)
            b = await tasks.brief(conn, task)
        before = len(started)
        await grader.finish(None, dsn, task, b, tid, upto, frozenset(graded))
        return started[before:]

    assert len(run(go({"finish"}, *sends("done", "failed", None)))) == 1
    assert "message 0" in started[-1] and "message 1" not in started[-1] and "message 2" not in started[-1]
    assert run(go({"finish"}, *sends("failed"))) == []
    assert run(go({"deliveries"}, *sends("done"))) == []
    (one,) = run(go({"deliveries"}, *sends("done"), read_upto_after_report=True))
    assert "PDF at /x.pdf" in one


# -- one read, recorded -------------------------------------------------------------------------


@pytest.mark.parametrize("got", [{"note": "the PDF has no cover page", "acted": [5]}, {"error": "the read failed"}, {"note": None, "acted": []}])
def test_a_read_writes_its_row_and_its_note_only_when_it_has_one(dsn, monkeypatch, got):
    async def read(kind, inputs, cwd, add_dirs, base_url, profile):
        assert base_url and "/t/" in base_url
        return got

    monkeypatch.setattr(grader, "run_read", read)

    async def go():
        task = await new_task(dsn)
        gateway = await bridges.gateway(dsn)
        await grader._read(gateway, dsn, task, "finish", "t1", "inputs", ".", "/p/turn.sb")
        await gateway.close()
        async with await db.connect(dsn) as conn:
            return await ledger.read(conn, task)

    rows = run(go())
    (r,) = [r["payload"] for r in rows if r["type"] == "grader.read"]
    notes = [x for x in rows if x["type"] == "grader.noted"]
    assert r["read"] == "finish" and r["model"] == grader.MODELS["finish"] and r["error"] == got.get("error")
    if got.get("note"):
        assert [n["payload"]["text"] for n in notes] == [got["note"]] and r["note_id"] == notes[0]["id"]
        assert notes[0]["payload"]["guard_id"] == "grader.finish" and r["acted"] == [5]
    else:
        assert notes == [] and r["note_id"] is None


def test_a_reads_answer_is_one_json_object_or_an_error():
    result = lambda text, **kw: json.dumps({"result": text, **kw}).encode()
    assert grader.outcome(result('fine.\n```json\n{"note": "  say which Mac  ", "acted": [3, true]}\n```')) == {
        "note": "say which Mac", "acted": [3]}  # fmt: skip
    assert grader.outcome(result('{"note": "", "acted": []}')) == {"note": None, "acted": []}
    assert "error" in grader.outcome(result("no json here")) and "error" in grader.outcome(b"not json")
    assert "error" in grader.outcome(result("x", is_error=True))


# -- the guards ----------------------------------------------------------------------------------


def test_both_reads_are_seeded_guards_and_a_note_is_a_firing(fresh):
    by_id = {g["guard_id"]: guards.seeded_payload(g) for g in guards.SEEDED}
    for gid in ("grader.start", "grader.finish"):
        g = by_id[gid]
        assert (g["granted_at"], g["expires"], g["mission_items"]) == ("2026-12-29", "2027-03-29", [1, 6])
        assert "48937c932e05" in g["incident"] and "kinds 1" in g["incident"] and "Approved" in g["note"]

    async def go():
        now = datetime(2027, 3, 30, tzinfo=UTC)
        async with await db.connect(fresh) as conn:
            before = {i["id"]: i for i in (await routines.due(conn, now))["items"] if i["kind"] == "guard"}
            task = await tasks.start(conn, tasks.Brief(instruction="chat", chat={"channel": "slack", "chat_id": "T/C"}))
            await ledger.append(conn, task, *note("x"))
            after = {i["id"]: i for i in (await routines.due(conn, now))["items"] if i["kind"] == "guard"}
            return before, after

    before, after = run(go())
    assert before["grader.start"]["last_firing"] is None
    assert after["grader.start"]["last_firing"] is not None and after["grader.finish"]["last_firing"] is None



def test_the_start_read_opens_the_live_transcript_as_the_kernel_opens_a_turns_files(tmp_path):
    import os

    config = tmp_path / "claude"
    session = config / "projects" / "d"
    session.mkdir(parents=True)
    command = runs.TurnCommand(argv=[], env={}, cwd=".", harness="h",
                               transcript=runs.Transcript(str(tmp_path), "claude", "s1"))  # fmt: skip
    assert grader.session_bytes(command, 0) is None
    secret = tmp_path / "secret.txt"
    secret.write_text("kernel-only")
    (session / "s1.jsonl").symlink_to(secret)
    assert grader.session_bytes(command, 0) is None
    (session / "s1.jsonl").unlink()
    os.mkfifo(session / "s1.jsonl")  # never opened for a blocking read
    assert grader.session_bytes(command, 0) is None
    (session / "s1.jsonl").unlink()
    (session / "s1.jsonl").write_text(calls(2))
    data, size = grader.session_bytes(command, 0)
    assert size == len(data) and grader.rendered(data.decode().splitlines())[1] == 2
    assert grader.session_bytes(command, size) == (b"", size)


def test_a_read_runs_under_the_turns_own_sandbox_profile(tmp_path, monkeypatch):
    """The same profile and path as every turn (`workspace.sandboxed`): no
    rule of its own."""
    seen = {}

    class Proc:
        pid, returncode = 0, 0

        async def communicate(self, data):
            return json.dumps({"result": '{"note": null, "acted": []}'}).encode(), b""

    async def spawn(*argv, **kw):
        seen["argv"] = list(argv)
        return Proc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    profile = str(tmp_path / "turn.sb")
    assert run(grader.run_read("start", "x", ".", [], None, profile)) == {"note": None, "acted": []}
    argv = seen["argv"]
    assert argv[: argv.index("-f") + 2][-2:] == ["-f", profile] and argv[0].endswith("sandbox-exec")
    assert argv[argv.index("-f") + 2] == grader.settings.claude
    work = tmp_path / "work" / "t" / "home" / "profiles" / "turn.sb"
    work.parent.mkdir(parents=True)
    work.write_text("old")
    with bridges.configure(work_dir=str(tmp_path / "work")):
        b = tasks.Brief(instruction="x", harness={"sandbox_profile": str(work)})
        assert grader.profile_of(b) == str(work) and work.read_text() == workspace.turn_profile()
