"""Another Mac, over ssh: the one route between Valor's Macs (Tailscale,
docs/machine.md). The `watch` routine reads a peer's health with it, a
chat session hands a message to a chat another Mac owns
(`tools/chat_tasks.py`, `TaskSteer`) and a Mac hands a project's open
loops to its chat wherever it is served (`core/memory.py`, `loops`), both
by `hand_in`, and the dashboard's Delegation page
reads each peer's delegation metadata (`core/delegation.py`). It opens no access: the Macs' own ssh
keys decide which pairs connect.
"""

import asyncio
import json
from typing import Any

from core.settings import settings

SSH = ("/usr/bin/ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10")
# A `python -m core` command on the Mac reached, in its checkout.
KERNEL = "cd ~/src/ai && .venv/bin/python -m core"
# ssh's own exit status for a connection it could not make.
NO_ROUTE = 255


def host(machine: str) -> str:
    """The ssh host of a Mac by its name (`settings.machine`, a spec's
    `machine`): its Tailscale name, `Valor the Alpha` -> `valor-the-alpha`,
    as `VALOR_WATCH` names the Macs."""
    return "-".join(machine.lower().split())


async def ssh(host: str, command: str, stdin: bytes | None = None, timeout: float = 300) -> tuple[int, str]:
    """Run `command` on `host`, with `stdin` when given: its exit status and
    output; `NO_ROUTE` with ssh's own message when it could not connect, or
    when it did not return in `timeout` seconds (then ssh is killed and reaped)."""
    proc = await asyncio.create_subprocess_exec(
        *SSH, host, command,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )  # fmt: skip
    try:
        out, _ = await asyncio.wait_for(proc.communicate(stdin), timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return NO_ROUTE, f"ssh did not return in {timeout:g} s"
    return proc.returncode or 0, out.decode(errors="replace")


class Unreached(RuntimeError):
    """ssh could not connect to the other Mac."""


async def kernel(machine: str, verb: str, given: dict[str, Any]) -> dict[str, Any]:
    """`python -m core <verb>` on Mac `machine`, `given` as JSON on stdin:
    the last JSON line it printed. `Unreached` when ssh could not connect;
    else a RuntimeError with its own error (a Mac whose update has not
    reached the command names it)."""
    status, out = await ssh(host(machine), f"{KERNEL} {verb}", json.dumps(given).encode())
    if status == NO_ROUTE:
        raise Unreached(f"no route from {settings.machine} to {machine}: {out.strip()}")
    lines = [line for line in out.splitlines() if line.startswith("{")]
    if status != 0 or not lines:
        raise RuntimeError(f"{machine} did not do `{verb}`: {out.strip()[-300:]}")
    return json.loads(lines[-1])


async def hand_in(conn, machine: str, inbound: dict[str, Any]) -> str:
    """Record `inbound` (an `intake.Inbound`'s fields, a hand-on) in the
    ledger of Mac `machine`, whose kernel binds it: here on `conn`, else
    its `core receive`. Its received id."""
    from core import intake

    if machine == settings.machine:
        return (await intake.receive(conn, intake.Inbound(**inbound))).received_id
    return (await kernel(machine, "receive", inbound))["received_id"]
