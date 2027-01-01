"""The send check (guard `send.check`, docs/plans/e54b8f2a-send-check.md):
a chat turn's message is sorted by one `send.sort` judgement on its text;
simple with no promise goes with no other read; otherwise it comes back
for a missing editor pass or a promise with nothing scheduled behind it;
a send effect whose payload does not set its done field true comes back
too (Tom's Desk, 2026-12-31, "Switch on with the done field"); two send-backs a turn,
then it goes and the miss is recorded; a failed or slow judgement lets it go.
The hook makes no call without a send, and lets the send go on any error.
The judgement port is stubbed: these test what the kernel does around it."""

import asyncio
import json
import os
import subprocess
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

from core import bridge, db, guards, judgement, ledger, machine, send_check, tasks, workspace
from core.judgement_tasks import BY_SITE, SORT
from tests import bridges

pytestmark = pytest.mark.spend(usd=0)
run = asyncio.run
HOOK = Path(__file__).resolve().parent.parent / "skills" / "valor" / "hooks" / "send_check.py"
SIMPLE = {"simple": "proceed", "promise": "proceed"}


class Port:
    """A judgement port answering each site from `answers` (site -> action
    dict, "fail", or a callable of the message), recording what it asked."""

    def __init__(self, answers, delay=0.0):
        self.answers, self.delay, self.asked = answers, delay, []

    async def judge(self, task, inputs, *, task_id, ref, dsn=None):
        self.asked.append((task.site, dict(inputs)))
        if self.delay:
            await asyncio.sleep(self.delay)
        got = self.answers.get(task.site, "fail")
        got = got(inputs["message"]) if callable(got) else got
        kind = "judgement.failed" if got == "fail" else "judgement.answered"
        jid = ledger.new_id()
        if dsn is not None:
            async with await db.connect(dsn) as conn:
                await ledger.append(conn, task_id, kind, {"judgement_id": jid, "site": task.site, "ref": ref})
        action = {} if got == "fail" else dict(got)
        return judgement.Judgement(jid, task.site, got != "fail", {}, action, (), "primary", "m", 0, ())


def line(kind, content, at):
    return json.dumps({"type": kind, "timestamp": at.isoformat(), "message": {"content": content}})


def skill(name, at):
    return line("assistant", [{"type": "tool_use", "name": "Skill", "input": {"skill": name}}], at)


async def session_turn(dsn, work, lines=()) -> tuple[str, str, str]:
    """A chat session with a turn started now (and one before it), its live
    transcript holding `lines`: the session, the transcript path and the turn."""
    turn_id = ledger.new_id()
    async with await db.connect(dsn) as conn:
        task = await tasks.start(
            conn, tasks.Brief(instruction="chat", chat={"channel": "slack", "chat_id": "T/C"})
        )
        await ledger.append(conn, task, "turn.started", {"turn_id": ledger.new_id(), "state": "clarify"})
        await ledger.append(conn, task, "turn.started", {"turn_id": turn_id, "state": "clarify"})
    folder = workspace.layout(task).work_state / "claude" / "projects" / "-repo"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "0b5e1d2a-1111-2222-3333-444455556666.jsonl"
    path.write_text("".join(x + "\n" for x in lines))
    return task, str(path), turn_id


def body(*texts, kind="stop", path=None, action="slack.send_message"):
    return {"kind": kind, "transcript_path": path,
            "messages": [{"name": f"m{i}.json", "action_type": action, "text": t} for i, t in enumerate(texts)]}  # fmt: skip


async def checked(dsn, task) -> list[dict]:
    async with await db.connect(dsn) as conn:
        return [r["payload"] for r in await ledger.read(conn, task) if r["type"] == "send.checked"]


@pytest.fixture
def work(tmp_path):
    with bridges.configure(work_dir=str(tmp_path / "work")):
        yield tmp_path


def soon():
    return datetime.now(UTC) + timedelta(seconds=5)


# -- the sort ---------------------------------------------------------------------------------


def test_a_simple_reply_is_one_judgement_and_opens_no_transcript(dsn, work, monkeypatch):
    def opened(*a, **k):
        raise AssertionError("a simple reply read the transcript")

    monkeypatch.setattr(send_check, "transcript_lines", opened)
    port = Port({"send.sort": SIMPLE})

    async def go():
        task, path, tid = await session_turn(dsn, work)
        got = await send_check.check(port, dsn, task, tid, body("yes, Thursday works", path=path))
        assert got == {"feedback": None}
        assert [a[0] for a in port.asked] == ["send.sort"]
        assert port.asked[0][1] == {"message": "slack: yes, Thursday works"}
        (row,) = await checked(dsn, task)
        assert row["guard_id"] == "send.check" and row["messages"][0]["result"] == "pass"

    run(go())


def test_not_simple_comes_back_without_the_writing_pass_and_goes_with_it(dsn, work):
    port = Port({"send.sort": {**SIMPLE, "simple": "caution"}})

    async def go():
        task, path, tid = await session_turn(
            dsn, work, [skill("yudame:writing", datetime.now(UTC) - timedelta(days=1))]
        )
        got = await send_check.check(port, dsn, task, tid, body("a long report", path=path))
        assert got["feedback"].splitlines()[1] == send_check.LINES["editor"].format(name="m0.json")
        task, path, tid = await session_turn(dsn, work, [skill("yudame:writing", soon())])
        assert (await send_check.check(port, dsn, task, tid, body("a long report", path=path)))[
            "feedback"
        ] is None

    run(go())


def test_an_email_needs_the_email_flow_not_only_the_writing_pass(dsn, work):
    port = Port({"send.sort": {**SIMPLE, "simple": "caution"}})

    async def go():
        task, path, tid = await session_turn(dsn, work, [skill("yudame:writing", soon())])
        got = await send_check.check(port, dsn, task, tid, body("Dear Ann", path=path, action="email.send"))
        assert "yudame:email" in got["feedback"]
        task, path, tid = await session_turn(dsn, work, [skill("yudame:email", soon())])
        got = await send_check.check(port, dsn, task, tid, body("Dear Ann", path=path, action="email.send"))
        assert got["feedback"] is None

    run(go())


def test_a_transcript_of_another_task_is_not_read(dsn, work):
    port = Port({"send.sort": {**SIMPLE, "simple": "caution"}})

    async def go():
        _, path, _ = await session_turn(dsn, work, [skill("yudame:writing", soon())])
        task, _, tid = await session_turn(dsn, work)
        got = await send_check.check(port, dsn, task, tid, body("a long report", path=path))
        assert "yudame:writing" in got["feedback"]

    run(go())


# -- promises ---------------------------------------------------------------------------------


PROMISE = {"send.sort": {"simple": "proceed", "promise": "caution"}}


def test_a_promise_with_nothing_behind_it_comes_back(dsn, work):
    async def go():
        task, _, tid = await session_turn(dsn, work)
        got = await send_check.check(
            Port(PROMISE), dsn, task, tid, body("I'll report back when it's through")
        )
        assert send_check.LINES["promise"].format(name="m0.json") in got["feedback"]

    run(go())


def test_a_promise_goes_with_a_wake_this_turn_writes_and_not_with_only_a_drop(tmp_path):
    (tmp_path / ".valor").mkdir()
    (tmp_path / ".valor" / "wake.md").write_text("drop post: 1\n---\n2h\npost: ask.json\nwaits on Ann")
    assert send_check.wake_written(str(tmp_path)) and run(
        send_check.backed("unused", "x", [], str(tmp_path), "t", None)
    )
    (tmp_path / ".valor" / "wake.md").write_text("drop post: 1")
    assert not send_check.wake_written(str(tmp_path)) and not send_check.wake_written(None)
    # A wake the session would not set backs nothing.
    (tmp_path / ".valor" / "wake.md").write_text("tomorrow morning\ncheck the deploy")
    assert not send_check.wake_written(str(tmp_path))


async def act(dsn, task, turn_id, verb, child, kind="done"):
    """A `valor-record act` of this turn on `child`, with its outcome."""
    effect = ledger.new_id()
    async with await db.connect(dsn) as conn:
        await ledger.append(conn, task, "effect.intent", {"effect_id": effect, "action_type": f"task.{verb}",
                            "target": child, "request_id": f"{turn_id}/act/k", "payload": {}})  # fmt: skip
        await ledger.append(conn, task, "effect.outcome", {"effect_id": effect, "kind": kind,
                            "result": {"task_id": child}})  # fmt: skip


def test_a_promise_goes_with_an_open_task_this_turn_started_and_not_once_it_settled(dsn, work):
    say = "I'll report back when it's through"

    async def go():
        task, _, tid = await session_turn(dsn, work)
        async with await db.connect(dsn) as conn:
            child = await tasks.start(conn, tasks.Brief(instruction="the work", parent_id=task))
        # An open child alone, started in no turn of this message, carries nothing.
        assert (await send_check.check(Port(PROMISE), dsn, task, tid, body(say)))["feedback"]
        await act(dsn, task, tid, "start", child)
        assert (await send_check.check(Port(PROMISE), dsn, task, tid, body(say)))["feedback"] is None
        async with await db.connect(dsn) as conn:
            await tasks.stop(conn, child, reason="done elsewhere")
        # A new message: the one that went unchanged this turn is not asked again.
        got = await send_check.check(Port(PROMISE), dsn, task, tid, body(say + " tonight"))
        assert "promises something later" in got["feedback"]

    run(go())


def test_a_promise_goes_with_a_task_action_the_turns_effect_files_request(dsn, work):
    async def go():
        task, _, tid = await session_turn(dsn, work)
        said = body("I'll report back when it's through")
        assert (await send_check.check(Port(PROMISE), dsn, task, tid, {**said, "acts": ["task.stop"]}))[
            "feedback"
        ]
        got = await send_check.check(Port(PROMISE), dsn, task, tid, {**said, "acts": ["task.start"]})
        assert got["feedback"] is None

    run(go())


def test_what_carries_a_promise_is_this_turns_acts_and_reports_since_the_last_turn():
    now = datetime.now(UTC)
    rows = [
        {"type": "effect.intent", "at": now, "payload": {"effect_id": "e1", "action_type": "task.steer",
                                                         "request_id": "t2/act/a"}},
        {"type": "effect.outcome", "at": now, "payload": {"effect_id": "e1", "kind": "done",
                                                          "result": {"task_id": "steered"}}},
        {"type": "effect.intent", "at": now, "payload": {"effect_id": "e2", "action_type": "task.start",
                                                         "request_id": "t1/act/a"}},
        {"type": "effect.outcome", "at": now, "payload": {"effect_id": "e2", "kind": "done",
                                                          "result": {"task_id": "last-turn"}}},
        {"type": "effect.intent", "at": now, "payload": {"effect_id": "e3", "action_type": "task.start",
                                                         "request_id": "t2/act/b"}},
        {"type": "effect.outcome", "at": now, "payload": {"effect_id": "e3", "kind": "failed", "result": None}},
        {"type": "child.reported", "at": now - timedelta(hours=2), "payload": {"child_id": "old-report"}},
        {"type": "child.reported", "at": now, "payload": {"child_id": "new-report"}},
        {"type": "turn.collected", "at": now, "payload": {"turn_id": "t0", "wake": {"after_s": 60, "name": "r"}}},
    ]  # fmt: skip
    assert send_check.behind(rows, "t2", now - timedelta(hours=1)) == {"steered", "new-report"}


def test_feedback_names_each_problem_and_suggests_no_wording(dsn, work):
    port = Port({"send.sort": lambda m: {"simple": "caution", "promise": "proceed"} if "report" in m
                 else {**SIMPLE, "promise": "caution"}})  # fmt: skip

    async def go():
        task, path, tid = await session_turn(dsn, work)
        got = await send_check.check(
            port, dsn, task, tid, body("a long report", "I'll post when done", path=path)
        )
        lines = got["feedback"].splitlines()
        assert lines[0] == send_check.HEAD and len(lines) == 3
        assert lines[1].startswith("m0.json: the writing pass") and lines[2].startswith(
            "m1.json: it promises"
        )
        assert not any('"' in x or "'" in x.replace("isn't", "") for x in lines)

    run(go())


# -- failure, rounds --------------------------------------------------------------------------


def test_a_failed_judgement_lets_the_message_go_unjudged(dsn, work):
    async def go():
        task, _, tid = await session_turn(dsn, work)
        assert (await send_check.check(Port({}), dsn, task, tid, body("I'll report back")))[
            "feedback"
        ] is None
        (row,) = await checked(dsn, task)
        assert row["messages"][0]["result"] == "unjudged"

    run(go())


def test_a_judgement_past_the_budget_lets_the_message_go_and_still_writes_its_row(dsn, work, monkeypatch):
    monkeypatch.setattr(send_check, "BUDGET_S", 0.2)
    port = Port({"send.sort": PROMISE["send.sort"]}, delay=0.6)

    async def go():
        task, _, tid = await session_turn(dsn, work)
        assert (await send_check.check(port, dsn, task, tid, body("I'll report back")))["feedback"] is None
        (row,) = await checked(dsn, task)
        assert row["messages"][0]["result"] == "unjudged"
        await asyncio.sleep(1.0)
        async with await db.connect(dsn) as conn:
            kinds = [r["type"] for r in await ledger.read(conn, task)]
        assert "judgement.answered" in kinds and not send_check._running

    run(go())


def test_two_send_backs_a_turn_then_it_goes_missed_also_renamed_and_as_a_slack_post(dsn, work):
    async def go():
        task, _, tid = await session_turn(dsn, work)
        port = Port(PROMISE)
        say = "I'll report back when it's through"
        assert (await send_check.check(port, dsn, task, tid, body(say)))["feedback"]
        renamed = body(say)
        renamed["messages"][0]["name"] = "again.json"
        assert (await send_check.check(port, dsn, task, tid, renamed))["feedback"]
        post = {
            "kind": "post",
            "messages": [{"name": "the Slack post", "action_type": "slack.post", "text": say}],
        }
        assert (await send_check.check(port, dsn, task, tid, post))["feedback"] is None
        rows = await checked(dsn, task)
        assert [r["round"] for r in rows] == [0, 1, 2]
        assert rows[2]["messages"][0]["result"] == "missed" and rows[2]["kind"] == "post"
        # Another turn starts its own count.
        assert (await send_check.check(port, dsn, task, "t3", body(say)))["feedback"]

    run(go())


def test_a_message_that_already_went_unchanged_this_turn_is_not_asked_again(dsn, work):
    port = Port({"send.sort": lambda m: SIMPLE if m == "slack: thanks" else PROMISE["send.sort"]})

    async def go():
        task, _, tid = await session_turn(dsn, work)
        assert (await send_check.check(port, dsn, task, tid, body("thanks", "I'll report back")))["feedback"]
        asked = len(port.asked)
        assert await send_check.check(port, dsn, task, tid, body("thanks", "Done: the report is in"))
        assert (
            len(port.asked) == asked + 1 and port.asked[-1][1]["message"] == "slack: Done: the report is in"
        )
        assert (await checked(dsn, task))[1]["messages"][0]["result"] == "seen"

    run(go())


def test_a_task_turn_and_a_call_without_a_send_are_not_checked(dsn, work):
    async def go():
        async with await db.connect(dsn) as conn:
            task = await tasks.start(conn, tasks.Brief(instruction="work"))
        assert (await send_check.check(Port(PROMISE), dsn, task, "t2", body("I'll report back")))[
            "feedback"
        ] is None
        assert await checked(dsn, task) == []
        assert await send_check.check(Port(PROMISE), dsn, task, "t2", {"messages": []}) == {"feedback": None}

    run(go())


# -- rows, guard, tasks -----------------------------------------------------------------------


def test_the_rows_are_quiet_and_the_fold_ignores_them():
    row = {"id": 9, "type": "send.checked", "payload": {"guard_id": "send.check"}, "at": datetime.now(UTC)}
    assert ledger.quiet(row)
    started = [{"id": 1, "type": "task.started", "payload": {"instruction": "x"}, "at": datetime.now(UTC)}]
    assert machine.fold(started).summary() == machine.fold([*started, row]).summary()
    for site in ("send.sort",):
        assert ledger.quiet({"type": "judgement.answered", "payload": {"site": site}})


def test_the_guard_is_permanent_with_tom_grant_and_the_tasks_are_declared():
    (g,) = [g for g in guards.SEEDED if g["guard_id"] == "send.check"]
    assert g["term"] == "permanent" and "expires" not in guards.seeded_payload(g)
    assert "critical element I want carefully restored" in g["note"] and "48937c932e05" in g["incident"]
    assert BY_SITE["send.sort"] is SORT and "send.tried" not in BY_SITE
    assert [q.id for q in SORT.questions] == ["simple", "promise"] and set(SORT.inputs) == {"message"}
    assert SORT.guard == "send.check"


# -- the hook ---------------------------------------------------------------------------------


class Kernel(BaseHTTPRequestHandler):
    answer: ClassVar[dict | int] = {"feedback": None}
    asked: ClassVar[list] = []

    def do_POST(self):
        Kernel.asked.append((self.path, json.loads(self.rfile.read(int(self.headers["content-length"])))))
        if isinstance(Kernel.answer, int):
            self.send_response(Kernel.answer)
            self.end_headers()
            return
        out = json.dumps(Kernel.answer).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture
def kernel():
    server = HTTPServer(("127.0.0.1", 0), Kernel)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Kernel.asked, Kernel.answer = [], {"feedback": None}
    yield f"http://127.0.0.1:{server.server_port}/t/x/record"
    server.shutdown()


def hook(event, url, on=True):
    env = {"PATH": os.environ["PATH"], "VALOR_RECORD_URL": url, **({"VALOR_SEND_CHECK": "1"} if on else {})}
    return subprocess.run(["/usr/bin/python3", "-I", str(HOOK)], input=json.dumps(event), env=env, capture_output=True,
                          text=True, check=True).stdout  # fmt: skip


def effects(tmp_path, **files):
    folder = tmp_path / ".valor" / "effects"
    folder.mkdir(parents=True)
    for name, e in files.items():
        (folder / f"{name}.json").write_text(json.dumps(e))
    return {"hook_event_name": "Stop", "cwd": str(tmp_path), "transcript_path": "/t/a.jsonl"}


def test_the_hook_sends_only_sends_and_blocks_with_the_kernels_lines(tmp_path, kernel):
    event = effects(tmp_path, reply={"action_type": "slack.send_message", "payload": {"text": "it's live"}},
                    canvas={"action_type": "slack.write_canvas", "payload": {"text": "a canvas"}},
                    say={"action_type": "meet.say", "payload": {"text": "hello"}},
                    mail={"action_type": "email.send", "payload": {"subject": "Hi", "body": "the notes"}})  # fmt: skip
    Kernel.answer = {"feedback": "Send check: not sent yet.\nreply.json: it says"}
    out = json.loads(hook(event, kernel))
    assert out == {"decision": "block", "reason": "Send check: not sent yet.\nreply.json: it says"}
    ((path, sent),) = Kernel.asked
    assert sent["acts"] == []
    assert (
        path == "/t/x/record/sendcheck" and sent["kind"] == "stop" and sent["transcript_path"] == "/t/a.jsonl"
    )
    assert [(m["name"], m["text"]) for m in sent["messages"]] == [("mail.json", "Hi\n\nthe notes"),
                                                                 ("reply.json", "it's live")]  # fmt: skip


def test_the_hook_names_the_task_actions_the_turn_requests(tmp_path, kernel):
    event = effects(tmp_path, reply={"action_type": "slack.send_message", "payload": {"text": "I'll post"}},
                    work={"action_type": "task.start", "payload": {"instruction": "x"}},
                    halt={"action_type": "task.stop", "payload": {}})  # fmt: skip
    assert hook(event, kernel) == ""
    assert Kernel.asked[0][1]["acts"] == ["task.start"]


def test_the_hook_denies_a_slack_mcp_post_with_the_kernels_lines(kernel):
    Kernel.answer = {"feedback": "Send check: not sent yet.\nthe Slack post: it promises"}
    event = {
        "hook_event_name": "PreToolUse",
        "tool_name": "mcp__slack__post",
        "tool_input": {"text": "I'll post"},
    }
    out = json.loads(hook(event, kernel))["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and "it promises" in out["permissionDecisionReason"]
    assert Kernel.asked[0][1]["messages"][0]["action_type"] == "slack.post"


def test_the_hook_makes_no_call_without_a_send_or_when_off_and_lets_errors_go(tmp_path, kernel):
    event = effects(tmp_path, canvas={"action_type": "slack.write_canvas", "payload": {"text": "a canvas"}})
    assert hook(event, kernel) == "" and Kernel.asked == []
    (tmp_path / ".valor" / "effects" / "r.json").write_text(
        json.dumps({"action_type": "telegram.send_message", "payload": {"text": "hi"}})
    )
    assert hook(event, kernel, on=False) == "" and Kernel.asked == []
    Kernel.answer = 500
    assert hook(event, kernel) == "" and len(Kernel.asked) == 1
    assert hook(event, "http://127.0.0.1:9/t/x/record") == ""


def test_the_hooks_sends_are_the_kernels():
    import importlib.util

    spec = importlib.util.spec_from_file_location("send_check_hook", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert set(mod.SENDS) == set(bridge.FIELD_SENDS)


def test_a_chat_turn_gets_the_check_only_while_it_is_on():
    from core.__main__ import _reading_env

    chat = tasks.Brief(instruction="x", chat={"channel": "slack", "chat_id": "T/C"})
    with bridges.configure(send_check=True):
        assert _reading_env(chat)["VALOR_SEND_CHECK"] == "1"
        task = tasks.Brief(instruction="x", project={"name": "p", "chat": "s:1"})
        assert "VALOR_SEND_CHECK" not in _reading_env(task)
    with bridges.configure(send_check=False):
        assert "VALOR_SEND_CHECK" not in _reading_env(chat)


def test_the_check_is_on_unless_set_off(monkeypatch):
    from core.settings import Settings

    for value, on in (("", True), ("on", True), ("1", True), ("off", False)):
        monkeypatch.setenv("VALOR_SEND_CHECK", value)
        assert Settings().send_check is on


# -- the done field on the send (Tom, 2026-12-30, message 1798645424.689909; Tom's Desk, 2026-12-31) --

DONE = bridge.FIELDS[0]


def fielded(text, fields, action="slack.send_message"):
    return {
        "kind": "stop",
        "messages": [{"name": "m0.json", "action_type": action, "text": text, "fields": fields}],
    }


def test_the_done_field_is_the_only_field_and_no_done_judgement_is_asked():
    assert bridge.FIELDS == ("claims_done_only_on_what_was_tried_since_the_last_change",)


def test_a_send_with_its_done_field_true_goes_with_one_judgement(dsn, work):
    port = Port({"send.sort": SIMPLE})

    async def go():
        task, _, tid = await session_turn(dsn, work)
        assert (await send_check.check(port, dsn, task, tid, fielded("it's live", {DONE: True})))[
            "feedback"
        ] is None
        assert [a[0] for a in port.asked] == ["send.sort"]

    run(go())


def test_a_send_missing_its_done_field_or_not_true_comes_back_naming_it_even_with_the_sort_down(dsn, work):
    line = send_check.FIELD_LINE.format(name="m0.json", field=DONE)

    async def go():
        for fields, port in (({DONE: False}, Port({"send.sort": SIMPLE})), ({DONE: None}, Port({"send.sort": SIMPLE})),
                             ({DONE: "yes"}, Port({}))):  # fmt: skip
            task, _, tid = await session_turn(dsn, work)
            got = (await send_check.check(port, dsn, task, tid, fielded("all four have it", fields)))[
                "feedback"
            ]
            assert got.splitlines()[1:] == [line]
            (row,) = await checked(dsn, task)
            assert row["messages"][0]["result"] == "back"

    run(go())


def test_the_done_field_sits_beside_the_editor_pass_and_the_promise_rule(dsn, work):
    port = Port({"send.sort": {"simple": "caution", "promise": "caution"}})

    async def go():
        task, path, tid = await session_turn(dsn, work)
        got = await send_check.check(port, dsn, task, tid, {**fielded("a report; I'll post", {DONE: False}),
                                                            "transcript_path": path})  # fmt: skip
        assert got["feedback"].splitlines()[1:] == [
            send_check.LINES["editor"].format(name="m0.json"),
            send_check.LINES["promise"].format(name="m0.json"),
            send_check.FIELD_LINE.format(name="m0.json", field=DONE),
        ]

    run(go())


def test_the_send_usage_names_the_done_field_only_while_the_check_is_on():
    with bridges.configure(send_check=True):
        on = {d.action_type: d.usage for d in bridge.declared_performers()}
    with bridges.configure(send_check=False):
        off = {d.action_type: d.usage for d in bridge.declared_performers()}
    for kind in bridge.FIELD_SENDS:
        assert f'"{DONE}": true' in on[kind] and DONE not in off[kind]
    assert DONE not in (on["slack.write_canvas"] or "")


def test_the_hook_carries_each_sends_done_field_and_a_post_none(tmp_path, kernel):
    event = effects(tmp_path, reply={"action_type": "slack.send_message", "payload": {"text": "hi", DONE: True}},
                    other={"action_type": "telegram.send_message", "payload": {"text": "yo"}})  # fmt: skip
    hook(event, kernel)
    assert [m["fields"] for m in Kernel.asked[0][1]["messages"]] == [{DONE: None}, {DONE: True}]
    post = {"hook_event_name": "PreToolUse", "tool_name": "mcp__slack__post", "tool_input": {"text": "done"}}
    hook(post, kernel)
    assert "fields" not in Kernel.asked[1][1]["messages"][0]


# -- the off switch and the total (review, 2026-12-31) -----------------------------------------


def test_off_passed_through_runs_no_hook(tmp_path, kernel):
    event = effects(tmp_path, reply={"action_type": "slack.send_message", "payload": {"text": "it's live"}})
    env = {"PATH": os.environ["PATH"], "VALOR_RECORD_URL": kernel}
    for value in ("off", "on", ""):
        out = subprocess.run(["/usr/bin/python3", "-I", str(HOOK)], input=json.dumps(event),
                             env={**env, "VALOR_SEND_CHECK": value}, capture_output=True, text=True, check=True)  # fmt: skip
        assert out.stdout == ""
    assert Kernel.asked == []
    command = json.loads((HOOK.parent / "hooks.json").read_text())["hooks"]["Stop"][0]["hooks"][0]["command"]
    for value, runs in (("off", False), ("1", True)):
        probe = command.replace('/usr/bin/python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks/send_check.py"', "echo ran")
        got = subprocess.run(["/bin/sh", "-c", probe], env={**env, "VALOR_SEND_CHECK": value},
                             capture_output=True, text=True, check=False)  # fmt: skip
        assert ("ran" in got.stdout) is runs


async def post_check(dsn, gateway, task, tid, payload):
    import aiohttp

    url = gateway.issue(task, tid) + "/record/sendcheck"
    async with aiohttp.ClientSession() as http, http.post(url, json=payload) as r:
        return await r.json()


def test_the_gateway_checks_nothing_while_the_check_is_off(dsn, work):
    async def go():
        task, _, tid = await session_turn(dsn, work)
        gateway = await bridges.gateway(dsn, judgement_port=Port(PROMISE))
        try:
            with bridges.configure(send_check=False):
                assert await post_check(dsn, gateway, task, tid, body("I'll report back")) == {
                    "feedback": None
                }
            assert await checked(dsn, task) == []
            with bridges.configure(send_check=True):
                assert (await post_check(dsn, gateway, task, tid, body("I'll report back")))["feedback"]
        finally:
            await gateway.close()

    run(go())


def test_the_gateway_answers_within_its_total_and_the_row_is_still_written(dsn, work, monkeypatch):
    monkeypatch.setattr(send_check, "TOTAL_S", 0.2)
    real = send_check.rows_of

    async def slow(conn, task_id):
        await asyncio.sleep(0.6)
        return await real(conn, task_id)

    monkeypatch.setattr(send_check, "rows_of", slow)
    check, ran = send_check.check, []

    async def kept(*a, **kw):  # the shielded check, for the test to wait on rather than the wall clock
        ran.append(asyncio.current_task())
        return await check(*a, **kw)

    monkeypatch.setattr(send_check, "check", kept)

    async def go():
        task, _, tid = await session_turn(dsn, work)
        gateway = await bridges.gateway(dsn, judgement_port=Port(PROMISE))
        try:
            with bridges.configure(send_check=True):
                assert await post_check(dsn, gateway, task, tid, body("I'll report back")) == {
                    "feedback": None
                }
                # Answered past its total while the check ran on: it still writes its row. A wall wait of
                # 1.0 s a loaded suite outran left no row yet (kernel merge checks, 2027-01-01).
                await ran[0]
            assert len(await checked(dsn, task)) == 1
        finally:
            await gateway.close()

    run(go())


def test_a_check_reads_only_the_kinds_it_uses(dsn, work):
    async def go():
        task, _, _ = await session_turn(dsn, work)
        async with await db.connect(dsn) as conn:
            await ledger.append(conn, task, "message.heard", {"text": "x"})
            kinds = {r["type"] for r in await send_check.rows_of(conn, task)}
        assert kinds <= set(send_check.READS) and "turn.started" in kinds

    run(go())
