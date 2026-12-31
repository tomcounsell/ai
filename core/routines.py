"""Routines: scheduled work as a standing objective, never a bare script.

A routine is `routines/<name>/routine.toml` in the kernel's own checkout
(`settings.routines_dir`). Its first run registers a standing objective, a
root task carrying `Brief.routine` and the marker `{"objective": NAME}`; a
`routine.registered` row on the `routines` stream records it, and a unique
index keeps one live objective per name and ceiling. Each run is a child of
the objective, so the objective tree's rollup (`tasks.tree_spending`) is the
routine's spending. `routine.ran` rows on the objective record each firing.

`run` is `python -m core routine NAME`: launchd runs it, the routine's
runner starts or continues the run, and the resident kernel drives the
run's tasks as background work (`tasks.background`). `due` is the expiry
sweep's one fold: the routines whose ninety days are up, and the routines
past their review date; `model_review` puts the guards and everything else
in agent contexts to review once per change of main model.
`report` is the period spending fold the command line and the status page
both read. Spending is reported and never stops anything.
"""

import asyncio
import contextlib
import hashlib
import os
import plistlib
import re
import sys
import tomllib
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from core import backup, guards, ledger, machine, tasks, workspace
from core.settings import resolve_model, settings

STREAM = "routines"
OBJECTIVE = "objective"
LABEL = "com.valor.routine"
ROOT = Path(__file__).resolve().parent.parent
USE_DAYS = 90  # the governance paragraph and Mission item 5: ninety days
EXPIRY_RUNNER = "expiry"
OUTCOMES = ("started", "continued", "nothing_due", "finished", "failed", "running")
SCHEDULE_KEYS = {"minute": "Minute", "hour": "Hour", "day": "Day", "weekday": "Weekday", "month": "Month"}
# launchd.plist(5), StartCalendarInterval: Weekday 0 and 7 are both Sunday.
CALENDAR_RANGES = {"minute": (0, 59), "hour": (0, 23), "day": (1, 31), "weekday": (0, 7), "month": (1, 12)}

# The names a launchd job carries: the settings that reach Postgres (the
# names `backup.PLIST_ENV` lists for it).
PLIST_ENV = (
    *(n for n in backup.PLIST_ENV if n.startswith(("VALOR_PG", "VALOR_DB"))),
    # What shapes the turn slot, the projects and the workspaces must match
    # the kernel's, or a routine's turns run beside Tom's and resolve other paths.
    "VALOR_MACHINE",
    "VALOR_WORK",
    "VALOR_PROJECTS",
    # Tom's addresses, which match no project's invites (routines/invites).
    "VALOR_OPERATOR_EMAIL",
    # The Macs `watch` watches, and where its reports go.
    "VALOR_WATCH",
    # The weekly restart's walk, on the Mac that walks it (`core/restart.py`).
    "VALOR_RESTART_ORDER",
    # Where the update routine snapshots the Valor folder (core/snapshot.py).
    "VALOR_SNAPSHOT_DIR",
    # Tom's own chats: the watch's desk rows say where he answers by them (`desk.toms`).
    "VALOR_OPERATOR_CHANNEL",
    "VALOR_OPERATOR_CHAT",
    "VALOR_OPERATOR_SLACK_IDS",
    "VALOR_OPERATOR_TELEGRAM_ID",
    "VALOR_OPERATOR_IMESSAGE",
    "VALOR_OPERATOR_WHATSAPP",
)


class Refused(ValueError):
    """A routine the kernel will not load or run."""


@dataclass(frozen=True)
class Routine:
    """`routine.toml`, as the kernel's checkout holds it. `need`, `purpose`
    and `review` are stored and shown, never enforced: at `review` the
    expiry run asks whether the routine still serves `purpose`. `project` and `branch` name the project spec
    and branch a runner that starts a workspace task provisions."""

    name: str
    runner: str
    ceiling: str
    model: str
    mission_item: str
    need: tuple[str, ...]
    created: date
    instruction: str
    schedule: dict[str, int]
    interval: int | None
    digest: str
    project: str | None = None
    at_load: bool = False
    branch: str | None = None
    purpose: str | None = None
    review: date | None = None


def load(name: str, directory: str | Path | None = None) -> Routine:
    """The routine `name` from `directory` (default `settings.routines_dir`).
    Refused: a name that is not a plain directory name, an unknown routine,
    a toml that is malformed, names another routine, lacks a key, or gives
    an unknown ceiling or schedule key."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name):
        raise Refused(f"{name!r} is not a routine name")
    root = Path(directory or settings.routines_dir)
    path = root / name / "routine.toml"
    try:
        raw = path.read_bytes()
        found = tomllib.loads(raw.decode())
    except FileNotFoundError:
        raise Refused(f"no routine {name} in {root}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise Refused(f"{path}: {exc}") from None
    if found.get("name") != name:
        raise Refused(f"{path} names {found.get('name')!r}, not {name}")
    for key in ("runner", "ceiling", "model", "mission_item", "instruction", "created"):
        if key not in found:
            raise Refused(f"{path} lacks {key!r}")
    if not isinstance(found["ceiling"], str) or found["ceiling"] not in tasks.EFFECT_RANK:
        raise Refused(f"{path}: unknown effect class {found['ceiling']!r}")
    if not isinstance(found.get("schedule") or {}, dict):
        raise Refused(f"{path}: [schedule] is a table")
    schedule = dict(found.get("schedule") or {})
    interval = schedule.pop("interval", None)
    at_load = schedule.pop("at_load", False)
    if type(at_load) is not bool:
        raise Refused(f"{path}: [schedule] at_load is true or false")
    unknown = sorted(set(schedule) - set(SCHEDULE_KEYS))
    if unknown or not (schedule or interval):
        raise Refused(f"{path}: [schedule] takes {', '.join([*SCHEDULE_KEYS, 'interval'])}")
    if schedule and interval is not None:
        raise Refused(f"{path}: [schedule] takes calendar keys or interval, not both")
    for key, value in schedule.items():
        low, high = CALENDAR_RANGES[key]
        if type(value) is not int or not low <= value <= high:
            raise Refused(f"{path}: [schedule] {key} is a whole number from {low} to {high} (launchd)")
    if interval is not None and (type(interval) is not int or not 1 <= interval < 2**63):
        raise Refused(
            f"{path}: [schedule] interval is a whole number of seconds, 1 or more, "
            "that a plist integer holds (a signed 64-bit value)"
        )
    created = found["created"]
    if not isinstance(created, date) or isinstance(created, datetime):
        raise Refused(f"{path}: created is a date")
    review = found.get("review")
    if review is not None and (not isinstance(review, date) or isinstance(review, datetime)):
        raise Refused(f"{path}: review is a date")
    purpose = found.get("purpose")
    if purpose is not None and not isinstance(purpose, str):
        raise Refused(f"{path}: purpose is text")
    need = found.get("need") or []
    if not isinstance(need, list) or not all(isinstance(n, str) for n in need):
        raise Refused(f"{path}: need is a list of text")
    return Routine(
        name=name,
        runner=found["runner"],
        ceiling=found["ceiling"],
        model=found["model"],
        mission_item=str(found["mission_item"]),
        need=tuple(need),
        created=created,
        instruction=found["instruction"],
        schedule=schedule,
        interval=interval,
        digest=hashlib.sha256(raw).hexdigest(),
        project=found.get("project"),
        branch=found.get("branch"),
        at_load=at_load,
        purpose=purpose,
        review=review,
    )


def names(directory: str | Path | None = None) -> list[str]:
    """Every routine the checkout holds, sorted."""
    root = Path(directory or settings.routines_dir)
    if not root.is_dir():
        return []
    return sorted(p.parent.name for p in root.glob("*/routine.toml"))


def launchd_path() -> str:
    """The PATH of the kernel's and every routine's launchd job: the system
    directories first, then those of the tools a turn or a check runs
    (`claude`, `git`, Postgres, `uv`), and rustup's `$CARGO_HOME/bin`
    (`~/.cargo/bin` by default) when it holds `cargo`, as a developer's
    shell has it."""
    path = ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    cargo = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo") / "bin"
    for d in (os.path.dirname(settings.claude), os.path.dirname(settings.git_bin), settings.pg_bin,
              os.path.dirname(settings.uv), str(cargo) if (cargo / "cargo").exists() else ""):  # fmt: skip
        if d and d not in path:
            path.append(d)
    return ":".join(path)


def plist(routine: Routine, *, python: str | None = None, root: Path = ROOT) -> bytes:
    """The launchd job: the kernel's interpreter, `-m core routine NAME`, the
    toml's schedule, `launchd_path()`, the settings in `PLIST_ENV` that were
    set when it was printed, and nothing else. It names no script and
    carries no secret."""
    env = {"HOME": str(Path.home()), "PATH": launchd_path()}
    env.update({k: os.environ[k] for k in PLIST_ENV if k in os.environ})
    log = Path(settings.log_dir) / f"routine-{routine.name}.log"
    job: dict[str, Any] = {
        "Label": f"{LABEL}.{routine.name}",
        "ProgramArguments": [
            settings.launcher,
            python or sys.executable,
            "-m",
            "core",
            "routine",
            routine.name,
        ],
        "WorkingDirectory": str(root),
        "EnvironmentVariables": env,
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    }
    if routine.interval:
        job["StartInterval"] = routine.interval
    else:
        job["StartCalendarInterval"] = {SCHEDULE_KEYS[k]: v for k, v in routine.schedule.items()}
    if routine.at_load:
        job["RunAtLoad"] = True
    return plistlib.dumps(job)


# -- registration ---------------------------------------------------------------


async def registrations(conn, name: str) -> list[dict[str, Any]]:
    """Every `routine.registered` row of the routine, in id order: `id`, `at`,
    and the payload's fields."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, payload, at FROM events WHERE task_id = %s AND type = 'routine.registered' "
            "AND payload->>'name' = %s ORDER BY id",
            (STREAM, name),
        )
        rows = await cur.fetchall()
    return [{"id": r["id"], "at": r["at"], **r["payload"]} for r in rows]


def live(registered: list[dict[str, Any]], ceiling: str) -> dict[str, Any] | None:
    """The registration at `ceiling` that no later one replaces."""
    replaced = {r.get("replaces") for r in registered}
    return next(
        (r for r in reversed(registered) if r["ceiling"] == ceiling and r["objective"] not in replaced), None
    )


async def _register(conn, r: Routine, *, replaces: str | None, by: str, via: str) -> str:
    seat_model = resolve_model(r.model)
    brief = tasks.Brief(
        instruction=f"routine {r.name}: {r.instruction}",
        max_effect_class=r.ceiling,
        model=seat_model,
        routine=r.name,
    )
    objective = await tasks.start(conn, brief, marker={OBJECTIVE: r.name}, by=by, via=via)
    await ledger.append(
        conn,
        STREAM,
        "routine.registered",
        {
            "name": r.name,
            "ceiling": r.ceiling,
            "digest": r.digest,
            "need": list(r.need),
            "mission_item": r.mission_item,
            "objective": objective,
            "replaces": replaces,
        },
    )
    return objective


async def ensure(conn, r: Routine, *, restart: bool = False) -> tuple[str, str | None]:
    """The routine's live objective at its ceiling, registered on the first
    run. Returns `(objective id, stopped)`: `stopped` is the id of the
    stopped objective when Tom's stop holds (no restart asked), else None.
    `restart` registers a fresh objective, `replaces` naming the stopped one;
    on a routine that is not stopped it changes nothing."""
    async with conn.transaction():
        await ledger.lock(conn, f"routine:{r.name}")
        found = live(await registrations(conn, r.name), r.ceiling)
        if found is None:
            return await _register(
                conn, r, replaces=None, by="routine", via=f"python -m core routine {r.name}"
            ), None
        objective = found["objective"]
        if await tasks.is_stopped(conn, objective):
            if not restart:
                return objective, objective
            fresh = await _register(
                conn, r, replaces=objective, by="tom", via=f"python -m core routine {r.name} --restart"
            )
            return fresh, None
        return objective, None


# -- spending -------------------------------------------------------------------


async def spend(
    conn, roots: list[str], *, since: datetime | None = None, until: datetime | None = None
) -> dict[str, Any]:
    """The metered spending under `roots` (each root's subtree):
    `spent_usd_micros` over the charges with `at` after `since` and not after
    `until`, `charges`, and `open_calls` listed apart. A report."""
    nodes: list[str] = []
    for root in roots:
        nodes += [root, *await tasks.subtree(conn, root)]
    metered = list(roots)
    charges: list[dict[str, Any]] = []
    open_calls: dict[str, Any] = {}
    for task_id in metered:
        got = await tasks.tree_spending(conn, task_id)
        charges += got["charges"]
        open_calls |= got["tree_open_calls"]
    kept = [
        c
        for c in charges
        if (since is None or datetime.fromisoformat(c["at"]) > since)
        and (until is None or datetime.fromisoformat(c["at"]) <= until)
    ]
    return {
        "spent_usd_micros": sum(c["usd_micros"] for c in kept),
        "charges": kept,
        "open_calls": open_calls,
    }


async def runs(conn, objectives: list[str]) -> list[dict[str, Any]]:
    """The routine's `routine.ran` rows in id order: `run` (task id or None),
    `outcome`, `summary`, `at`, and the objective they are on."""
    if not objectives:
        return []
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, task_id, payload, at FROM events WHERE type = 'routine.ran' AND task_id = ANY(%s) "
            "ORDER BY id",
            (objectives,),
        )
        rows = await cur.fetchall()
    return [{"id": r["id"], "objective": r["task_id"], "at": r["at"], **r["payload"]} for r in rows]


async def state_of(conn, task_id: str) -> str:
    """A task's state for a report: `stopped` for a fenced one, `node` for an
    objective node, else the machine's state."""
    if await tasks.is_stopped(conn, task_id):
        return "stopped"
    f = machine.fold(await ledger.read(conn, task_id))
    return "node" if f.legacy else f.state.value


async def report(conn, name: str, now: datetime | None = None) -> dict[str, Any]:
    """The routine as the command line and the status page show it: its
    objectives, the rolling period's metered spending (charges after
    `now - period` and not after `now`, over every objective of the name) with
    open calls listed apart, the runs in the period, the last run and its
    result, and each run's own spending. Nothing reads it to decide."""
    now = now or datetime.now(UTC)
    since = now - timedelta(days=settings.routine_period_days)
    registered = await registrations(conn, name)
    objectives = [r["objective"] for r in registered]
    period = await spend(conn, objectives, since=since, until=now)
    ran = await runs(conn, objectives)
    by_run: dict[str | None, dict[str, Any]] = {}
    for row in ran:
        key = row.get("run") or f"none-{row['id']}"
        first = by_run.setdefault(key, {"run": row.get("run"), "started_at": row["at"], "firings": 0})
        first.update(outcome=row["outcome"], summary=row.get("summary"), at=row["at"])
        first["firings"] += 1
    listed = list(by_run.values())
    for entry in listed:
        entry["spent_usd_micros"] = (
            (await spend(conn, [entry["run"]]))["spent_usd_micros"] if entry["run"] else 0
        )
        entry["state"] = await state_of(conn, entry["run"]) if entry["run"] else None
        if entry["state"] == "stopped":
            entry["outcome"] = "stopped"  # a stop after the firing outlives its outcome
    in_period = [e for e in listed if since < e["started_at"] <= now]
    last = listed[-1] if listed else None
    try:
        review = load(name).review
    except Refused:
        review = None
    return {
        "review": review,
        "name": name,
        "objectives": objectives,
        "ceilings": sorted({r["ceiling"] for r in registered}),
        "need": registered[-1]["need"] if registered else [],
        "mission_item": registered[-1]["mission_item"] if registered else None,
        "period_days": settings.routine_period_days,
        "period_spent_usd_micros": period["spent_usd_micros"],
        "period_open_calls": period["open_calls"],
        "period_runs": len(in_period),
        "last": last,
        "runs": listed,
    }


async def reports(conn, now: datetime | None = None) -> list[dict[str, Any]]:
    """`report` for every routine the checkout holds or the ledger registered."""
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT DISTINCT payload->>'name' FROM events WHERE task_id = %s AND type = 'routine.registered'",
            (STREAM,),
        )
        registered = [r[0] for r in await cur.fetchall()]
    return [await report(conn, n, now) for n in sorted({*names(), *registered})]


def line(name: str, rep: dict[str, Any], run: str | None, outcome: str, run_spent: int) -> str:
    """The one line `python -m core routine` prints."""
    return (
        f"routine {name}: run {run or 'none'} {outcome}; metered spending {tasks.usd(run_spent)}; "
        f"{name} over the last {rep['period_days']} days: {tasks.usd(rep['period_spent_usd_micros'])} "
        f"in {rep['period_runs']} runs"
    )


def listing(rep: dict[str, Any]) -> str:
    """One routine's line in `python -m core routines`: its last run and
    result, and the period's spending, the figures the status page shows."""
    last = rep["last"]
    seen = (
        f"last run {last['run'] or 'none'} {last['outcome']} at {last['at']:%Y-%m-%d %H:%M}"
        if last
        else "never run"
    )
    review = f"; review {rep['review']}" if rep.get("review") else ""
    return (
        f"{rep['name']}: {seen}; over the last {rep['period_days']} days "
        f"{tasks.usd(rep['period_spent_usd_micros'])} in {rep['period_runs']} runs{review}"
    )


# -- running --------------------------------------------------------------------


@dataclass
class Ran:
    """What a runner did: the run's task id (None when it started none), the
    outcome, a short summary, and `cleared`: the finding keys an ended or
    stopped task held that this run saw gone (`core/findings.py`)."""

    run: str | None
    outcome: str
    summary: str
    cleared: list[str] = field(default_factory=list)


@dataclass
class Context:
    """What a runner is given. `last` is the latest `routine.ran` row on the
    objective (None on the first firing), `start_project` the composition
    root's start of a provisioned workspace task."""

    conn: Any
    routine: Routine
    objective: str
    now: datetime
    last: dict[str, Any] | None
    start_project: Callable[..., Awaitable[str]] | None = None
    dsn: str | None = None
    ran: list[dict[str, Any]] = field(default_factory=list)


Runner = Callable[[Context], Awaitable[Ran]]


async def run(
    conn,
    name: str,
    runners: dict[str, Runner],
    *,
    restart: bool = False,
    now: datetime | None = None,
    start_project: Callable[..., Awaitable[str]] | None = None,
    directory: str | Path | None = None,
    dsn: str | None = None,
) -> str:
    """`python -m core routine NAME`: load the toml, register the objective on
    the first run, and stop at once, writing nothing, when Tom stopped it
    (`restart` begins a fresh one). Otherwise the routine's runner starts or
    continues the run, and `routine.ran` and the printed line record it. An
    expiry firing holds the session lock `routine:expiry` throughout."""
    r = load(name, directory)
    if r.runner not in runners:
        raise Refused(
            f"routine {name} names runner {r.runner!r}; the kernel has {', '.join(sorted(runners))}"
        )
    if r.runner != EXPIRY_RUNNER:
        return await _fire(conn, r, runners, restart=restart, now=now, start_project=start_project, dsn=dsn)
    # A second expiry firing waits here, outside any transaction, until the
    # first has recorded `routine.ran`, and then continues its open sweep.
    async with holding(conn, f"routine:{r.name}"):
        return await _fire(conn, r, runners, restart=restart, now=now, start_project=start_project, dsn=dsn)


@asynccontextmanager
async def holding(conn, key: str) -> AsyncIterator[None]:
    """The session advisory lock `key` on `conn`, waited for, released on
    the way out."""
    await conn.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (key,))
    try:
        yield
    finally:
        await conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (key,))


class Words:
    """One routine run's light-seat calls (`claude -p`, no tools): a run
    task of the routine's objective started at the first call, through a
    gateway that meters it there, each call `(text, system)` with
    `system` defaulting to the one given; `close` ends it."""

    def __init__(self, ctx: Context, system: str, what: str):
        self.ctx, self.system, self.what = ctx, system, what
        self.run_id, self.gw, self.base = None, None, None
        self.held = contextlib.AsyncExitStack()

    async def __call__(self, text: str, system: str | None = None) -> str:
        from core.gateway import ClaudeLogin, Gateway, ask

        if self.base is None:
            self.run_id = await tasks.start_child(
                self.ctx.conn, self.ctx.objective, ceiling=self.ctx.routine.ceiling,
                marker={"objective": self.ctx.routine.name}, by="routine",
                via=f"python -m core routine {self.ctx.routine.name}", routine=self.ctx.routine.name,
                instruction=f"routine {self.ctx.routine.name}: {self.what}", model=resolve_model("light"),
            )  # fmt: skip
            self.home = Path(settings.work_dir).expanduser() / self.run_id / "words"
            self.home.mkdir(parents=True, exist_ok=True)
            # The gateway records this lock as each call's holder.
            await self.held.enter_async_context(holding(self.ctx.conn, f"run:{self.run_id}"))
            self.gw = Gateway(self.ctx.dsn, credential=ClaudeLogin())
            await self.gw.start()
            self.base = self.gw.issue(self.run_id, "words")
        return await ask(settings.claude, self.base, self.home, "light", system or self.system, text)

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


async def _fire(
    conn,
    r: Routine,
    runners: dict[str, Runner],
    *,
    restart: bool,
    now: datetime | None,
    start_project: Callable[..., Awaitable[str]] | None,
    dsn: str | None,
) -> str:
    name = r.name
    objective, stopped = await ensure(conn, r, restart=restart)
    if stopped:
        return f"routine {name} is stopped (task {stopped}); --restart starts it again"
    given = now
    now = now or datetime.now(UTC)
    ran = await runs(conn, [objective])
    ctx = Context(
        conn=conn,
        routine=r,
        objective=objective,
        now=now,
        last=ran[-1] if ran else None,
        start_project=start_project,
        dsn=dsn,
        ran=ran,
    )
    did = await runners[r.runner](ctx)
    if did.outcome not in OUTCOMES:
        raise Refused(f"runner {r.runner} returned the outcome {did.outcome!r}")
    spent = (await spend(conn, [did.run]))["spent_usd_micros"] if did.run else 0
    row = {"run": did.run, "outcome": did.outcome, "summary": did.summary, "spent_usd_micros": spent}
    if did.cleared:
        row["cleared"] = sorted(did.cleared)
    await ledger.append(conn, objective, "routine.ran", row)
    return line(name, await report(conn, name, given or datetime.now(UTC)), did.run, did.outcome, spent)


async def open_node(ctx: Context) -> str | None:
    """The run a sweeping runner continues: the objective's latest child
    whose marker is `{"objective": NAME}` (a hand-started child is never a
    run), when it is not stopped, no `routine.ran` names it `finished` or
    `failed`, and its workspace, if it had one, is not removed. Call it
    holding `routine:<name>` (`holding`), so two firings find one run."""
    closed = {
        row.get("run")
        for row in await runs(ctx.conn, [ctx.objective])
        if row["outcome"] in ("finished", "failed")
    }
    for child in reversed(await tasks.children(ctx.conn, ctx.objective)):
        marker = await (
            await ctx.conn.execute(
                "SELECT payload->>%s FROM events WHERE task_id = %s AND type = 'task.started'",
                (OBJECTIVE, child),
            )
        ).fetchone()
        if marker is None or marker[0] != ctx.routine.name:
            continue
        removed = await (
            await ctx.conn.execute(
                f"SELECT 1 FROM documents d WHERE d.id = %s AND {workspace.removed('d.id')}", (child,)
            )
        ).fetchone()
        if child in closed or removed or await tasks.is_stopped(ctx.conn, child):
            return None
        return child
    return None


# -- the expiry sweep -----------------------------------------------------------


def _day(at: datetime) -> date:
    return at.astimezone(UTC).date()


async def _sweeps(conn) -> list[dict[str, Any]]:
    """Every sweep task that is open or merged, with what it listed and when."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT task_id, payload, at FROM events WHERE type = 'task.started' AND payload ? 'due' "
            "AND payload->>'sweep' = 'expiry' ORDER BY id"
        )
        found = await cur.fetchall()
    return [r for r in found if not await tasks.is_stopped(conn, r["task_id"])]


async def due(conn, now: datetime) -> dict[str, list[dict[str, Any]]]:
    """What the expiry sweep lists at `now`: `items` (each `kind` routine
    or review, with its id, name, incident, mission items, grant and expiry
    dates). No guard expires by the calendar (the governance paragraph):
    guards come up only in the model-change review (`model_review`)."""
    today = _day(now)
    listed: dict[tuple[str, str], date] = {}
    for sweep in await _sweeps(conn):
        for item in sweep["payload"]["due"]:
            key = (item["kind"], item["id"])
            listed[key] = max(listed.get(key, date.min), _day(sweep["at"]))

    def listed_recently(key: tuple[str, str]) -> bool:
        return key in listed and today < listed[key] + timedelta(days=USE_DAYS)

    items: list[dict[str, Any]] = []
    expiry_names = set()
    for name in names():
        try:
            if load(name).runner == EXPIRY_RUNNER:
                expiry_names.add(name)
        except Refused:
            continue
    cutoff = now - timedelta(days=USE_DAYS)
    malformed: list[str] = []
    for name in names():
        if name in expiry_names or listed_recently(("routine", name)):
            continue
        registered = await registrations(conn, name)
        if not registered or registered[0]["at"] > cutoff:
            continue
        if await _used(conn, [r["objective"] for r in registered], cutoff):
            continue
        try:
            r = load(name)
        except Refused as exc:
            malformed.append(f"{name}: {exc}")
            continue
        items.append(
            {
                "kind": "routine",
                "id": name,
                "name": f"the routine {name}",
                "incident": "; ".join(r.need) or None,
                "mission_items": [r.mission_item],
                "granted_at": _day(registered[0]["at"]).isoformat(),
                "expires": (_day(registered[0]["at"]) + timedelta(days=USE_DAYS)).isoformat(),
            }
        )
    for name in names():
        try:
            r = load(name)
        except Refused:
            continue  # reported once above, or by the next run
        if r.review is None or today < r.review:
            continue
        # Keyed by name and date, apart from the ninety-day key: neither
        # listing hides the other, and a moved date is listed when it passes.
        key = ("review", f"{name}@{r.review.isoformat()}")
        if listed_recently(key):
            continue
        items.append(
            {
                "kind": "review",
                "id": key[1],
                "routine": name,
                "name": f"the routine {name}",
                "purpose": r.purpose,
                "incident": "; ".join(r.need) or None,
                "mission_items": [r.mission_item],
                "granted_at": r.created.isoformat(),
                "expires": r.review.isoformat(),
            }
        )
    return {"items": items, "malformed": malformed}


async def _used(conn, objectives: list[str], cutoff: datetime) -> bool:
    """Whether a run in the window led to use: an effect performed, a
    question Tom answered, a child task that delivered, or an item put on
    the strategy meeting's agenda (`core/agenda.py`)."""
    for row in await runs(conn, objectives):
        if row["at"] < cutoff or not row.get("run"):
            continue
        nodes = [row["run"], *await tasks.subtree(conn, row["run"])]
        found = await (
            await conn.execute(
                "SELECT 1 FROM events WHERE (task_id = ANY(%s) AND ((type = 'effect.outcome' "
                "AND payload->>'kind' = 'done') OR type = 'question.answered')) "
                "OR (task_id = ANY(%s) AND type = 'task.delivered') "
                "OR (task_id = 'agenda' AND type = 'agenda.item' AND payload->>'run' = ANY(%s)) LIMIT 1",
                (nodes, nodes[1:], nodes),
            )
        ).fetchone()
        if found:
            return True
    return False


def _entry(i: dict[str, Any]) -> str:
    """One listed item with its incident, mission items, grant date and
    expiry."""
    if i["kind"] == "review":
        return (
            f"- review {i['routine']}: past its review date {i['expires']}\n"
            f"  purpose: {i['purpose'] or '(none stated)'}\n"
            f"  requested: {i['incident']}\n"
            f"  mission items: {', '.join(str(m) for m in i['mission_items'] or [])}"
        )
    return (
        f"- {i['kind']} {i['id']}: {i['name']}\n"
        f"  incident: {i['incident']}\n"
        f"  mission items: {', '.join(str(m) for m in i['mission_items'] or [])}\n"
        f"  granted {i['granted_at']}, expires {i['expires']}"
    )


def render(found: dict[str, list[dict[str, Any]]], r: Routine) -> str:
    """The expiry report: the routine's own text, then each item."""
    return "\n".join([r.instruction.strip(), "", "Due now:", *(_entry(i) for i in found["items"])])


async def task_runner(ctx: Context) -> Ran:
    """A routine whose work is one task: start it on the routine's project,
    an SDLC task (`{"sdlc": 1}`) the working session runs with the routine's
    instruction and ceiling, which ends it with `stop.md` when the work was
    only effects. A Mac the project is not placed on starts nothing, so the
    work happens once, on one Mac. First its ended runs' notes are
    harvested (`findings.harvest_runs`): each `FIX <routine>:<key> ...` line
    starts one fix task, since a turn cannot start one itself."""
    from core import findings  # findings imports this module

    r = ctx.routine
    if ctx.start_project is None or not r.project:
        raise Refused(f"routine {r.name} starts a project task; none is given")
    spec = workspace.Spec.load(r.project)
    placed = spec.machine or settings.default_machine
    if placed != settings.machine:
        return Ran(
            None, "nothing_due", f"not placed here: {r.project} is on {placed}, this is {settings.machine}"
        )
    fixed, held, cleared = await findings.harvest_runs(ctx)
    run_id = await ctx.start_project(
        ctx.conn,
        parent=ctx.objective,
        instruction=r.instruction,
        routine=r.name,
        ceiling=r.ceiling,
        model=r.model,
        project=r.project,
        branch=r.branch,
        marker={"sdlc": 1},
    )
    summary = "; ".join(
        x
        for x in (
            f"started {run_id}",
            f"fixes started {len(fixed)}, held {len(held)}" if fixed or held else "",
            f"cleared {', '.join(cleared)}" if cleared else "",
        )
        if x
    )
    return Ran(run_id, "started", summary, cleared)


REVIEW_HEAD = (
    "Routines past their review date (docs/routines.md, Expiry). For each: stop a routine of Valor's own "
    "that no longer serves its purpose (`python -m core stop <objective>` on every Mac it runs on; stopping "
    "is easy to undo, and no file is deleted before Tom has seen the list), ask whoever requested any other "
    "(on their desk, with your recommendation), or commit a new `review` date to its routine.toml with what "
    "showed it still serves its purpose (`python -m core routines` on each Mac)."
)


MODEL_HEAD = (
    "The main model changed (the governance paragraph; Tom, 2026-12-30, messages 1798628019.735069 and "
    "1798628105.642979, and 11:20 message 1798629613.801209). Review once everything that goes into agent "
    "contexts for what the new model no longer needs or needs differently: persona/, the stage and role "
    "texts in skills/sdlc/, skills/valor/, the corrections in force, and the guards below with their "
    "catches since the last review. A trial guard that caught something becomes permanent (its term and "
    "`term_at` in core/guards.py) and a quiet one is removed; a permanent one, or one that cannot show a "
    "catch, stays unless the new model plainly makes it redundant, with the reason. Decide each yourself and "
    "start one task that carries the decisions out and adds the model to `REVIEWED_MODELS` in "
    "core/guards.py. Put the result on Tom's Desk as one item with the toms-desk skill, `Important: no`; his "
    "answer the other way, whenever it comes, undoes a removal."
)
WRITES_NOTHING = "can't show a catch: writes nothing"


async def catches(conn, since: datetime | None) -> tuple[list[str], list[str]]:
    """The catch table since `since` (None: ever): a line per seeded guard,
    its verdict rows (`machine.VERDICT_ROWS`) on tasks that are not
    background, the Homebrew hold's its `watch.held` rows, the send check's
    its `send.checked` rows that sent a message back, a guard that
    writes no firing `WRITES_NOTHING`; then a line per event type, for the
    checks outside the ledger."""
    after = since or datetime.min.replace(tzinfo=UTC)
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT task_id, payload->>'guard_id' AS guard_id, at FROM events WHERE type = ANY(%s) "
            "AND payload->>'guard_id' IS NOT NULL AND at > %s ORDER BY id",
            (list(machine.VERDICT_ROWS), after),
        )
        verdicts = await cur.fetchall()
    found: dict[str, list[date]] = {}
    background: dict[str, bool] = {}
    for v in verdicts:
        if v["task_id"] not in background:
            background[v["task_id"]] = await tasks.background(conn, v["task_id"])
        if not background[v["task_id"]]:
            found.setdefault(v["guard_id"], []).append(_day(v["at"]))
    # The watch is a routine, so its holds are background: each is the Homebrew hold's catch all the same.
    held = await (await conn.execute(
        "SELECT count(*), max(at) FROM events WHERE type = 'watch.held' AND at > %s", (after,))).fetchone()  # fmt: skip
    # The send check's catches are its checks that sent a message back (`core/send_check.py`).
    sent_back = await (await conn.execute(
        "SELECT count(*), max(at) FROM events WHERE type = 'send.checked' AND at > %s "
        "AND payload->'messages' @> '[{\"result\": \"back\"}]'", (after,))).fetchone()  # fmt: skip
    guard_lines = []
    for g in guards.SEEDED:
        gid = g["guard_id"]
        if gid == "nightly.hold":
            n, last = held[0], held[1] and _day(held[1])
        elif gid == "send.check":
            n, last = sent_back[0], sent_back[1] and _day(sent_back[1])
        else:
            n, last = len(found.get(gid, [])), max(found.get(gid, []), default=None)
        if not g.get("firing_record", True):
            caught = WRITES_NOTHING
        else:
            caught = f"caught {n}" + (f", last {last.isoformat()}" if last else "")
        guard_lines.append(f"- guard {gid} ({g['term']}): {caught}")
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT type, count(*), max(at) FROM events WHERE at > %s GROUP BY type ORDER BY type", (after,)
        )
        kinds = [f"- {t}: {n}, last {_day(last).isoformat()}" for t, n, last in await cur.fetchall()]
    return guard_lines, kinds


async def model_review(conn, objective: str) -> str | None:
    """One `expiry` report to the `valor` session when the main model
    (`settings.SEATS["frontier"]`) is not in `guards.REVIEWED_MODELS`, keyed
    `expiry:model:<id>`, so each model is put once; its catch table counts
    since the previous model's report. Returns the about key made."""
    from core import notices

    model = resolve_model("frontier")
    if model in guards.REVIEWED_MODELS or (session := await _valor_session(conn)) is None:
        return None
    key = f"expiry:model:{model}"
    last = await (await conn.execute(
        "SELECT max(at) FROM events WHERE type = 'child.reported' AND payload->>'about_key' LIKE 'expiry:model:%%' "
        "AND payload->>'from' = %s AND payload->>'about_key' <> %s", (objective, key))).fetchone()  # fmt: skip
    guard_lines, kinds = await catches(conn, last[0])
    since = f"since {_day(last[0]).isoformat()}" if last[0] else "ever"
    text = "\n".join([MODEL_HEAD, "", f"Main model now {model}; reviewed: {', '.join(guards.REVIEWED_MODELS)}.",
                      "", f"Guards, catches {since}:", *guard_lines, "", f"Record rows by type, {since}:", *kinds])  # fmt: skip
    return await notices.request(conn, objective, kind="expiry", about_key=key, text=text, session=session)


async def expiry_runner(ctx: Context) -> Ran:
    """Report what is due, as the run's summary. It starts no task and
    deletes nothing itself. A change of main model goes to the session of
    the `valor` project's first chat, on the Mac that project is placed
    on, as one `expiry` report, the model-change review (`model_review`);
    routines past their review date go as one more (`review_report`). A
    routine past its ninety days is listed in the summary only."""
    reviewed = await model_review(ctx.conn, ctx.objective)
    found = await due(ctx.conn, ctx.now)
    unread = "".join(f"; not read, {m}" for m in found["malformed"])
    if not found["items"]:
        made = f"; reported as {reviewed}" if reviewed else ""
        return Ran(None, "listed" if reviewed else "nothing_due", f"nothing due{unread}{made}")
    text = render(found, ctx.routine)
    reviews = [i for i in found["items"] if i["kind"] == "review"]
    reported = [
        reviewed,
        await review_report(ctx.conn, ctx.objective, reviews, render({"items": reviews}, ctx.routine)),
    ]
    made = ", ".join(r for r in reported if r)
    return Ran(None, "listed", text + unread + (f"; reported as {made}" if made else ""))


async def _valor_session(conn) -> str | None:
    """The session of the `valor` project's first chat, when that project
    is placed on this Mac; else None."""
    from core import intake

    try:
        spec = workspace.Spec.load("valor")
    except workspace.Refused, FileNotFoundError:
        return None
    if not spec.placed_here or not spec.chats:
        return None
    channel, _, chat_id = spec.chats[0].partition(":")
    return await intake.session_for(conn, channel, chat_id, spec)


async def review_report(conn, objective: str, items: list[dict[str, Any]], listed: str) -> str | None:
    """One `expiry` report of the routines past their review date, to the
    `valor` chat's session when that project is placed here; its about key
    names every item, so the same list is reported once. None when there
    is nothing to report, the project is elsewhere, or it was made."""
    from core import notices

    if not items or (session := await _valor_session(conn)) is None:
        return None
    key = "expiry:" + ",".join(sorted(i["id"] for i in items))
    return await notices.request(conn, objective, kind="expiry", about_key=key,
                                 text=f"{REVIEW_HEAD}\n\n{listed}", session=session)  # fmt: skip
