"""`tests/simloop.py`: the call tests' clock moves only when the loop is idle
with nothing outstanding, so load never moves it and a hang fails."""

import asyncio
import socket
import sys
import threading
import time

import pytest

from core import db
from tests.simloop import SimLoop, run

pytestmark = pytest.mark.spend(usd=0)


def test_a_wait_moves_the_clock_by_what_was_asked_however_late_the_wake():
    async def go():
        loop = asyncio.get_running_loop()
        start, began = loop.time(), time.monotonic()
        await asyncio.sleep(0.2)
        return loop.time() - start, time.monotonic() - began

    moved, took = run(go())
    assert moved == pytest.approx(0.2, abs=1e-6) and took >= 0.2


def test_a_blocked_loop_moves_no_simulated_time():
    async def go():
        loop = asyncio.get_running_loop()
        start = loop.time()
        time.sleep(0.3)  # noqa: ASYNC251  the machine too loaded to run the loop
        return loop.time() - start

    assert run(go()) == 0


def test_work_due_first_is_done_first_however_slow_the_machine():
    """The race the call tests lost: a person's audio due at 0.2 s, its delivery slow under load (here a
    reply that really takes 0.3 s), and the call's pause at 0.3 s. On the real clock the pause came
    first; on this one the audio is in before the pause is looked at."""
    order = []

    async def person(loop, a):
        await asyncio.sleep(0.2)
        await loop.sock_recv(a, 1)
        order.append("heard")

    async def pause():
        await asyncio.sleep(0.3)
        order.append("pause")

    async def go():
        loop = asyncio.get_running_loop()
        a, b = socket.socketpair()
        a.setblocking(False)
        threading.Timer(0.3, b.send, [b"x"]).start()
        await asyncio.gather(person(loop, a), pause())
        a.close(), b.close()

    run(go())
    assert order == ["heard", "pause"]


def test_a_timer_due_during_a_pending_read_waits_for_the_read():
    """A query in flight (here a socket a thread answers 0.2 s of real time on) holds the clock."""

    async def go():
        loop = asyncio.get_running_loop()
        a, b = socket.socketpair()
        a.setblocking(False)
        threading.Timer(0.2, b.send, [b"y"]).start()
        start = loop.time()
        got = asyncio.create_task(loop.sock_recv(a, 1))
        timer = asyncio.create_task(asyncio.sleep(0.01))
        done, _ = await asyncio.wait([got, timer], return_when=asyncio.FIRST_COMPLETED)
        await asyncio.gather(got, timer)
        a.close(), b.close()
        return got in done, loop.time() - start

    read_first, took = run(go())
    assert read_first and took == pytest.approx(0.01)


def test_a_subprocess_is_waited_for_however_long_it_really_takes():
    async def go():
        proc = await asyncio.create_subprocess_exec(sys.executable, "-c", "import time; time.sleep(0.5)")
        return await asyncio.wait_for(proc.wait(), 0.1)

    assert run(go()) == 0


def test_a_thread_is_waited_for_however_long_it_really_takes():
    async def go():
        return await asyncio.wait_for(asyncio.to_thread(time.sleep, 0.3), 0.1)

    run(go())


def test_an_open_listening_connection_does_not_stop_the_clock(dsn):
    async def go():
        loop = asyncio.get_running_loop()
        conn = await db.listen(dsn, ["simloop_test"])
        loop.listening(conn)
        try:
            waiting = asyncio.create_task(anext(conn.notifies()))
            await asyncio.sleep(0)
            start = loop.time()
            await asyncio.sleep(0.3)
            waiting.cancel()
            return loop.time() - start
        finally:
            await conn.close()

    assert run(go()) == pytest.approx(0.3, abs=1e-6)


@pytest.mark.parametrize("hang", ["read", "subprocess"])
def test_what_never_answers_fails_within_the_bound(hang):
    loop = SimLoop()
    loop.STALL_S = 0.3

    async def go():
        if hang == "read":
            a, _b = socket.socketpair()  # `_b` kept open: nothing is ever sent on it
            a.setblocking(False)
            await asyncio.get_running_loop().sock_recv(a, 1)
        else:
            proc = await asyncio.create_subprocess_exec("sleep", "30")
            try:
                await asyncio.wait_for(proc.wait(), 10)
            finally:
                proc.kill()

    began = time.monotonic()
    with (
        pytest.raises(TimeoutError, match="waited 0.3 s of real time on"),
        asyncio.Runner(loop_factory=lambda: loop) as r,
    ):
        r.run(go())
    assert time.monotonic() - began < 10
