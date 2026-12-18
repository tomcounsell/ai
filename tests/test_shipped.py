"""What shipped reaches the product room (docs/plans/ops-hears-shipped.md):
a task's merge, or its end decided `Done:`, heard by a dev room's session
also reaches the session of its project's `product_room`, once, with its
reporter named so that session may steer it; a task the product room
started is told once; a project with none is as before. Made-up projects
and rooms."""

import asyncio
import pathlib
import uuid
from datetime import timedelta

import pytest

from core import broker, db, intake, ledger, machine, notices, session, tasks, workspace
from core.machine import State
from core.settings import settings
from tests.test_board import say
from tests.test_kernel import dm  # noqa: F401  the operator and the valor spec, as a fixture
from tests.test_machine import Ledger

pytestmark = pytest.mark.spend(usd=0)
run = asyncio.run


def room() -> str:
    return f"T0ABC/C{uuid.uuid4().hex[:8].upper()}"


def project(dev: str, product: str | None, *, named: bool = True, extra: str = "") -> str:
    name = f"p{uuid.uuid4().hex[:6]}"
    chats = [f'"slack:{dev}"'] + ([f'"slack:{product}"'] if product else [])
    (pathlib.Path(settings.projects_dir) / f"{name}.toml").write_text(
        f'name = "{name}"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\nchats = [{", ".join(chats)}]\n'
        + (f'product_room = "slack:{product}"\n' if product and named else "")
        + extra
    )
    return name


async def opened(dsn, chat: str) -> str:
    """The chat's session, started by a message there."""
    return (await say(dsn, chat, "hello", f"1795{uuid.uuid4().int % 10**6:06d}.000100"))["task_id"]


async def child(dsn, parent: str, name: str, **kw) -> str:
    async with await db.connect(dsn) as conn:
        return await tasks.start(
            conn, tasks.Brief(instruction="Ship the export", project={"name": name}, parent_id=parent, **kw)
        )


def mine(task: str, p):
    """A row's payload with its turn ids made the task's own (one turn row
    per turn id in the whole ledger)."""
    if isinstance(p, dict):
        return {k: f"{task}-{v}" if k == "turn_id" else mine(task, v) for k, v in p.items()}
    return p


async def merge(dsn, task: str) -> None:
    """The task's rows to MERGE, then the merge's outcome through the
    broker's own `_outcome`, as a landed merge writes it."""
    led = Ledger().to_checks().checks("pass", "pass", "no_change")
    effect = ledger.new_id()
    async with await db.connect(dsn) as conn:
        for row in led.rows[1:]:
            await ledger.append(conn, task, row["type"], mine(task, row["payload"]))
        held = {
            "effect_id": effect,
            "action_type": "merge",
            "payload": {"candidate": mine(task, led.candidate)},
        }
        await ledger.append(conn, task, "effect.held", held)
        await ledger.append(conn, task, "effect.intent", {**held, "idempotency_key": "k"})
        described = {"action_type": "merge", "target": "main", "payload": {"target_branch": "main"}}
        outcome = {"effect_id": effect, "idempotency_key": "k", "kind": "done", "result": {}, "error": None}
        async with conn.transaction():
            await broker._outcome(conn, task, outcome, described)
        assert machine.fold(await ledger.read(conn, task)).state is State.MERGED


async def end(dsn, task: str, payload: dict) -> None:
    async with await db.connect(dsn) as conn:
        for row in Ledger().plan().rows[1:]:
            await ledger.append(conn, task, row["type"], mine(task, row["payload"]))
        await ledger.append(conn, task, "task.ended", payload)


async def owe(dsn, task: str) -> list[str]:
    async with await db.connect(dsn) as conn:
        return await notices.owe(conn, task)


async def heard(dsn, task: str) -> list[tuple[str, dict]]:
    """Every report the task made: the session it is on, its payload."""
    async with await db.connect(dsn) as conn:
        rows = await (
            await conn.execute(
                "SELECT task_id, payload FROM events WHERE type = 'child.reported' AND payload->>'from' = %s "
                "ORDER BY id",
                (task,),
            )
        ).fetchall()
    return [(t, p) for t, p in rows]


async def session_of(dsn, chat: str) -> str | None:
    async with await db.connect(dsn) as conn:
        return await intake.chat_session(conn, "slack", chat)


async def stop(dsn, task: str) -> None:
    async with await db.connect(dsn) as conn:
        await tasks.stop(conn, task, reason="test", by="tom", via="test")


@pytest.mark.parametrize("room_open", [True, False])
def test_a_dev_room_tasks_merge_reaches_the_product_rooms_session_once(dsn, dm, room_open):  # noqa: F811
    """One report on the dev room's session and one copy, same text, on
    the product room's, open already or opened for it; owing again adds
    nothing; the task then reports to the product room's session too."""
    dev, product = room(), room()
    name = project(dev, product)

    async def go():
        here = await opened(dsn, dev)
        ops = await opened(dsn, product) if room_open else None
        task = await child(dsn, here, name)
        await merge(dsn, task)
        keys = await owe(dsn, task)
        again = await owe(dsn, task)
        ops = ops or await session_of(dsn, product)
        async with await db.connect(dsn) as conn:
            reporting = await tasks.reporting(conn, ops)
        return here, ops, task, keys, again, await heard(dsn, task), reporting

    here, ops, task, keys, again, got, reporting = run(go())
    (first, theirs), (second, copy) = got
    assert (first, second) == (here, ops) and ops is not None
    assert copy["text"] == theirs["text"] and "merged into main" in copy["text"]
    assert copy["about_key"] == "ops:" + theirs["about_key"] and keys == [copy["about_key"]] and again == []
    assert copy["ops"] and copy["child_id"] == task and not copy.get("quiet") and not theirs.get("ops")
    assert task in reporting
    assert session._reporter(copy).startswith(f"Task {task}, started in another room, shipped (report)")


def test_a_task_the_product_room_started_is_told_once_even_by_a_later_session(dsn, dm):  # noqa: F811
    """Compared by chat: the session that started it has ended and the
    room has a new one, which hears the report (`notices.live`: an ended
    session's reports reach its chat's live one), and still no copy is made."""
    product = room()
    name = project(room(), product)

    async def go():
        first = await opened(dsn, product)
        task = await child(dsn, first, name)
        async with await db.connect(dsn) as conn:  # it ends; a stop would stop its task too
            await ledger.append(
                conn, first, "task.ended", {"kind": "decided", "by": "valor", "text": "Done: idle"}
            )
        later = await opened(dsn, product)
        await merge(dsn, task)
        await owe(dsn, task)
        return first, later, await heard(dsn, task)

    first, later, got = run(go())
    assert first != later and [t for t, _ in got] == [later]


def test_a_project_with_no_product_room_is_as_before(dsn, dm):  # noqa: F811
    dev, product = room(), room()
    name = project(dev, product, named=False)

    async def go():
        here = await opened(dsn, dev)
        task = await child(dsn, here, name)
        await merge(dsn, task)
        return here, await owe(dsn, task), await heard(dsn, task), await session_of(dsn, product)

    here, keys, got, none = run(go())
    assert keys == [] and [t for t, _ in got] == [here] and none is None


def test_a_sub_project_is_covered_by_the_spec_listing_it(dsn, dm):  # noqa: F811
    dev, product = room(), room()
    sub = project(room(), None)
    project(dev, product, extra=f'projects = ["{sub}"]\n')

    async def go():
        task = await child(dsn, await opened(dsn, dev), sub)
        await merge(dsn, task)
        await owe(dsn, task)
        return await heard(dsn, task), await session_of(dsn, product)

    got, ops = run(go())
    assert [t for t, _ in got][1:] == [ops] and ops is not None


def test_an_already_copied_merge_opens_no_session_when_the_rooms_has_ended(dsn, dm):  # noqa: F811
    dev, product = room(), room()
    name = project(dev, product)

    async def go():
        task = await child(dsn, await opened(dsn, dev), name)
        await merge(dsn, task)
        await owe(dsn, task)
        await stop(dsn, await session_of(dsn, product))
        await owe(dsn, task)
        return await session_of(dsn, product)

    assert run(go()) is None


def test_a_done_end_reaches_the_product_room_and_a_failed_or_stopped_one_does_not(dsn, dm):  # noqa: F811
    dev, product = room(), room()
    name = project(dev, product)

    async def go():
        here = await opened(dsn, dev)
        done, failed, stopped = [await child(dsn, here, name) for _ in range(3)]
        await end(dsn, done, {"kind": "decided", "by": "valor", "text": "Done: released to production"})
        await end(dsn, failed, {"kind": "step", "by": "kernel", "check": "test", "tries": 3})
        await end(dsn, stopped, {"kind": "decided", "by": "valor", "text": "Stopped: not worth it"})
        for t in (done, failed, stopped):
            await owe(dsn, t)
        return [[s for s, _ in await heard(dsn, t)] for t in (done, failed, stopped)], here

    (done, failed, stopped), here = run(go())
    assert len(done) == 2 and done[0] == here and failed == [here] and stopped == [here]


def test_a_merge_older_than_the_window_is_not_sent(dsn, dm, monkeypatch):  # noqa: F811
    dev, product = room(), room()
    name = project(dev, product)
    monkeypatch.setattr(notices, "SHIPPED_WINDOW", timedelta(0))

    async def go():
        here = await opened(dsn, dev)
        task = await child(dsn, here, name)
        await merge(dsn, task)
        await owe(dsn, task)
        return here, await heard(dsn, task), await session_of(dsn, product)

    here, got, none = run(go())
    assert [t for t, _ in got] == [here] and none is None


def test_a_routines_task_under_the_dev_room_is_copied_quiet(dsn, dm):  # noqa: F811
    """Its report on the dev room is not quiet (that room is its parent),
    so a copy is made, quiet by the existing rule (the product room is not
    its parent): held in the record, no news to tell."""
    dev, product = room(), room()
    name = project(dev, product)

    async def go():
        task = await child(dsn, await opened(dsn, dev), name, routine="security")
        await merge(dsn, task)
        await owe(dsn, task)
        return await heard(dsn, task)

    (_, theirs), (_, copy) = run(go())
    assert not theirs.get("quiet") and copy["quiet"] and copy["ops"]


def test_a_product_room_that_is_not_one_of_the_chats_is_refused(tmp_path):
    raw = {"name": "n", "repo": "r", "kind": "plain", "suite": "true", "chats": ["slack:T0ABC/C0A"]}
    assert (
        workspace.Spec.from_dict({**raw, "product_room": "slack:T0ABC/C0A"}).product_room == "slack:T0ABC/C0A"
    )
    with pytest.raises(workspace.Refused):
        workspace.Spec.from_dict({**raw, "product_room": "slack:T0ABC/C0B"})
