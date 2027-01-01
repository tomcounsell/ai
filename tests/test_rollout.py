"""The kernel rolling itself forward to its own merges (`core/rollout.py`,
`Kernel.roll`) on real Postgres and checkouts cloned from a local bare
remote: fast-forward and restart, `recover` ending the rollout, a dependency
or schema change rolling with its sync or backup, and `serve` exiting for
the restart. Backup, sync, migrate and restart are stand-ins. No model call.
"""

import asyncio
import os
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

import psycopg
import pytest

from core import credentials, db, git, intake, judgement, ledger, rollout, serve
from core.settings import settings
from tests import bridges, scripted
from tests.bridges import FakeBridge, new_task, of_type, rows, typed
from tests.conftest import TEST_DB
from tests.scripted import commit

pytestmark = pytest.mark.spend(usd=0)


run = asyncio.run


class Repo:
    """A bare `origin` with `main`, a `dev` clone that lands merges on it,
    and the kernel's checkout `co`, cloned at the base commit."""

    def __init__(self, tmp_path: Path):
        tmp_path = tmp_path.resolve()
        self.origin, self.dev, self.co = tmp_path / "origin.git", tmp_path / "dev", tmp_path / "co"
        subprocess.run([settings.git_bin, "init", "-q", "--bare", str(self.origin)], check=True)
        scripted.git(self.origin, "symbolic-ref", "HEAD", "refs/heads/main")
        subprocess.run([settings.git_bin, "init", "-q", "-b", "main", str(self.dev)], check=True)
        commit(self.dev, "README.md", "the kernel\n", "base")
        self.base = commit(self.dev, "core/a.py", "A = 1\n", "core")
        scripted.git(self.dev, "remote", "add", "origin", str(self.origin))
        scripted.git(self.dev, "push", "-q", "origin", "main")
        subprocess.run([settings.git_bin, "clone", "-q", str(self.origin), str(self.co)], check=True)
        self.url = git.push_url(self.co)

    def land(self, path: str, text: str = "x\n", branch: str = "main") -> str:
        sha = commit(self.dev, path, text, f"change {path}")
        scripted.git(self.dev, "push", "-q", "--force", "origin", f"HEAD:refs/heads/{branch}")
        return sha

    def head(self) -> str:
        return scripted.git(self.co, "rev-parse", "HEAD")


async def landed(dsn, task, remote, sha) -> str:
    """A merge effect's rows as the broker writes them: held, intent, outcome."""
    effect = uuid.uuid4().hex
    held = {"effect_id": effect, "action_type": "merge", "target": "main", "payload": {"head_sha": sha}}
    held["idempotency_key"] = effect
    result = {"remote": remote, "branch": "main", "sha": sha}
    async with await db.connect(dsn) as conn, conn.transaction():
        await ledger.append(conn, task, "effect.held", {**held, "effect_class": "act"})
        await ledger.append(conn, task, "effect.intent", {**held, "approval_id": None})
        await ledger.append(
            conn, task, "effect.outcome", {"effect_id": effect, "kind": "done", "result": result}
        )
    return effect


def kernel(dsn, repo: Repo, task: str) -> serve.Kernel:
    """A kernel on the test database rolling `repo.co`, the stand-in
    backup, sync, and migrate recording each call, in one list `k.ran` of
    `(step, the checkout's head then)`. `ready` records each task `schedule`
    considers, so an empty list after a wake means no job could have
    started."""

    def step(name: str, *database: str) -> None:
        k.ran.append((name, repo.head()))
        if name == "migrate":
            k.migrated.extend(database)

    k = serve.Kernel(
        None, {}, None, dsn, checkout=repo.co, started=repo.base, sync=lambda: step("sync"),
        migrate=lambda d: step("migrate", d), backup=lambda d: step("backup", d),
    )  # fmt: skip
    k.ran, k.migrated, k.ready = [], [], []

    async def active(conn):
        return [task]

    async def ready(conn, task_id, chats_only=False):
        k.ready.append(task_id)

    k.active, k._ready = active, ready
    return k


async def tick(k: serve.Kernel, dsn: str) -> str | None:
    """One wake: the sha of a `Restart`, or None."""
    k.ready.clear()
    async with await db.connect(dsn) as conn:
        try:
            await k.tick(conn)
        except rollout.Restart as exc:
            return exc.sha
    return None


def dbname(dsn: str) -> str:
    return psycopg.conninfo.conninfo_to_dict(dsn)["dbname"]


async def rolled(dsn, repo: Repo, sha: str) -> tuple:
    """A task whose merge of `sha` landed, and the kernel's tick after it."""
    task = await new_task(dsn)
    effect = await landed(dsn, task, repo.url, sha)
    k = kernel(dsn, repo, task)
    return task, effect, k, await tick(k, dsn)


async def recovered(dsn, repo: Repo, running: str) -> list[str]:
    async with await db.connect(dsn) as conn:
        return (await serve.recover(conn, checkout=repo.co, running=running))["rolled"]


# -- done, as evidence -------------------------------------------------------------------


def test_a_core_merge_restarts_and_recover_ends_it(fresh, tmp_path):
    repo = Repo(tmp_path)
    sha = repo.land("core/b.py")

    task, effect, k, restarted = run(rolled(fresh, repo, sha))
    assert restarted == sha
    (row,) = typed(run(rows(fresh, task)), "rollout.restarting")
    steps = ["fetch", "restart class", "fast-forward", "migrate"]
    assert row == {"effect_id": effect, "sha": sha, "from": repo.base, "steps": steps, "covers": []}
    assert repo.head() == sha
    assert k.migrated == [dbname(fresh)]
    assert k.ready == []  # no job started on that wake

    assert run(recovered(fresh, repo, sha)) == [effect]
    (ended,) = typed(run(rows(fresh, task)), "rollout.ended")
    assert ended == {"effect_id": effect, "outcome": "done", "head": sha}
    assert run(recovered(fresh, repo, sha)) == []


# -- dependencies and schema -------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "first"), [("uv.lock", "sync"), ("pyproject.toml", "sync"), ("core/schema.sql", "backup")]
)
def test_a_dependency_or_schema_change_rolls_with_its_sync_or_backup(fresh, tmp_path, path, first):
    """The backup runs before the checkout moves; the sync after the
    fast-forward, against the merged lock, before the migrate."""
    ran = [first, "migrate"]
    repo = Repo(tmp_path)
    sha = repo.land(path)

    task, effect, k, restarted = run(rolled(fresh, repo, sha))
    assert restarted == sha and repo.head() == sha
    heads = {"backup": repo.base, "sync": sha, "migrate": sha}
    assert k.ran == [(step, heads[step]) for step in ran]
    written = run(rows(fresh, task))
    (restarting,) = typed(written, "rollout.restarting")
    named = {"sync": "dependencies", "backup": "backup", "migrate": "migrate"}
    order = ["fetch", "restart class", *(["backup"] if "backup" in ran else []), "fast-forward"]
    order += [named[s] for s in ran if s != "backup"]
    assert restarting["effect_id"] == effect and restarting["steps"] == order
    assert typed(written, "rollout.failed") == [] and typed(written, "notice.requested") == []


# -- the exit ----------------------------------------------------------------------------


def test_python_m_core_serve_exits_with_status_1_on_a_restart(monkeypatch):
    import core.__main__ as main

    async def restarting(*args, **kw):
        raise rollout.Restart("a" * 40)

    monkeypatch.setattr(main, "port", lambda: judgement.JudgementPort({}))
    monkeypatch.setattr(main, "runners", lambda port: {})
    monkeypatch.setattr(serve, "serve", restarting)
    with pytest.raises(SystemExit) as exc:
        run(main._serve())
    assert exc.value.code == f"kernel restarting for {'a' * 40}"  # a message: status 1


# -- the bridges -------------------------------------------------------------------------

# A scratch layout like this repository's: telegram imports core.intake
# inside a function and its own wire relatively; core.intake imports
# core.channels; nothing imports core/serve.py.
LAYOUT = {
    "bridges/__init__.py": "", "bridges/telegram/__init__.py": "",
    "bridges/telegram/bridge.py": "from . import wire\n\ndef go():\n    from core import intake\n",
    "bridges/telegram/wire.py": "import json\n", "bridges/slack/sub/x.py": "",
    "bridges/slack/__init__.py": "from bridges.slack.sub import x\n",
    "bridges/slack/sub/__init__.py": "from core.bridge import Outbox\n",
    "bridges/whatsapp/child/wa.mjs": "", "bridges/whatsapp/__init__.py": "import core.bridge\n", "core/__init__.py": "",
    "core/intake.py": "from core.channels import C\n", "core/channels.py": "C = 1\n", "core/bridge.py": "",
    "core/serve.py": "from core import intake\n",
}  # fmt: skip


def layout(tmp_path: Path) -> tuple[Path, str]:
    co = tmp_path / "co"
    subprocess.run([settings.git_bin, "init", "-q", "-b", "main", str(co)], check=True)
    for path, text in LAYOUT.items():
        sha = commit(co, path, text, path)
    return co, sha


def test_a_bridges_closure_and_what_a_diff_reaches(tmp_path):
    co, _ = layout(tmp_path)
    files = {n: rollout.closure(co, n) for n in ("telegram", "slack", "whatsapp")}
    assert files["telegram"] == {
        "bridges/__init__.py", "bridges/telegram/__init__.py", "bridges/telegram/bridge.py",
        "bridges/telegram/wire.py", "core/__init__.py", "core/intake.py", "core/channels.py",
    }  # fmt: skip
    assert {"bridges/slack/sub/__init__.py", "core/bridge.py", "core/__init__.py"} <= files["slack"]
    assert not {"core/intake.py", "core/serve.py"} & files["slack"]
    # This checkout: the shared code is in every bridge's, the kernel's own in none.
    for name in rollout.BRIDGES:
        mine = rollout.closure(Path(__file__).resolve().parent.parent, name)
        assert {"core/bridge.py", "core/intake.py", "core/channels.py"} <= mine, name
        assert not {"core/serve.py", "core/rollout.py", "core/router.py"} & mine, name
    assert rollout.reaches(["core/channels.py"], files["telegram"], "telegram")
    assert not rollout.reaches(["core/channels.py"], files["slack"], "slack")
    assert not rollout.reaches(["bridges/slack/sub/x.py"], files["telegram"], "telegram")
    assert rollout.reaches(["bridges/whatsapp/child/wa.mjs"], files["whatsapp"], "whatsapp")
    quiet = ["docs/a.md", "tests/t.py", "persona/p.md", "skills/s.md", "README.md"]
    for name, f in files.items():
        assert rollout.reaches(["uv.lock"], f, name) and rollout.reaches(["pyproject.toml"], f, name)
        assert not rollout.reaches(quiet, f, name)


def test_which_live_bridges_are_stale(tmp_path):
    co, base = layout(tmp_path)
    shared = commit(co, "core/channels.py", "C = 2\n", "shared")
    running = commit(co, "core/serve.py", "x = 1\n", "kernel only")
    ahead = commit(co, "bridges/telegram/wire.py", "import os\n", "telegram ahead")
    assert rollout.stale(co, running, [("telegram", running), ("slack", base), ("whatsapp", base)]) == set()
    # Behind and reached, behind on a quiet diff, ahead, unstamped, an unknown sha, no head.
    for sha, stale in [(base, 1), (shared, 0), (ahead, 1), (None, 1), ("f" * 40, 1), (rollout.NO_HEAD, 0)]:
        assert rollout.stale(co, running, [("telegram", sha)]) == ({"telegram"} if stale else set()), sha


def test_the_voice_job_is_stale_when_a_diff_since_reaches_what_it_imports(tmp_path):
    co, base = layout(tmp_path)
    voice = commit(co, "tools/voice.py", "from core import intake\n", "voice")
    elsewhere = commit(co, "core/serve.py", "x = 2\n", "kernel only")
    shared = commit(co, "core/channels.py", "C = 3\n", "shared")
    assert not rollout.voice_stale(co, elsewhere, [voice])
    assert rollout.voice_stale(co, shared, [elsewhere])  # what voice imports, transitively
    assert rollout.voice_stale(co, voice, [base]) and rollout.voice_stale(co, shared, ["f" * 40])
    assert not rollout.voice_stale(co, shared, [])


def test_a_rollouts_end_restarts_the_voice_job_when_it_reaches_it(fresh, tmp_path):
    """The voice job ran without `/hear` on every Mac for days after the
    change that added it (2026-11-05): the rollout that reaches it kicks it,
    before the dashboard."""
    co, base = layout(tmp_path)
    voice = commit(co, "tools/voice.py", "import json\n", "voice")
    running = commit(co, "core/serve.py", "x = 2\n", "kernel only")

    async def go(since):
        task, effect = await new_task(fresh), uuid.uuid4().hex
        kicked = []
        async with await db.connect(fresh) as conn:
            await ledger.append(
                conn, task, "rollout.restarting", {"effect_id": effect, "sha": running, "from": since}
            )
            await serve.recover(conn, checkout=co, running=running, kick=lambda label: kicked.append(label))
        return kicked

    assert run(go(base)) == [rollout.VOICE, rollout.UI]
    assert run(go(voice)) == [rollout.UI]


def test_a_kick_is_launchctl_kickstart_and_its_failure_a_reason(monkeypatch):
    import core.bridge

    for name, label in rollout.BRIDGES.items():
        assert __import__(f"bridges.{name}.__main__", fromlist=["LABEL"]).LABEL == label
    assert __import__("tools.voice", fromlist=["LABEL"]).LABEL == rollout.VOICE
    assert core.bridge.NO_HEAD == rollout.NO_HEAD
    monkeypatch.setattr(rollout.binaries, "require", lambda p: str(p))
    assert rollout.kick_argv("com.x") == ["/bin/launchctl", "kickstart", "-k", f"gui/{os.getuid()}/com.x"]
    outcomes = iter([0, 113, None])  # one per kick below; None: it never returns

    def fake(argv, timeout, **kw):
        assert argv == rollout.kick_argv("com.x")
        if (code := next(outcomes)) is None:
            raise subprocess.TimeoutExpired(argv, timeout)
        return subprocess.CompletedProcess(argv, code, "", "Could not find service\n")

    monkeypatch.setattr(rollout.subprocess, "run", fake)
    assert rollout.kick("com.x") is None
    assert rollout.kick("com.x") == "launchctl kickstart exited with status 113: Could not find service"
    assert "did not return" in rollout.kick("com.x")


async def holding(dsn, name: str, channel: str | None = None, wait: bool = True):
    """A connection named `name`, holding (or with `wait=False` waiting on)
    `channel`'s bridge lock: an advisory lock is the database's own, and the
    machine's bridges hold theirs in the kernel's."""
    conn = await db.connect(dsn, application_name=name)
    lock = ("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (f"bridge:{channel}:{settings.machine}",))
    if channel:
        conn.waiting = asyncio.create_task(conn.execute(*lock)) if not wait else await conn.execute(*lock)
    return conn


def test_a_rollouts_end_restarts_the_stale_bridges_holding_their_locks(fresh, tmp_path, monkeypatch):
    """A stale holder is kicked before `rollout.ended`, which names it; a
    current holder, a stale waiter, other connections, and another
    database's bridge are not. (`NO_HEAD`: `test_which_live_bridges_are_stale`.)"""
    # The kick restarts nothing, so no bridge connects again: not waited for.
    monkeypatch.setattr(serve, "BRIDGE_WAIT_S", 0.0)
    co, base = layout(tmp_path)
    commit(co, "core/channels.py", "C = 2\n", "channels")  # reaches telegram
    running = commit(co, "core/bridge.py", "X = 1\n", "bridge")  # reaches slack, whatsapp
    kicked: list[str] = []
    other = db.migrate(f"{TEST_DB}_rollout_other", fresh=True)

    def kick(label):
        with psycopg.connect(fresh) as c:  # nothing is ended before the kick
            assert c.execute("SELECT count(*) FROM events WHERE type = 'rollout.ended'").fetchone()[0] == 0
        kicked.append(label)
        return "no such service" if label == "com.valor.email" else None

    async def go():
        task, effect = await new_task(fresh), uuid.uuid4().hex
        async with await db.connect(fresh) as conn:
            await ledger.append(conn, task, "rollout.restarting", {"effect_id": effect, "sha": running})
        named = [(f"valor-telegram@{base}", "telegram"), (f"valor-slack@{running}", "slack"),
                 ("valor-email", "email"),  # unstamped: started before stamps
                 ("valor-email-watch", None), (f"valor-kernel@{base}", None), (f"valor-bogus@{base}", None),
                 ("valor-telegram-perform", None)]  # fmt: skip
        conns = [await holding(fresh, n, ch) for n, ch in named]
        conns.append(await holding(other, f"valor-whatsapp@{base}", "whatsapp"))
        # A second slack, stale, waiting on the lock the current one holds; closed last, so its wait ends.
        waiter = await holding(fresh, f"valor-slack@{base}", "slack", wait=False)
        async with await db.connect(fresh) as conn:
            q = "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
            while (await (await conn.execute(q)).fetchone())[0] == 0:
                await asyncio.sleep(0.05)
        try:
            async with await db.connect(fresh) as conn:
                done = await serve.recover(conn, checkout=co, running=running, kick=kick)
                again = await serve.recover(conn, checkout=co, running=running, kick=kick)
        finally:
            for c in [*reversed(conns), waiter]:
                await c.close()
            waiter.waiting.cancel()
        return task, effect, done, again

    task, effect, done, again = run(go())
    # The dashboard last, every time: it holds no lock to read.
    assert kicked == ["com.valor.kernel.telegram", "com.valor.email", rollout.UI]
    assert done["bridges"] == ["com.valor.kernel.telegram", rollout.UI] and done["rolled"] == [effect]
    assert again["bridges"] == [] and again["rolled"] == []  # nothing to end: no kick
    (ended,) = typed(run(rows(fresh, task)), "rollout.ended")
    assert ended["restarted"] == {"com.valor.kernel.telegram": base, rollout.UI: None}
    assert ended["restart_failed"] == {"com.valor.email": "no such service"}


def test_a_failed_bridge_pass_still_ends_the_rollout_and_the_stamp(fresh, tmp_path, monkeypatch):
    import core.bridge

    co, running = layout(tmp_path)
    calls = []

    async def broken(*a, **kw):
        calls.append(a)
        raise psycopg.OperationalError("gone")

    async def go():
        task = await new_task(fresh)
        async with await db.connect(fresh) as conn:
            await ledger.append(conn, task, "rollout.restarting", {"effect_id": "e1", "sha": running})
            monkeypatch.setattr(serve, "restart_bridges", broken)
            unread = await serve.recover(conn, checkout=None, running=running, kick=lambda label: None)
            assert calls == []  # no checkout: no bridge is read or kicked
            done = await serve.recover(conn, checkout=co, running=running, kick=lambda label: None)
        return task, unread, done

    task, unread, done = run(go())
    assert unread["rolled"] == [] and unread["bridges"] == []
    assert done["rolled"] == ["e1"] and done["bridges"] == []
    (ended,) = typed(run(rows(fresh, task)), "rollout.ended")
    assert "restarted" not in ended
    # The stamp: the lock connection names the head, or `none` when git fails.
    seen, bridge = [], FakeBridge("whatsapp")

    async def named(outbox):
        q = "SELECT application_name FROM pg_stat_activity WHERE pid = pg_backend_pid()"
        seen.append((await (await outbox.conn.execute(q)).fetchone())[0])

    bridge.run = named
    monkeypatch.setattr(core.bridge, "ROOT", co)
    for head in (lambda root: running, mock.Mock(side_effect=rollout.binaries.Untrusted("no git"))):
        monkeypatch.setattr(core.bridge.git, "head", head)
        with pytest.raises(SystemExit):
            run(core.bridge.serve(bridge, fresh))
    assert seen == [f"valor-whatsapp@{running}", "valor-whatsapp@none"]


# -- updates (docs/plans/update.md) ------------------------------------------------------

ROOM = "-1009000000001"  # the made-up engineering room: valor.toml's update_chat in the test below


async def asked(dsn, **kw) -> str:
    async with await db.connect(dsn) as conn:
        return await intake.request_update(conn, by="tom", via="test", **kw)


def updates(dsn) -> list[dict]:
    return run(rows(dsn, intake.UPDATES))


def reports(dsn) -> list[tuple[str, dict]]:
    """The update stream's reports, wherever they were written: the
    session that heard each, or the stream itself when none did."""

    async def go():
        async with await db.connect(dsn) as conn:
            return await (
                await conn.execute(
                    "SELECT task_id, payload FROM events WHERE type = 'child.reported' "
                    "AND payload->>'from' = %s ORDER BY id",
                    (intake.UPDATES,),
                )
            ).fetchall()

    return [tuple(r) for r in run(go())]


def test_an_update_to_a_tip_ahead_restarts_and_recover_ends_it_kicking_the_dashboard(fresh, tmp_path):
    repo = Repo(tmp_path)
    sha = repo.land("core/b.py")
    request = run(asked(fresh))
    assert run(asked(fresh)) == request  # one open request: a second joins it
    assert run(tick(kernel(fresh, repo, "none"), fresh)) == sha and repo.head() == sha
    (restarting,) = typed(updates(fresh), "rollout.restarting")
    assert (restarting["effect_id"], restarting["sha"], restarting["from"]) == (request, sha, repo.base)
    kicked: list[str] = []

    async def go():
        bridge = await holding(fresh, "valor-telegram", "telegram")  # unstamped: stale
        try:
            async with await db.connect(fresh) as conn:
                return await serve.recover(
                    conn, checkout=repo.co, running=sha, kick=kicked.append, setup=dict
                )
        finally:
            await bridge.close()

    assert run(go())["rolled"] == [request]
    assert kicked == ["com.valor.kernel.telegram", rollout.UI]
    (ended,) = typed(updates(fresh), "rollout.ended")
    assert (ended["outcome"], ended["head"]) == ("done", sha)
    assert "setup" not in ended  # nothing fixed: nothing recorded
    assert run(asked(fresh)) != request  # ended: the next request is a new one


def test_a_rollout_with_a_changed_lockfile_installs_before_the_whatsapp_kick(fresh, tmp_path, monkeypatch):
    """VALOR-QF (#3698): a start restarting the WhatsApp bridge before setup's
    `npm ci` left the new child loading a node_modules being rewritten."""
    monkeypatch.setattr(serve, "BRIDGE_WAIT_S", 0.0)  # the test's bridge never reconnects
    repo = Repo(tmp_path)
    sha = repo.land("bridges/whatsapp/child/package-lock.json", '{"lockfileVersion": 3}\n')
    request = run(asked(fresh))
    assert run(tick(kernel(fresh, repo, "none"), fresh)) == sha
    order: list[str] = []

    def setup():
        order.append("npm ci")
        return {"fixed": [rollout.BRIDGES["whatsapp"]]}

    async def go():
        bridge = await holding(fresh, f"valor-whatsapp@{repo.base}", "whatsapp")  # on the old commit
        try:
            async with await db.connect(fresh) as conn:
                return await serve.recover(
                    conn, checkout=repo.co, running=sha, kick=order.append, setup=setup
                )
        finally:
            await bridge.close()

    assert run(go())["bridges"] == [rollout.BRIDGES["whatsapp"], rollout.UI]
    assert order == ["npm ci", rollout.BRIDGES["whatsapp"], rollout.UI]
    (ended,) = typed(updates(fresh), "rollout.ended")
    assert ended["effect_id"] == request
    assert ended["setup"] == {"fixed": [rollout.BRIDGES["whatsapp"]]}
    assert ended["restarted"] == {rollout.BRIDGES["whatsapp"]: repo.base, rollout.UI: None}


def test_an_update_to_the_started_commit_ends_up_to_date_that_wake(fresh, tmp_path):
    repo = Repo(tmp_path)
    request = run(asked(fresh))
    assert run(tick(kernel(fresh, repo, "none"), fresh)) is None
    (ended,) = typed(updates(fresh), "rollout.ended")
    assert ended == {"effect_id": request, "outcome": "up_to_date", "sha": repo.base}


def test_a_fast_forward_only_update_ends_with_from(fresh, tmp_path):
    repo = Repo(tmp_path)
    sha = repo.land("docs/x.md")
    request = run(asked(fresh))
    assert run(tick(kernel(fresh, repo, "none"), fresh)) is None
    (ended,) = typed(updates(fresh), "rollout.ended")
    assert ended == {
        "effect_id": request,
        "outcome": "done",
        "head": sha,
        "steps": ["fetch", "restart class", "fast-forward"],
        "from": repo.base,
    }


def test_a_merge_due_with_an_update_rolls_once_by_the_request(fresh, tmp_path):
    repo = Repo(tmp_path)
    merged = repo.land("core/b.py")
    task = run(new_task(fresh))
    effect = run(landed(fresh, task, repo.url, merged))
    tip = repo.land("core/c.py")
    request = run(asked(fresh))
    assert run(tick(kernel(fresh, repo, task), fresh)) == tip
    (restarting,) = typed(updates(fresh), "rollout.restarting")
    assert restarting["effect_id"] == request
    assert restarting["covers"] == [{"effect_id": effect, "task_id": task, "sha": merged}]
    assert typed(run(rows(fresh, task)), "rollout.restarting") == []
    assert sorted(run(recovered(fresh, repo, tip))) == sorted([effect, request])
    (ended,) = typed(run(rows(fresh, task)), "rollout.ended")
    assert ended["rolled_by"] == request


def test_a_judge_error_fails_the_merge_and_never_the_update(fresh, tmp_path, monkeypatch):
    repo = Repo(tmp_path)
    task = run(new_task(fresh))
    run(landed(fresh, task, repo.url, repo.land("core/b.py")))
    run(asked(fresh))

    def refused(*a):
        raise git.GitError("config refused")

    monkeypatch.setattr(rollout, "judge", refused)
    assert run(tick(kernel(fresh, repo, task), fresh)) is None
    (failed,) = typed(run(rows(fresh, task)), "rollout.failed")
    assert failed["step"] == "fetch"
    assert typed(updates(fresh), "rollout.failed") == []


@pytest.mark.parametrize("error", [git.GitError("no remote"), credentials.CredentialError("no key")])
def test_a_failed_update_fetch_waits_for_the_tick_and_tells_the_room(fresh, tmp_path, monkeypatch, error):
    repo = Repo(tmp_path)
    request = run(asked(fresh, reply={"channel": "telegram", "chat_id": ROOM, "message_id": "77"}))
    calls = []

    def tip(*a):
        calls.append(a)
        raise error

    monkeypatch.setattr(rollout, "tip", tip)
    k = kernel(fresh, repo, "none")
    run(tick(k, fresh))
    run(tick(k, fresh))
    assert len(calls) == 1  # not again before the next `serve_tick_s` wake
    (failed,) = typed(updates(fresh), "rollout.failed")
    assert (failed["effect_id"], failed["step"], failed["reason"]) == (request, "fetch", str(error))
    for _ in range(rollout.NOTICE_AFTER - 1):
        k.parked_at = float("-inf")
        run(tick(k, fresh))
    assert len(calls) == rollout.NOTICE_AFTER
    # No project lists the room here, so no session hears it: the record holds it.
    ((where, notice),) = reports(fresh)
    assert notice["text"].startswith("I could not update my own system: ")
    assert (where, notice["kind"], notice["quiet"]) == (intake.UPDATES, "rollout", True)
    assert len(typed(updates(fresh), "rollout.failed")) == 1  # the same step and reason: one row


def test_a_failed_update_fetch_stays_open_across_a_start_and_rolls_on_the_next_fetch(
    fresh, tmp_path, monkeypatch
):
    repo = Repo(tmp_path)
    sha = repo.land("core/b.py")
    request = run(asked(fresh, reply={"channel": "telegram", "chat_id": ROOM, "message_id": "77"}))

    def down(*a):
        raise git.GitError("network down")

    with monkeypatch.context() as m:
        m.setattr(rollout, "tip", down)
        run(tick(kernel(fresh, repo, "none"), fresh))
    assert run(recovered(fresh, repo, repo.base)) == []
    assert typed(updates(fresh), "rollout.ended") == []
    assert run(tick(kernel(fresh, repo, "none"), fresh)) == sha and repo.head() == sha
    assert not [n for _, n in reports(fresh) if "I run" in n["text"]]
    assert run(recovered(fresh, repo, sha)) == [request]
    (ended,) = typed(updates(fresh), "rollout.ended")
    assert (ended["outcome"], ended["head"]) == ("done", sha)


def test_update_wait_past_its_deadline_exits_1_writing_nothing_more(fresh, monkeypatch):
    import argparse

    import core.__main__ as main

    monkeypatch.setattr(main, "UPDATE_WAIT_S", 0.0)

    async def go():
        async with await db.connect(fresh) as conn:
            await main._update(conn, argparse.Namespace(by="tom", wait=True))

    with pytest.raises(SystemExit) as exc:
        run(go())
    assert "still open" in str(exc.value.code)
    assert [r["type"] for r in updates(fresh)] == ["update.requested"]


async def waited(dsn, monkeypatch, rows_after, wait_s=0.0):
    """`update --wait` joining a request whose rows `rows_after(conn,
    request)` writes first: the exit it raised, or None."""
    import argparse

    import core.__main__ as main

    monkeypatch.setattr(main, "UPDATE_WAIT_S", wait_s)
    request = await asked(dsn)

    async def joined(conn, **kw):
        return request  # as `request_update` joins a request still open

    monkeypatch.setattr(intake, "request_update", joined)
    async with await db.connect(dsn) as conn:
        await rows_after(conn, request)
        try:
            await main._update(conn, argparse.Namespace(by="tom", wait=True))
        except SystemExit as exc:
            return exc.code
    return None


async def append(conn, kind, payload):
    async with conn.transaction():
        await ledger.append(conn, intake.UPDATES, kind, payload)


def test_update_wait_after_a_failure_then_a_hold_keeps_waiting(fresh, monkeypatch):
    """The cowboy case (docs/plans/update-wait-latest.md): a request joined
    once its fetch failed and its rollout then held is still open."""

    async def rows_after(conn, request):
        await append(
            conn, "rollout.failed", {"effect_id": request, "sha": "", "step": "fetch", "reason": "R"}
        )
        await append(conn, "rollout.held", {"effect_id": request, "sha": "abc"})

    code = run(waited(fresh, monkeypatch, rows_after, wait_s=1.0))  # one poll, then the deadline
    assert "still open" in code and "failed" not in code


def test_update_wait_after_a_failure_then_a_hold_and_an_end_prints_the_end(fresh, monkeypatch, capsys):
    async def rows_after(conn, request):
        await append(
            conn, "rollout.failed", {"effect_id": request, "sha": "", "step": "fetch", "reason": "R"}
        )
        await append(conn, "rollout.held", {"effect_id": request, "sha": "abc"})
        await append(conn, "rollout.restarting", {"effect_id": request, "sha": "abc", "from": "old"})
        await append(
            conn, "rollout.ended",
            {"effect_id": request, "outcome": "done", "sha": "abc", "head": "abc", "restarted": {"bridge": "ok"}},
        )  # fmt: skip

    assert run(waited(fresh, monkeypatch, rows_after, wait_s=5.0)) is None
    out = capsys.readouterr().out
    assert "done: from old to abc" in out and "restarted bridge" in out


def test_update_wait_on_a_failure_as_the_latest_row_exits_with_it(fresh, monkeypatch):
    async def rows_after(conn, request):
        await append(conn, "rollout.held", {"effect_id": request, "sha": "abc"})
        await append(
            conn, "rollout.failed", {"effect_id": request, "sha": "abc", "step": "sync", "reason": "S"}
        )

    assert run(waited(fresh, monkeypatch, rows_after, wait_s=5.0)) == "failed at sync: S"


def test_the_same_failure_after_a_hold_is_a_new_row_and_ends_the_wait(fresh, tmp_path, monkeypatch):
    k = kernel(fresh, Repo(tmp_path), "none")

    async def rows_after(conn, request):
        m = rollout.Merge(request, intake.UPDATES, 0, "", "", "")
        await k._failed(conn, m, ["fetch"], "fetch", "R")
        await k._failed(conn, m, ["fetch"], "fetch", "R")  # nothing between: one row
        await append(conn, "rollout.held", {"effect_id": request, "sha": "abc"})
        await k._failed(conn, m, ["fetch"], "fetch", "R")

    assert run(waited(fresh, monkeypatch, rows_after, wait_s=5.0)) == "failed at fetch: R"
    assert [r["type"] for r in updates(fresh) if r["type"].startswith("rollout.")] == [
        "rollout.failed", "rollout.held", "rollout.failed",
    ]  # fmt: skip


async def posted(dsn, text: str, chat: str = ROOM) -> dict:
    """A Telegram group message from a member who is not Tom, received
    and bound: its binding."""
    mid = str(uuid.uuid4().int % 10**9)
    inbound = intake.Inbound(
        channel="telegram", chat_id=chat, chat_kind="group", message_id=mid, sender_id="78",
        sender_name="Kim", sent_at="2026-10-20T09:30:00+00:00", text=text, reply_to=None,
    )  # fmt: skip
    async with await db.connect(dsn) as conn:
        got = await intake.receive(conn, inbound)
        await intake.bind(conn)
    (bound,) = await of_type(dsn, "message.bound", received_id=got.received_id)
    return bound | {"message_id": mid}


def test_a_valor_spec_without_update_chat_or_with_one_that_does_not_normalise_updates_from_no_chat(
    fresh, tmp_path
):
    """The spec's `update_chat` is the one source (docs/plans/update.md): with
    none, `/update` in a listed room is an ordinary message; with one that is
    not a chat, the spec is refused and no chat updates."""
    with bridges.operator(tmp_path):
        spec = Path(settings.projects_dir) / "valor.toml"
        spec.write_text(bridges.VALOR_SPEC + f'chats = ["telegram:{ROOM}"]\n')
        assert run(posted(fresh, "/update"))["as"] != "update"
        spec.write_text(bridges.VALOR_SPEC + f'chats = ["telegram:{ROOM}"]\nupdate_chat = "nowhere"\n')
        assert run(posted(fresh, "/update"))["as"] != "update"
        assert typed(updates(fresh), "update.requested") == []


def test_update_in_the_engineering_room_is_a_request_and_one_report_to_its_session(fresh, tmp_path):
    with bridges.operator(tmp_path):
        (Path(settings.projects_dir) / "valor.toml").write_text(
            bridges.VALOR_SPEC
            + f'chats = ["telegram:{ROOM}", "telegram:-1001"]\nupdate_chat = "telegram:{ROOM}"\n'
        )
        first = run(posted(fresh, " /update "))
        second = run(posted(fresh, "/update@valorengels_bot"))
        assert (first["as"], second["as"]) == ("update", "update")
        (request,) = typed(updates(fresh), "update.requested")
        assert (request["by"], request["via"]) == ("Kim", "telegram")
        assert request["reply"] == {"channel": "telegram", "chat_id": ROOM, "message_id": first["message_id"]}
        for text, chat in (("/update please", ROOM), ("/update", "-1001")):
            assert run(posted(fresh, text, chat))["as"] != "update"
        assert len(typed(updates(fresh), "update.requested")) == 1

        repo = Repo(tmp_path)
        for _ in range(2):  # a new kernel each time, as after a restart
            k = kernel(fresh, repo, "none")
            run(tick(k, fresh))
            run(tick(k, fresh))
        ((where, reply),) = reports(fresh)
        assert (reply["about_key"], reply["kind"]) == (f"update:{request['request_id']}", "update")
        assert where == run(session_of(fresh, ROOM)) and not reply.get("quiet")
        assert reply["text"] == (
            f"Your /update in this chat (message {first['message_id']}): "
            f"I am already up to date, at {repo.base[:12]}."
        )
        assert not typed(updates(fresh), "notice.requested")


def test_update_in_a_room_with_no_session_open_opens_one_for_its_report(fresh, tmp_path):
    """`/update` binds to no session; when it ends, the room's session is
    opened to hear its report, once over several ticks."""
    with bridges.operator(tmp_path):
        (Path(settings.projects_dir) / "valor.toml").write_text(
            bridges.VALOR_SPEC + f'chats = ["telegram:{ROOM}"]\nupdate_chat = "telegram:{ROOM}"\n'
        )
        first = run(posted(fresh, "/update"))
        assert first["as"] == "update" and run(session_of(fresh, ROOM)) is None
        repo = Repo(tmp_path)
        k = kernel(fresh, repo, "none")
        for _ in range(3):
            run(tick(k, fresh))
        opened = run(session_of(fresh, ROOM))
        ((where, reply),) = reports(fresh)
        assert opened is not None and where == opened and reply["kind"] == "update"


async def session_of(dsn, chat):
    async with await db.connect(dsn) as conn:
        return await intake.chat_session(conn, "telegram", chat)


def test_the_update_routine_writes_one_request_and_no_task(fresh, monkeypatch):
    import dataclasses

    import core.__main__ as main
    from core import routines

    monkeypatch.setattr(main, "settings", dataclasses.replace(settings, uv="/usr/bin/true"))

    async def go():
        async with await db.connect(fresh) as conn:
            await routines.run(conn, "update", main._routine_runners(), directory=serve.ROOT / "routines")

    run(go())
    (request,) = typed(updates(fresh), "update.requested")
    assert (request["by"], request["via"]) == ("routine", "routine")
    (ran,) = run(of_type(fresh, "routine.ran"))
    assert (ran["run"], ran["outcome"]) == (None, "started")
    (objective,) = run(of_type(fresh, "task.started"))  # the routine's own record; no run task
    assert objective["objective"] == "update"


def test_the_update_routine_prunes_uv_and_leaves_low_disk_to_the_watch(fresh, tmp_path, monkeypatch):
    """The prune is started and left running: a task's uv holding the
    Mac's shared cache makes `uv cache prune` wait, and the routine must
    still end and report (a uv here that blocks until released)."""
    import dataclasses
    import shutil

    import core.__main__ as main
    from core import routines

    uv = tmp_path / "uv"
    release = tmp_path / "release"
    uv.write_text(f'#!/bin/sh\necho "$@" >> {tmp_path}/argv\nwhile [ ! -e {release} ]; do sleep 0.05; done\n')
    uv.chmod(0o755)
    from bridges.meet import google

    profile = signed(tmp_path / "meet-chrome")
    changed = dataclasses.replace(settings, uv=str(uv), meet_profile=profile)
    # The call profile is read through `google`'s settings, and the accounts from the
    # Mac's own specs: both stubbed, or the Mac's real sign-in decides the report.
    monkeypatch.setattr(main, "settings", changed)
    monkeypatch.setattr(google, "settings", changed)
    monkeypatch.setattr(google.Account, "here", classmethod(lambda cls, specs=None: [cls.own()]))
    monkeypatch.setattr(shutil, "disk_usage", lambda _: shutil._ntuple_diskusage(228e9, 220e9, 8e9))

    async def go():
        async with await db.connect(fresh) as conn:
            for _ in range(2):
                await routines.run(conn, "update", main._routine_runners(), directory=serve.ROOT / "routines")

    try:
        run(go())
        ran = run(of_type(fresh, "routine.ran"))
        assert len(ran) == 2 and ran[0]["summary"].endswith("; uv cache prune started; 8 GB free")
        for _ in range(600):  # 30 s: under the parallel suite the stub had not started in 5 s (2026-12-03)
            if (tmp_path / "argv").exists() and (tmp_path / "argv").read_text() == "cache prune\n" * 2:
                break
            time.sleep(0.05)
        assert (tmp_path / "argv").read_text() == "cache prune\n" * 2
    finally:
        release.touch()
    assert reports(fresh) == []  # low disk is the watch's report (routines/watch), not the update's


def signed(profile: Path, email: str | None = "valor@yuda.me") -> str:
    """A call profile as Chrome leaves it, signed in to `email` (none: signed out)."""
    from tests.test_meet_sign_in import signed_in

    signed_in(profile, email=email)
    return str(profile)


def test_the_update_names_an_unsigned_call_profile_once_a_week_per_mac(fresh, tmp_path, monkeypatch):
    """The Charlie's call profile was first signed in when Tom was asked
    mid-call (2026-11-02): each Mac's update tells him beforehand."""
    import dataclasses
    import shutil

    import core.__main__ as main
    from core import routines

    uv = tmp_path / "uv"
    uv.write_text("#!/bin/sh\n")
    uv.chmod(0o755)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: shutil._ntuple_diskusage(228e9, 100e9, 128e9))
    out = signed(tmp_path / "out", email=None)
    inside = signed(tmp_path / "in")

    from bridges.meet import google

    async def update(machine, profile, day):
        changed = dataclasses.replace(settings, uv=str(uv), machine=machine, meet_profile=profile)
        monkeypatch.setattr(main, "settings", changed)
        monkeypatch.setattr(google, "settings", changed)
        async with await db.connect(fresh) as conn:
            ctx = routines.Context(conn, None, "update", datetime(2026, 11, day, 20, tzinfo=UTC), None)
            await main.update_runner(ctx)

    async def go():
        await update("Valor the Alpha", out, 3)  # a Tuesday
        await update("Valor the Alpha", out, 4)  # the same week: no second notice
        await update("Valor the Bravo", out, 4)  # another Mac that week: its own
        await update("Valor the Delta", inside, 4)  # signed in: nothing
        await update("Valor the Alpha", out, 10)  # the next week: again

    run(go())
    got = [n for _, n in reports(fresh)]
    assert [n["about_key"] for n in got] == ["meet-profile:Valor the Alpha:2026-W45",
                                             "meet-profile:Valor the Bravo:2026-W45",
                                             "meet-profile:Valor the Alpha:2026-W46"]  # fmt: skip
    assert all(n["kind"] == "rollout" and "meet-sign-in" in n["text"] for n in got)
    assert got[1]["text"].startswith("Valor the Bravo cannot join a Google Meet call")
    assert got[1]["text"].endswith("The Chrome window may be left open; the next call quits it.")

    # A second account on the Mac (docs/plans/9f4967d9-google-per-project.md): its
    # own notice, its own week, naming its own command; own's, signed in, says nothing.
    client = google.Account("valor@client.example")
    monkeypatch.setattr(google.Account, "here", classmethod(lambda cls, specs=None: [cls.own(), client]))
    run(update("Valor the Delta", inside, 4))
    run(update("Valor the Delta", inside, 5))
    (late,) = [n for _, n in reports(fresh)][3:]
    assert late["about_key"] == "meet-profile:Valor the Delta:valor@client.example:2026-W45"
    assert (
        "as valor@client.example" in late["text"]
        and "meet-sign-in --account valor@client.example" in late["text"]
    )


def test_python_m_ui_plist_is_the_dashboards_job():
    import plistlib

    done = subprocess.run([sys.executable, "-m", "ui", "--plist"], capture_output=True, check=True)
    job, kernel_job = plistlib.loads(done.stdout), plistlib.loads(serve.plist())
    assert job["Label"] == rollout.UI == "com.valor.ui"
    assert job["ProgramArguments"] == [*kernel_job["ProgramArguments"][:2], "-m", "ui"]
    assert job["StandardOutPath"].endswith("ui.log") and "ProcessType" not in job


def test_an_update_that_rolls_nothing_still_checks_the_setup(fresh, tmp_path):
    repo = Repo(tmp_path)
    request = run(asked(fresh))
    k = kernel(fresh, repo, "none")
    k.setup = lambda: {"fixed": ["com.valor.voice"]}
    assert run(tick(k, fresh)) is None
    (ended,) = typed(updates(fresh), "rollout.ended")
    assert ended == {
        "effect_id": request,
        "outcome": "up_to_date",
        "sha": repo.base,
        "setup": {"fixed": ["com.valor.voice"]},
    }


# -- connected means the bridge's own connection is up (Tom, 2026-10-25) ------------


def test_a_bridge_is_connected_only_while_its_own_connection_is_up(fresh, tmp_path, monkeypatch):
    """Its lock connection runs from start, before it connects, so a Slack
    bridge whose connect keeps failing is not connected; once up it is,
    from then; after a disconnect, or a listener the database dropped and
    `wait` replaced while it was up, as it is."""
    from core import bridge as port
    from core import permissions

    monkeypatch.setattr(permissions, "AGENTS", tmp_path)
    (tmp_path / f"{rollout.BRIDGES['slack']}.plist").write_bytes(b"")
    slack = FakeBridge("slack")
    up = [False]

    async def connected():
        return up[0]

    slack.connected = connected

    async def go():
        seen = []
        lock = await db.connect(fresh, application_name="valor-slack@abc123")
        listener = await db.connect(fresh, application_name="valor-slack-listen")
        async with await db.connect(fresh) as conn:
            outbox = port.Outbox(slack, {}, conn, conn, listener, fresh)

            async def state():
                await outbox.report()
                (s,) = [s for s in await rollout.services(conn) if s["name"] == "slack"]
                seen.append((s["commit"], s["since"] is not None))
                return s["since"]

            await state()
            up[0] = True
            since = await state()
            # This database's only: another worker's bridge test is on the same server.
            await conn.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                               "WHERE datname = current_database() "
                               "AND application_name LIKE 'valor-slack-up@%%'")  # fmt: skip
            with bridges.configure(serve_tick_s=0.05):
                assert await outbox.wait() is False
            again = await state()
            up[0] = False
            await state()
            await outbox.listener.close()
        await lock.close()
        return seen, since, again

    seen, since, again = run(go())
    assert seen == [("abc123", False), ("abc123", True), ("abc123", True), ("abc123", False)]
    assert since == again and rollout.states([{"name": "slack", "since": since}]) == {
        "slack": f"connected since {since:%Y-%m-%d %H:%M:%S} UTC"
    }
    assert rollout.states([{"name": "kernel", "since": since}, {"name": "slack", "since": None}]) == {
        "slack": "not connected"
    }


def test_a_bridge_of_two_workspaces_is_one_row_with_each_parts_state(fresh, tmp_path, monkeypatch):
    """Slack serving two workspaces is one `slack` row, its commit from the
    lock connection, `parts` each workspace's since, and `since` None while
    either is down; a bridge of one part keeps the plain name."""
    from core import bridge as port
    from core import permissions

    monkeypatch.setattr(permissions, "AGENTS", tmp_path)
    (tmp_path / f"{rollout.BRIDGES['slack']}.plist").write_bytes(b"")
    slack = FakeBridge("slack")
    up = {"T0AAA": False, "T0BBB": False}

    async def connected():
        return dict(up)

    slack.connected = connected

    async def go():
        seen = []
        lock = await db.connect(fresh, application_name="valor-slack@abc123")
        listener = await db.connect(fresh, application_name="valor-slack-listen")
        async with await db.connect(fresh) as conn:
            outbox = port.Outbox(slack, {}, conn, conn, listener, fresh)

            async def state():
                await outbox.report()
                (s,) = [s for s in await rollout.services(conn) if s["name"] == "slack"]
                seen.append((outbox.named.partition("@")[2].count("="), s["commit"], s["since"] is not None))
                return s

            await state()
            up["T0BBB"] = True
            half = await state()
            up["T0AAA"] = True
            whole = await state()
            up["T0BBB"] = False
            await state()
            up.pop("T0BBB")
            one = await state()
            await outbox.listener.close()
        await lock.close()
        return seen, half, whole, one

    seen, half, whole, one = run(go())
    assert seen == [(0, "abc123", False), (2, "abc123", False), (2, "abc123", True), (2, "abc123", False),
                    (0, "abc123", True)]  # fmt: skip
    assert half["parts"]["T0AAA"] is None and half["parts"]["T0BBB"] and half["since"] is None
    assert whole["since"] == min(whole["parts"].values()) and "parts" not in one
    a, b = (f"{whole['parts'][t]:%Y-%m-%d %H:%M:%S} UTC" for t in ("T0AAA", "T0BBB"))
    assert rollout.states([whole, half]) == {
        "slack": f"not connected (T0AAA not connected, T0BBB connected since {b})"
    }
    assert rollout.states([whole]) == {
        "slack": f"connected since {min(a, b)} (T0AAA connected since {a}, T0BBB connected since {b})"
    }


def test_an_update_waits_for_every_workspace_of_a_restarted_slack_bridge(fresh, tmp_path, monkeypatch):
    """The old process's name, both parts up before the restart, is not
    taken for the new one; one part back is not enough; both are."""
    import time
    from datetime import UTC, datetime

    from core import permissions

    monkeypatch.setattr(permissions, "AGENTS", tmp_path)
    (tmp_path / f"{rollout.BRIDGES['slack']}.plist").write_bytes(b"")
    monkeypatch.setattr(serve, "BRIDGE_WAIT_S", 5.0)
    done = {"restarted": {rollout.BRIDGES["slack"]: "restarted"}}

    async def update(both: bool):
        old = int(time.time()) - 3600
        named = await db.connect(fresh, application_name=f"valor-slack-up@T0AAA={old},T0BBB={old}")
        after = datetime.now(UTC).replace(microsecond=0)

        async def comes():
            await asyncio.sleep(1.1)
            await named.close()
            now = int(time.time())
            return await db.connect(
                fresh, application_name=f"valor-slack-up@T0AAA={now},T0BBB={now if both else 0}"
            )

        coming = asyncio.create_task(comes())
        async with await db.connect(fresh) as conn:
            states = await serve.bridge_states(conn, done, after)
        await (await coming).close()
        return states["bridges"]["slack"]

    assert run(update(True)).startswith("connected since ")
    assert run(update(False)).startswith("not connected (T0AAA connected since ")


def test_a_killed_bridge_still_listed_beside_its_successor_does_not_hide_it(fresh, tmp_path, monkeypatch):
    """Each part's newest stamp is the bridge's, whichever row Postgres lists last."""
    import time
    from datetime import UTC, datetime

    from core import permissions

    monkeypatch.setattr(permissions, "AGENTS", tmp_path)
    old, now = int(time.time()) - 3600, int(time.time())

    async def go():
        held = [
            await db.connect(fresh, application_name=f"valor-slack-up@T0AAA={old},T0BBB={old}"),
            await db.connect(fresh, application_name=f"valor-slack-up@T0AAA={now},T0BBB={now}"),
            await db.connect(fresh, application_name=f"valor-telegram-up@{now}"),
            await db.connect(fresh, application_name=f"valor-telegram-up@{old}"),
        ]
        try:
            async with await db.connect(fresh) as conn:
                return {s["name"]: s for s in await rollout.services(conn)}
        finally:
            for c in held:
                await c.close()

    found = run(go())
    stamp = datetime.fromtimestamp(now, UTC)
    assert found["slack"]["since"] == stamp and set(found["slack"]["parts"].values()) == {stamp}
    assert found["telegram"]["since"] == stamp


def test_an_update_reports_each_bridges_state_waiting_for_one_it_installed(fresh, tmp_path, monkeypatch):
    """The `rollout.ended` row names each installed bridge connected or
    not; a bridge the setup check just installed is waited for, and one
    that never connects in `BRIDGE_WAIT_S` is named not connected."""
    import time

    from core import permissions

    agents = tmp_path / "agents"
    agents.mkdir()
    monkeypatch.setattr(permissions, "AGENTS", agents)
    for label in (rollout.BRIDGES["telegram"], rollout.BRIDGES["slack"]):
        (agents / f"{label}.plist").write_bytes(b"")
    monkeypatch.setattr(serve, "BRIDGE_WAIT_S", 3.0)
    repo = Repo(tmp_path)

    async def update(slack_comes: bool):
        request = await asked(fresh)
        telegram = await db.connect(fresh, application_name=f"valor-telegram-up@{int(time.time()) - 3600}")
        k = kernel(fresh, repo, "none")
        installed = asyncio.Event()
        loop = asyncio.get_running_loop()

        def setup():
            loop.call_soon_threadsafe(installed.set)
            return {"fixed": [permissions.SLACK]}

        k.setup = setup
        late = []

        async def connects():  # the job the setup check loaded, connecting a second later
            await installed.wait()
            await asyncio.sleep(1.1)
            late.append(await db.connect(fresh, application_name=f"valor-slack-up@{int(time.time())}"))

        coming = asyncio.create_task(connects()) if slack_comes else None
        await tick(k, fresh)
        if coming:
            await coming
        for c in [telegram, *late]:
            await c.close()
        (ended,) = [
            r for r in typed(await rows(fresh, intake.UPDATES), "rollout.ended") if r["effect_id"] == request
        ]
        return ended["bridges"]

    came, never = run(update(True)), run(update(False))
    assert came["telegram"].startswith("connected since ") and came["slack"].startswith("connected since ")
    assert never["slack"] == "not connected" and never["telegram"].startswith("connected since ")
    assert serve.said(never) == f"slack not connected; telegram {never['telegram']}"


# -- a held rollout (task 99962267) ---------------------------------------------------------


async def _held_now(dsn):
    from core import health

    async with await db.connect(dsn) as conn:
        return await health.holding(conn)


def _busy(k: serve.Kernel) -> None:
    """A job other than a background turn's, so the kernel holds its restart."""
    k.jobs["busy"] = asyncio.get_running_loop().create_future()


def test_a_held_merge_is_one_row_across_kernel_restarts_and_ends_when_a_start_contains_it(
    fresh, tmp_path, monkeypatch
):
    """Tom, 2026-12-10: health said healthy while a rollout held new jobs.
    The hold is one `rollout.held` row from its first wake, kept through a
    kernel restarted mid-hold (its time is the hold's start, read from the
    ledger), stuck past `HOLD_STUCK_S`, and ended when the kernel starts on
    a commit containing the merge."""
    from core import health

    repo = Repo(tmp_path)
    sha = repo.land("core/b.py")

    async def go():
        task = await new_task(fresh)
        effect = await landed(fresh, task, repo.url, sha)
        k = kernel(fresh, repo, task)
        _busy(k)
        assert await tick(k, fresh) is None
        assert await tick(k, fresh) is None
        again = kernel(fresh, repo, task)  # launchd restarted the kernel, still on the base
        _busy(again)
        assert await tick(again, fresh) is None
        written = await rows(fresh, task)
        (held,) = [r for r in written if r["type"] == "rollout.held"]
        assert held["payload"] == {"effect_id": effect, "sha": sha}
        now = await _held_now(fresh)
        assert now == {"sha": sha, "since": held["at"].astimezone(UTC).isoformat(timespec="seconds"),
                       "stuck": False}  # fmt: skip
        monkeypatch.setattr(health, "HOLD_STUCK_S", 0.0)
        assert (await _held_now(fresh))["stuck"] is True
        for name, value in (("services", lambda agents: {}), ("tailscale", lambda: None),
                            ("claude", lambda: None), ("apps", dict), ("logged_in", lambda: True)):  # fmt: skip
            monkeypatch.setattr(health, name, value)
        out = await health.report(fresh, agents=tmp_path)
        assert out["held"]["stuck"] and out["probe"] is None and out["healthy"] is False
        scripted.git(repo.co, "merge", "-q", "--ff-only", sha)  # started on a commit containing it
        assert effect in await recovered(fresh, repo, sha)
        assert await _held_now(fresh) is None
        assert typed(await rows(fresh, task), "rollout.ended", effect_id=effect)

    run(go())


def test_a_held_merge_a_later_restart_covers_is_not_held(fresh, tmp_path):
    repo = Repo(tmp_path)
    first = repo.land("core/b.py")

    async def go():
        task = await new_task(fresh)
        effect = await landed(fresh, task, repo.url, first)
        k = kernel(fresh, repo, task)
        _busy(k)
        assert await tick(k, fresh) is None
        assert (await _held_now(fresh))["sha"] == first
        second = repo.land("core/c.py")
        await landed(fresh, task, repo.url, second)
        del k.jobs["busy"]
        assert await tick(k, fresh) == second
        (restarting,) = typed(await rows(fresh, task), "rollout.restarting")
        assert [c["effect_id"] for c in restarting["covers"]] == [effect]
        assert await _held_now(fresh) is None

    run(go())


# -- chats answered during a hold (task fa7d1f33) ---------------------------------------


async def _hold_kernel(dsn, *task_ids: str) -> serve.Kernel:
    """A real kernel scheduling `task_ids`, its job starts recorded in
    `k.started` (kind, task) instead of run."""
    k = serve.Kernel(None, {}, None, dsn)
    k.started = []

    async def active(conn):
        return list(task_ids)

    def record(kind):
        async def job(task_id, *_):
            k.started.append((kind, task_id))

        return job

    k.active = active
    k._step, k._recollect, k._provision = record("step"), record("recollect"), record("provision")
    return k


async def _schedule(k: serve.Kernel, dsn: str) -> list[tuple[str, str]]:
    async with await db.connect(dsn) as conn:
        await k.schedule(conn)
    await asyncio.gather(*k.jobs.values())
    k.jobs.clear()
    return sorted(k.started)


async def _chat_waiting(dsn) -> str:
    """A chat session with a message to answer."""
    chat = await new_task(dsn, chat={"channel": "slack", "chat_id": "T1/C1"})
    async with await db.connect(dsn) as conn:
        await ledger.append(conn, chat, "message.steered", {"text": "hello?", "by": "tom", "via": "slack"})
    return chat


@pytest.mark.parametrize("why", ["restart_due", "python_moved"])
def test_a_chat_is_answered_while_a_restart_waits_and_no_other_task_starts(fresh, why):
    """The Bald, 2026-12-17: a merge held new jobs behind one build turn
    for over six hours, and Tom's four messages in a team chat got no answer.
    While a merge or a moved interpreter waits on the running jobs, a chat
    session's step starts; a task in judge, an uncollected one, and one
    waiting to be provisioned start nothing, though each starts with no
    restart due."""

    async def go():
        chat = await _chat_waiting(fresh)
        judge = await new_task(fresh)
        uncollected = await new_task(fresh)
        unprovisioned = await new_task(fresh, project={"name": "nowhere"})
        k = await _hold_kernel(fresh, chat, judge, uncollected, unprovisioned)
        k.uncollected.add(uncollected)
        if why == "restart_due":
            k.restart_due = rollout.Merge("e", "t", 1, "u", "main", "s")
        else:
            k.python_moved = True
        held = await _schedule(k, fresh)
        k.restart_due, k.python_moved, k.started = None, False, []
        free = await _schedule(k, fresh)
        return chat, judge, uncollected, unprovisioned, held, free

    chat, judge, uncollected, unprovisioned, held, free = run(go())
    assert held == [("step", chat)]
    assert free == sorted([("step", chat), ("step", judge), ("recollect", uncollected),
                           ("provision", unprovisioned)])  # fmt: skip


def test_no_chat_starts_while_a_restart_request_drains(fresh):
    """After an open restart request drains, the update routine restarts the
    Mac, so a chat turn started then would be killed: nothing starts."""

    async def go():
        chat = await _chat_waiting(fresh)
        k = await _hold_kernel(fresh, chat)
        k.restarting = {"request_id": "r", "drained": False, "at": datetime.now(UTC)}
        return await _schedule(k, fresh)

    assert run(go()) == []


def test_a_chat_running_keeps_the_merge_held_and_the_merge_applies_before_the_next_chat(fresh, tmp_path):
    """A chat job started during a hold is a running job: the merge waits
    for it. Once every job has ended, the wake that finds a chat waiting
    restarts first (`roll` before `schedule`), so chats never postpone it."""
    repo = Repo(tmp_path)
    sha = repo.land("core/b.py")

    async def go():
        task = await new_task(fresh)
        await landed(fresh, task, repo.url, sha)
        k = kernel(fresh, repo, task)
        _busy(k)  # the long build turn
        assert await tick(k, fresh) is None
        del k.jobs["busy"]
        k.jobs["chat"] = asyncio.get_running_loop().create_future()  # a chat started during the hold
        assert await tick(k, fresh) is None
        assert ("migrate", repo.head()) not in k.ran and repo.head() == repo.base
        del k.jobs["chat"]
        k.ready.clear()
        restarted = await tick(k, fresh)
        return restarted, list(k.ready)

    restarted, ready = run(go())
    assert restarted == sha
    assert ready == []  # no chat was started on the wake that restarted
