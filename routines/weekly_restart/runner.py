"""The `restart` routine: the weekly restart in Tom's accepted slot, as
`core/restart.py` says. Deterministic: no turn decides anything. The
password goes only to the restarting command's stdin, never to an argv, an
environment, a row or a log."""

import asyncio
import json
import shlex
import subprocess
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from core import call, credentials, ledger, notices, restart
from core.remote import KERNEL, host, ssh
from core.routines import Context, Ran
from core.settings import settings

Shell = Callable[[list[str], bytes | None], Awaitable[tuple[int, str]]]
Remote = Callable[[str, str], Awaitable[tuple[int, str]]]
Calendar = Callable[[datetime], Awaitable[list[dict[str, Any]]]]


async def _shell(argv: list[str], stdin: bytes | None = None) -> tuple[int, str]:
    def run() -> tuple[int, str]:
        done = subprocess.run(argv, input=stdin, capture_output=True, check=False)
        return done.returncode, (done.stdout + done.stderr).decode(errors="replace")

    return await asyncio.to_thread(run)


def _secret(ref: str) -> str | None:
    return credentials.op_read(ref, settings.vault_env)


async def _calendar(now: datetime) -> list[dict[str, Any]]:
    """The occurrences of `restart.EVENT` whose slot holds `now`, or ended
    within `restart.SETTLE` (Macs given a turn are still settled), read as
    Valor (the `invites` routine's `gws` call)."""
    from bridges.meet.google import Account
    from routines.invites.runner import _gws

    params = {"calendarId": "primary", "eventId": restart.EVENT, "timeMin": (now - restart.SETTLE).isoformat(),
              "timeMax": (now + timedelta(seconds=1)).isoformat()}  # fmt: skip
    return (await _gws(settings.gws, Account.own(), "instances", params)).get("items") or []


async def _health(remote: Remote, name: str) -> dict[str, Any] | None:
    status, out = await remote(host(name), f"{KERNEL} health")
    lines = [line for line in out.splitlines() if line.startswith("{")]
    if status != 0 or not lines:
        return None
    try:
        return json.loads(lines[-1])
    except ValueError:
        return None


def _go(until: datetime, update: bool) -> str:
    """The ssh command that gives a Mac its turn: `restart.GO`, then its routine started."""
    body = shlex.quote(json.dumps({"until": until.isoformat(), "update": update}))
    return (f"mkdir -p ~/.config/valor && printf %s {body} > ~/.config/valor/restart-go && "
            f"launchctl kickstart gui/$(id -u)/{restart.LABEL}")  # fmt: skip


def runner(
    *,
    shell: Shell = _shell,
    secret: Callable[[str], str | None] = _secret,
    remote: Remote = ssh,
    calendar: Calendar = _calendar,
    wait: timedelta = restart.WAIT,
    poll_s: float = 10.0,
):
    """The `restart` runner; tests give their own shell, secret, ssh, calendar and wait."""

    async def ended(ctx: Context, request_id: str | None, outcome: str, why: str) -> Ran:
        # Reported by health's `restart.last`, which the Cowboy's watch reads for every Mac.
        await restart.end(ctx.conn, request_id, outcome, reason=why)
        return Ran(None, "failed" if outcome == "failed" else "finished", f"{outcome}: {why}")

    async def local(ctx: Context, may_update: bool) -> Ran:
        """This Mac's turn: steps 1-6 of `core/restart.py`."""
        if await call.in_progress(ctx.conn):
            return await ended(ctx, None, "skipped", "a call is live")
        who = restart.user()
        if (await shell([*restart.SUDO, "-l", *restart.FDESETUP], None))[0] != 0:
            return await ended(ctx, None, "not set up", "sudo asks for a password: at the Mac, `sudo visudo -f "
                               f"/etc/sudoers.d/valor-restart` needs: {restart.SUDOERS.format(user=who)}")  # fmt: skip
        ref = restart.PASSWORD_REF.format(machine=settings.machine)
        password = secret(ref)
        if not password:
            return await ended(ctx, None, "not set up", f"its login password is not in 1Password as {ref}")
        update: list[str] = []
        if may_update:
            version = (await shell(["/usr/bin/sw_vers", "-productVersion"], None))[1].strip()
            update = restart.pending((await shell([restart.SOFTWAREUPDATE, "-l"], None))[1], version)
        if update:
            status, out = await shell([*restart.SUDO, restart.SOFTWAREUPDATE, "--download", *update], None)
            if status != 0:
                return await ended(
                    ctx, None, "failed", f"downloading {', '.join(update)} failed: {out.strip()[-200:]}"
                )
        request_id = await restart.request(ctx.conn, update)
        deadline = time.monotonic() + wait.total_seconds()
        while time.monotonic() < deadline:
            if (await restart.open_request(ctx.conn, settle=False) or {}).get("drained"):
                break
            await asyncio.sleep(poll_s)
        if await call.in_progress(ctx.conn):
            return await ended(ctx, request_id, "skipped", "a call began while work ended")
        argv = restart.restart_argv(update, who)
        await ledger.append(
            ctx.conn, restart.STREAM, "restart.restarting", {"request_id": request_id, "argv": argv}
        )
        status, out = await shell(argv, restart.stdin(update, who, password))
        if status != 0:
            return await ended(
                ctx, request_id, "failed", f"{' '.join(argv[2:4])} exited {status}: {out.strip()[-200:]}"
            )
        return Ran(None, "finished", f"restarting{' to install ' + ', '.join(update) if update else ''}")

    async def sent(ctx: Context, occ: str) -> dict[str, dict[str, Any]]:
        """Each Mac's latest `restart.sent`, `.back` and `.not_back` in this occurrence."""
        found: dict[str, dict[str, Any]] = {}
        for row in await ledger.read(ctx.conn, ctx.objective):
            if (
                row["type"] in ("restart.sent", "restart.back", "restart.not_back", "restart.unreachable")
                and row["payload"]["occurrence"] == occ
            ):
                found.setdefault(row["payload"]["host"], {})[row["type"]] = row["payload"]
        return found

    async def orchestrate(ctx: Context) -> Ran:
        """The Cowboy's walk of `ORDER` in an accepted slot (`core/restart.py`)."""
        occ = restart.occurrence(await calendar(ctx.now), ctx.now, settings.operator_email)
        if occ is None:
            return Ran(None, "nothing_due", "no restart slot now")
        if occ["answer"] != "accepted":
            return Ran(None, "nothing_due", f"Tom has not accepted this week's slot ({occ['answer']})")
        done = await sent(ctx, occ["id"])
        states: dict[str, str] = {}
        for name in restart.ORDER:
            mine = done.get(name, {})
            if name == settings.machine:
                h: dict[str, Any] | None = {"restart": restart.state(None, await restart.last(ctx.conn))}
            else:
                h = await _health(remote, name)
            r = (h or {}).get("restart") or {}
            go = mine.get("restart.sent")
            since = datetime.fromisoformat(go["at"]) if go else ctx.now
            if go is None and h is None:
                states[name] = "unreachable"  # never given its turn: reported once, the next goes on
                if "restart.unreachable" not in mine:
                    await ledger.append(ctx.conn, ctx.objective, "restart.unreachable",
                                        {"occurrence": occ["id"], "at": ctx.now.isoformat(), "host": name})  # fmt: skip
                    await notices.request(
                        ctx.conn, restart.STREAM, kind="rollout", about_key=f"unreachable:{occ['id']}:{name}",
                        text=f"I could not reach {name} for its weekly restart, so it was not restarted. "
                        "The others go on; it is tried again while the slot lasts.",
                    )  # fmt: skip
            elif r.get("booted") and datetime.fromisoformat(r["booted"]) >= occ["start"]:
                states[name] = "back"
                if "restart.back" not in mine:
                    await ledger.append(ctx.conn, ctx.objective, "restart.back",
                                        {"occurrence": occ["id"], "at": ctx.now.isoformat(), "host": name, "needs": h.get("needs") or []})  # fmt: skip
            elif go is None:
                states[name] = "due"
            else:
                last = (r.get("last") or {}) if h is not None else {}
                ended_turn = bool(last) and datetime.fromisoformat(last["at"]) >= since
                late = restart.NOT_BACK_UPDATE if go["update"] else restart.NOT_BACK
                if ended_turn:
                    retry = (
                        last["outcome"] == "not set up"
                        and ctx.now - datetime.fromisoformat(last["at"]) >= restart.RETRY
                    )
                    states[name] = "due" if retry else last["outcome"]
                elif ctx.now - since < late:
                    states[name] = "restarting"  # given its turn, not yet back or ended it
                else:  # unreachable, or reachable and neither restarted nor ended its turn
                    states[name] = "not back"
                    if "restart.not_back" not in mine:
                        await ledger.append(
                            ctx.conn,
                            ctx.objective,
                            "restart.not_back",
                            {"occurrence": occ["id"], "at": ctx.now.isoformat(), "host": name},
                        )
                        await notices.request(
                            ctx.conn, restart.STREAM, kind="rollout", about_key=f"not-back:{occ['id']}:{name}",
                            text=f"{name} has not come back from its restart, given its turn at "
                            f"{since.astimezone():%H:%M}: someone at it checks it (it may be at its password "
                            "screen). The others go on.",
                        )  # fmt: skip
        said = "; ".join(f"{n}: {s}" for n, s in states.items())
        if ctx.now >= occ["end"]:
            return Ran(None, "finished", f"{said}; the slot has ended")  # settled, no new turn
        if "restarting" in states.values():
            return Ran(None, "finished", said)  # one Mac at a time
        name = next((n for n in restart.ORDER if states[n] == "due"), None)
        if name is None:
            return Ran(None, "finished", said)
        left = occ["end"] - ctx.now
        if left < (restart.LAST_FIT if name == restart.ORDER[-1] else restart.MAC_FIT):
            return Ran(None, "finished", f"{said}; {name} waits for the next accepted week")
        update = left >= restart.UPDATE_FIT
        turn = {"occurrence": occ["id"], "at": ctx.now.isoformat(), "host": name, "update": update}
        if name == settings.machine:
            await ledger.append(ctx.conn, ctx.objective, "restart.sent", turn)
            return await local(ctx, update)
        status, out = await remote(host(name), _go(occ["end"], update))
        if status != 0:  # not given its turn: unreachable at the next firing, reported there
            return Ran(None, "finished", f"{said}; {name} could not be given its turn: {out.strip()[-200:]}")
        await ledger.append(ctx.conn, ctx.objective, "restart.sent", turn)
        return Ran(None, "finished", f"{said}; {name} given its turn")

    async def run(ctx: Context) -> Ran:
        if restart.GO.exists():
            turn = json.loads(restart.GO.read_text() or "{}")
            restart.GO.unlink()
            if datetime.fromisoformat(turn["until"]) > ctx.now:
                return await local(ctx, bool(turn.get("update")))
        if settings.machine != restart.ORDER[-1]:
            return Ran(None, "nothing_due", "not given a turn")
        return await orchestrate(ctx)

    return run
