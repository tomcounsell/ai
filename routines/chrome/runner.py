"""The `chrome` routine (`core/chrome.py`): each firing brings everyday
Chrome back when it is down or a needed profile runs no byob bridge,
applies a staged update in its hour, and reopens tabs a relaunch lost.
Deterministic: no turn decides anything.

A profile opened and still without a bridge is not opened again while
Chrome's process is the same one (`chrome.opened`'s `waiting`, the latest
row), so a broken bridge never opens a window every five minutes; one
notice says which. A firing with nothing to do writes nothing."""

import asyncio
import time
from datetime import tzinfo
from types import ModuleType
from typing import Any

from core import call, chrome, ledger, notices, restart
from core.routines import Context, Ran
from core.settings import settings

LATEST = "SELECT payload FROM events WHERE task_id = %s AND type = 'chrome.opened' ORDER BY id DESC LIMIT 1"


def runner(*, mac: ModuleType | Any = chrome, poll_s: float = 1.0, tz: tzinfo | None = None):
    """The `chrome` runner; tests give their own `mac` (`core.chrome`'s
    functions), poll and time zone."""

    async def gone(number: int) -> bool:
        deadline = time.monotonic() + mac.QUIT_S
        while mac.alive(number):
            if time.monotonic() >= deadline:
                return False
            await asyncio.sleep(poll_s)
        return True

    async def bridged(profiles: list[str]) -> dict[str, str]:
        deadline = time.monotonic() + mac.BRIDGE_S
        while True:
            live = mac.bridges()
            if all(p in live for p in profiles) or time.monotonic() >= deadline:
                return live
            await asyncio.sleep(poll_s)

    async def update_due(ctx: Context) -> tuple[str, str] | None:
        running, installed = mac.versions()
        if not running or not installed or running == installed:
            return None
        if ctx.now.astimezone(tz).hour != mac.UPDATE_HOUR:
            return None
        if await call.in_progress(ctx.conn) or await restart.open_request(ctx.conn, settle=False):
            return None
        return running, installed

    async def run(ctx: Context) -> Ran:
        number, needed = mac.pid(), mac.needed()
        snap, row = mac.read_snapshot(), await (await ctx.conn.execute(LATEST, (ctx.objective,))).fetchone()
        waiting = before = list((row[0] if row else {}).get("waiting") or [])
        did: dict[str, Any] = {}
        if number and (versions := await update_due(ctx)):
            did["update"] = {"from": versions[0], "to": versions[1]}
            snap = await mac.snapshot()
            mac.kill(number)
            if not await gone(number):
                did["update"]["quit"] = False
                await ledger.append(ctx.conn, ctx.objective, "chrome.opened", {**did, "waiting": waiting})
                await notices.request(
                    ctx.conn, ctx.objective, kind="rollout", about_key=f"chrome:quit:{number}",
                    text=f"Chrome on {settings.machine} did not quit within {mac.QUIT_S} s for its update to "
                         f"{versions[1]}; it is still running {versions[0]}, untouched.",
                )  # fmt: skip
                mac.drop_snapshot()
                return Ran(None, "failed", f"Chrome did not quit for {versions[1]}")
            number = None
        restore = number is None
        if restore:
            did["picker_off"] = mac.picker_off()
            opened = list(dict.fromkeys([*mac.last_active(), *(snap or {}), *needed]))
            waiting = []
        else:
            live = mac.bridges()
            waiting = [
                k for k in waiting if k.rpartition("@")[2] == str(number) and k.rpartition("@")[0] not in live
            ]
            held = {k.rpartition("@")[0] for k in waiting}
            opened = [p for p in needed if p not in live and p not in held]
        if not opened and snap is None:
            if waiting != before:  # a profile came back: opened again should it drop
                await ledger.append(
                    ctx.conn, ctx.objective, "chrome.opened", {"opened": [], "waiting": waiting}
                )
            return Ran(None, "nothing_due", "Chrome is open with every needed profile bridged")
        for profile in opened:
            mac.open_profile(profile, restore)
        live = await bridged(needed)
        number = mac.pid()
        waiting += [f"{p}@{number}" for p in opened if p in needed and p not in live]
        if snap is not None:
            lost: dict[str, list[str]] = {}
            for profile, urls in snap.items():
                if profile not in live:
                    lost[profile] = urls
                    continue
                have = await mac.tabs(live[profile])
                if missing := [u for u in urls if u not in have]:
                    await mac.reopen(live[profile], missing)
                    did.setdefault("reopened", {})[profile] = missing
            if lost:
                did["tabs_lost"] = lost
            mac.drop_snapshot()
        did.update(opened=opened, bridged=sorted(p for p in needed if p in live), waiting=waiting, pid=number)
        await ledger.append(ctx.conn, ctx.objective, "chrome.opened", did)
        down = [k.rpartition("@")[0] for k in waiting]
        for key in waiting:
            await notices.request(
                ctx.conn, ctx.objective, kind="rollout", about_key=f"chrome:{key}",
                text=f"Chrome's profile {key.rpartition('@')[0]!r} on {settings.machine} was opened but its "
                     f"browser control did not connect within {mac.BRIDGE_S} s; it is not opened again "
                     "until Chrome restarts.",
            )  # fmt: skip
        if lost := did.get("tabs_lost"):
            await notices.request(
                ctx.conn, ctx.objective, kind="rollout", about_key=f"chrome:tabs:{number}",
                text=f"After Chrome came back on {settings.machine}, the profiles {', '.join(sorted(lost))} had no "
                     "browser control, so their tabs could not be checked or reopened.",
            )  # fmt: skip
        what = (
            "updated to " + did["update"]["to"]
            if "update" in did
            else "opened " + (", ".join(opened) or "nothing")
        )
        return Ran(None, "failed" if down or did.get("tabs_lost") else "finished",
                   what + (f"; no bridge: {', '.join(down)}" if down else ""))  # fmt: skip

    return run
