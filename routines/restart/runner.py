"""The `restart` routine: this Mac's weekly restart, as `core/restart.py`
says. Deterministic: no turn decides anything. The password goes only to
the restarting command's stdin, never to an argv, an environment, a row or
a log."""

import asyncio
import subprocess
import time
from collections.abc import Awaitable, Callable
from datetime import timedelta

from core import call, credentials, ledger, notices, restart
from core.routines import Context, Ran
from core.settings import settings

Shell = Callable[[list[str], bytes | None], Awaitable[tuple[int, str]]]
BREW_NIGHTLY = "brew-nightly-update.sh"  # the vault's nightly Homebrew run (docs/machine.md)


async def _shell(argv: list[str], stdin: bytes | None = None) -> tuple[int, str]:
    def run() -> tuple[int, str]:
        done = subprocess.run(argv, input=stdin, capture_output=True, check=False)
        return done.returncode, (done.stdout + done.stderr).decode(errors="replace")

    return await asyncio.to_thread(run)


def _secret(ref: str) -> str | None:
    return credentials.op_read(ref, settings.vault_env)


async def _drained(conn, request_id: str) -> bool:
    row = await (
        await conn.execute(
            "SELECT 1 FROM events WHERE task_id = %s AND type = 'restart.drained' AND payload->>'request_id' = %s",
            (restart.STREAM, request_id),
        )
    ).fetchone()
    return row is not None


def runner(
    *,
    shell: Shell = _shell,
    secret: Callable[[str], str | None] = _secret,
    wait: timedelta = restart.WAIT,
    poll_s: float = 10.0,
):
    """The `restart` runner; tests give their own shell, secret and wait."""

    async def failed(ctx: Context, request_id: str | None, why: str) -> Ran:
        if request_id is not None:
            await restart.end(ctx.conn, request_id, "failed", reason=why)
        await notices.request(
            ctx.conn, restart.STREAM, kind="rollout", about_key=f"restart:{settings.machine}:{ctx.now:%Y-%m-%d}",
            text=f"{settings.machine} did not restart tonight: {why}. It kept running and holds no work; "
            "it tries again on its night next week.",
        )  # fmt: skip
        return Ran(None, "failed", why)

    async def run(ctx: Context) -> Ran:
        here = ctx.now.astimezone()
        if settings.restart not in ("on", "now"):
            return Ran(None, "nothing_due", "switched off on this Mac")
        if settings.restart == "on" and restart.night(settings.machine) != here.weekday():
            return Ran(None, "nothing_due", "not this Mac's night")
        if await call.in_progress(ctx.conn):
            return Ran(None, "finished", "skipped: a call is live")
        version = (await shell(["/usr/bin/sw_vers", "-productVersion"], None))[1].strip()
        update = restart.pending((await shell([restart.SOFTWAREUPDATE, "-l"], None))[1], version)
        if update:
            status, out = await shell([*restart.SUDO, restart.SOFTWAREUPDATE, "--download", *update], None)
            if status != 0:
                return await failed(
                    ctx, None, f"downloading {', '.join(update)} failed: {out.strip()[-200:]}"
                )
        request_id = await restart.request(ctx.conn, update)
        deadline = time.monotonic() + wait.total_seconds()
        while time.monotonic() < deadline:
            brew = (await shell(["/usr/bin/pgrep", "-f", BREW_NIGHTLY], None))[0] == 0
            if not brew and await _drained(ctx.conn, request_id):
                break
            await asyncio.sleep(poll_s)
        if await call.in_progress(ctx.conn):
            await restart.end(ctx.conn, request_id, "skipped", reason="a call began")
            return Ran(None, "finished", "skipped: a call began while work ended")
        who = restart.user()
        password = secret(restart.PASSWORD_REF.format(machine=settings.machine))
        if not password:
            return await failed(ctx, request_id, f"its login password is not in 1Password as "
                                f"{restart.PASSWORD_REF.format(machine=settings.machine)}")  # fmt: skip
        argv = restart.restart_argv(update, who)
        await ledger.append(
            ctx.conn, restart.STREAM, "restart.restarting", {"request_id": request_id, "argv": argv}
        )
        status, out = await shell(argv, restart.stdin(update, who, password))
        if status != 0:
            why = f"{' '.join(argv[2:4])} exited {status}: {out.strip()[-200:]}"
            if "password is required" in out:
                why += f". At the Mac, `sudo visudo -f /etc/sudoers.d/valor-restart` needs: {restart.SUDOERS.format(user=who)}"
            return await failed(ctx, request_id, why)
        return Ran(None, "finished", f"restarting{' to install ' + ', '.join(update) if update else ''}")

    return run
