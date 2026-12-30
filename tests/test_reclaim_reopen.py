"""Feedback on a task whose workspace the kernel reclaimed: the kernel
provisions it a new workspace from the target branch and its next turn is
a new session there (VALOR-KZ: every step had spawned the harness in the
removed directory)."""

import asyncio
import pathlib
import uuid
from datetime import timedelta

import pytest

from core import db, ledger, machine, runs, serve, session, tasks, workspace
from core.machine import State
from core.settings import settings
from tests import scripted
from tests.test_kernel import SESSION, new_task
from tests.test_machine import _reach

pytestmark = pytest.mark.spend(usd=0)
run = asyncio.run


@pytest.fixture(autouse=True)
def unsandboxed(tmp_path, monkeypatch):
    """A turn cannot nest sandbox-exec: the stand-in runs what follows `-f <profile>`."""
    from core import binaries

    shim = tmp_path / "sandbox-exec"
    shim.write_text('#!/bin/sh\nwhile [ "$1" != "-f" ]; do shift; done\nshift 2\nexec "$@"\n')
    shim.chmod(0o755)
    require = binaries.require
    monkeypatch.setattr(
        binaries, "require", lambda p: str(shim) if p == binaries.SANDBOX_EXEC else require(p)
    )


async def finished(dsn, tmp_path, where: State, **kw) -> tuple[str, pathlib.Path]:
    """A provisioned task with a commit of its own in its workspace, played to
    `where`; the origin's main gains `merged.txt` (a merge landing)."""
    ws, origin = scripted.workspace(tmp_path)
    name = f"app{uuid.uuid4().hex[:6]}"
    (pathlib.Path(settings.projects_dir) / f"{name}.toml").write_text(
        f'name = "{name}"\nrepo = "{origin}"\nkind = "plain"\nsuite = "true"\n'
    )
    task = await new_task(dsn, project={"name": name}, **kw)
    made = await asyncio.to_thread(workspace.provision, task, workspace.Spec.load(name), {})
    scripted.commit(pathlib.Path(made.workspace), "unmerged.txt", "x\n", "unmerged work")
    if where is State.MERGED:
        scripted.commit(ws, "merged.txt", "x\n", "merged work")
        scripted.git(ws, "push", "-q", "origin", "HEAD:refs/heads/main")
    async with await db.connect(dsn) as conn:
        await ledger.append(conn, task, "workspace.provisioned", {"fields": made.brief_fields()})
        for row in _reach(where).rows[1:]:
            p = {k: f"{task}-{v}" if k in ("turn_id", "effect_id") else v for k, v in row["payload"].items()}
            if row["type"] == "turn.ended":
                p["result"] = {**p["result"], "session_id": SESSION}
            await ledger.append(conn, task, row["type"], p)
    return task, pathlib.Path(made.workspace)


async def reclaimable(conn) -> set[str]:
    return {r[0] for r in await (await conn.execute(serve.RECLAIMABLE)).fetchall()}


@pytest.mark.parametrize("where", [State.MERGED, State.ENDED])
def test_feedback_after_reclaim_provisions_a_new_workspace_and_a_new_session(dsn, tmp_path, where):
    async def go():
        task, old = await finished(dsn, tmp_path, where)
        async with await db.connect(dsn) as conn:
            assert await workspace.reclaim(conn, task, by="t", via="t")
            assert not old.exists() and task not in await reclaimable(conn)
            await session.feedback(conn, task, "make it shorter")
            assert (await tasks.brief(conn, task)).workspace is None
            kernel = serve.Kernel(None, {}, None, dsn)
            assert await kernel._ready(conn, task) is None
            await kernel.jobs[task]
            b = await tasks.brief(conn, task)
            prompt, resume, _ = await session.next_prompt(conn, task)
            return (
                task,
                b,
                prompt,
                resume,
                await reclaimable(conn),
                machine.fold(await ledger.read(conn, task)),
            )

    task, b, prompt, resume, again, f = run(go())
    new = pathlib.Path(b.workspace)
    assert new.is_dir() and (new / "README.md").exists()
    # A merged task's work is on the target branch; an ended one's unmerged
    # commit was kept at reclaim and is back.
    assert (new / "unmerged.txt").exists() is (where is State.ENDED)
    assert (new / "merged.txt").exists() is (where is State.MERGED)
    assert f.state is State.PATCH and resume is None
    assert "Your workspace was rebuilt" in prompt and "make it shorter" in prompt and b.base_sha in prompt
    if where is State.MERGED:
        assert "work that was not is gone" in prompt
    else:
        assert scripted.git(new, "rev-parse", "HEAD") in prompt and "conversation" in prompt
    assert task in again  # reclaimed again once it finishes


def test_a_task_never_reclaimed_resumes_its_session(dsn, tmp_path):
    async def go():
        task, old = await finished(dsn, tmp_path, State.MERGED)
        async with await db.connect(dsn) as conn:
            await session.feedback(conn, task, "make it shorter")
            prompt, resume, _ = await session.next_prompt(conn, task)
            return old, await tasks.brief(conn, task), prompt, resume

    old, b, prompt, resume = run(go())
    assert resume == SESSION and b.workspace == str(old) and "rebuilt" not in prompt


def test_a_reprovisioned_tasks_ports_are_taken_and_its_services_swept(dsn, tmp_path, monkeypatch):
    """The latest workspace row decides (`workspace.removed`): a removal
    followed by a provisioning is a live workspace again."""
    port = 40000 + uuid.uuid4().int % 9000
    mirror = tmp_path / "t" / "kernel.git"
    project = {"name": "x", "ports": {"postgres": port}, "services": ["postgres"]}
    task = run(new_task(dsn, project=project, mirror=str(mirror)))
    monkeypatch.setattr(runs, "marked_services", lambda ids: [i for i in ids if i == task])
    monkeypatch.setattr(workspace, "stop_services", lambda t, lay: [{"service": "postgres"}])

    async def go():
        async with await db.connect(dsn) as conn:
            await ledger.append(conn, task, "workspace.removed", {"path": str(mirror.parent)})
            gone = (port in await workspace.taken_ports(conn), await workspace.sweep(conn, "nothing"))
            await ledger.append(conn, task, "workspace.provisioned", {"fields": {"mirror": str(mirror)}})
            back = (port in await workspace.taken_ports(conn), await workspace.sweep(conn, "nothing"))
            return gone, back

    (gone_taken, gone_swept), (back_taken, back_swept) = run(go())
    assert not gone_taken and gone_swept == []
    assert back_taken and [s["task"] for s in back_swept] == [task]


# -- Tom, 2026-12-17: finished within hours, idle after 5 days, revived on contact --


class Services:
    """A step's `services:<task>` claim the kernel holds until the task settles."""

    def __init__(self):
        self.closed = False

    def down(self):
        pass

    async def close(self):
        self.closed = True


async def last_at(conn, task):
    return max(r["at"] for r in await ledger.read(conn, task) if not ledger.quiet(r))


async def sweep_at(dsn, conn, at, _monkeypatch, kernel=None):
    """One `Kernel.reclaim` pass as if the clock read `at`."""

    class Clock(serve.datetime):
        @classmethod
        def now(cls, tz=None):
            return at

    kernel = kernel or serve.Kernel(None, {}, None, dsn)
    kernel.reclaimed_at = float("-inf")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(serve, "datetime", Clock)
        await kernel.reclaim(conn)
    return kernel


def test_a_finished_workspace_goes_after_two_hours_and_not_before(dsn, tmp_path, monkeypatch):
    async def go():
        task, old = await finished(dsn, tmp_path, State.MERGED)
        async with await db.connect(dsn) as conn:
            at = await last_at(conn, task)
            await sweep_at(dsn, conn, at + timedelta(hours=1, minutes=55), monkeypatch)
            early = old.exists()
            await sweep_at(dsn, conn, at + timedelta(hours=2, minutes=5), monkeypatch)
            return early, old.exists()

    assert run(go()) == (True, False)


def test_a_waiting_task_goes_after_five_days_idle_and_not_before(dsn, tmp_path, monkeypatch):
    async def go():
        task, old = await finished(dsn, tmp_path, State.WAITING)
        async with await db.connect(dsn) as conn:
            at = await last_at(conn, task)
            # A reaction is quiet: it is not activity.
            await ledger.append(conn, task, "reaction.sent", {"emoji": "eyes"})
            await sweep_at(dsn, conn, at + timedelta(days=4, hours=23), monkeypatch)
            early = old.exists()
            busy = serve.Kernel(None, {}, None, dsn)
            busy.jobs[task] = object()
            await sweep_at(dsn, conn, at + timedelta(days=5, minutes=1), monkeypatch, busy)
            running = old.exists()
            await sweep_at(dsn, conn, at + timedelta(days=5, minutes=1), monkeypatch)
            rows = await ledger.read(conn, task)
            return early, running, old.exists(), rows[-1]

    early, running, still, row = run(go())
    assert early and running and not still
    assert row["type"] == "workspace.removed" and row["payload"]["reason"] == "idle"


def test_a_quiet_chat_session_holding_its_services_is_settled_and_reclaimed(dsn, tmp_path, monkeypatch):
    """A chat session is in `clarify` for its whole life and keeps its
    `services:<task>` claim until it settles, which it never does; chatter
    not put to it (`message.heard`) is not activity."""

    async def go():
        task, old = await finished(
            dsn, tmp_path, State.CLARIFY, chat={"channel": "slack", "chat_id": "T0/C1"}
        )
        async with await db.connect(dsn) as conn:
            at = await last_at(conn, task)
            await ledger.append(conn, task, "message.heard", {"text": "lunch?", "received_id": 1})
            kernel = serve.Kernel(None, {}, None, dsn)
            held = kernel.services[task] = Services()
            await sweep_at(dsn, conn, at + timedelta(days=5, minutes=1), monkeypatch, kernel)
            return old.exists(), task in kernel.services, held.closed

    assert run(go()) == (False, False, True)


def test_a_task_with_a_held_merge_or_a_file_in_a_pending_send_is_kept(dsn, tmp_path, monkeypatch):
    async def go():
        held, held_ws = await finished(dsn, tmp_path / "a", State.BUILD)
        made, made_ws = await finished(dsn, tmp_path / "b", State.BUILD)
        sender = await new_task(dsn)
        async with await db.connect(dsn) as conn:
            await ledger.append(conn, held, "effect.held", {"effect_id": f"{held}-m", "action_type": "merge",
                                                           "payload": {}})  # fmt: skip
            await ledger.append(conn, sender, "effect.intent", {"effect_id": f"{sender}-s", "action_type": "slack.send",
                                "payload": {"files": [str(made_ws / "report.pdf")]}})  # fmt: skip
            at = max([await last_at(conn, held), await last_at(conn, made)])
            await sweep_at(dsn, conn, at + timedelta(days=5, minutes=1), monkeypatch)
            return held_ws.exists(), made_ws.exists()

    assert run(go()) == (True, True)


def test_a_steer_to_an_idle_reclaimed_task_makes_it_again_with_its_work(dsn, tmp_path, monkeypatch):
    big = workspace.KEEP_MAX_BYTES + 1

    async def go():
        task, old = await finished(dsn, tmp_path, State.BUILD)
        head = scripted.git(old, "rev-parse", "HEAD")
        (old / "README.md").write_text("edited, not committed\n")
        (old / "notes.txt").write_text("untracked\n")
        (old / "dump.bin").write_bytes(b"x" * big)
        async with await db.connect(dsn) as conn:
            at = await last_at(conn, task)
            await sweep_at(dsn, conn, at + timedelta(days=5, minutes=1), monkeypatch)
            gone = not old.exists()
            kernel = serve.Kernel(None, {}, None, dsn)
            await kernel._ready(conn, task)
            quiet = task not in kernel.jobs  # nothing reached it: not made again
            await ledger.append(conn, task, "message.steered",
                                {"text": "carry on", "provenance": ledger.provenance("valor", "act", False)})  # fmt: skip
            await kernel._ready(conn, task)
            await kernel.jobs[task]
            b = await tasks.brief(conn, task)
            prompt, resume, _ = await session.next_prompt(conn, task)
            return head, gone, quiet, b, prompt, resume

    head, gone, quiet, b, prompt, resume = run(go())
    new = pathlib.Path(b.workspace)
    assert gone and quiet and resume is None
    assert scripted.git(new, "rev-parse", "HEAD") == head and (new / "unmerged.txt").exists()
    assert (new / "README.md").read_text() == "edited, not committed\n"
    assert (new / "notes.txt").read_text() == "untracked\n" and not (new / "dump.bin").exists()
    assert scripted.git(new, "diff", "--cached", "--name-only") == ""  # back unstaged
    assert scripted.git(pathlib.Path(b.mirror), "rev-parse", "refs/valor/base") == b.base_sha
    assert "Your workspace was rebuilt" in prompt and head in prompt and "carry on" in prompt
    assert "dump.bin" in prompt and "conversation" in prompt
    # It works: a commit in the new workspace comes into its kernel mirror.
    sha = scripted.commit(new, "more.txt", "y\n", "more work")
    lay = workspace.Layout(new.parent)
    assert (
        workspace.fetch_into_mirror(lay.mirror, new, sha, "refs/valor/t", lay.profiles / "turn.sb", "t")
        == sha
    )


def test_only_a_message_put_to_a_reclaimed_chat_session_makes_it_again(dsn, tmp_path, monkeypatch):
    async def go():
        task, old = await finished(
            dsn, tmp_path, State.CLARIFY, chat={"channel": "slack", "chat_id": "T0/C1"}
        )
        async with await db.connect(dsn) as conn:
            at = await last_at(conn, task)
            await sweep_at(dsn, conn, at + timedelta(days=5, minutes=1), monkeypatch)
            gone = not old.exists()
            kernel = serve.Kernel(None, {}, None, dsn)
            await ledger.append(conn, task, "message.heard", {"text": "lunch?", "received_id": 1})
            await kernel._ready(conn, task)
            heard = task in kernel.jobs
            await ledger.append(
                conn, task, "message.steered", {"text": "Valor, the numbers?", "received_id": 2}
            )
            await kernel._ready(conn, task)
            await kernel.jobs[task]
            prompt, _, _ = await session.next_prompt(conn, task)
            return gone, heard, (await tasks.brief(conn, task)).workspace, prompt

    gone, heard, made, prompt = run(go())
    assert gone and not heard and made and pathlib.Path(made).is_dir()
    assert "Valor, the numbers?" in prompt and "Your workspace was rebuilt" in prompt


def test_a_workspace_whose_keep_fails_stays_and_the_others_still_go(dsn, tmp_path, monkeypatch):
    async def go():
        bad, bad_ws = await finished(dsn, tmp_path / "a", State.ENDED)
        good, good_ws = await finished(dsn, tmp_path / "b", State.ENDED)
        keep = workspace.keep

        def failing(task_id, lay, cache):
            if task_id == bad:
                raise RuntimeError("git failed")
            return keep(task_id, lay, cache)

        monkeypatch.setattr(workspace, "keep", failing)
        async with await db.connect(dsn) as conn:
            at = max([await last_at(conn, bad), await last_at(conn, good)])
            await sweep_at(dsn, conn, at + timedelta(hours=3), monkeypatch)
        return bad_ws.exists(), good_ws.exists()

    assert run(go()) == (True, False)


def _with_target(ws: pathlib.Path, size: int = 4096) -> pathlib.Path:
    """The task folder's cargo `target/`, holding one file of `size` bytes."""
    target = ws.parent / "target"
    (target / "debug").mkdir(parents=True)
    (target / "debug" / "app").write_bytes(b"x" * size)
    return target


def _disk(monkeypatch, free: list[float]):
    """`serve.free_gb` reads each of `free` in turn, then stays at the last."""
    monkeypatch.setattr(serve, "free_gb", lambda: free.pop(0) if len(free) > 1 else free[0])


def test_a_low_disk_clears_the_cargo_target_of_an_open_task_running_nothing(dsn, tmp_path, monkeypatch):
    async def go():
        task, ws = await finished(dsn, tmp_path, State.BUILD)
        target = _with_target(ws)
        _disk(monkeypatch, [5.0])
        async with await db.connect(dsn) as conn:
            await sweep_at(dsn, conn, await last_at(conn, task) + timedelta(minutes=1), monkeypatch)
            rows = await ledger.read(conn, task)
        return target.exists(), ws.exists(), rows[-1], [p.name for p in ws.parent.iterdir()]

    present, kept, row, names = run(go())
    assert not present and kept
    assert row["type"] == "workspace.target_cleared" and row["payload"]["bytes"] >= 4096
    assert ledger.quiet(row)
    assert not [n for n in names if n.startswith(".rm-target-")]


def test_a_task_with_a_job_or_services_here_keeps_its_target_on_a_low_disk(dsn, tmp_path, monkeypatch):
    async def go():
        working, a = await finished(dsn, tmp_path / "a", State.BUILD)
        serving, b = await finished(dsn, tmp_path / "b", State.CLARIFY)
        targets = [_with_target(a), _with_target(b)]
        _disk(monkeypatch, [5.0])
        async with await db.connect(dsn) as conn:
            kernel = serve.Kernel(None, {}, None, dsn)
            kernel.jobs[working] = asyncio.get_running_loop().create_future()
            kernel.services[serving] = Services()
            await sweep_at(
                dsn, conn, await last_at(conn, working) + timedelta(minutes=1), monkeypatch, kernel
            )
            kernel.jobs.pop(working).cancel()
        return [t.exists() for t in targets]

    assert run(go()) == [True, True]


def test_a_job_starting_before_the_lock_is_taken_keeps_the_target(dsn, tmp_path):
    async def go():
        task, ws = await finished(dsn, tmp_path, State.BUILD)
        target = _with_target(ws)
        async with await db.connect(dsn) as conn:
            size = await workspace.clear_target(conn, task, busy=lambda: True, by="kernel", via="serve")
        return size, target.exists()

    assert run(go()) == (None, True)


def test_enough_free_disk_clears_no_target(dsn, tmp_path, monkeypatch):
    async def go():
        task, ws = await finished(dsn, tmp_path, State.BUILD)
        target = _with_target(ws)
        _disk(monkeypatch, [serve.LOW_DISK_GB + 1])
        async with await db.connect(dsn) as conn:
            await sweep_at(dsn, conn, await last_at(conn, task) + timedelta(minutes=1), monkeypatch)
        return target.exists()

    assert run(go())


def test_targets_go_least_recently_active_first_until_the_disk_is_back_over(dsn, tmp_path, monkeypatch):
    """Ordered by each task's latest row other than a quiet one, neither by
    when the task began nor by its target's own time: the first-made task,
    steered since, goes last, and the target made last goes first."""

    async def go():
        steered, a = await finished(dsn, tmp_path / "a", State.BUILD)
        _, b = await finished(dsn, tmp_path / "b", State.BUILD)
        _, c = await finished(dsn, tmp_path / "c", State.BUILD)
        async with await db.connect(dsn) as conn:
            await ledger.append(conn, steered, "message.steered",
                                {"text": "go", "provenance": ledger.provenance("valor", "act", False)})  # fmt: skip
            ta, tc, tb = _with_target(a), _with_target(c), _with_target(b)
            # Low until b's and c's are gone (other tests' tasks in the same
            # record, older still, may go before them).
            monkeypatch.setattr(serve, "free_gb", lambda: 5.0 if tb.exists() or tc.exists()
                                else serve.LOW_DISK_GB + 1)  # fmt: skip
            await sweep_at(dsn, conn, await last_at(conn, steered) + timedelta(minutes=1), monkeypatch)
        return ta.exists(), tb.exists(), tc.exists()

    assert run(go()) == (True, False, False)


def test_a_task_with_no_target_gets_no_row_on_a_low_disk(dsn, tmp_path, monkeypatch):
    async def go():
        task, _ = await finished(dsn, tmp_path, State.BUILD)
        _disk(monkeypatch, [5.0])
        async with await db.connect(dsn) as conn:
            await sweep_at(dsn, conn, await last_at(conn, task) + timedelta(minutes=1), monkeypatch)
            return [r["type"] for r in await ledger.read(conn, task)]

    assert "workspace.target_cleared" not in run(go())
