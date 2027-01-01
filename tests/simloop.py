"""An event loop on a simulated clock, for tests that drive `core/call.py`.

`SimLoop.time()` moves only when the loop has nothing to run and nothing
outstanding, and then by the wait to its next timer, waited for real but
counted as asked, never as long as a loaded machine took to wake. Outstanding is what
will wake the loop from outside: an fd it waits on (a query in flight, a
pipe, a socket), an executor job, a subprocess not yet exited, the default
executor's shutdown. While any is outstanding the loop blocks on real I/O
and its clock stands still, so however slow the machine, a timer never
fires before work that was due first: a person's audio played by a test is
never late past the call's pause (task ae60af4f's merge runs, 2027-01-01,
where the real clock let a loaded suite's call speak early).

Quiet, never outstanding: the loop's own self-pipe, a listening server, and
the connections named to `listening` (a `db.listen` connection waits for
notifications for the whole call). A real wait of `STALL_S` with nothing
arriving raises, naming the fds, so a hang fails instead of freezing."""

import asyncio
import selectors
import time
from asyncio.selector_events import BaseSelectorEventLoop


class _Selector:
    def __init__(self, loop, real: selectors.BaseSelector):
        self.loop, self.real = loop, real

    def __getattr__(self, name):
        return getattr(self.real, name)

    def select(self, timeout=None):
        events = self.real.select(0)
        if events or timeout == 0:
            return events
        loop = self.loop
        if loop.stalled:  # a real loop, once one hang has been raised
            return self.real.select(timeout)
        if timeout is not None and not loop.outstanding():
            # Waited for real, as a plain loop waits, so a test's pace and CPU are what they were (a
            # suite of calls run flat out starved the real-Chrome tests beside them, the merge checks,
            # 2027-01-02); the clock moves by the wait asked, never by how late the machine woke.
            began = time.monotonic()
            events = self.real.select(timeout)
            loop.now += min(timeout, time.monotonic() - began) if events else timeout
            return events
        events = self.real.select(loop.STALL_S)
        if not events:
            loop.stalled = True
            raise TimeoutError(
                f"the simulated loop waited {loop.STALL_S} s of real time on {loop.outstanding()}"
            )
        return events


class SimLoop(asyncio.SelectorEventLoop):
    STALL_S = 60.0

    def __init__(self):
        super().__init__()
        self.now = time.monotonic()
        self.stalled = False
        self.jobs: set[asyncio.Future] = set()
        self.procs: list = []
        self.quiet: list = []  # connections waiting on notifications
        self.shutting = False
        self._selector = _Selector(self, self._selector)

    def time(self) -> float:
        return self.now

    def listening(self, conn) -> None:
        self.quiet.append(conn)

    def outstanding(self) -> list[str]:
        """What will wake the loop from outside, named; empty when nothing will."""
        quiet = {c.pgconn.socket for c in self.quiet if not c.closed}
        fds = []
        for key in self.real_map().values():
            reader, writer = key.data
            if writer is None:
                callback = getattr(reader._callback, "__func__", None)
                if key.fd in quiet or callback in (
                    BaseSelectorEventLoop._read_from_self,
                    BaseSelectorEventLoop._accept_connection,
                ):
                    continue
            fds.append(f"fd {key.fd}")
        return [
            *fds,
            *(["an executor job"] if self.jobs else []),
            *[f"pid {p.get_pid()}" for p in self.procs if p.get_returncode() is None],
            *(["the executor's shutdown"] if self.shutting else []),
        ]

    def real_map(self):
        return self._selector.real.get_map()

    def run_in_executor(self, executor, func, *args):
        job = super().run_in_executor(executor, func, *args)
        self.jobs.add(job)
        job.add_done_callback(self.jobs.discard)
        return job

    async def _make_subprocess_transport(self, *args, **kwargs):
        transport = await super()._make_subprocess_transport(*args, **kwargs)
        self.procs.append(transport)
        return transport

    async def shutdown_default_executor(self, timeout=None):
        self.shutting = True
        try:
            await super().shutdown_default_executor(timeout)
        finally:
            self.shutting = False


def run(coro):
    """`asyncio.run` on a `SimLoop`."""
    return asyncio.run(coro, loop_factory=SimLoop)
