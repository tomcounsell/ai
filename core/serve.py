"""The resident kernel: `python -m core serve`.

It runs until killed, under launchd. It holds the session lock
`kernel:<settings.machine>` for its life, so a second `serve` waits, and a
restart after a kill waits until Postgres ends the dead session.

On start it recovers (`recover`) what a killed kernel left:

- a turn with no `turn.ended` whose run is not live: its processes are
  reaped, and it ends `interrupted`;
- a call opened with no charge whose holder lock is free: charged at its
  estimate, marked estimated;
- the last working turn of a task that ended and was never collected: its
  signals are read again (`signals.recollect`, in a worker thread) and recorded; the
  broker's `request_id` makes a re-request return the first effect. A
  collection that raises is logged and the kernel starts; the task is
  collected by a job before it is stepped, parked like any job that fails;
- an intent of a kernel type with no outcome: reconciled;
- services a killed kernel left up: swept;
- a kernel merge with a rollout row and no `rollout.ended` that the
  running commit contains: ended `done` (`core/rollout.py`). When there is
  one, first each bridge holding its lock on code the running commit
  changed where it reaches the bridge is restarted (`restart_bridges`),
  then the dashboard (`com.valor.ui`), and the row names the jobs
  restarted and any that failed to.

Then it starts the gateway, listens on `valor_events`, and on each wake (a
row, or `settings.serve_tick_s` with none) binds every recorded message
(`intake.bind`), starts a job for each message's next reaction
(`reactions.pending`), and one for each heard message to be asked
whether it is meant for Valor (`intake.unaddressed`; both kept in
`reacting`, apart from the task jobs, so a task's step never waits on
one), requests the notices each task owes (`notices.owe`),
writes the end of each Meet call whose process is gone (`core.call.sweep`),
rolls the kernel forward to its own merges (`roll`), and schedules jobs
(`schedule`). A job is one step of one task
(`router.step`), a provisioning, or the collection recover could not
make; one job per
task at a time, and at most `settings.max_turns` harness jobs at once,
foreground first, then in queue order (`tasks.queue`: the order the
tasks became ready, their latest rows oldest first, moved by the writers'
placements); a clarify step (a question to Tom) is started whenever
it is ready, outside that count. A turn also holds one of the machine's turn slots
(`core/slot.py`), which `python -m core run` shares.

A task is stepped again when it moved, when its turn finished `idle`
(once the wake it set is due, if it set one, `session.asleep`; behind
every ready task that did not go idle, and among idle tasks the oldest
latest row first, so an idle task never holds the slot from other work, whatever its queue place), or when a row it did not write
lands on its stream (an answer, a steer, a stop, an effect's outcome); a
chat session only when a message wakes it or one of its tasks reports
(`session.chat_waiting`), or a wake it asked for falls due with no new
rows (`session.wake_due`), and its provisioning runs no setup and starts
no services. A step that failed is stepped again by the kernel once `router.retry_due`
says the delay after it has passed, and the task ends with a report at
`router.STEP_TRIES` failures in a row. A step that answers `parked` (a
merge whose facts git could not read, whose push has no answer yet, or
whose try again is not due) parks the task. A provisioning that failed is
tried again after `PROVISION_BACKOFF_S`, doubling, and at
`PROVISION_TRIES` failures the task ends with a report.

A job that cannot start its work (another process holds the task's
services, or the job raises before the task's own rows record why) parks
the task: it is tried again on the next row on its stream or the next
`serve_tick_s` wake, whichever comes first, and never in a loop. A wake's
failure in binding, notices, or scheduling is logged per task, and the
kernel goes on.

A merge of the kernel's own code (its outcome names the checkout's push
URL and branch) rolls the running kernel forward. One that changes only
`persona/`, `skills/`, `docs/`, `tests/` or top-level `*.md` is
fast-forwarded at once. Any other first holds `schedule` (every job but a
chat session's step) until every job
but the background turn's has ended (one `rollout.held` row when the hold
starts, which `health` reports, ended like a failed one), then cancels the background turn,
backs up the database when the merge changes `core/schema.sql` (`python -m
core backup`'s dump), fast-forwards the checkout, runs `uv sync --frozen`
when it changes `uv.lock` or `pyproject.toml`, runs the merged code's
migrate, writes `rollout.restarting`, and raises `rollout.Restart`, which
leaves `serve`; launchd starts the kernel again, and the new kernel's
start restarts each bridge the merge reached. A failed step writes
`rollout.failed`, steps the checkout (and its dependencies) back when it
had moved, lifts the hold, and is tried again on the next `serve_tick_s`
wake; after `rollout.NOTICE_AFTER` failures of one merge, Tom gets one
notice saying what failed.

An update request (`intake.request_update`) rolls the same way to the
branch's tip, fetched each wake it is open and not waiting: a tip the
started commit contains ends it `up_to_date` at once; any other is a
merge on the `updates` stream, its effect id the request id, and a merge
due with it is covered. A failed fetch is `rollout.failed` at `fetch` with
no sha, so the request stays open across a start and is fetched again, and
its notice says "I could not update my own system". A request asked in a
chat (`/update` in Valor's engineering room) gets one reply there when it
ends (`update:<request>`), and its failure notice goes there too.
"""

import asyncio
import dataclasses
import functools
import json
import os
import plistlib
import re
import shutil
import sys
import time
import traceback
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import sentry_sdk
from psycopg.types.json import Jsonb

from core import (
    backup,
    board,
    bridge,
    broker,
    credentials,
    db,
    git,
    health,
    intake,
    judgement,
    ledger,
    machine,
    notices,
    reactions,
    restart,
    rollout,
    router,
    routines,
    runs,
    session,
    signals,
    spending,
    tasks,
    verdicts,
    workspace,
)
from core import call as calls
from core.gateway import Gateway
from core.machine import State
from core.settings import settings

PROVISION_TRIES = 3
# A finished task's workspace is removed two hours after it merged, stopped
# or ended, and an open task's or chat session's after five days with
# nothing reaching it (`workspace.reclaim`, `idle`); what only the
# folder held of work that did not merge is kept in the shared cache
# (`workspace.keep`). Until then feedback on a merge and a restart of ended
# work use it; anything that reaches a reclaimed task and gives it a step
# provisions it again (`_wanted`), from its kept work or the target branch
# (`tasks.brief`, `_ready`). On the main Mac, 2026-10-16, 26 finished
# workspaces (67 GB) had filled the disk and stopped a client project's
# turn; on the Captain, 2026-12-17, 37 finished in one day (38 GB) and 65
# chat sessions never reclaimed left 3.1 GB free (Tom: "within hours if
# known for sure ... after 5 days of no activity").
RECLAIM_AFTER_S = 2 * 3600.0
IDLE_RECLAIM_AFTER_S = 5 * 86400.0
RECLAIM_EVERY_S = 600.0
# Under this many GB free on the home volume, each pass also removes the
# cargo `target/` of open tasks running nothing here, least recently active
# first, until it is back over (`Kernel.clear_targets`): on 2026-12-30 seven
# open tasks of one Rust project held 3 to 6 GB each between stages and
# filled the Pirate, whose Postgres then crash-looped.
LOW_DISK_GB = 20.0
PROVISION_BACKOFF_S = 60.0
HARNESS = {State.PLAN, State.CRITIQUE, State.BUILD, State.CHECKS, State.PATCH}
# Started whenever ready, outside `max_turns`: a question to Tom (clarify)
# never waits on the build of another task.
AT_ONCE = {State.JUDGE, State.CLARIFY, State.MERGE}
# A background step whose last row is older than this is served as foreground,
# in ready order (docs/routines.md, "Background work").
BACKGROUND_WAIT = timedelta(hours=1)
LABEL = "com.valor.kernel"
# A bridge's lock connection (`core.bridge.serve`): its channel, and its stamp.
BRIDGE_CONNECTION = re.compile(r"valor-([a-z]+)(?:@([0-9a-z]+))?")
# The connection in this database holding a bridge's lock, `%s` its key
# (a bigint lock is held as classid, its high half, objid, its low half).
LOCK_HOLDER = (
    "SELECT a.application_name FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid "
    "CROSS JOIN (SELECT hashtextextended(%s, 0) AS k) h "
    "WHERE l.locktype = 'advisory' AND l.granted AND l.objsubid = 1 "
    "AND l.database = (SELECT oid FROM pg_database WHERE datname = current_database()) "
    "AND a.datname = current_database() "
    "AND l.classid = ((h.k >> 32) & 4294967295)::oid AND l.objid = (h.k & 4294967295)::oid"
)
ROOT = Path(__file__).resolve().parent.parent
# The kernel's own rows: a database restart (`db.restarted`), a restart for
# a Python move (`kernel.restarting`), and the services it then restarted
# (`kernel.kicked`).
KERNEL_STREAM = "kernel"


def kernel_key() -> str:
    return f"kernel:{settings.machine}"


async def _try(conn, key: str) -> bool:
    got = await (
        await conn.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 0))", (key,))
    ).fetchone()
    return bool(got[0])


async def _unlock(conn, key: str) -> None:
    await conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (key,))


LAST_WORKING_ENDED = (
    "SELECT DISTINCT ON (e.task_id) e.task_id, e.payload, s.payload FROM events e "
    "JOIN events s ON s.task_id = e.task_id AND s.type = 'turn.started' "
    "AND s.payload->>'turn_id' = e.payload->>'turn_id' "
    "WHERE e.type = 'turn.ended' AND e.payload->>'outcome' <> 'preempted' "
    "AND s.payload->>'state' IS NOT NULL "
    "AND COALESCE((s.payload->>'fresh')::boolean, false) = false "
    "AND COALESCE((s.payload->>'compaction')::boolean, false) = false "
    "AND (%(task)s::text IS NULL OR e.task_id = %(task)s) "
    "ORDER BY e.task_id, e.id DESC"
)


async def recollect(conn, task_id: str, performers: router.PerformersFactory | None = None) -> str | None:
    """Collect the task's last working turn if it ended and was never
    collected. Returns the turn's id, or None when there is nothing to
    collect or a live run holds the task."""
    found = await (await conn.execute(LAST_WORKING_ENDED, {"task": task_id})).fetchone()
    if found is None:
        return None
    return await _recollect(conn, task_id, found[1], found[2], performers)


async def _recollect(
    conn, task_id: str, ended: dict[str, Any], started: dict[str, Any], performers
) -> str | None:
    turn_id = ended["turn_id"]
    collected = await (
        await conn.execute(
            "SELECT 1 FROM events WHERE task_id = %s AND type = 'turn.collected' AND payload->>'turn_id' = %s",
            (task_id, turn_id),
        )
    ).fetchone()
    if collected is not None:
        return None
    f = machine.fold(await ledger.read(conn, task_id))
    if f.legacy or f.calibration or f.state is State.MERGED:
        return None
    key = f"run:{task_id}"
    if not await _try(conn, key):
        return None
    try:
        b = await tasks.brief(conn, task_id)
        found = (
            await asyncio.to_thread(signals.recollect, b.workspace, turn_id)
            if b.workspace
            else signals.Signals()
        )
        await session.record(
            conn,
            task_id,
            turn_id,
            found,
            state=State(started["state"]),
            workspace=b.workspace,
            finished=ended.get("outcome") == "done" and not (ended.get("result") or {}).get("is_error"),
            brief=b,
            performers=performers(b) if performers else None,
        )
    finally:
        await _unlock(conn, key)
    return turn_id


async def recover(
    conn,
    performers: router.PerformersFactory | None = None,
    kernel_types: tuple[str, ...] = (
        "push_branch",
        "merge",
        "task.start",
        "task.answer",
        "task.steer",
        "task.stop",
        "task.used",
    ),
    *,
    checkout: Path | None = None,
    running: str | None = None,
    kick: Callable[[str], str | None] | None = None,
    setup: Callable[[], dict[str, list[str]]] | None = None,
    live: set[str] | None = None,
) -> dict[str, list]:
    """Settle what a killed kernel left. Returns what was done, by kind.
    With the kernel's `checkout` and the `running` commit, also ends the
    rollouts that commit contains (`rolled`); with `kick` too, when there
    is one to end, first restarts each bridge on code the running commit
    changed (`restart_bridges`, `bridges`), and with `setup`, checks this
    Mac's setup (`permissions.ensure`), recording both on those rows.
    With `live`, the tasks whose jobs this kernel runs, it settles only what
    a database restart left mid-life (`Kernel.regain`) and kills nothing:
    every session lock went with the old server, so a free lock no longer
    means a dead holder. It charges no call at its estimate, reaps no
    process and sweeps no service; a turn with no end, of a task not in
    `live`, ends `interrupted` only when none of its processes is running
    (`runs.turn_alive`)."""
    done: dict[str, list] = {
        "charged": [],
        "interrupted": [],
        "recollected": [],
        "uncollected": [],
        "reconciled": [],
        "swept": [],
        "bridges": [],
        "rolled": [],
        "kicked": [],
    }

    # Calls opened with no charge, whose holder is gone: the worst case.
    for task_id, call in (
        []
        if live is not None
        else await (
            await conn.execute(
                "SELECT o.task_id, o.payload FROM events o WHERE o.type IN ('gateway.opened', %s) "
                "AND NOT EXISTS (SELECT 1 FROM events c WHERE c.type = 'gateway.charged' "
                "AND c.payload->>'call_id' = o.payload->>'call_id') ORDER BY o.id",
                (tasks.LEGACY_OPENED,),
            )
        ).fetchall()
    ):
        holder = call.get("holder")
        if not holder or not await _try(conn, holder):
            continue
        try:
            await spending.charge(
                conn,
                task_id,
                call["call_id"],
                int(call.get("estimate_usd_micros") or 0),
                {"turn_id": call.get("turn_id"), "estimated": True, "reason": "kernel restarted"},
            )
            done["charged"].append(call["call_id"])
        finally:
            await _unlock(conn, holder)

    # Turns with no end whose run is not live.
    for task_id, turn_id in await (
        await conn.execute(
            "SELECT s.task_id, s.payload->>'turn_id' FROM events s WHERE s.type = 'turn.started' "
            "AND NOT EXISTS (SELECT 1 FROM events e WHERE e.task_id = s.task_id AND e.type = 'turn.ended' "
            "AND e.payload->>'turn_id' = s.payload->>'turn_id') ORDER BY s.id"
        )
    ).fetchall():
        key = f"run:{task_id}"
        if task_id in (live or ()) or not await _try(conn, key):
            continue
        try:
            if live is not None and await asyncio.to_thread(runs.turn_alive, turn_id):
                continue
            reaped = [] if live is not None else await asyncio.to_thread(runs.reap, turn_id)
            if live is None:
                reaped += await asyncio.to_thread(
                    runs.reap_sandboxed, f"valor.turn.{turn_id}", "valor.turn.none"
                )
            metered = await spending.turn_spent(conn, task_id, turn_id)
            async with conn.transaction():
                if reaped:
                    await ledger.append(
                        conn, task_id, "turn.reaped", {"turn_id": turn_id, "processes": reaped}
                    )
                await ledger.append(
                    conn,
                    task_id,
                    "turn.ended",
                    {
                        "turn_id": turn_id,
                        "outcome": "interrupted",
                        "returncode": None,
                        "result": {},
                        "reason": "kernel restarted" if live is None else "database restarted",
                        "metered_usd_micros": metered,
                    },
                )
            done["interrupted"].append(turn_id)
        finally:
            await _unlock(conn, key)

    # The last working turn of a task, ended and never collected. One whose
    # collection raises is logged and left for the kernel to try again.
    for task_id, ended, started in await (await conn.execute(LAST_WORKING_ENDED, {"task": None})).fetchall():
        if task_id in (live or ()):
            continue
        try:
            turn_id = await _recollect(conn, task_id, ended, started, performers)
        except Exception as exc:  # noqa: BLE001  one task's collection fails alone; the kernel starts
            _log(f"task {task_id}: collecting turn {ended['turn_id']} failed: {exc!r}")
            sentry_sdk.capture_exception(exc)
            done["uncollected"].append(task_id)
            continue
        if turn_id is not None:
            done["recollected"].append(turn_id)

    # Intents of a kernel type, or a chat session's task action, with no outcome.
    for effect_id in await broker.dangling(conn, list(kernel_types)):
        row = await (
            await conn.execute(
                "SELECT task_id FROM events WHERE type = 'effect.intent' AND payload->>'effect_id' = %s",
                (effect_id,),
            )
        ).fetchone()
        built = performers(await tasks.brief(conn, row[0])) if performers else broker.Performers()
        outcome = await broker.reconcile(conn, built, effect_id)
        if outcome is not None:
            done["reconciled"].append(effect_id)

    if live is not None:
        return done
    # Services a killed kernel left up.
    reaped = await workspace.sweep(conn, "", workspace.work_dir())
    by_task: dict[str, list] = {}
    for r in reaped:
        by_task.setdefault(r["task"], []).append(r)
    for task_id, processes in by_task.items():
        if not processes[0].get("orphan"):
            async with conn.transaction():
                await ledger.append(conn, task_id, "services.reaped", {"processes": processes})
    done["swept"] = reaped

    if checkout is not None and running is not None:
        try:
            ending = await _rolled(conn, checkout, running)
        except git.GitError as exc:
            _log(f"the kernel's checkout cannot be read; rollouts not ended: {exc}")
            sentry_sdk.capture_exception(exc)
            ending = []
        kicked: dict[str, dict] = {}
        acting = datetime.now(UTC).replace(microsecond=0)
        # Setup first: its `npm ci` rewrites the WhatsApp child's node_modules,
        # which a bridge restarted before it would be loading (VALOR-QF, #3698).
        if ending and setup is not None:
            kicked |= await _setup(setup)
        if ending and kick is not None:
            try:
                since = [
                    r[0]
                    for r in await (
                        await conn.execute(
                            "SELECT DISTINCT payload->>'from' FROM events WHERE type = 'rollout.restarting' "
                            "AND payload->>'effect_id' = ANY(%s) AND payload->>'from' IS NOT NULL",
                            ([p["effect_id"] for _, p in ending],),
                        )
                    ).fetchall()
                ]
                kicked |= await restart_bridges(conn, checkout, running, kick, since)
            except Exception as exc:  # noqa: BLE001  the bridges' restart never stops the kernel's start
                _log(f"the bridges were not restarted: {exc!r}")
                sentry_sdk.capture_exception(exc)
            done["bridges"] = sorted(kicked.get("restarted", {}))
        if ending:
            kicked |= await bridge_states(conn, kicked, acting)
        for task_id, payload in ending:
            async with conn.transaction():
                await ledger.append(conn, task_id, "rollout.ended", payload | kicked)
            done["rolled"].append(payload["effect_id"])
    if kick is not None:
        done["kicked"] = await kick_services(conn, kick)
    return done


async def kick_services(conn, kick: Callable[[str], str | None]) -> list[str]:
    """After a restart for a Python move (`Kernel.drain`), restart every
    other service of this Mac (`health.services`: the bridges, voice, email,
    the dashboard) once, onto the new interpreter, and write `kernel.kicked`
    naming them and any that failed. A routine's or the backup's job is not
    a service: each starts on the new interpreter at its next run."""
    due = await (
        await conn.execute(
            "SELECT 1 FROM events r WHERE r.task_id = %s AND r.type = 'kernel.restarting' "
            "AND NOT EXISTS (SELECT 1 FROM events k WHERE k.task_id = r.task_id "
            "AND k.type = 'kernel.kicked' AND k.id > r.id)",
            (KERNEL_STREAM,),
        )
    ).fetchone()
    if due is None:
        return []
    labels = [label for label in await asyncio.to_thread(health.services) if label != LABEL]
    failed = {}
    for label in labels:
        why = await asyncio.to_thread(kick, label)
        if why is not None:
            failed[label] = why
    kicked = [label for label in labels if label not in failed]
    await ledger.append(conn, KERNEL_STREAM, "kernel.kicked", {"kicked": kicked, "failed": failed})
    _log(
        f"restarted on the new python: {', '.join(kicked) or 'nothing'}"
        + (f"; failed: {failed}" if failed else "")
    )
    return kicked


async def _setup(setup: Callable[[], dict[str, list[str]]]) -> dict[str, dict]:
    """`setup`'s result, as the `setup` field of a `rollout.ended` row when
    it did anything. A failed check never stops the kernel or its update."""
    try:
        done = await asyncio.to_thread(setup)
    except Exception as exc:  # noqa: BLE001
        done = {"failed": [repr(exc)]}
    if done:
        _log(f"setup: {json.dumps(done)}")
    return {"setup": done} if done else {}


# How long an update's report waits for a bridge it restarted or installed
# to connect before naming it not connected.
BRIDGE_WAIT_S = 60.0


async def bridge_states(conn, done: dict[str, Any], after: datetime) -> dict[str, dict[str, str]]:
    """`bridges`, each installed bridge's state (`rollout.states`) for an
    update's `rollout.ended` row. `done` is what the update restarted and
    set up, from `after` on; a bridge among them is waited for, at most
    `BRIDGE_WAIT_S`, until it connects after `after` (its old process,
    killed by the restart, may still be connected; for a bridge of
    several parts, every part), else it is named not connected."""
    acted = [*(done.get("restarted") or {}), *(done.get("setup") or {}).get("fixed", [])]
    labels = {label: channel for channel, label in rollout.BRIDGES.items()}
    waiting = {labels[a.split(":")[0]] for a in acted if a.split(":")[0] in labels}
    deadline = time.monotonic() + BRIDGE_WAIT_S
    while True:
        found = await rollout.services(conn)
        for s in found:
            if s["name"] not in waiting:
                continue
            if s.get("parts"):  # every part reconnected since the restart
                s["parts"] = {p: v if v and v >= after else None for p, v in s["parts"].items()}
                s["since"] = min(s["parts"].values()) if all(s["parts"].values()) else None
            elif s["since"] and s["since"] < after:
                s["since"] = None
        down = {s["name"] for s in found if not s["since"]}
        if not (down & waiting) or time.monotonic() >= deadline:
            states = rollout.states(found)
            return {"bridges": states} if states else {}
        await asyncio.sleep(2)


def said(bridges: dict[str, str]) -> str:
    """The bridges' states as one sentence's clause."""
    return "; ".join(f"{name} {state}" for name, state in sorted(bridges.items()))


async def restart_bridges(
    conn, checkout: Path, running: str, kick: Callable[[str], str | None], since: list[str] = ()
) -> dict[str, dict]:
    """Restart each bridge holding its lock, `bridge:<channel>:<machine>`,
    in this database, whose start commit differs from `running` in code it
    runs (`rollout.stale`), one at a time, off the loop, then the voice job
    when the diff from a commit in `since` (what the rollouts rolled from)
    reaches it (`rollout.voice_stale`), then the dashboard's job
    (`rollout.UI`), which holds no connection to read, so it is kicked
    every time. Returns `restarted`, each label with the stamp
    it replaced (None when unstamped), and `restart_failed`, each label
    with why; empty ones left out."""
    live: list[tuple[str, str | None]] = []
    for channel in rollout.BRIDGES:
        row = await (await conn.execute(LOCK_HOLDER, (f"bridge:{channel}:{settings.machine}",))).fetchone()
        found = BRIDGE_CONNECTION.fullmatch(row[0] or "") if row else None
        if found and found[1] == channel:
            live.append((channel, found[2]))
            if found[2] == rollout.NO_HEAD:
                _log(f"the {channel} bridge could not read its head; it is not restarted")
    due = await git.threaded(rollout.stale, checkout, running, live) if live else set()
    restarted: dict[str, str | None] = {}
    failed: dict[str, str] = {}
    kicks = [(rollout.BRIDGES[channel], stamp) for channel, stamp in live if channel in due]
    if since and await git.threaded(rollout.voice_stale, checkout, running, list(since)):
        kicks.append((rollout.VOICE, None))
    for label, stamp in [*kicks, (rollout.UI, None)]:
        why = await git.threaded(kick, label)
        if why is None:
            restarted[label] = stamp
            _log(f"restarted {label}, started at {stamp}, for {running}")
        else:
            failed[label] = why
            _log(f"restarting {label} failed: {why}")
    return {k: v for k, v in (("restarted", restarted), ("restart_failed", failed)) if v}


async def _rolled(conn, checkout: Path, running: str) -> list[tuple[str, dict[str, Any]]]:
    """The `rollout.ended` rows owed, `(task, payload)`: one for every
    kernel merge with a `rollout.restarting` row, a `rollout.held` row, or
    a `rollout.failed` row naming a sha (an update's failed fetch names none), or
    covered by a restarting row, that has no `rollout.ended` and whose sha
    the running commit contains, `rolled_by` the merge whose restart
    covered it, or `by: started` when no restart names it (rolled by hand,
    or carried by a later restart). `recover` writes them."""
    ended = {
        r[0]
        for r in await (
            await conn.execute("SELECT payload->>'effect_id' FROM events WHERE type = 'rollout.ended'")
        ).fetchall()
    }
    named: dict[str, dict[str, Any]] = {}
    for task_id, type_, p in await (
        await conn.execute(
            "SELECT task_id, type, payload FROM events "
            "WHERE type IN ('rollout.restarting', 'rollout.failed', 'rollout.held') ORDER BY id"
        )
    ).fetchall():
        if type_ == "rollout.restarting":
            named[p["effect_id"]] = {"task": task_id, "sha": p["sha"], "own": True}
            for c in p.get("covers") or []:
                if not named.get(c["effect_id"], {}).get("own"):
                    named[c["effect_id"]] = {"task": c["task_id"], "sha": c["sha"], "by": p["effect_id"]}
        elif p["sha"]:
            named.setdefault(p["effect_id"], {"task": task_id, "sha": p["sha"]})
    open_ = {e: v for e, v in named.items() if e not in ended}
    if not open_:
        return []

    def contained() -> set[str]:
        return {e for e, v in open_.items() if git.is_ancestor(checkout, v["sha"], running)}

    held = await git.threaded(contained)
    rolled = []
    for effect_id, v in open_.items():
        if effect_id not in held:
            continue
        payload: dict[str, Any] = {"effect_id": effect_id, "outcome": "done", "head": running}
        if v.get("by") and (v["by"] in held or v["by"] in ended):
            payload["rolled_by"] = v["by"]
        elif not v.get("own"):
            payload["by"] = "started"
        rolled.append((v["task"], payload))
    return rolled


# The kernel's merge outcomes not yet ended, oldest first.
# Tasks with a provisioned workspace not removed since: the kernel's
# provisioning writes a row, a start with `--project` (and a routine run's)
# the task's document.
RECLAIMABLE = (
    "SELECT d.id FROM documents d WHERE d.kind = 'task' AND (d.body->>'mirror' IS NOT NULL OR EXISTS ("
    "SELECT 1 FROM events p WHERE p.task_id = d.id AND p.type = 'workspace.provisioned')) "
    f"AND NOT {workspace.removed('d.id')}"
)
MERGE_OUTCOMES = (
    "SELECT o.id, o.task_id, o.payload->>'effect_id', o.payload->'result' FROM events o "
    "JOIN events i ON i.type = 'effect.intent' AND i.payload->>'effect_id' = o.payload->>'effect_id' "
    "LEFT JOIN events h ON h.type = 'effect.held' AND h.payload->>'effect_id' = o.payload->>'effect_id' "
    "WHERE o.type = 'effect.outcome' AND o.payload @> '{\"kind\": \"done\"}' "
    "AND COALESCE(i.payload->>'action_type', h.payload->>'action_type') = 'merge' "
    "AND NOT EXISTS (SELECT 1 FROM events e WHERE e.type = 'rollout.ended' "
    "AND e.payload->>'effect_id' = o.payload->>'effect_id') ORDER BY o.id"
)
# The update requests asked in a chat that ended with no report yet: id,
# the chat, the `rollout.ended` payload, and the `rollout.restarting` one.
UNREPLIED = (
    "SELECT r.payload->>'request_id', r.payload->'reply', e.payload, s.payload FROM events r "
    "JOIN events e ON e.type = 'rollout.ended' AND e.payload->>'effect_id' = r.payload->>'request_id' "
    "LEFT JOIN events s ON s.type = 'rollout.restarting' AND s.payload->>'effect_id' = r.payload->>'request_id' "
    "WHERE r.task_id = 'updates' AND r.type = 'update.requested' AND r.payload ? 'reply' "
    "AND NOT EXISTS (SELECT 1 FROM events n WHERE ((n.task_id = 'updates' AND n.type = 'notice.requested') "
    "OR (n.type = 'child.reported' AND n.payload->>'from' = 'updates')) "
    "AND n.payload->>'about_key' = 'update:' || (r.payload->>'request_id')) ORDER BY r.id"
)


class Kernel:
    """The jobs this process runs, and what each task last saw."""

    def __init__(
        self,
        gateway: Gateway,
        runners: Mapping[State | machine.Check, router.Runner],
        performers: router.PerformersFactory | None,
        dsn: str,
        uncollected: set[str] | None = None,
        *,
        checkout: Path | None = None,
        started: str | None = None,
        migrate: Callable[[str], None] | None = None,
        credential: str | Path | None = None,
        sync: Callable[[], None] | None = None,
        backup: Callable[[str], None] | None = None,
        setup: Callable[[], dict[str, list[str]]] | None = None,
        judgement_port: judgement.JudgementPort | None = None,
    ):
        self.gateway, self.runners, self.performers, self.dsn = gateway, runners, performers, dsn
        # The checkout this process runs from and its commit then; with no
        # checkout, nothing is rolled.
        self.checkout, self.started, self.credential = checkout, started, credential
        self.migrate = migrate or (functools.partial(rollout.migrate, checkout) if checkout else None)
        self.sync = sync or (functools.partial(rollout.sync, checkout, settings.uv) if checkout else None)
        self.backup = backup or _backup
        self.setup = setup  # every update's check of this Mac's setup (`permissions.ensure`)
        self.restart_due: rollout.Merge | None = None  # holds `schedule` until the jobs end
        # The interpreter this process started on; when Homebrew moves it,
        # `drain` restarts the kernel once its jobs end.
        self.python = os.path.realpath(sys.executable)
        self.python_moved = False
        # This Mac's open restart request (`core/restart.py`): holds `schedule`.
        self.restarting: dict[str, Any] | None = None
        self.judged: set[str] = set()  # merge effects contained in `started`, or not the kernel's
        self.waiting: set[str] = set()  # failed since the last `serve_tick_s` wake
        self.failures: dict[str, int] = {}  # failed tries of each merge's rollout in this process
        self.backed_up: set[str] = set()  # merges whose database backup this process took
        # Tasks whose ended turn recover could not collect: collected by a
        # job before the task is stepped.
        self.uncollected: set[str] = set(uncollected or ())
        self.jobs: dict[str, asyncio.Task] = {}
        # Reaction jobs by `received_id` (`core/reactions.py`), apart from
        # `jobs`: a task's step is scheduled while its message's reaction is
        # judged. A job that raised is asked again on a later wake.
        self.judgement_port = judgement_port
        self.reacting: dict[str, asyncio.Task] = {}
        self.harness: set[str] = set()  # the foreground tasks whose harness jobs run
        self.background: set[str] = set()  # the background tasks whose harness jobs run
        self.services: dict[str, router._Services] = {}
        self.swept: set[str] = set()
        self.seen: dict[str, int] = {}  # the latest row a step of the task read or wrote
        # Each open task's latest row when it was last read for a step: its
        # place in the queue, so a running task keeps the row it started at.
        self.since: dict[str, int] = {}
        # Tasks whose job could not start its work, with the latest row then:
        # tried again on a newer row or the next `serve_tick_s` wake.
        self.parked: dict[str, int] = {}
        # Tasks whose last step went idle: they queue behind every other
        # ready task of their kind, and rotate among themselves by latest row,
        # so an idle task never holds a slot by its queue place.
        self.idle: set[str] = set()
        self.parked_at = time.monotonic()
        self.reclaimed_at = float("-inf")
        self.wake = asyncio.Event()

    async def tick(self, conn) -> None:
        """One wake: bind, owe, roll, schedule. A failure for one task is logged,
        and the others go on."""
        now = time.monotonic()
        if now - self.parked_at >= settings.serve_tick_s:
            self.parked.clear()
            self.waiting.clear()
            self.parked_at = now
        await intake.bind(conn)
        try:
            await self.react(conn)
        except Exception as exc:  # noqa: BLE001  the reactions are read again on the next wake
            _log(f"reactions failed: {exc!r}")
            sentry_sdk.capture_exception(exc)
        for task_id in await self.active(conn):
            try:
                await notices.owe(conn, task_id)
            except Exception as exc:  # noqa: BLE001  one task's notice fails alone
                _log(f"task {task_id}: notices failed: {exc!r}")
                sentry_sdk.capture_exception(exc)
        try:
            await board.owe(conn)
        except Exception as exc:  # noqa: BLE001  the boards are read again on the next wake
            _log(f"decision boards failed: {exc!r}")
            sentry_sdk.capture_exception(exc)
        try:
            for ended in await calls.sweep(conn):
                _log(f"call {ended}: its process was gone, so its end is written")
        except Exception as exc:  # noqa: BLE001  the calls are read again on the next wake
            _log(f"calls failed: {exc!r}")
            sentry_sdk.capture_exception(exc)
        try:
            await self.hold(conn)
        except Exception as exc:  # noqa: BLE001  the request is read again on the next wake
            _log(f"restart hold failed: {exc!r}")
            sentry_sdk.capture_exception(exc)
        try:
            await self.drain(conn)
            await self.roll(conn)
        except rollout.Restart:
            raise
        except Exception as exc:  # noqa: BLE001  a rollout's failure leaves the wake to schedule
            self.restart_due = None
            _log(f"rollout failed: {exc!r}")
            sentry_sdk.capture_exception(exc)
        await self.schedule(conn)
        try:
            await self.reclaim(conn)
        except Exception as exc:  # noqa: BLE001  a removal that fails is tried on the next pass
            _log(f"workspace reclaim failed: {exc!r}")
            sentry_sdk.capture_exception(exc)

    async def reclaim(self, conn) -> None:
        """Every `RECLAIM_EVERY_S`, remove the workspace of each task that
        finished `RECLAIM_AFTER_S` ago, or has been idle
        `IDLE_RECLAIM_AFTER_S` (`idle`), and runs no job here,
        then the copies of Chrome.app its launches left
        (`workspace.chrome_clones`). An open task keeps its services until
        it settles, so an idle one is settled first."""
        if time.monotonic() - self.reclaimed_at < RECLAIM_EVERY_S:
            return
        self.reclaimed_at = time.monotonic()
        now = datetime.now(UTC)
        before = now - timedelta(seconds=RECLAIM_AFTER_S)
        idle_before = now - timedelta(seconds=IDLE_RECLAIM_AFTER_S)
        for (task_id,) in await (await conn.execute(RECLAIMABLE)).fetchall():
            b = await tasks.brief(conn, task_id)
            if task_id in self.jobs or not b.mirror:
                continue
            root = Path(b.mirror).parent

            async def quiet(rows, root=root) -> bool:
                return await idle(conn, rows, idle_before, root)

            if task_id in self.services:
                if not await quiet(await ledger.read(conn, task_id)):
                    continue
                await self.settle(task_id)
            try:
                why = await workspace.reclaim(
                    conn, task_id, by="kernel", via="serve", before=before, idle=quiet
                )
            except Exception as exc:  # noqa: BLE001  one task's removal fails alone; tried on the next pass
                _log(f"task {task_id}: workspace reclaim failed: {exc!r}")
                sentry_sdk.capture_exception(exc)
                continue
            if why:
                _log(f"task {task_id}: removed its {why} workspace")
        if free_gb() < LOW_DISK_GB:
            await self.clear_targets(conn)
        if gone := await git.threaded(workspace.chrome_clones):
            _log(f"removed {len(gone)} copies of Chrome.app its launches left")

    async def clear_targets(self, conn) -> None:
        """Remove the cargo `target/` of each task with a workspace and no
        job or services here, the one with the oldest latest row (other than
        a quiet one) first, until `LOW_DISK_GB` are free
        (`workspace.clear_target`). Its next build compiles from scratch."""

        def busy(task_id: str) -> bool:
            return task_id in self.jobs or task_id in self.services

        found = []
        for (task_id,) in await (await conn.execute(RECLAIMABLE)).fetchall():
            b = await tasks.brief(conn, task_id)
            if busy(task_id) or not b.mirror or not (Path(b.mirror).parent / "target").is_dir():
                continue
            rows = await ledger.read(conn, task_id)
            last = max((r["at"] for r in rows if not ledger.quiet(r)), default=None)
            found.append((last is not None, last, task_id))
        for *_, task_id in sorted(found):
            if free_gb() >= LOW_DISK_GB:
                break
            try:
                size = await workspace.clear_target(
                    conn, task_id, busy=lambda t=task_id: busy(t), by="kernel", via="serve"
                )
            except Exception as exc:  # noqa: BLE001  one task's removal fails alone; tried on the next pass
                _log(f"task {task_id}: cargo target removal failed: {exc!r}")
                sentry_sdk.capture_exception(exc)
                continue
            if size is not None:
                _log(f"task {task_id}: removed its cargo target ({size / 1e9:.1f} GB), disk low")

    async def react(self, conn) -> None:
        """A job of its own for each message's next reaction not already
        being written (`reactions.pending`), and for each heard message
        still to be asked whether it is meant for Valor (`intake.address`)."""
        due = [(i["row"]["received_id"], self._react, i) for i in await reactions.pending(conn)]
        if self.judgement_port is not None:
            due += [(f"addressed:{i['id']}", self._address, i) for i in await intake.unaddressed(conn)]
        for key, run, item in due:
            if key in self.reacting:
                continue
            job = asyncio.create_task(run(item))
            self.reacting[key] = job

            def finished(job, key=key):
                self.reacting.pop(key, None)
                if not job.cancelled() and (e := job.exception()) is not None:
                    _log(f"reaction job for message {key}: {e!r}")
                    sentry_sdk.capture_exception(e)

            job.add_done_callback(finished)

    async def _react(self, item: dict[str, Any]) -> None:
        async with await db.connect(self.dsn) as conn:
            await reactions.react(self.judgement_port, conn, item, self.dsn)

    async def _address(self, item: dict[str, Any]) -> None:
        async with await db.connect(self.dsn) as conn:
            await intake.address(self.judgement_port, conn, item, self.dsn)

    async def drain(self, conn) -> None:
        """When Homebrew moved the interpreter this process runs on, hold new
        jobs but chat sessions' steps (`schedule`), and once only background turns run, cancel them,
        write `kernel.restarting` and raise `rollout.Restart`: launchd starts
        the kernel on the new interpreter, and its start restarts this Mac's
        other services (`kick_services`). The nightly's `kickstart -k`
        killed running work instead."""
        if not self.python_moved:
            now = os.path.realpath(sys.executable)
            if now == self.python:
                return
            self.python_moved = True
            _log(f"python moved from {self.python} to {now}: restarting once the running jobs end")
        if self._holding():
            return
        running = [self.jobs[t] for t in self.background if t in self.jobs]
        for job in running:
            job.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        await ledger.append(
            conn, KERNEL_STREAM, "kernel.restarting", {"reason": "python", "from": self.python}
        )
        raise rollout.Restart("python moved")

    async def regain(self, conn) -> None:
        """After the database came back from losing every session: re-take
        each task's `services:<task>` (a handle refused it is closed, and the
        task's next step opens one), then settle what the outage ended
        without killing anything (`recover` with `live`)."""
        for task_id, services in list(self.services.items()):
            if not await services.claim():
                self.services.pop(task_id, None)
                await services.close()
        done = await recover(conn, self.performers, live=set(self.jobs))
        self.uncollected |= set(done["uncollected"])
        _log(f"after the database came back: {json.dumps({k: len(v) for k, v in done.items()})}")

    async def hold(self, conn) -> None:
        """While this Mac's restart request is open, hold new jobs
        (`schedule`) and let running ones end; once only background turns
        run and the request is `restart.CANCEL_AFTER` old, cancel them; when
        no job runs, write `restart.drained` (`core/restart.py`)."""
        self.restarting = await restart.open_request(conn)
        if self.restarting is None or self.restarting["drained"] or self._holding():
            return
        running = [self.jobs[t] for t in self.background if t in self.jobs]
        if running and datetime.now(UTC) - self.restarting["at"] < restart.CANCEL_AFTER:
            return
        for job in running:
            job.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        await restart.drained(conn, self.restarting["request_id"], len(running))
        _log(f"restart {self.restarting['request_id']}: drained, {len(running)} background turns cancelled")

    def _holding(self) -> bool:
        """A job other than a background turn's is running."""
        return any(t not in self.background for t in self.jobs)

    async def roll(self, conn) -> None:
        """Roll the kernel forward to its due merge, if any (module
        docstring). Git runs off the loop; a wake with nothing new runs none."""
        if self.checkout is None or self.started is None:
            return
        await self._replied(conn)
        if self.restart_due is not None and self._holding():
            return
        merges = []
        for row, task_id, effect_id, result in await (await conn.execute(MERGE_OUTCOMES)).fetchall():
            if effect_id in self.judged:
                continue
            m = rollout.Merge.of(row, task_id, effect_id, result)
            if m is None:
                self.judged.add(effect_id)
            else:
                merges.append(m)
        request = await (await conn.execute(intake.OPEN_UPDATE)).fetchone()
        if request is not None and request[1] not in self.waiting:
            row, request_id = request
            try:
                url, branch, tip = await git.threaded(rollout.tip, self.checkout, self.credential)
            except (git.GitError, credentials.CredentialError) as exc:
                # No sha: nothing was fetched, so a start leaves the request open (`_rolled`).
                m = rollout.Merge(request_id, intake.UPDATES, row, "", "", "")
                await self._failed(conn, m, ["fetch"], "fetch", str(exc))
                return
            m = rollout.Merge(request_id, intake.UPDATES, row, url, branch, tip)
            if await git.threaded(git.is_ancestor, self.checkout, tip, self.started):
                acting = datetime.now(UTC).replace(microsecond=0)
                checked = await _setup(self.setup) if self.setup else {}
                checked |= await bridge_states(conn, checked, acting)
                await self._ended(conn, m, outcome="up_to_date", sha=tip, **checked)
            else:
                merges = sorted([*merges, m], key=lambda x: x.row)
        retry = self.restart_due is not None
        self.restart_due = None
        if not merges or (not retry and all(m.effect_id in self.waiting for m in merges)):
            return
        try:
            due, judged = await git.threaded(rollout.judge, self.checkout, self.started, merges)
        except git.GitError as exc:
            # The failure is the newest merge's to the checkout's origin URL
            # and branch, read from its files alone; no task's when unread.
            try:
                origin = await git.threaded(git.origin, self.checkout)
            except git.GitError:
                origin = None
            # An update request is never blamed for a merge's failure.
            ours = [m for m in merges if m.task_id != intake.UPDATES and (m.remote, m.branch) == origin]
            if ours:
                await self._failed(conn, ours[-1], ["fetch"], "fetch", str(exc))
            else:
                self.waiting.update(m.effect_id for m in merges)  # tried again on the next tick
                _log(f"the kernel's checkout cannot be read; no merge rolled: {exc}")
                sentry_sdk.capture_exception(exc)
            return
        self.judged.update(judged)
        if not due or (not retry and all(m.effect_id in self.waiting for m in due)):
            return
        plan = await git.threaded(rollout.prepare, self.checkout, self.started, due, self.credential)
        for m in plan.superseded:
            await self._ended(
                conn, m, outcome="superseded", sha=m.sha, reason=f"{m.sha} is not on {m.branch}"
            )
        m = plan.target
        if m is None:
            return
        if plan.failed is not None:
            await self._failed(conn, m, plan.steps, *plan.failed)
            return
        if plan.restart:
            if self._holding():
                self.restart_due = m
                await self._held(conn, m)
                return
            await self._apply(conn, plan)
            return
        steps = [*plan.steps, "fast-forward"]
        try:
            before, head = await git.threaded(rollout.fast_forward, self.checkout, m.sha)
        except git.GitError as exc:
            await self._failed(conn, m, steps, "fast-forward", str(exc))
            return
        await self._ended(conn, m, outcome="done", head=head, steps=steps, **{"from": before})
        for c in plan.covered:
            await self._ended(conn, c, outcome="done", head=head, rolled_by=m.effect_id)
        _log(f"rolled out {m.sha} with no restart")

    async def _held(self, conn, m: rollout.Merge) -> None:
        """One `rollout.held` row when the merge starts to hold new jobs:
        none while its latest held, failed or restarting row is a held one,
        so a kernel restarted mid-hold keeps the hold's first time, which
        `health` reads."""
        _log(f"rollout of {m.sha}: holding new jobs until the running ones end")
        latest = await (
            await conn.execute(
                "SELECT type FROM events WHERE type IN ('rollout.held', 'rollout.failed', 'rollout.restarting') "
                "AND payload @> %s ORDER BY id DESC LIMIT 1",
                (Jsonb({"effect_id": m.effect_id}),),
            )
        ).fetchone()
        if latest is None or latest[0] != "rollout.held":
            async with conn.transaction():
                await ledger.append(conn, m.task_id, "rollout.held", {"effect_id": m.effect_id, "sha": m.sha})

    async def _apply(self, conn, plan: rollout.Plan) -> None:
        """Cancel the background turns, back up, fast-forward, sync, migrate,
        and raise `Restart`; every other job has ended."""
        m = plan.target
        running = [self.jobs[t] for t in self.background if t in self.jobs]
        for job in running:
            job.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        steps = list(plan.steps)
        database = psycopg.conninfo.conninfo_to_dict(self.dsn).get("dbname") or settings.database
        if plan.backup and m.effect_id not in self.backed_up:
            steps.append("backup")
            try:
                await git.threaded(self.backup, database)
            except Exception as exc:  # noqa: BLE001  any failure of the backup is the rollout's
                await self._failed(conn, m, steps, "backup", str(exc))
                return
            self.backed_up.add(m.effect_id)
        steps.append("fast-forward")
        try:
            before, _ = await git.threaded(rollout.fast_forward, self.checkout, m.sha)
        except git.GitError as exc:
            await self._failed(conn, m, steps, "fast-forward", str(exc))
            return
        for step, run in (("dependencies", self.sync if plan.sync else None), ("migrate", self.migrate)):
            if run is None:
                continue
            steps.append(step)
            try:
                await git.threaded(run, *([database] if step == "migrate" else []))
            except Exception as exc:  # noqa: BLE001  any failure of the merged code's step is the rollout's
                mixed = await self._step_back(before, m.sha, plan.sync)
                await self._failed(conn, m, steps, step, str(exc), mixed=mixed)
                return
        covers = [{"effect_id": c.effect_id, "task_id": c.task_id, "sha": c.sha} for c in plan.covered]
        async with conn.transaction():
            await ledger.append(
                conn,
                m.task_id,
                "rollout.restarting",
                {
                    "effect_id": m.effect_id,
                    "sha": m.sha,
                    "from": self.started,
                    "steps": steps,
                    "covers": covers,
                },
            )
        _log(f"rollout of {m.sha}: restarting")
        raise rollout.Restart(m.sha)

    async def _step_back(self, before: str | None, sha: str, synced: bool) -> bool:
        """The checkout back to `before`, and its dependencies synced to it
        again when the rollout synced them; whether it is left mixed."""
        try:
            mixed = await git.threaded(rollout.step_back, self.checkout, before, sha)
        except git.GitError:
            return True
        if synced and not mixed:
            try:
                await git.threaded(self.sync)
            except Exception:  # noqa: BLE001  a failed sync back leaves the environment mixed
                return True
        return mixed

    async def _ended(self, conn, m: rollout.Merge, **payload) -> None:
        async with conn.transaction():
            await ledger.append(conn, m.task_id, "rollout.ended", {"effect_id": m.effect_id, **payload})

    async def _failed(
        self, conn, m: rollout.Merge, steps: list[str], step: str, reason: str, *, mixed: bool = False
    ) -> None:
        """A `rollout.failed` row when the step or reason changed, or a hold
        or restart came since the last one; the
        merge's one notice once it has failed `rollout.NOTICE_AFTER` times,
        and one more when the kernel is left on mixed code. Tried again on
        the next `serve_tick_s` wake."""
        self.waiting.add(m.effect_id)
        self.failures[m.effect_id] = tries = self.failures.get(m.effect_id, 0) + 1
        _log(f"rollout of {m.sha} (effect {m.effect_id}) failed at {step}: {reason}")
        latest = await (
            await conn.execute(
                "SELECT type, payload FROM events "
                "WHERE type IN ('rollout.held', 'rollout.failed', 'rollout.restarting') "
                "AND payload->>'effect_id' = %s ORDER BY id DESC LIMIT 1",
                (m.effect_id,),
            )
        ).fetchone()
        latest = latest[1] if latest is not None and latest[0] == "rollout.failed" else None
        update, where = m.task_id == intake.UPDATES, {}
        if update and (tries >= rollout.NOTICE_AFTER or mixed):
            # An update asked in the room is reported to the room's session,
            # as its sender may not be Tom.
            asked = await (
                await conn.execute(
                    "SELECT payload->'reply' FROM events WHERE task_id = %s AND type = 'update.requested' "
                    "AND payload->>'request_id' = %s",
                    (intake.UPDATES, m.effect_id),
                )
            ).fetchone()
            if asked and asked[0]:
                where = {"session": await intake.session_for(conn, asked[0]["channel"], asked[0]["chat_id"])}
        async with conn.transaction():
            if mixed or latest is None or (latest.get("step"), latest.get("reason")) != (step, reason):
                await ledger.append(
                    conn,
                    m.task_id,
                    "rollout.failed",
                    {"effect_id": m.effect_id, "sha": m.sha, "step": step, "reason": reason, "steps": steps}
                    | ({"mixed": True} if mixed else {}),
                )
            if tries >= rollout.NOTICE_AFTER:
                await notices.request(
                    conn,
                    m.task_id,
                    kind="rollout",
                    about_key=f"rollout:{m.effect_id}",
                    text=notices.lead(
                        await notices.headline(conn, m.task_id), _rollout_text(step, tries, update)
                    ),
                    **where,
                )
            if mixed:
                await notices.request(
                    conn,
                    m.task_id,
                    kind="rollout",
                    about_key=f"rollout:{m.effect_id}:mixed",
                    text=notices.lead(
                        await notices.headline(conn, m.task_id),
                        ("updating my own system" if update else "it is merged, but putting it live")
                        + " failed partway and I could not undo it, so my system now runs a mix of old and "
                        f"new code. I try again every {settings.serve_tick_s:g} seconds.",
                    ),
                    **where,
                )

    async def _replied(self, conn) -> None:
        """One report to the room's session for each update asked there
        that ended, under `update:<request>`, so a restart never makes it
        twice; the session tells the room."""
        for request_id, reply, ended, restarting in await (await conn.execute(UNREPLIED)).fetchall():
            start = ended.get("from") or (restarting or {}).get("from")
            if ended.get("outcome") == "up_to_date":
                text = f"I am already up to date, at {ended['sha'][:12]}."
            elif ended.get("outcome") == "done":
                head = ended["head"][:12]
                text = (
                    f"I updated my own system from {start[:12]} to {head}." if start else f"I run {head} now."
                )
                if ended.get("restarted"):
                    text += f" Restarted: {', '.join(sorted(ended['restarted']))}."
                if ended.get("restart_failed"):
                    text += f" Not restarted: {', '.join(sorted(ended['restart_failed']))}."
            else:
                text = f"The update ended {ended.get('outcome')}: {ended.get('reason') or 'no reason given'}."
            if ended.get("bridges"):
                text += f" Bridges: {said(ended['bridges'])}."
            await notices.request(
                conn,
                intake.UPDATES,
                kind="update",
                about_key=f"update:{request_id}",
                text=f"Your /update in this chat (message {reply['message_id']}): {text}",
                session=await intake.session_for(conn, reply["channel"], reply["chat_id"]),
            )

    async def active(self, conn) -> list[str]:
        rows = await (
            await conn.execute(
                "SELECT t.task_id FROM events t WHERE t.type = 'task.started' AND NOT EXISTS ("
                "SELECT 1 FROM events s WHERE s.task_id = t.task_id AND s.type = 'task.stopped') "
                "ORDER BY t.id"
            )
        ).fetchall()
        return [r[0] for r in rows]

    async def schedule(self, conn) -> None:
        ready: list[tuple[bool, int, str]] = []
        active = await self.active(conn)
        for task_id in [t for t in self.services if t not in active and t not in self.jobs]:
            # Stopped since its last step: its services stop and its lock is released.
            try:
                await self.settle(task_id)
            except Exception as exc:  # noqa: BLE001  one task's settling fails alone
                _log(f"task {task_id}: settling failed: {exc!r}")
                sentry_sdk.capture_exception(exc)
        if self.restarting is not None:
            return  # this Mac restarts once drained: no new job until the running ones end
        # A merge or a moved interpreter waiting on the running jobs starts
        # no task's job, but a chat session is still answered: on the Bald,
        # 2026-12-17, one eight-hour build turn left Tom's chat unanswered.
        chats_only = self.restart_due is not None or self.python_moved
        open_ids: list[str] = []
        for task_id in active:
            if task_id in self.jobs:
                open_ids.append(task_id)
                continue
            try:
                found = await self._ready(conn, task_id, chats_only=chats_only)
            except Exception as exc:  # noqa: BLE001  one task's scheduling fails alone
                _log(f"task {task_id}: scheduling failed: {exc!r}")
                sentry_sdk.capture_exception(exc)
                continue
            if found is False:
                continue
            open_ids.append(task_id)
            if found is not None:
                ready.append(found)
        # Foreground before background, then queue order, up to the limit; a
        # task whose last step went idle goes behind the rest, oldest latest
        # row first (`self.idle`). The queue's order is the order the tasks
        # became ready, their latest rows oldest first, so a task's step that
        # wrote rows goes behind one ready since; a task not read yet goes
        # last, in start order (Cowboy, 2026-12-18: by start order, a fresh
        # task waited five hours behind older tasks stepping again).
        order = sorted(open_ids, key=lambda t: (t not in self.since, self.since.get(t, 0)))
        positions = tasks.queue(order, await tasks.moves(conn, open_ids))
        free = settings.max_turns - len(self.harness) - len(self.background)

        def key(r: tuple[bool, int, str]) -> tuple:
            idle = r[2] in self.idle
            return (r[0], idle, r[1] if idle else positions.get(r[2], len(positions)), r[2])

        ranked = sorted(ready, key=key)
        for i, (background, latest, task_id) in enumerate(ranked[: max(free, 0)]):
            _log(f"task {task_id}: step started, queue position {i + 1} of {len(ranked)} ready")
            (self.background if background else self.harness).add(task_id)
            self._start(task_id, self._step(task_id, latest), latest)

    async def _ready(
        self, conn, task_id: str, *, chats_only: bool = False
    ) -> tuple[bool, int, str] | bool | None:
        """Start the task's job if it has one now; a harness step is
        returned instead, for `schedule` to choose: foreground before
        background, then queue order. False: the task is closed (merged,
        ended, stopped, calibration, or legacy) and has no queue place.
        With `chats_only`, a task that is not a chat session starts nothing."""
        if chats_only and not (await tasks.brief(conn, task_id)).chat:
            return None
        rows = await ledger.read(conn, task_id)
        f = machine.fold(rows)
        if f.legacy or f.calibration or f.state in tasks.TERMINAL:
            self.since.pop(task_id, None)
            await self.settle(task_id)
            return False
        last = max((r for r in rows if not ledger.quiet(r)), key=lambda r: r["id"], default=None)
        latest = last["id"] if last else 0
        self.since[task_id] = latest
        if task_id in self.parked:
            if latest <= self.parked[task_id]:
                return None
            del self.parked[task_id]
        if task_id in self.uncollected:
            self._start(task_id, self._recollect(task_id), latest)
            return None
        b = await tasks.brief(conn, task_id)
        if b.project and not b.workspace:
            if _provision_due(rows) and _wanted(rows, f, b.chat):
                self._start(task_id, self._provision(task_id, b.project.get("name")), latest)
            return None
        if not router.has_step(rows, f, b.chat):
            return None  # a chat session waits for the chat or its tasks, not its own outcomes
        if latest <= self.seen.get(task_id, 0) and not (router.retry_due(rows) or session.wake_due(rows)):
            return None
        if f.state in AT_ONCE:
            self._start(task_id, self._step(task_id, latest), latest)
        elif f.state in HARNESS:
            # Background waits behind foreground, but not for an urgent fix nor
            # past `BACKGROUND_WAIT` after its last row, then it takes its place
            # in ready order (Cowboy, 2026-12-31: three act-at-once fixes had no
            # step for 11.5 hours behind a steady stream of foreground steps).
            waited = last is not None and datetime.now(UTC) - last["at"] > BACKGROUND_WAIT
            background = await tasks.background(conn, task_id) and not (
                waited or await tasks.urgent(conn, task_id)
            )
            return (background, latest, task_id)
        return None

    def _start(self, task_id: str, coro, latest: int) -> None:
        job = asyncio.create_task(coro)
        self.jobs[task_id] = job

        def finished(_):
            self.jobs.pop(task_id, None)
            self.harness.discard(task_id)
            self.background.discard(task_id)
            if not job.cancelled() and (e := job.exception()) is not None:
                _log(f"task {task_id}: job failed: {e!r}")
                sentry_sdk.capture_exception(e)
                self.parked[task_id] = latest
            self.wake.set()

        job.add_done_callback(finished)

    async def _recollect(self, task_id: str) -> None:
        """Collect the turn recover could not; a failure parks the task."""
        async with await db.connect(self.dsn) as conn:
            await recollect(conn, task_id, self.performers)
        self.uncollected.discard(task_id)

    async def _provision(self, task_id: str, name: str | None) -> None:
        """Provision a task started by message, off the loop. A failure is a
        `workspace.failed` row, tried again when `_provision_due`; the one
        that makes `PROVISION_TRIES` ends the task (`task.ended`, kind
        `provision`), and Tom gets a report.

        Under `provision:<task>`, the lock the only writer of
        `workspace.provisioned` holds, the condition `_ready` scheduled this
        on is read again: a job that waited on the lock does nothing once the
        task was stopped, ended, provisioned, or failed with no try due. A task
        directory found then is a provisioning that died (a killed kernel):
        it is removed, with what it left running, and made again; its ports
        are free to choose again."""
        async with await db.connect(self.dsn) as conn:
            lock = f"provision:{task_id}"
            await conn.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (lock,))
            try:
                rows = await ledger.read(conn, task_id)
                f = machine.fold(rows)
                if f.legacy or f.calibration or f.state in (State.MERGED, State.ENDED, State.STOPPED):
                    return
                b = await tasks.brief(conn, task_id)
                if not b.project or b.workspace or not _provision_due(rows):
                    return
                try:
                    if os.path.lexists(workspace.layout(task_id).root):
                        await git.threaded(workspace.remove, task_id)
                    spec = workspace.Spec.load(name or "")
                    if b.chat:
                        # A chat session reads; its tasks build. No setup or services.
                        spec = dataclasses.replace(spec, setup=(), services=())
                    await conn.execute("SELECT pg_advisory_lock(hashtextextended('workspace:ports', 0))")
                    try:
                        taken = await workspace.taken_ports(conn)
                        ports: dict[str, int] = {}
                        if "postgres" in spec.services:
                            ports["postgres"] = workspace.choose_port(settings.pg_ports, taken)
                        if "redis" in spec.services:
                            ports["redis"] = workspace.choose_port(settings.redis_ports, taken)
                        workspace.reserve(task_id, ports)
                    finally:
                        await _unlock(conn, "workspace:ports")
                    # A cancel (the kernel closing) stops its git and setup
                    # commands and waits for its cleanup before the lock goes.
                    kept, base = _kept(rows)
                    made = await git.threaded(workspace.provision, task_id, spec, ports,
                                              base=(base or b.base_sha) if kept else None, kept=kept)  # fmt: skip
                except Exception as exc:  # noqa: BLE001  any failure is the task's to report, not the kernel's
                    async with conn.transaction():
                        await ledger.lock(conn, f"task:{task_id}")
                        await ledger.append(conn, task_id, "workspace.failed", {"reason": str(exc)})
                    tries = _provision_failures(await ledger.read(conn, task_id))
                    if tries >= PROVISION_TRIES:
                        await verdicts.end(conn, task_id, "provision", str(exc), tries=tries)
                    return
                async with conn.transaction():
                    await ledger.append(
                        conn, task_id, "workspace.provisioned", {"fields": made.brief_fields()}
                    )
            finally:
                await _unlock(conn, lock)

    async def _step(self, task_id: str, latest: int) -> None:
        services = self.services.get(task_id)
        if services is None:
            services = await router._Services.open(self.dsn, task_id)
            if not await services.claim():
                # Another process runs the task: tried again on its next row
                # or the next `serve_tick_s` wake.
                await services.close()
                self.parked[task_id] = latest
                return
            self.services[task_id] = services
        first = task_id not in self.swept
        self.swept.add(task_id)
        written: dict[int, dict[str, Any]] = {}
        collecting = ledger.WRITTEN.set(written)
        try:
            out = await router.step(
                self.gateway, task_id, self.runners, self.dsn, self.performers, services, sweep=first
            )
        except Exception as exc:  # noqa: BLE001  a step's failure is the task's; the kernel goes on
            _log(f"task {task_id}: step failed: {''.join(traceback.format_exception_only(exc)).strip()}")
            sentry_sdk.capture_exception(exc)
            out = {"status": "failed"}
        finally:
            ledger.WRITTEN.reset(collecting)
        if out.get("status") not in ("moved", "idle", "parked"):
            # The step's own rows are seen before the read below, so a read
            # that raises does not step the task again past its backoff
            # (`router.retry_due`). The read sets `seen` again when it works.
            for row_id in sorted(r for r in written if r > latest):
                if written[row_id]["type"] == "child.reported":
                    break
                if not ledger.quiet(written[row_id]):
                    self.seen[task_id] = row_id
        async with await db.connect(self.dsn) as conn:
            rows = await ledger.read(conn, task_id)
            chat = bool((await tasks.brief(conn, task_id)).chat)
        self.seen[task_id] = latest
        (self.idle.add if out.get("status") == "idle" else self.idle.discard)(task_id)
        if out.get("status") == "parked":
            # Asked again on the next row or the next `serve_tick_s` wake.
            self.seen.pop(task_id, None)
            self.parked[task_id] = latest
        elif out.get("status") not in ("moved", "idle"):
            # An idle step is stepped again, after the ready tasks whose
            # latest row is older. Otherwise seen: the rows the step read, and the rows it wrote up to the
            # first another writer added while it ran, which steps it again.
            for r in rows:
                if r["id"] <= latest or ledger.quiet(r):
                    continue
                # A chat's report its own step wrote (a failed `meet.join`'s) waits
                # for a turn, as another writer's would.
                if r["id"] not in written or (chat and r["type"] == "child.reported"):
                    break
                self.seen[task_id] = r["id"]
        state = machine.fold(rows).state
        if state in router.SETTLED or state is State.MERGE:
            await self.settle(task_id)

    async def settle(self, task_id: str) -> None:
        """The task needs Tom, is done, or was stopped: its services stop and
        `services:<task>` is released."""
        services = self.services.pop(task_id, None)
        if services is not None:
            try:
                await asyncio.to_thread(services.down)
            finally:
                await services.close()

    async def close(self) -> None:
        jobs = [*self.jobs.values(), *self.reacting.values()]
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        for task_id in list(self.services):
            await self.settle(task_id)


def free_gb() -> float:
    """GB free on the home volume, where task folders are."""
    return shutil.disk_usage(Path.home()).free / 1e9


def _log(text: str) -> None:
    """To stderr (the job's log); a line that cannot be written is dropped,
    so a full disk never raises inside a job's callback or the loop
    (2026-12-09, ENOSPC cut `_start`'s `finished` off before it parked the
    task and woke the loop)."""
    try:
        print(text, file=sys.stderr, flush=True)
    except OSError:
        pass


# A rollout step (`rollout.prepare`, `Kernel._restart`), in Tom's words.
ROLLOUT_STEPS = {
    "fetch": "fetching the merged code",
    "restart class": "working out what the change needs",
    "uncommitted": "checking that my own code has no uncommitted changes the restart would run",
    "fast-forward": "moving my running code onto it",
    "backup": "backing up my database first",
    "dependencies": "installing its dependencies",
    "migrate": "updating my database",
}


def _rollout_text(step: str, tries: int, update: bool = False) -> str:
    """The rollout notice's sentence: what failed, in plain words; the step
    and reason stay on `rollout.failed`."""
    return (
        (
            "I could not update my own system: "
            if update
            else "it is merged, but I could not put it live on my own system: "
        )
        + f"{ROLLOUT_STEPS.get(step, 'one step of putting it live')} failed {tries} times. "
        f"I try again every {settings.serve_tick_s:g} seconds."
    )


def _backup(database: str) -> None:
    """The rollout's backup before a schema change: `python -m core
    backup`'s dump of the kernel database."""
    backup.dump(database=database)


def _provision_failures(rows: list[dict[str, Any]]) -> int:
    """The provisionings that failed since Tom last steered the task or gave
    feedback on it."""
    count = 0
    for r in reversed(rows):
        if r["type"] in ("message.steered", "feedback.given"):
            break
        count += r["type"] == "workspace.failed"
    return count


async def idle(conn, rows: list[dict[str, Any]], before, root: Path) -> bool:
    """Whether an open task's workspace can go for want of use: a task the
    kernel drives (not a routine's run or an older node, which only their
    own runner steps, nor a calibration), whose latest row other than a
    quiet one (`ledger.quiet`) or a chat message not put to it
    (`message.heard`) is from before `before`, with no retry or wake due,
    no effect of its own unresolved (its performer reads the workspace),
    and no other task's unresolved effect naming a path in `root` (a
    session's send of a file its task made)."""
    f = machine.fold(rows)
    if f.legacy or f.calibration:
        return False
    last = max((r["at"] for r in rows if not ledger.quiet(r) and r["type"] != "message.heard"), default=None)
    if last is None or last >= before or router.retry_due(rows) or session.wake_due(rows):
        return False
    effects: dict[str, bool] = {}
    for r in rows:
        if r["type"] in ("effect.held", "effect.intent", "effect.outcome", "effect.refused"):
            effects[str(r["payload"].get("effect_id"))] = r["type"] in ("effect.held", "effect.intent")
    if any(effects.values()):
        return False
    named = await (
        await conn.execute(
            "SELECT 1 FROM events i WHERE i.type IN ('effect.held', 'effect.intent') "
            "AND strpos(i.payload::text, %s) > 0 AND NOT EXISTS (SELECT 1 FROM events o "
            "WHERE o.type IN ('effect.outcome', 'effect.refused') "
            "AND o.payload->>'effect_id' = i.payload->>'effect_id') LIMIT 1",
            (f"{root}/",),
        )
    ).fetchone()
    return named is None


def _wanted(rows: list[dict[str, Any]], f: machine.Fold, chat) -> bool:
    """Whether a task with no workspace is provisioned one: never yet, or
    reclaimed (`workspace.removed`) and since given a step
    (`router.has_step`) by a row that is not quiet and not a chat message
    put to no one (`message.heard`) — a steer, an answer, feedback, a
    child's report — or by a retry or a wake falling due. A waiting task
    is made again once answered, a quiet chat session once addressed."""
    gone = next((r["id"] for r in reversed(rows) if r["type"] == "workspace.removed"), None)
    if gone is None:
        return True
    if not router.has_step(rows, f, chat):
        return False
    if router.retry_due(rows) or session.wake_due(rows):
        return True
    return any(r["id"] > gone and not ledger.quiet(r) and r["type"] != "message.heard" for r in rows)


def _kept(rows: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str | None]:
    """What the latest reclaim kept of the task (`workspace.keep`), and the
    base its workspace had, to provision it again on; none for a task
    never reclaimed, or reclaimed once merged."""
    gone = next((r for r in reversed(rows) if r["type"] == "workspace.removed"), None)
    kept = (gone or {}).get("payload", {}).get("kept")
    if not kept:
        return None, None
    made = next((r for r in reversed(rows) if r["type"] == "workspace.provisioned"), None)
    return kept, ((made or {}).get("payload", {}).get("fields") or {}).get("base_sha")


def _provision_due(rows: list[dict[str, Any]], now: datetime | None = None) -> bool:
    """No provisioning failed, or the delay after the last failure, doubling
    from `PROVISION_BACKOFF_S`, has passed while fewer than
    `PROVISION_TRIES` have failed. A steer or feedback starts the count
    again."""
    tries = _provision_failures(rows)
    if tries == 0:
        return True
    if tries >= PROVISION_TRIES:
        return False
    last = next(r for r in reversed(rows) if r["type"] == "workspace.failed")
    at = last.get("at")
    now = now or datetime.now(UTC)
    return at is None or now >= at + timedelta(seconds=PROVISION_BACKOFF_S * 2 ** (tries - 1))


async def _listen(listener, wake: asyncio.Event) -> None:
    async for _ in listener.notifies():
        wake.set()


async def serve(
    runners: Mapping[State | machine.Check, router.Runner],
    performers: router.PerformersFactory | None = None,
    *,
    dsn: str | None = None,
    gateway: Gateway | None = None,
    checkout: Path | None = ROOT,
    migrate: Callable[[str], None] | None = None,
    credential: str | Path | None = None,
    kick: Callable[[str], str | None] | None = rollout.kick,
    setup: Callable[[], dict[str, list[str]]] | None = None,
    judgement_port: judgement.JudgementPort | None = None,
) -> None:
    """Run the kernel until killed, or until a rollout of its own merge
    raises `rollout.Restart`. `checkout` is the checkout it runs from and
    rolls forward; `credential` the GitHub key file for the fetch
    (default `settings.github_keyfile`); `kick` restarts a bridge's
    launchd job at start (`restart_bridges`); `setup` checks this Mac's
    setup on every update (`permissions.ensure`); `judgement_port` picks
    the reactions."""
    dsn = dsn or settings.dsn()
    started = None
    if checkout is not None:
        try:
            started = await git.threaded(git.head, checkout)
        except git.GitError as exc:
            _log(f"the kernel's checkout cannot be read; nothing is rolled out by this process: {exc}")
            sentry_sdk.capture_exception(exc)
    # Stamped like a bridge's lock connection, so the dashboard names the commit it runs.
    name = f"valor-kernel@{started or bridge.NO_HEAD}"
    mend = health.Mend(dsn)
    tailnet = health.Tailnet()
    grants = health.Grants()
    conn = listener = None
    owned_gateway = gateway is None
    kernel = None
    try:
        # A database that fails at start is waited for, and restarted when
        # it fails curably (`health.Mend`), never left to launchd's restarts.
        while True:
            try:
                conn = await _connect(dsn, name)
                listener = await db.connect(dsn, application_name="valor-kernel-listen")
                done = await recover(
                    conn, performers, checkout=checkout, running=started, kick=kick, setup=setup
                )
                break
            except psycopg.Error as exc:
                _log(f"the kernel's database is not working: {exc!r}")
                for c in (conn, listener):
                    if c is not None:
                        await c.close()
                conn = listener = None
                await mend.check()
                await tailnet.check()
                await asyncio.sleep(settings.serve_tick_s)
        await _outage_ended(conn, mend)
        print(f"kernel recovered: {json.dumps({k: len(v) for k, v in done.items()})}", flush=True)
        if gateway is None:
            from core.gateway import ClaudeLogin, OpenAIKey

            gateway = Gateway(
                dsn,
                credential=ClaudeLogin(),
                openai_credential=OpenAIKey(),
                performers=performers,
                judgement_port=judgement_port,
            )
            await gateway.start()
        kernel = Kernel(
            gateway,
            runners,
            performers,
            dsn,
            set(done["uncollected"]),
            checkout=checkout,
            started=started,
            migrate=migrate,
            credential=credential if credential is not None else settings.github_keyfile,
            setup=setup,
            judgement_port=judgement_port,
        )
        await listener.execute("LISTEN valor_events")
        listening = asyncio.create_task(_listen(listener, kernel.wake))
        lost = False  # the kernel's connection was lost, and with it every session lock on the server
        try:
            while True:
                kernel.wake.clear()
                try:
                    if conn.closed:
                        conn = await _connect(dsn, name)
                    if listening.done():
                        # The listening connection died: a new one, and the
                        # tick catches up what was missed.
                        await listener.close()
                        listener = await db.connect(dsn, application_name="valor-kernel-listen")
                        await listener.execute("LISTEN valor_events")
                        listening = asyncio.create_task(_listen(listener, kernel.wake))
                    if lost:
                        await _outage_ended(conn, mend)
                        await kernel.regain(conn)
                        lost = False
                    await kernel.tick(conn)
                except rollout.Restart:
                    raise
                except Exception as exc:  # noqa: BLE001  the next wake tries again
                    _log(f"kernel wake failed: {exc!r}")
                    sentry_sdk.capture_exception(exc)
                    lost = lost or conn.closed
                # A new connection each wake: a quiet Mac whose old one still
                # works is a broken database too (`health.probe`).
                if not await mend.check():
                    lost = lost or conn.closed
                await tailnet.check()
                try:
                    await grants.check(conn)
                except Exception as exc:  # noqa: BLE001  read again at the next hour
                    _log(f"reading the privacy grants failed: {exc!r}")
                    sentry_sdk.capture_exception(exc)
                try:
                    await asyncio.wait_for(kernel.wake.wait(), settings.serve_tick_s)
                except TimeoutError:
                    pass
        finally:
            listening.cancel()
    finally:
        if kernel is not None:
            await kernel.close()
        if owned_gateway and gateway is not None:
            await gateway.close()
        for c in (listener, conn):
            if c is not None:
                await c.close()


async def _connect(dsn: str, name: str):
    """The kernel's connection, holding the kernel lock."""
    conn = await db.connect(dsn, application_name=name)
    try:
        await conn.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (kernel_key(),))
    except BaseException:
        await conn.close()
        raise
    return conn


async def _outage_ended(conn, mend: health.Mend) -> None:
    """Record an outage the kernel restarted the database for (`db.restarted`)."""
    ended = mend.outage()
    if ended is not None:
        _log(f"the database works again: {json.dumps(ended)}")
        await ledger.append(conn, KERNEL_STREAM, "db.restarted", ended)


PLIST_ENV = (
    "VALOR_PGHOST",
    "VALOR_PGPORT",
    "VALOR_DB",
    "VALOR_PG_OWNER",
    "VALOR_PG_BIN",
    "VALOR_PG_PASSFILE",
    # Where the rollout's backup before a schema change goes, and how many
    # dumps it keeps: the same as the backup job's (`backup.PLIST_ENV`).
    "VALOR_BACKUP_DIR",
    "VALOR_BACKUP_KEEP",
    "VALOR_MEMORY",
    "VALOR_CLAUDE",
    "VALOR_GIT",
    "VALOR_WORK",
    "VALOR_PROJECTS",
    "VALOR_LOG_DIR",
    "VALOR_MACHINE",
    "VALOR_DEFAULT_MACHINE",
    "VALOR_OPERATOR_TELEGRAM_ID",
    "VALOR_OPERATOR_EMAIL",
    "VALOR_OPERATOR_SLACK_IDS",
    "VALOR_OPERATOR_IMESSAGE",
    "VALOR_OPERATOR_WHATSAPP",
    "VALOR_OPERATOR_CHANNEL",
    "VALOR_OPERATOR_CHAT",
    "VALOR_EMAIL_ADDRESS",
    "VALOR_INBOUND",
    "VALOR_SERVE_TICK_S",
)


def plist(*, python: str | None = None, root: Path = ROOT) -> bytes:
    """The launchd job for the kernel: kept alive, started at load."""
    env = {"HOME": str(Path.home()), "PATH": routines.launchd_path()}
    env.update({k: os.environ[k] for k in PLIST_ENV if k in os.environ})
    log = Path(settings.log_dir) / "kernel.log"
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [
                settings.launcher,
                python or str(root / ".venv" / "bin" / "python"),
                "-m",
                "core",
                "serve",
            ],
            "WorkingDirectory": str(root),
            "EnvironmentVariables": env,
            "KeepAlive": True,
            "RunAtLoad": True,
            "ProcessType": "Interactive",
            "StandardOutPath": str(log),
            "StandardErrorPath": str(log),
        }
    )
