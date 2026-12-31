"""The `watch` routine (docs/plans/a4601299-db-self-recovery.md): a Mac
watches the Macs in `VALOR_WATCH` (the main Mac the other three; one
other Mac the main Mac) and fixes what the watched Mac could not.
Deterministic: no turn decides anything.

Each run reads each target's `python -m core health` over ssh
(`core/remote.py`: `BatchMode`, a 10 s connect timeout):

- healthy: the hold files `~/.config/brew-nightly/hold-<host>` on the
  target and here are deleted, so the nightly upgrades both again;
- broken (a failing or frozen database, a service down, an update held
  past `health.HOLD_STUCK_S`, or a health that did not finish in
  `health.HEALTH_LIMIT_S`, each named by `_broken`): the hold files are written (`watch.held`, the `nightly.hold`
  guard's firing), so neither Mac takes the nightly upgrade that may have
  broken it. Broken at the run before too, the target has had a watch's
  time to heal itself (`core/health.py`), and `health --fix` runs there:
  healthy after it is `watch.fixed`, recorded and never reported; still
  broken is `watch.failed`, reported once;
- unreachable (asleep, off, Tailscale down): `watch.unreachable` and no
  hold, since a Mac that cannot be read holds no one's updates; reported
  once when it has been unreachable `UNREACHABLE_REPORT`.

Each run also reports, once a day, each read target and this Mac whose
free disk is under `DISK_LOW_GB` (`_disk`), and repairs each read target
whose update is failing (`_repair`): a failing update is not reported
(Tom, 2026-11-24: "don't report to me. self-heal"). Only a peer repairs:
every Mac is another's target (the main Mac reads the other three, one
other Mac the main Mac), so each failure is seen once, and a repair turn on the
failing Mac would itself hold the update it waits for. It starts a task under the `valor`
project while it still fails, one task at a time, at most one a day per Mac (a repair that ended with the failure still open is tried again the next day), the routine's own work, so its
end is a quiet result and only its question, for what only Tom holds,
wakes the operator chat's session; the task finds why, runs `python -m
core realign` on a diverged checkout, and confirms the next update. Each
branch `realign` kept local commits on (`health`'s `kept`) gets one task
to land or drop it.

Each item of a health's `needs` (what needs a person at a Mac: logged
out, an app not open, a privacy grant lost, a weekly restart that
failed, Claude Code behind) goes on the "At Valor's Macs" tab of Tom's Desk (`core/desk.py`),
not to chat (Tom, 2026-12-14: read on the go, it is forgotten by the time he
is at a Mac): only on the main Mac, which reads the other three, for
its own health and each target read, in one reconcile after the run's other
work. A need gone is marked done there; a Mac not read keeps its rows. A
`watch.needs` row records each Mac's list when it changes. Then every Mac
saves what waits on Tom in its own projects (`desk.asks`) to its file in
the synced Valor folder, and the main Mac puts every Mac's on Tom's Desk's
Items tab (`desk.reconcile_items`) and lists what waits at his computer
(`desk_answer.publish_computer`), last, so a failure there holds up
nothing before it, and saves the answers Tom gave on its cards for every
Mac; each Mac delivers its own (`desk.deliver`) first in its next
run, so the ask it answers is gone from that run's list. Then each Mac
reconciles the Items tab of each person's desk among its projects by Key
and delivers the answers they gave on it (`desk.keep`).
An ask not yet worded as Tom's row is worded by
one call on the light seat (`desk.WORDING`), through a gateway this run
starts only then, on a run of its own, as the `hours` routine titles its
blocks; on the same run, each person in this Mac's projects whose page
facts changed has their page written again (`memory.write_pages`,
`memory.PAGE_WRITING`), last, after every desk. A Mac not back
from its weekly restart is the restart routine's to report
(`core/restart.py`), in the slot Tom is present for.

A row is written only when a target's state changes. A report goes to the
operator chat's session (`notices.request`), Valor's own voice in Tom's DM;
on a Mac with no session to hear it (the Mac watching the main Mac, whose
session may be what is down), it is a fatal Sentry event instead.
"""

import asyncio
import contextlib
import json
import shlex
import shutil
from collections.abc import Awaitable, Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import sentry_sdk

from core import desk, desk_answer, health, intake, ledger, machine, notices, routines, tasks, workspace
from core.remote import KERNEL, ssh
from core.routines import Context, Ran
from core.settings import resolve_model, settings

HOLDS = "~/.config/brew-nightly"
UNREACHABLE_REPORT = timedelta(hours=24)
HEALTH = f"{KERNEL} health"
STREAM = "watch"
STATES = ("watch.healthy", "watch.held", "watch.fixed", "watch.failed", "watch.unreachable")
# Below this much free disk a Mac is reported, once a day (Tom, 2026-10-22).
DISK_LOW_GB = 15

Remote = Callable[[str, str], Awaitable[tuple[int, str]]]


async def _health(remote: Remote, host: str, fix: bool = False) -> dict[str, Any] | None:
    """The target's health report; None when it cannot be read."""
    status, out = await remote(host, HEALTH + (" --fix" if fix else ""))
    lines = [line for line in out.splitlines() if line.startswith("{")]
    if status != 0 or not lines:
        return None
    try:
        return json.loads(lines[-1])
    except ValueError:
        return None


def _hold(host: str, on: bool) -> str:
    path = f"{HOLDS}/hold-{shlex.quote(host)}"
    return f"mkdir -p {HOLDS} && touch {path}" if on else f"rm -f {path}"


async def _holds(remote: Remote, host: str, on: bool, here: Path) -> None:
    """The hold file for `host` on the target and on this Mac."""
    await remote(host, _hold(host, on))
    mine = here / f"hold-{host}"
    if on:
        here.mkdir(parents=True, exist_ok=True)
        mine.touch()
    else:
        mine.unlink(missing_ok=True)


def _broken(h: dict[str, Any]) -> str:
    """What makes a health report not healthy, in a line: the database
    (a frozen ledger is its probe), services down, a stuck hold, a health
    that did not finish; then free disk."""
    down = [label for label, pid in (h.get("services") or {}).items() if pid is None]
    parts = [f"database: {h['probe']}"] if h.get("probe") else []
    if down:
        parts.append(f"not running: {', '.join(down)}")
    held = h.get("held") or {}
    if held.get("stuck"):
        parts.append(f"update {held['sha'][:12]} held, taking no new work, since {held['since']}")
    if h.get("timed_out"):
        parts.append(f"health did not finish in {h['timed_out']:g} s")
    return "; ".join(parts) + f"; {h.get('free_gb')} GB free"


async def _last(conn, objective: str, types: tuple[str, ...] = STATES) -> dict[str, dict[str, Any]]:
    """Each target's latest row of `types` on the objective (its state row)."""
    found: dict[str, dict[str, Any]] = {}
    for row in await ledger.read(conn, objective):
        if row["type"] in types:
            found[row["payload"]["host"]] = {
                "id": row["id"],
                "at": row["at"],
                "type": row["type"],
                **row["payload"],
            }
    return found


async def _tell(conn, key: str, text: str) -> None:
    """Once per `key`: to the operator chat's session, or to Sentry when this
    Mac has none to hear it (the report row, quiet, keeps it once)."""
    made = await notices.request(conn, STREAM, kind="rollout", about_key=key, text=text)
    if made is not None and await intake.operator_session(conn) is None:
        sentry_sdk.capture_message(text, level="fatal")


async def _disk(ctx, host: str, free: float | None) -> None:
    """Once a day per Mac, a report when its free disk is under `DISK_LOW_GB`.
    No Sentry event where no session hears it: each Mac's watch reports its
    own disk, and the main Mac's reaches Tom (another Mac's own notices went
    unheard six times before its disk filled, 2026-11-19)."""
    if free is not None and free < DISK_LOW_GB:
        await notices.request(ctx.conn, STREAM, kind="rollout", about_key=f"disk:{host}:{ctx.now:%Y-%m-%d}",
                              text=f"{host} has {free:.0f} GB of disk left. Builds start failing when it fills; "
                              "what should go?")  # fmt: skip


async def _macs(ctx, seen: dict[str, list[str]], sheet: Callable[..., Awaitable[None]]) -> None:
    """Every read Mac's needs onto the "At Valor's Macs" tab, in one
    reconcile; then a `watch.needs` row for each Mac whose list changed."""
    if not seen:
        return
    await sheet(seen, ctx.now.astimezone().date())
    was = await _last(ctx.conn, ctx.objective, ("watch.needs",))
    for host, items in seen.items():
        if set(items) != set((was.get(host) or {}).get("items") or ()):
            await ledger.append(
                ctx.conn, ctx.objective, "watch.needs", {"host": host, "items": sorted(items)}
            )


class _Words:
    """`desk.Word` for one watch run: one `claude -p` on the light seat
    each, through a gateway started at the first, on a run task of the
    watch's objective (the `hours` routine's pattern); `close` ends it."""

    def __init__(self, ctx):
        self.ctx, self.run_id, self.gw, self.base = ctx, None, None, None
        self.held = contextlib.AsyncExitStack()

    async def __call__(self, text: str, system: str = desk.WORDING) -> str:
        from core.gateway import ClaudeLogin, Gateway, ask

        if self.base is None:
            self.run_id = await tasks.start_child(
                self.ctx.conn, self.ctx.objective, ceiling=self.ctx.routine.ceiling,
                marker={"objective": self.ctx.routine.name}, by="routine",
                via=f"python -m core routine {self.ctx.routine.name}", routine=self.ctx.routine.name,
                instruction=f"routine {self.ctx.routine.name}: word Tom's asks", model=resolve_model("light"),
            )  # fmt: skip
            self.home = Path(settings.work_dir).expanduser() / self.run_id / "words"
            self.home.mkdir(parents=True, exist_ok=True)
            # The gateway records this lock as each call's holder.
            await self.held.enter_async_context(routines.holding(self.ctx.conn, f"run:{self.run_id}"))
            self.gw = Gateway(self.ctx.dsn, credential=ClaudeLogin())
            await self.gw.start()
            self.base = self.gw.issue(self.run_id, "words")
        return await ask(settings.claude, self.base, self.home, "light", system, text)

    async def close(self) -> None:
        if self.run_id is None:
            return
        try:
            if self.gw is not None:
                try:
                    await self.gw.drain(self.run_id)
                finally:
                    await self.gw.close()
        finally:
            await self.held.aclose()
            await asyncio.to_thread(workspace.rmtree, self.home.parent)


REPAIR = (
    "{host}'s update has failed since {since} UTC, at {step}: {reason}. It takes no merged change until "
    'that is cleared. Repair it yourself; Tom is not told (2026-11-24: "don\'t report to me. self-heal"). '
    "Reach it with `ssh {host}`; a step that reads ~/Desktop/Valor runs as a one-off gui launchd job through "
    "~/Applications/Valor.app's valor-run. Find why from its ~/Library/Logs/valor/kernel.log and its "
    "ledger's rollout.failed rows. Where its live checkout ~/src/ai has diverged from origin (a commit made "
    "there), run `cd ~/src/ai && .venv/bin/python -m core realign` on it: it keeps the local commits on a "
    "branch pushed to origin, puts the checkout back on its branch's tip and requests an update; the watch "
    "gives the kept branch its own task. Any other cause, fix it as a developer at that Mac would, deleting "
    "nothing. Then confirm the next update ends done and its services restarted (`.venv/bin/python -m core "
    "update --wait` there). A fix to Valor's code is a commit with a test here; with nothing to merge, end "
    "with stop.md. Ask in question.md only for what only Tom holds, such as a credential; nothing else "
    "reaches him."
)
LAND = (
    "{name} had local commits on its live checkout of Valor's repository, kept on branch {branch} at {sha} "
    "(pushed to origin) when `python -m core realign` put it back on main. Review that work: land it on main "
    "here with a test if it is sound, or end with stop.md saying why it should be dropped. Delete nothing."
)


async def _started(ctx, key: str, value: str) -> bool:
    """Whether a task already carries `{key: value}` in its `task.started`."""
    found = await (
        await ctx.conn.execute(
            "SELECT 1 FROM events WHERE type = 'task.started' AND payload->>%s = %s LIMIT 1", (key, value)
        )
    ).fetchone()
    return found is not None


async def _start(ctx, key: str, value: str, instruction: str) -> None:
    """One task under the `valor` project for `{key: value}`, the watch's own
    work (`routine`), a child of its objective, unless one was started or
    this run cannot start one."""
    if ctx.start_project is None or await _started(ctx, key, value):
        return
    await ctx.start_project(
        ctx.conn, parent=ctx.objective, instruction=instruction, routine=ctx.routine.name,
        ceiling=ctx.routine.ceiling, model=ctx.routine.model, project=tasks.VALOR, branch=None,
        marker={"sdlc": 1, key: value},
    )  # fmt: skip


async def _repairing(ctx, host: str) -> bool:
    """Whether a repair task for `host` is still open: running, or waiting on
    its question."""
    rows = await (
        await ctx.conn.execute(
            "SELECT task_id FROM events WHERE type = 'task.started' AND payload->>'repair' LIKE %s",
            (f"{host}:%",),
        )
    ).fetchall()
    for (task_id,) in rows:
        if machine.fold(await ledger.read(ctx.conn, task_id)).state not in tasks.TERMINAL:
            return True
    return False


async def _repair(ctx, host: str, h: dict[str, Any]) -> None:
    """A repair of a failing update while it is still failing, at most once a
    day per Mac (the `disk:` report's day stamp) and only when no repair of
    that Mac is open (Tom, 2026-11-24: "self-heal": a repair that ended with
    the failure still open is tried again the next day), and a task for each
    branch its realign kept."""
    update = h.get("update")
    if update and not await _repairing(ctx, host):
        await _start(ctx, "repair", f"{host}:{update.get('since')}:{ctx.now:%Y-%m-%d}", REPAIR.format(
            host=host, since=update.get("since"), step=update.get("step"),
            reason=str(update.get("reason"))[:500]))  # fmt: skip
    for k in h.get("kept") or ():
        await _start(ctx, "kept", f"{host}:{k['sha']}", LAND.format(name=host, **k))


def runner(
    *,
    remote: Remote = ssh,
    holds: Path | None = None,
    targets: tuple[str, ...] | None = None,
    own: Callable[[], Awaitable[dict[str, Any]]] = health.report,
    sheet: Callable[..., Awaitable[None]] = desk.reconcile,
    laptop: Callable[..., Awaitable[dict]] = desk_answer.reconcile,
    asks: Path | None = None,
    word: Callable[[Any], desk.Word] | None = None,
):
    """The `watch` runner; tests give their own `remote`, hold directory,
    targets, own health, Sheet tabs (`sheet`, `laptop`), asks folder and
    wording call (`word`, given the run's context)."""

    async def _laptop(ctx, mine: bool) -> str | None:
        """This Mac's asks saved; on the main Mac, every Mac's on the tab.
        The wording calls' run task, when there were any, so the run's
        `routine.ran` counts their spend."""
        folder = asks or Path(settings.asks_dir)
        # Tom's decisions first, so an ask they answer is gone from this run's.
        macs = {p.stem for p in folder.glob("*.json")}
        await desk.deliver(ctx.conn, desk.read_decided(folder), macs, mine)
        used: dict[str, Any] = {}
        say = word(ctx) if word is not None else _Words(ctx)
        try:
            rows = await desk.asks(ctx.conn, say, desk.words(folder), used)
            desk.save(rows, folder, used)
            if mine:
                macs = desk.load(folder)
                live = {r[desk.ASK_KEY] for rows in macs.values() for r in rows}
                # An answer tapped meanwhile (`desk_answer.settle`) finds its row before or after this, never during.
                async with ctx.conn.transaction():
                    await ledger.lock(ctx.conn, desk_answer.TAB)
                    decided = await laptop(macs)
                desk.save_decided(decided, folder, live)
            # Everyone else's desk among this Mac's projects, from the same waits (`desk.keep`).
            await desk.keep(ctx.conn)
            # Each client board's answers, read as its client's account, to its product room (`desk.pass_on`).
            await desk.pass_on(ctx.conn)
            # Last, on the same calls' run, so a page that cannot be written holds up no desk.
            await _pages(ctx, say)
        finally:
            if isinstance(say, _Words):
                await say.close()
        return getattr(say, "run_id", None)

    async def _pages(ctx, say) -> None:
        """Each person's page in this Mac's projects written again where
        their facts changed (`memory.write_pages`), on the same calls'
        run; with memory unread, none."""
        from core import memory

        for spec in workspace.Spec.here():
            try:
                await memory.write_pages(ctx.conn, spec, lambda system, text: say(text, system=system))
            except memory.Unavailable:
                return

    async def run(ctx: Context) -> Ran:
        watched = settings.watch if targets is None else targets
        # Needs go on the Sheet only from the main Mac (the one with an operator
        # chat), which reads the others: each Mac's needs once.
        mine = intake.operator_chat() is not None
        seen = {settings.machine: (await own()).get("needs") or []} if mine else {}
        if not watched:
            await _macs(ctx, seen, sheet)
            return Ran(await _laptop(ctx, mine), "nothing_due", "this Mac watches no other")
        here = holds or Path(HOLDS).expanduser()
        last = await _last(ctx.conn, ctx.objective)
        said = []
        await _disk(ctx, settings.machine, shutil.disk_usage(Path.home()).free / 1e9)
        for host in watched:
            was = last.get(host) or {}
            state, detail, h = await _watch(ctx, remote, host, was, here)
            unreachable = was["at"] if h is None and was.get("type") == "watch.unreachable" else None
            await desk_answer.watched(ctx.conn, host, h, unreachable, ctx.now)
            said.append(f"{host}: {state}")
            if state != was.get("type", "watch.healthy").removeprefix("watch."):
                await ledger.append(ctx.conn, ctx.objective, f"watch.{state}", {"host": host, **detail})
            if h is not None:
                await _repair(ctx, host, h)
                if mine:  # by the name Tom knows it by, as its own health gives it
                    seen[h.get("machine") or host] = h.get("needs") or []
        # Last, so a Sheet that cannot be written fails the run after the watch's own work.
        await _macs(ctx, seen, sheet)
        return Ran(await _laptop(ctx, mine), "finished", "; ".join(said))

    async def _watch(ctx, remote, host, was, here) -> tuple[str, dict[str, Any], dict[str, Any] | None]:
        h = await _health(remote, host)
        if h is None:
            if was.get("type") == "watch.unreachable" and ctx.now - was["at"] >= UNREACHABLE_REPORT:
                await _tell(ctx.conn, f"watch:{host}:unreachable:{was['id']}",
                            f"I have not been able to reach {host} since {was['at']:%Y-%m-%d %H:%M} UTC "
                            "(asleep, off, or off the network). Nothing on it is held back for this.")  # fmt: skip
            return "unreachable", {}, None
        await _disk(ctx, host, h.get("free_gb"))
        if h.get("healthy"):
            await _holds(remote, host, False, here)
            return "healthy", {}, h
        await _holds(remote, host, True, here)
        if was.get("type") not in ("watch.held", "watch.failed"):
            return "held", {"detail": _broken(h)}, h
        fixed = await _health(remote, host, fix=True)
        after = await _health(remote, host)
        if after is not None and after.get("healthy"):
            await _holds(remote, host, False, here)
            return "fixed", {"detail": _broken(h), "fixed": (fixed or {}).get("fixed")}, after
        detail = _broken(after or h)
        if was.get("type") != "watch.failed":
            await _tell(ctx.conn, f"watch:{host}:failed:{was.get('id')}",
                        f"{host} is broken and neither it nor I could fix it: {detail}. "
                        "Its nightly updates are held until it is healthy.")  # fmt: skip
        return "failed", {"detail": detail, "fixed": (fixed or {}).get("fixed")}, after or h

    return run
