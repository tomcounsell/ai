"""A bridge's one long-lived child: JSON-RPC 2.0, one object a line, over
its stdin and stdout. The iMessage bridge runs `imsg rpc` (openclaw/imsg,
docs/rpc.md); the WhatsApp bridge runs `bridges/whatsapp/child/wa.mjs`.

`call` sends a request and returns its result, or raises `RpcError` with
the server's code and data. Every notification (`message`,
`watch.overflow`) goes to `notes`, in order. When the child's stdout ends,
each call waiting is failed with `Gone` and `notes` gets `None`, so the
bridge stops and launchd starts it again.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
from typing import Any

# A line from the child may carry a whole message with its text; asyncio's
# default line limit is 64 KiB.
LINE_LIMIT = 16 << 20


class RpcError(RuntimeError):
    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(f"{message} ({code})")
        self.code, self.data = code, data


class Gone(RuntimeError):
    """The child exited, so a call's answer will never come."""


class Child:
    def __init__(self, argv: list[str]):
        self.argv = argv
        self.proc: asyncio.subprocess.Process | None = None
        self.notes: asyncio.Queue[dict | None] = asyncio.Queue()
        self._waiting: dict[int, asyncio.Future] = {}
        self._ids = itertools.count(1)
        self._reader: asyncio.Task | None = None

    async def start(self) -> None:
        self.proc = await asyncio.create_subprocess_exec(
            *self.argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            limit=LINE_LIMIT,
        )
        self._reader = asyncio.create_task(self._read())

    def alive(self) -> bool:
        return self.proc is not None and self.proc.returncode is None and not self._reader.done()

    async def call(self, method: str, params: dict[str, Any]) -> Any:
        if not self.alive():
            raise Gone("the child is not running")
        n = next(self._ids)
        answer = asyncio.get_running_loop().create_future()
        self._waiting[n] = answer
        try:
            line = json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params}) + "\n"
            self.proc.stdin.write(line.encode())
            await self.proc.stdin.drain()
            return await answer
        finally:
            # A call cancelled before its answer: the answer, when it comes,
            # finds no one waiting and is dropped.
            self._waiting.pop(n, None)

    async def _read(self) -> None:
        try:
            while line := await self.proc.stdout.readline():
                msg = json.loads(line)
                answer = self._waiting.pop(msg.get("id"), None) if "id" in msg else None
                if answer is not None:
                    if "error" in msg:
                        e = msg["error"]
                        answer.set_exception(RpcError(e.get("code", 0), e.get("message", ""), e.get("data")))
                    else:
                        answer.set_result(msg.get("result"))
                elif "method" in msg:
                    await self.notes.put({"method": msg["method"], **(msg.get("params") or {})})
        finally:
            for answer in self._waiting.values():
                if not answer.done():
                    answer.set_exception(Gone("the child exited before it answered"))
            self._waiting.clear()
            await self.notes.put(None)

    async def close(self) -> None:
        if self.proc is None:
            return
        if self.proc.returncode is None:
            self.proc.stdin.close()
            try:
                await asyncio.wait_for(self.proc.wait(), 10)
            except TimeoutError:
                self.proc.kill()
                await self.proc.wait()
        if self._reader is not None:
            self._reader.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reader
