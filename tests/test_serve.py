"""The resident kernel on real Postgres: it runs a task's scripted turns,
recovers a kill mid-turn, collects a turn ended before its collect once, runs
one step per event, stops a turn under it, and leaves serve on a restart. Each
test has a database of its own; the kill test SIGKILLs `tests/kernel_child.py`.
"""

import asyncio
import dataclasses
import json
import os
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import core.gateway
from core import broker, db, ledger, machine, notices, rollout, router, runs, serve, session, signals, tasks
from core.__main__ import _performers
from core.machine import State
from tests import bridges, scripted
from tests.bridges import OPERATOR, OPERATOR_CHAT, new_task, rows, typed
from tests.scripted import commit
from tests.test_kernel import audit

pytestmark = pytest.mark.spend(usd=0)

ROOT = Path(__file__).resolve().parent.parent


run = asyncio.run


@pytest.fixture
def op(tmp_path):
    with bridges.operator(tmp_path) as s:
        yield s


async def until(check, timeout: float = 60, every: float = 0.1):
    end = time.monotonic() + timeout
    while True:
        got = await check()
        if got:
            return got
        if time.monotonic() > end:
            raise AssertionError(f"timed out waiting on {check.__name__}")
        await asyncio.sleep(every)


async def state(dsn, task) -> State:
    return machine.fold(await rows(dsn, task)).state


def only(kernel: serve.Kernel, *tasks_: str) -> serve.Kernel:
    async def active(conn):
        return list(tasks_)

    kernel.active = active
    return kernel


async def tick(kernel: serve.Kernel, dsn: str) -> None:
    async with await db.connect(dsn) as conn:
        await kernel.tick(conn)


async def settled(kernel: serve.Kernel) -> None:
    while kernel.jobs:
        await asyncio.gather(*list(kernel.jobs.values()), return_exceptions=True)


async def ticks(kernel: serve.Kernel, dsn: str, n: int) -> None:
    for _ in range(n):
        await tick(kernel, dsn)
        await settled(kernel)


def send(text: str) -> dict:
    return {"action_type": "telegram.send_message", "target": OPERATOR_CHAT, "payload": {"text": text}}


# -- a kill mid-turn ----------------------------------------------------------------


def kernel_child(tmp_path, dsn, runners, log) -> subprocess.Popen:
    env = {
        **os.environ, "KERNEL_DSN": dsn, "KERNEL_RUNNERS": runners,
        "KERNEL_PIDFILE": str(tmp_path / "sleeper.pid"), "VALOR_MACHINE": "m-test",
        "VALOR_DEFAULT_MACHINE": "m-test", "VALOR_SERVE_TICK_S": "0.2",
        "VALOR_OPERATOR_TELEGRAM_ID": OPERATOR, "VALOR_OPERATOR_CHAT": OPERATOR_CHAT,
        "VALOR_PROJECTS": str(tmp_path / "projects"), "VALOR_WORK": str(tmp_path / "work"),
    }  # fmt: skip
    return subprocess.Popen(
        [sys.executable, "-m", "tests.kernel_child"], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT
    )


def test_kill_mid_turn(fresh, op, tmp_path):
    ws, _ = scripted.workspace(tmp_path)
    task = run(scripted.start(fresh, ws))
    pidfile = tmp_path / "sleeper.pid"

    async def call_open():
        return typed(await rows(fresh, task), "gateway.opened", route="gateway") and pidfile.exists()

    async def critiqued():
        return await state(fresh, task) is State.CRITIQUE

    with (tmp_path / "kernel.log").open("w") as log:
        kernel = kernel_child(tmp_path, fresh, "hang", log)
        try:
            run(until(call_open, 60))
            os.kill(kernel.pid, signal.SIGKILL)
            kernel.wait()
            sleeper = int(pidfile.read_text())
            assert runs.alive(sleeper)
            kernel = kernel_child(tmp_path, fresh, "scripted", log)
            run(until(critiqued, 90))
        finally:
            kernel.kill()
            kernel.wait()

    written = run(rows(fresh, task))
    (opened,) = typed(written, "gateway.opened", route="gateway")
    (charged,) = typed(written, "gateway.charged", call_id=opened["call_id"])
    assert charged["estimated"] is True and charged["usd_micros"] == opened["estimate_usd_micros"]
    started = typed(written, "turn.started")
    first = typed(written, "turn.ended", turn_id=started[0]["turn_id"])
    assert first[0]["outcome"] == "interrupted" and first[0]["reason"] == "kernel restarted"
    assert not runs.alive(sleeper)
    assert started[0]["brief_sha256"] == started[1]["brief_sha256"]

    async def stopped():
        async with await db.connect(fresh) as conn:
            return audit(await tasks.status(conn, task))

    assert run(stopped()) == []


def _plan_signals(ws: Path, turn: str, *effects: str) -> Path:
    commit(ws, "docs/plan.md", "plan\n", "Plan")
    v = ws / ".valor"
    (v / "effects").mkdir(parents=True, exist_ok=True)
    plan = {"path": "docs/plan.md", "stakes": "a toy change", "scope": []}
    plan.update(critique_rounds=0, review_rounds=1)
    (v / "plan.json").write_text(json.dumps(plan))
    for name in effects:
        (v / "effects" / name).write_text(json.dumps(send(name)))
    return v


async def _ended(dsn, task, turn, state_) -> None:
    async with await db.connect(dsn) as conn:
        await ledger.append(conn, task, "turn.started", {"turn_id": turn, "state": state_})
        ended = {"turn_id": turn, "outcome": "done", "returncode": 0, "result": {}}
        await ledger.append(conn, task, "turn.ended", ended)


def test_kill_after_ended_before_collected(fresh, op, tmp_path):
    ws, _ = scripted.workspace(tmp_path)

    async def go():
        task = await scripted.start(fresh, ws)
        turn = ledger.new_id()
        await _ended(fresh, task, turn, "plan")
        _plan_signals(ws, turn, "a.json")
        signals.collect(ws, turn)
        async with await db.connect(fresh) as conn:
            b = await tasks.brief(conn, task)
            # The effect was requested before the kill.
            action = broker.Action(**send("a.json"))
            await broker.request(conn, _performers(b), task, action, request_id=f"{turn}/a.json")
            done = await serve.recover(conn, _performers)
            again = await serve.recover(conn, _performers)
        return task, turn, done, again

    task, turn, done, again = run(go())
    written = run(rows(fresh, task))
    assert done["recollected"] == [turn] and again["recollected"] == []
    assert len(typed(written, "turn.collected", turn_id=turn)) == 1
    # An SDLC task has no send (only a chat session does): the request is
    # refused once, and the recollection does not ask it again.
    assert len(typed(written, "effect.refused", request_id=f"{turn}/a.json")) == 1
    assert machine.fold(written).state is State.CRITIQUE


# -- scheduling ---------------------------------------------------------------------------


def test_one_step_per_event(fresh, op):
    calls = []

    async def counting(ctx):
        calls.append(ctx.task_id)
        if len(calls) == 1:
            async with await db.connect(ctx.dsn) as conn:
                await ledger.append(conn, ctx.task_id, "test.moved", {})
            return {"status": "moved"}
        return {"status": "idle"}

    async def go():
        task = await new_task(fresh)
        kernel = only(serve.Kernel(None, {State.JUDGE: counting}, None, fresh), task)
        await ticks(kernel, fresh, 5)
        after_moved = len(calls)
        async with await db.connect(fresh) as conn:
            await notices.request(conn, task, kind="test", about_key="test:quiet", text="quiet")
        await ticks(kernel, fresh, 3)
        after_quiet = len(calls)
        async with await db.connect(fresh) as conn:
            await ledger.append(conn, task, "test.poke", {})
        await ticks(kernel, fresh, 3)
        return after_moved, after_quiet, len(calls)

    assert run(go()) == (2, 2, 3)


def test_an_idle_task_gives_the_slot_to_other_ready_work(fresh, op, monkeypatch):
    """The incident's shape: one turn slot, a task whose turns go idle, and
    another task ready meanwhile."""
    monkeypatch.setattr(serve, "settings", dataclasses.replace(serve.settings, max_turns=1))
    calls = []

    async def idling(ctx):
        calls.append(ctx.task_id)
        async with await db.connect(ctx.dsn) as conn:
            await ledger.append(conn, ctx.task_id, "test.turn", {})  # the turn's own rows
        return {"status": "idle"}

    async def go():
        a = await new_task(fresh)
        await scripted.run_judge(fresh, a, "precise")
        kernel = only(serve.Kernel(None, {State.PLAN: idling}, None, fresh), a)
        await ticks(kernel, fresh, 2)  # alone, it is stepped again on every wake: no bound
        b = await new_task(fresh)
        await scripted.run_judge(fresh, b, "precise")
        only(kernel, a, b)
        await ticks(kernel, fresh, 4)
        return a, b

    a, b = run(go())
    # b arrived after a's last turn: b goes ahead of the idle a, then they alternate.
    assert calls == [a, a, b, a, b, a]


def test_a_task_ready_first_gets_the_next_slot_across_a_rollout_hold(fresh, op, monkeypatch):
    """The Cowboy, 2026-12-18: one slot, older tasks a and b stepping again
    and again, and c ready while a's step runs. By start order a and b took
    every slot for hours; c is served once the step ready before it is, and
    keeps its place through a rollout hold and the kernel's restart."""
    monkeypatch.setattr(serve, "settings", dataclasses.replace(serve.settings, max_turns=1))
    calls, active, ids = [], [], {}

    async def stepping(ctx):
        calls.append(ctx.task_id)
        if (
            ctx.task_id == ids["a"] and calls.count(ctx.task_id) == 2
        ):  # c becomes ready while a's second step runs
            ids["c"] = await new_task(fresh)
            await scripted.run_judge(fresh, ids["c"], "precise")
            active.append(ids["c"])
        async with await db.connect(ctx.dsn) as conn:
            await ledger.append(conn, ctx.task_id, "test.moved", {})  # the step's own rows
        return {"status": "moved"}

    def kernel():
        k = serve.Kernel(None, {State.PLAN: stepping}, None, fresh)

        async def listed(conn):
            return list(active)

        k.active = listed
        return k

    async def go():
        for name in "ab":
            ids[name] = await new_task(fresh)
            await scripted.run_judge(fresh, ids[name], "precise")
            active.append(ids[name])
        k = kernel()
        await ticks(k, fresh, 2)  # a, then b; then a again, during which c is ready
        await tick(k, fresh)  # a starts
        await settled(k)
        held = len(calls)
        k.restart_due = object()  # a rollout holds new jobs: nothing starts
        await ticks(k, fresh, 2)
        assert len(calls) == held
        k = kernel()  # the restart: nothing of the old kernel's state
        await ticks(k, fresh, 3)
        return ids

    ids = run(go())
    a, b, c = ids["a"], ids["b"], ids["c"]
    # b was ready before c, then c, before a's later step and b's.
    assert calls == [a, b, a, b, c, a]


def test_a_placement_anchored_to_a_running_task_holds(fresh, op, monkeypatch):
    """Two slots, a's step running: c, ready after b, is placed before a,
    so it takes the free slot ahead of b."""
    monkeypatch.setattr(serve, "settings", dataclasses.replace(serve.settings, max_turns=2))
    calls, release = [], asyncio.Event()

    async def stepping(ctx):
        calls.append(ctx.task_id)
        if len(calls) == 1:
            await release.wait()
        return {"status": "idle"}

    async def go():
        a, b, c = [await new_task(fresh) for _ in range(3)]
        await scripted.run_judge(fresh, a, "precise")
        k = only(serve.Kernel(None, {State.PLAN: stepping}, None, fresh), a, b, c)
        await tick(k, fresh)  # a runs, holding one slot

        async def running():
            return calls

        await until(running)
        for t in (b, c):
            await scripted.run_judge(fresh, t, "precise")
        async with await db.connect(fresh) as conn:
            await ledger.append(conn, c, "task.placed", {"anchor": a, "where": "before"})
        await tick(k, fresh)
        started = set(k.jobs)
        release.set()
        await settled(k)
        return a, c, started

    a, c, started = run(go())
    assert started == {a, c}


def test_a_retry_due_keeps_the_place_its_last_row_gave(fresh, op, monkeypatch):
    """A task stepped again with no new row (a due retry or wake) was ready
    first: it goes ahead of a step ready since."""
    monkeypatch.setattr(serve, "settings", dataclasses.replace(serve.settings, max_turns=1))
    calls = []

    async def stepping(ctx):
        calls.append(ctx.task_id)
        return {"status": "failed"}  # no row of its own: only a due retry steps it again

    async def go():
        a, b = await new_task(fresh), await new_task(fresh)
        await scripted.run_judge(fresh, a, "precise")
        k = only(serve.Kernel(None, {State.PLAN: stepping}, None, fresh), a, b)
        await ticks(k, fresh, 1)
        await scripted.run_judge(fresh, b, "precise")  # b is ready after a's step
        monkeypatch.setattr(router, "retry_due", lambda rows: True)
        await ticks(k, fresh, 1)
        return a

    a = run(go())
    assert calls == [a, a]


def test_stop_mid_turn_under_serve(fresh, op, tmp_path):
    ws, _ = scripted.workspace(tmp_path)
    scripted.steer(ws, sleep_once=30)

    async def go():
        task = await scripted.start(fresh, ws)
        gateway = await bridges.gateway(fresh)
        kernel = only(serve.Kernel(gateway, scripted.RUNNERS, None, fresh), task)
        try:
            await tick(kernel, fresh)

            async def turning():
                return typed(await rows(fresh, task), "turn.started")

            await until(turning)
            began = time.monotonic()
            async with await db.connect(fresh) as conn:
                await tasks.stop(conn, task, reason="test")
            await asyncio.wait_for(settled(kernel), 20)
            took = time.monotonic() - began
            kernel.active = serve.Kernel.active.__get__(kernel)
            await tick(kernel, fresh)
            return task, took, set(kernel.jobs)
        finally:
            await kernel.close()
            await gateway.close()

    task, took, jobs = run(go())
    written = run(rows(fresh, task))
    (ended,) = typed(written, "turn.ended")
    assert ended["outcome"] == "stopped" and took < 15
    assert machine.fold(written).state is State.STOPPED and jobs == set()


def test_a_restart_leaves_serve_and_a_failed_wake_does_not(fresh, monkeypatch, capsys):
    ticks, closed = [], []

    async def tick(self, conn):
        ticks.append(conn)
        if len(ticks) == 1:
            raise RuntimeError("one wake failed")
        raise rollout.Restart("a" * 40)

    async def close(self):
        closed.append("kernel")

    class Stand:
        def __init__(self, *args, **kw):
            pass

        async def start(self):
            pass

        async def close(self):
            closed.append("gateway")

    for where, name, stand_in in ((serve.Kernel, "tick", tick), (serve.Kernel, "close", close),
                                  (serve, "Gateway", Stand), (core.gateway, "ClaudeLogin", Stand),
                                  (core.gateway, "OpenAIKey", Stand)):  # fmt: skip
        monkeypatch.setattr(where, name, stand_in)
    monkeypatch.setattr(serve, "settings", dataclasses.replace(serve.settings, serve_tick_s=0.05))
    with pytest.raises(rollout.Restart):
        run(serve.serve({}, dsn=fresh, checkout=None))
    assert len(ticks) == 2 and closed == ["kernel", "gateway"]
    assert "kernel wake failed: RuntimeError('one wake failed')" in capsys.readouterr().err


# -- queue order (docs/plans/ask-reconciliation.md) ---------------------------------


def test_a_listening_chat_session_is_started_when_its_wake_falls_due_and_not_before(fresh, op, monkeypatch):
    """No row lands when a wake falls due: the kernel's own clock steps it
    (`session.wake_due` in `router.has_step` and in `_ready`). The test owns
    that clock, so slow ticks under `-n auto` cannot make the wake due early."""
    calls = []
    shift = [timedelta(0)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + shift[0]

    monkeypatch.setattr(session, "datetime", Clock)

    async def listening(ctx):
        calls.append(ctx.task_id)
        turn_id = ledger.new_id()
        async with await db.connect(ctx.dsn) as conn:
            woke = [w["turn_id"] for w in session.owed(await ledger.read(conn, ctx.task_id), Clock.now(UTC))]
            await ledger.append(conn, ctx.task_id, "turn.started", {"turn_id": turn_id, "state": "clarify"})
            await ledger.append(conn, ctx.task_id, "turn.ended", {"turn_id": turn_id, "outcome": "done",
                                "result": {}})  # fmt: skip
            await ledger.append(
                conn,
                ctx.task_id,
                "turn.collected",
                {
                    "turn_id": turn_id,
                    "state": "clarify",
                    "verdict": "idle",
                    "effects": [],
                    "errors": [],
                    "woke": woke,
                    "wake": {"after_s": 60, "post": None, "note": None} if len(calls) == 1 else None,
                },
            )
        return {"status": "listening"}

    async def go():
        task = await new_task(fresh, chat={"channel": "slack", "chat_id": "T1/C1"})
        await scripted.run_judge(fresh, task, "precise")
        kernel = only(serve.Kernel(None, {State.CLARIFY: listening}, None, fresh), task)
        async with await db.connect(fresh) as conn:
            await ledger.append(
                conn, task, "message.steered", {"message_id": "1", "text": "valor, a question?"}
            )
        await ticks(kernel, fresh, 2)  # the message's turn, which sets a 60s wake; then nothing due
        before = len(calls)
        shift[0] = timedelta(seconds=61)
        await ticks(kernel, fresh, 3)  # due: one turn, which spends it; then nothing again
        return before, len(calls), await state(fresh, task)

    before, after, now = run(go())
    assert (before, after, now) == (1, 2, State.CLARIFY)


def test_a_report_a_chat_sessions_own_step_wrote_steps_it_once_more(fresh, op):
    """The Charlie, 2026-11-02: a failed `meet.join` reported to the asking
    session inside that session's step, and the report waited 15 hours for
    a restart. The next tick steps it; once a turn has taken it, no more."""
    calls = []

    async def turn(ctx):
        calls.append(ctx.task_id)
        turn_id = ledger.new_id()
        async with await db.connect(ctx.dsn) as conn:
            await ledger.append(conn, ctx.task_id, "turn.started", {"turn_id": turn_id, "state": "clarify"})
            await ledger.append(conn, ctx.task_id, "turn.ended", {"turn_id": turn_id, "outcome": "done",
                                "result": {}})  # fmt: skip
            if len(calls) == 1:  # the turn's effect reports to its own session
                await ledger.append(conn, ctx.task_id, "child.reported", {"kind": "call", "about_key": "call:k:failed",
                                    "child_id": None, "text": "The call did not open"})  # fmt: skip
            await ledger.append(conn, ctx.task_id, "turn.collected", {"turn_id": turn_id, "state": "clarify",
                                "verdict": "idle", "effects": [], "errors": [], "woke": [], "wake": None})  # fmt: skip
        return {"status": "listening"}

    async def go():
        task = await new_task(fresh, chat={"channel": "slack", "chat_id": "T1/C1"})
        await scripted.run_judge(fresh, task, "precise")
        kernel = only(serve.Kernel(None, {State.CLARIFY: turn}, None, fresh), task)
        async with await db.connect(fresh) as conn:
            await ledger.append(conn, task, "message.steered", {"message_id": "1", "text": "valor, a call?"})
        await ticks(kernel, fresh, 1)
        after_report = session.chat_waiting(await rows(fresh, task))
        await ticks(kernel, fresh, 3)
        return after_report, len(calls), session.chat_waiting(await rows(fresh, task))

    after_report, stepped, still = run(go())
    assert after_report and stepped == 2 and not still


@pytest.fixture
def long_backoff(monkeypatch):
    """A failed step's backoff, and its cap, a day: the wall clock the kernel
    reads (`router.retry_due`) never makes a retry due within a test, however
    long its Mac stalls (verify at 019b2d48c35a: a 703 s suite ran past the
    60 s backoff, and the retry it made due was a second call)."""
    monkeypatch.setattr(router, "STEP_BACKOFF_S", 86400.0)
    monkeypatch.setattr(router, "STEP_BACKOFF_MAX_S", 86400.0)


def test_a_chat_session_whose_turn_fails_waits_for_its_backoff(fresh, op, long_backoff):
    """A chat's message its turns have not taken does not step it again
    past a failed step's backoff: an outage does not end the session."""
    calls = []

    async def failing(ctx):
        calls.append(ctx.task_id)
        return {"status": "failed"}

    async def go():
        task = await new_task(fresh, chat={"channel": "slack", "chat_id": "T1/C1"})
        await scripted.run_judge(fresh, task, "precise")
        kernel = only(serve.Kernel(None, {State.CLARIFY: failing}, None, fresh), task)
        async with await db.connect(fresh) as conn:
            await ledger.append(
                conn, task, "message.steered", {"message_id": "1", "text": "valor, a question?"}
            )
        await ticks(kernel, fresh, 6)
        return await rows(fresh, task)

    written = run(go())
    assert len(calls) == 1 and len(typed(written, "step.failed")) == 1
    assert not typed(written, "task.ended")


def read_fails_once_after(monkeypatch) -> list:
    """`tasks.brief` raising once, on its first call after the runner armed
    it (`armed.append`): the kernel's read after the step, `_step`'s tail,
    not `_ready`'s or `router.step`'s before the runner."""
    armed, real = [], tasks.brief

    async def brief(conn, task_id):
        if armed == [True]:
            armed.append("raised")
            raise RuntimeError("the read after the step failed")
        return await real(conn, task_id)

    monkeypatch.setattr(tasks, "brief", brief)
    return armed


@pytest.mark.parametrize("pause", [0, 0.25])
def test_a_failed_chat_step_whose_read_after_fails_still_waits_for_its_backoff(
    fresh, op, monkeypatch, pause, long_backoff
):
    """Verify red at 1420a70cb under `-n auto`: one failed read after the
    step parked the task at the row before it, its own `step.failed`
    unparked it, and it was stepped again at once. With `pause` past
    `serve_tick_s` (the `op` fixture's 0.2 s), the park is cleared between
    ticks, as every minute in production."""
    calls, armed = [], read_fails_once_after(monkeypatch)

    async def failing(ctx):
        calls.append(ctx.task_id)
        armed[:] = armed or [True]
        return {"status": "failed"}

    async def go():
        task = await new_task(fresh, chat={"channel": "slack", "chat_id": "T1/C1"})
        await scripted.run_judge(fresh, task, "precise")
        kernel = only(serve.Kernel(None, {State.CLARIFY: failing}, None, fresh), task)
        async with await db.connect(fresh) as conn:
            await ledger.append(
                conn, task, "message.steered", {"message_id": "1", "text": "valor, a question?"}
            )
        for _ in range(6):
            await ticks(kernel, fresh, 1)
            await asyncio.sleep(pause)
        return await rows(fresh, task)

    written = run(go())
    assert armed == [True, "raised"]
    assert len(calls) == 1 and len(typed(written, "step.failed")) == 1
    assert not typed(written, "task.ended")


def test_a_moved_step_whose_read_after_fails_is_stepped_in_its_new_state(fresh, op, monkeypatch):
    armed, planned = read_fails_once_after(monkeypatch), []

    async def judged(ctx):
        out = await scripted.judge("precise")(ctx)
        armed[:] = armed or [True]
        return {**out, "status": "moved"}

    async def plan(ctx):
        planned.append(ctx.task_id)
        return {"status": "waiting"}

    async def go():
        task = await new_task(fresh)
        kernel = only(serve.Kernel(None, {State.JUDGE: judged, State.PLAN: plan}, None, fresh), task)
        await ticks(kernel, fresh, 3)

    run(go())
    assert armed == [True, "raised"] and len(planned) == 1


def test_a_chat_steps_own_report_before_a_failed_read_still_gets_a_turn(fresh, op, monkeypatch, long_backoff):
    """The report a chat's failed step wrote itself is not taken as seen when
    the read after the step fails: the next tick steps it for the report."""
    calls, armed = [], read_fails_once_after(monkeypatch)

    async def failing(ctx):
        calls.append(ctx.task_id)
        if len(calls) == 1:
            async with await db.connect(ctx.dsn) as conn:
                await ledger.append(conn, ctx.task_id, "child.reported", {"kind": "call", "about_key": "call:k:failed",
                                    "child_id": None, "text": "The call did not open"})  # fmt: skip
        armed[:] = armed or [True]
        return {"status": "failed"}

    async def go():
        task = await new_task(fresh, chat={"channel": "slack", "chat_id": "T1/C1"})
        await scripted.run_judge(fresh, task, "precise")
        kernel = only(serve.Kernel(None, {State.CLARIFY: failing}, None, fresh), task)
        async with await db.connect(fresh) as conn:
            await ledger.append(conn, task, "message.steered", {"message_id": "1", "text": "valor, a call?"})
        await ticks(kernel, fresh, 4)

    run(go())
    assert armed == [True, "raised"] and len(calls) == 2


def test_ready_work_runs_foreground_first_then_in_start_order_moved_by_placements(fresh, op, monkeypatch):
    calls = []

    async def counting(ctx):
        calls.append(ctx.task_id)
        return {"status": "waiting"}  # neither moved nor idle: stepped again only on a new row

    async def go():
        a = await new_task(fresh, routine="r", origin_url="/repos/alpha.git")
        b = await new_task(fresh, routine="r", origin_url="/repos/beta.git")
        c = await new_task(fresh, routine="r", origin_url="/repos/alpha.git")
        tom = await new_task(fresh)
        for t in (a, b, c, tom):
            await scripted.run_judge(fresh, t, "precise")
        async with await db.connect(fresh) as conn:
            await session.shape(conn, a, after=c, by="valor")
        monkeypatch.setattr(serve, "settings", dataclasses.replace(serve.settings, max_turns=1))
        kernel = only(serve.Kernel(None, {State.PLAN: counting}, None, fresh), a, b, c, tom)
        await ticks(kernel, fresh, 4)
        ran = list(calls)
        # A label or a placement moves no task: nothing steps again.
        async with await db.connect(fresh) as conn:
            await session.shape(conn, b, confirm=True, before=a, by="valor")
        await ticks(kernel, fresh, 2)
        return ran, len(calls), (a, b, c, tom)

    ran, after, (a, b, c, tom) = run(go())
    assert ran == [tom, b, c, a] and after == 4


async def _starved(fresh, monkeypatch, *, aged: bool, **routine_kw):
    """With one slot and two foreground tasks that each write a row every
    step (so one is always ready), the order four steps go in, as
    ("f1"|"f2"|"r") labels. With `aged`, every row is past `BACKGROUND_WAIT`."""
    calls = []

    async def stepping(ctx):
        calls.append(ctx.task_id)
        async with await db.connect(ctx.dsn) as conn:
            await ledger.append(conn, ctx.task_id, "test.moved", {})  # the step's own rows
        return {"status": "moved"}

    f1, f2 = await new_task(fresh), await new_task(fresh)
    r = await new_task(fresh, **routine_kw)
    for t in (r, f1, f2):  # the routine task ready first, as the 01:34 fixes were
        await scripted.run_judge(fresh, t, "precise")
    if aged:  # its rows past the wait, as the ledger's `at` cannot be set back
        monkeypatch.setattr(serve, "BACKGROUND_WAIT", timedelta(0))
    monkeypatch.setattr(serve, "settings", dataclasses.replace(serve.settings, max_turns=1))
    kernel = only(serve.Kernel(None, {State.PLAN: stepping}, None, fresh), f1, f2, r)
    await ticks(kernel, fresh, 4)
    names = {f1: "f1", f2: "f2", r: "r"}
    return [names[c] for c in calls]


async def _fix_marked(fresh, now: bool) -> str:
    """A routine's fix task as `findings.start_fix` starts it, under a routine objective."""
    objective = await new_task(fresh, routine="security")
    async with await db.connect(fresh) as conn:
        finding = {"keys": ["security:acme/app:secret:x"], "source": "security"} | (
            {"now": True} if now else {}
        )
        return await tasks.start(
            conn, tasks.Brief(instruction="fix", parent_id=objective, routine="security", max_effect_class="act"),
            marker={"sdlc": 1, "finding": finding},
        )  # fmt: skip


def test_an_act_at_once_routine_fix_gets_the_next_slot_while_foreground_keeps_stepping(
    fresh, op, monkeypatch
):
    """Cowboy, 2026-12-31: three `now` fixes from the security review had no
    step for 11.5 hours while foreground steps kept the slots full."""

    async def go():
        objective = await new_task(fresh, routine="security")
        async with await db.connect(fresh) as conn:
            parent = await tasks.start(  # the `now` mark on an ancestor counts too
                conn, tasks.Brief(instruction="fix", parent_id=objective, routine="security"),
                marker={"sdlc": 1, "finding": {"keys": ["k"], "source": "security", "now": True}},
            )  # fmt: skip
            urgent = await tasks.urgent(conn, parent), await tasks.background(conn, parent)
        return urgent, await _starved(fresh, monkeypatch, aged=False, parent_id=parent, routine="security")

    (urgent, background), order = run(go())
    # Still background work for the catch table (`routines.catches`); foreground only to the scheduler.
    assert urgent and background
    assert order[0] == "r"


def test_a_routine_step_waits_behind_foreground_until_an_hour_after_its_last_row(fresh, op, monkeypatch):
    fresh_order = run(_starved(fresh, monkeypatch, aged=False, routine="security"))
    assert "r" not in fresh_order  # under the hour, foreground first, as before
    aged_order = run(_starved(fresh, monkeypatch, aged=True, routine="security"))
    # Past the hour, it takes its place in ready order: ready before both, served first,
    # then behind the foreground steps ready before its next one.
    assert aged_order[:3] == ["r", "f1", "f2"]


def test_only_a_now_marked_finding_makes_a_routine_task_urgent(fresh):
    async def go():
        week, now = await _fix_marked(fresh, False), await _fix_marked(fresh, True)
        async with await db.connect(fresh) as conn:
            return [await tasks.urgent(conn, t) for t in (week, now, await new_task(fresh))]

    assert run(go()) == [False, True, False]


def test_a_placement_after_a_failed_step_keeps_the_failure_and_its_backoff():
    at = datetime.now(UTC)
    rows_ = [
        {"id": 1, "type": "task.started", "payload": {"sdlc": 1}, "at": at},
        {"id": 2, "type": "step.failed", "payload": {"reason": "x"}, "at": at},
        {"id": 3, "type": "task.placed", "payload": {"anchor": "t", "where": "before"}, "at": at},
    ]
    assert not router.retry_due(rows_, now=at) and router.retry_due(rows_, now=at + timedelta(days=1))
    assert tasks.failed_step(rows_) is not None


def test_a_finished_tasks_workspace_is_removed_a_day_after_it_finished(dsn, tmp_path):
    from core import workspace

    async def go():
        async with await db.connect(dsn) as conn:
            (tmp_path / "w" / "kernel.git").mkdir(parents=True)
            task = await tasks.start(
                conn, tasks.Brief(instruction="x", mirror=str(tmp_path / "w" / "kernel.git"))
            )
            running = await workspace.reclaim(conn, task, by="t", via="t")
            await tasks.stop(conn, task, reason="done")
            day = datetime.now(UTC) - timedelta(seconds=serve.RECLAIM_AFTER_S)
            fresh = await workspace.reclaim(conn, task, by="t", via="t", before=day)
            return (
                running,
                fresh,
                await workspace.reclaim(conn, task, by="t", via="t", before=day + timedelta(days=2)),
            )

    assert run(go()) == (None, None, "finished") and not (tmp_path / "w").exists()


def test_a_routine_run_or_older_node_is_never_reclaimed_for_idleness(dsn, tmp_path):
    """Only the kernel's own steps make a reclaimed task again (`serve._wanted`);
    a routine's run is a node its runner steps, which would find no workspace."""

    async def go():
        async with await db.connect(dsn) as conn:
            (tmp_path / "w" / "kernel.git").mkdir(parents=True)
            task = await tasks.start(
                conn,
                tasks.Brief(instruction="x", mirror=str(tmp_path / "w" / "kernel.git")),
                marker={"objective": "verify"},  # a routine's run, as `routines.open_node` reads it
            )
            later = datetime.now(UTC) + timedelta(days=30)
            rows = await ledger.read(conn, task)
            return await serve.idle(conn, rows, later, tmp_path / "w")

    assert run(go()) is False


def test_the_kernel_reclaims_a_workspace_recorded_in_the_task_document(dsn, tmp_path, monkeypatch):
    """`core start --project` and a routine run record the workspace in the
    task's document, with no `workspace.provisioned` row; the Delta kept
    eight such finished workspaces from 2026-10-16 on."""
    monkeypatch.setattr(serve, "RECLAIM_AFTER_S", 0.0)

    async def go():
        async with await db.connect(dsn) as conn:
            (tmp_path / "w" / "kernel.git").mkdir(parents=True)
            task = await tasks.start(
                conn, tasks.Brief(instruction="x", mirror=str(tmp_path / "w" / "kernel.git"))
            )
            await tasks.stop(conn, task, reason="done")
            await serve.Kernel(None, {}, None, dsn).reclaim(conn)

    run(go())
    assert not (tmp_path / "w").exists()


def test_the_kernel_and_routine_jobs_find_uv_after_the_system_directories(monkeypatch, tmp_path):
    """A routine runs the project's setup (`uv sync --frozen`) as the kernel
    does, so its launchd job gets the kernel's PATH, `uv`'s directory on it."""
    import plistlib

    from core import routines
    from core.settings import settings

    monkeypatch.setattr(
        routines, "settings", dataclasses.replace(settings, uv=str(tmp_path / "uvbin" / "uv"))
    )
    r = routines.load("verify", Path(__file__).resolve().parent.parent / "routines")
    paths = [plistlib.loads(p)["EnvironmentVariables"]["PATH"] for p in (routines.plist(r), serve.plist())]
    assert paths[0] == paths[1]
    path = paths[0].split(":")
    assert path[:4] == ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    assert str(tmp_path / "uvbin") in path and settings.pg_bin in path
    assert os.path.dirname(settings.git_bin) in path and os.path.dirname(settings.claude) in path


def test_a_log_line_a_full_disk_refuses_is_dropped_and_a_failed_job_still_parks_its_task(fresh, monkeypatch):
    """2026-12-09: the Pirate's disk filled, `_log`'s print raised ENOSPC
    inside `_start`'s `finished`, and the task was neither parked nor the
    loop woken."""

    class Full:
        def write(self, text):
            raise OSError(28, "No space left on device")

        def flush(self):
            raise OSError(28, "No space left on device")

    monkeypatch.setattr(serve.sys, "stderr", Full())
    serve._log("a line with nowhere to go")
    kernel = serve.Kernel(None, {}, None, fresh)

    async def go():
        async def failing():
            raise RuntimeError("the step failed")

        kernel._start("t-full", failing(), 7)
        await asyncio.wait_for(kernel.wake.wait(), 5)
        assert kernel.parked["t-full"] == 7 and "t-full" not in kernel.jobs

    run(go())
