"""A check's directory lasts as long as its run: its checkout and venv go
when the run ends, its `<name>.<step>.out` logs stay (the Charlie's disk
filled three times on 2026-11-10 with every check run of every task kept
until the task's reclaim)."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import binaries, checks, db, fresh, ledger, router, workspace
from core.machine import State
from core.settings import settings
from tests import bridges, scripted

pytestmark = pytest.mark.spend(usd=0)

TASK = "a1b2c3d4e5f6"
JUNIT = '<testsuite><testcase classname="t" name="a"/></testsuite>'


def git(repo: Path, *args: str) -> str:
    return subprocess.run([settings.git_bin, "-C", str(repo), *args], check=True, capture_output=True,
                          text=True).stdout.strip()  # fmt: skip


def test_a_fresh_directory_goes_when_its_run_ends_and_its_logs_stay(tmp_path):
    lay = workspace.Layout(tmp_path / TASK)

    async def go(fail: bool):
        async with workspace.fresh(lay.checks / "review-x") as check_dir:
            assert (check_dir / "tmp").is_dir() and (check_dir / "claude").is_dir()
            (check_dir / "repo" / ".venv").mkdir(parents=True)
            (lay.checks / "review-x.setup-0.out").write_text("log")
            if fail:
                raise ValueError("the run failed")
            return "verdict"

    assert asyncio.run(go(False)) == "verdict"
    assert not (lay.checks / "review-x").exists()
    with pytest.raises(ValueError):
        asyncio.run(go(True))
    assert not (lay.checks / "review-x").exists()
    assert (lay.checks / "review-x.setup-0.out").read_text() == "log"


def test_a_removal_that_fails_leaves_the_runs_result(tmp_path, monkeypatch, capsys):
    lay = workspace.Layout(tmp_path / TASK)
    real = workspace.rmtree

    async def go():
        async with workspace.fresh(lay.checks / "critique-x"):
            monkeypatch.setattr(workspace, "rmtree", lambda p: (_ for _ in ()).throw(OSError(66, "busy")))
            return "recorded"

    assert asyncio.run(go()) == "recorded"
    assert "critique-x: not removed after its run" in capsys.readouterr().err
    monkeypatch.setattr(workspace, "rmtree", real)

    async def again():  # the next run's fresh directory clears what was left
        async with workspace.fresh(lay.checks / "critique-x") as check_dir:
            return sorted(p.name for p in check_dir.iterdir())

    assert asyncio.run(again()) == ["claude", "codex", "pi", "tmp"]


@pytest.fixture
def made(tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "_valor_key", lambda: None)
    # A turn cannot nest sandbox-exec, so the suite runs unsandboxed here.
    monkeypatch.setattr(workspace, "sandboxed", lambda profile, mark, *argv: list(argv))
    ws, origin = scripted.workspace(tmp_path)
    scripted.commit(ws, "a.txt", "a\n", "a commit")
    git(ws, "push", "-q", "origin", "HEAD:refs/heads/main")
    work = tmp_path / "work"
    spec = workspace.Spec(name="app", repo=str(origin), kind="plain", suite="true")
    # The test's own task id: a check's processes are reaped by a mark made
    # from it, so a shared one would kill another worker's.
    task = ledger.new_id()
    workspace.provision(task, spec, {}, work=work)
    return workspace.layout(task, work), git(ws, "rev-parse", "HEAD")


def suite(lay, sha, command, *, stop_after=None, setup="true"):
    b = SimpleNamespace(mirror=str(lay.mirror), project={"suite": command, "setup": [setup]})

    async def go():
        stop = asyncio.create_task(asyncio.sleep(3600 if stop_after is None else stop_after))
        try:
            return await checks.suite(
                SimpleNamespace(task_id=lay.root.name), lay, b, sha, "head", stop, digest="d"
            )
        finally:
            stop.cancel()

    return asyncio.run(go())


FAILED = '<testsuite><testcase classname="t" name="a"><failure message="boom">trace</failure></testcase></testsuite>'


def name_of(sha: str) -> str:
    """The check's name as the verify runner builds it (`test-<role>-<sha12>`)."""
    return f"test-head-{sha[:12]}"


def test_a_suite_runs_checkout_goes_and_its_report_stays_beside_its_logs(made):
    lay, sha = made
    for _ in range(2):  # a second run at the same commit checks out again
        ran = suite(lay, sha, f"printf '{FAILED}' > {{junit}}")
        assert ran["exit"] == 0 and ran["tests"]["failed"] == ["t::a"] and ran["cause"] is None, ran
        assert not (lay.checks / name_of(sha)).exists()
    names = {p.name for p in lay.checks.iterdir()}
    assert {f"{name_of(sha)}.suite.out", f"{name_of(sha)}.setup-0.out", f"{name_of(sha)}.junit.xml"} <= names
    # The verify runner reads the failure's message after the checkout is gone.
    assert checks.junit_failures(lay.checks, name_of(sha)) == [
        {"id": "t::a", "kind": "failed", "message": "boom", "text": "trace"}
    ]


@pytest.mark.parametrize("setup", ["true", "exit 4"])
def test_a_run_that_writes_no_report_never_reads_the_last_ones(made, setup):
    lay, sha = made
    assert suite(lay, sha, f"printf '{FAILED}' > {{junit}}")["tests"]["failed"] == ["t::a"]
    ran = suite(lay, sha, "exit 3", setup=setup)
    assert ran["tests"] is None and checks.junit_failures(lay.checks, name_of(sha)) == []


def test_a_report_left_as_a_link_or_a_directory_is_refused_and_nothing_outside_is_moved(made, tmp_path):
    lay, sha = made
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "junit.xml").write_text(FAILED)
    ran = suite(lay, sha, f"ln -s {outside / 'junit.xml'} {{junit}}")
    assert "is a link" in ran["junit"] and ran["tests"] is None
    assert checks.junit_failures(lay.checks, name_of(sha)) == []
    # `tmp` itself replaced by a link to a directory holding a report.
    ran = suite(lay, sha, f'd=$(dirname {{junit}}); rm -rf "$d"; ln -s {outside} "$d"')
    assert ran["tests"] is None and not (lay.checks / f"{name_of(sha)}.junit.xml").exists()
    assert (outside / "junit.xml").read_text() == FAILED
    # A directory where the report should be is refused, and the next run's report is read.
    ran = suite(lay, sha, "mkdir {junit} && touch {junit}/x")
    assert "not a" in ran["junit"] and ran["tests"] is None
    assert suite(lay, sha, f"printf '{JUNIT}' > {{junit}}")["tests"]["passed"] == ["t::a"]


def test_a_failed_setup_and_a_stop_leave_no_checkout(made):
    lay, sha = made
    ran = suite(lay, sha, "true", setup="exit 4")
    assert ran["setup"]["ok"] is False and ran["exit"] == 4
    assert not (lay.checks / name_of(sha)).exists()
    with pytest.raises(checks._Stopped):
        suite(lay, sha, "sleep 30", stop_after=0.5)
    assert not (lay.checks / f"test-head-{sha[:12]}").exists()


# -- the fresh runners: critique, review, docs -------------------------------------------------

# A fresh session's turn: prints its verdict as Claude Code's result; with
# `commit`, first commits a doc in its checkout and names that head.
VERDICT_TURN = r"""
import json, subprocess, sys
verdict, commit = json.loads(sys.argv[1]), sys.argv[2] == "1"
if commit:
    open("docs.md", "w").write("documented\n")
    git = [sys.argv[3], "-c", "user.name=d", "-c", "user.email=d@example.com"]
    subprocess.run([*git, "add", "docs.md"], check=True)
    subprocess.run([*git, "commit", "-qm", "docs"], check=True)
    verdict["head"] = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True,
                                     text=True).stdout.strip()
print(json.dumps({"result": json.dumps(verdict) if verdict else "no verdict here", "is_error": False,
                  "session_id": "00000000-0000-4000-8000-0000000000bb"}))
"""


def fresh_for(verdict: dict, commit: bool = False):
    from harnesses import claude_code

    def for_(prompt, checkout, model, harness, harness_name):
        def build(url, brief, turn_id, news="", subagent=""):
            return claude_code.TurnCommand(
                argv=[sys.executable, "-c", VERDICT_TURN, json.dumps(verdict), "1" if commit else "0",
                      settings.git_bin],
                env={**harness["env"], "PATH": os.environ["PATH"], "HOME": os.environ["HOME"]},
                cwd=checkout, harness="script", parse=claude_code.parse, tmpdir=harness["tmpdir"],
            )  # fmt: skip

        return build

    return for_


@pytest.fixture
def provisioned(dsn, tmp_path, monkeypatch):
    """A task in a provisioned workspace with a plan commit and a candidate
    after it, both in its mirror; `to(state)` writes its rows to there."""
    from tests.test_kernel import new_task
    from tests.test_machine import Ledger

    monkeypatch.setattr(workspace, "_valor_key", lambda: None)
    # A turn cannot nest sandbox-exec: the stand-in runs what follows `-f <profile>`.
    shim = tmp_path / "sandbox-exec"
    shim.write_text('#!/bin/sh\nwhile [ "$1" != "-f" ]; do shift; done\nshift 2\nexec "$@"\n')
    shim.chmod(0o755)
    require = binaries.require
    monkeypatch.setattr(
        binaries, "require", lambda p: str(shim) if p == binaries.SANDBOX_EXEC else require(p)
    )
    _, origin = scripted.workspace(tmp_path)
    task = asyncio.run(new_task(dsn))
    spec = workspace.Spec(name=f"app-{task}", repo=str(origin), kind="plain", suite="true")
    # The spec on disk now: its setup is the one a check runs.
    (Path(settings.projects_dir) / f"{spec.name}.toml").write_text(
        f'name = "{spec.name}"\nrepo = "{origin}"\nkind = "plain"\nsuite = "true"\nsetup = ["echo spec-now"]\n'
    )
    made = workspace.provision(task, spec, {}, work=tmp_path / "work")
    lay = workspace.Layout(Path(made.mirror).parent)
    repo = Path(made.workspace)
    plan = scripted.commit(repo, "docs/plans/p.md", "# the plan\n", "plan")
    candidate = scripted.commit(repo, "app.txt", "built\n", "candidate")
    git(lay.mirror, "fetch", "-q", str(repo), "HEAD:refs/valor/test-head")

    def to(state: State) -> None:
        led = Ledger().plan(commit=plan, path="docs/plans/p.md")
        if state is State.CHECKS:
            led.critique("sound").build(sha=candidate)

        async def write():
            async with await db.connect(dsn) as conn:
                await ledger.append(conn, task, "workspace.provisioned", {"fields": made.brief_fields()})
                for row in led.rows[1:]:
                    p = {k: f"{task}-{v}" if k == "turn_id" else v for k, v in row["payload"].items()}
                    if isinstance(p.get("candidate"), dict):
                        p["candidate"] = {**p["candidate"], "turn_id": f"{task}-{p['candidate']['turn_id']}"}
                    await ledger.append(conn, task, row["type"], p)

        asyncio.run(write())

    return SimpleNamespace(task=task, lay=lay, plan=plan, candidate=candidate, to=to)


def step(dsn, task, runner):
    async def go():
        gateway = await bridges.gateway(dsn)
        try:
            out = await runner(router.Context(gateway, task, dsn, scripted._always))
            async with await db.connect(dsn) as conn:
                return out, await ledger.read(conn, task)
        finally:
            await gateway.close()

    return asyncio.run(go())


def left(lay) -> list[str]:
    """What stays in `checks/` beside the `.out` logs."""
    return (
        sorted(p.name for p in lay.checks.iterdir() if not p.name.endswith(".out"))
        if lay.checks.exists()
        else []
    )


def test_a_critiques_verdict_is_recorded_and_its_folder_goes(dsn, provisioned):
    t = provisioned
    t.to(State.CRITIQUE)
    out, rows = step(dsn, t.task, fresh.critique_runner(fresh_for({"verdict": "sound", "findings": []})))
    assert out == {"status": "moved"}, out
    assert [r["payload"]["verdict"] for r in rows if r["type"] == "critique.decided"] == ["sound"]
    assert left(t.lay) == []


@pytest.mark.parametrize("verdict", [{"verdict": "pass", "findings": []}, {}])
def test_a_reviews_folder_goes_with_a_verdict_and_without_one(dsn, provisioned, verdict):
    t = provisioned
    t.to(State.CHECKS)
    out, rows = step(dsn, t.task, fresh.review_runner(fresh_for(verdict)))
    decided = [r["payload"]["verdict"] for r in rows if r["type"] == "review.decided"]
    if verdict:
        assert out == {"status": "moved"} and decided == ["pass"], out
    else:
        assert out["status"] == "failed" and "no verdict" in out["turn"]["result"] and decided == []
    assert left(t.lay) == []
    # The review ran the spec's setup as it is now, not the provisioned copy.
    assert any("spec-now" in p.read_text() for p in t.lay.checks.glob("review-*.setup-0.out"))


def test_the_docs_commit_reaches_the_mirror_before_its_folder_goes(dsn, provisioned):
    t = provisioned
    t.to(State.CHECKS)
    out, rows = step(
        dsn, t.task, fresh.docs_runner(fresh_for({"verdict": "updated", "findings": []}, commit=True))
    )
    kept = next(r["payload"] for r in rows if r["type"] == fresh.DOCS_KEPT)
    assert out == {"status": "moved"} and kept["refused"] is None and kept["kept"] != t.candidate, (out, kept)
    assert git(t.lay.mirror, "rev-parse", f"refs/valor/docs/{kept['turn_id']}") == kept["kept"]
    assert git(t.lay.mirror, "show", f"{kept['kept']}:docs.md") == "documented"
    assert left(t.lay) == []


@pytest.fixture
def levels(monkeypatch):
    """docs/plans/effort-levels.md: each fresh turn takes `EFFORT` by its
    stage's name, not the task's seat's or the reviewer seat's. Returns the
    level each fresh turn was built with, in order."""
    from core import settings as s

    for name, level in (("frontier", "max"), ("reviewer", "max"), ("critique", "low"), ("docs", "medium"),
                        ("review", "high")):  # fmt: skip
        monkeypatch.setitem(s.EFFORT, name, level)
    seen: list[str | None] = []

    def watching(verdict: dict, commit: bool = False):
        inner = fresh_for(verdict, commit)

        def for_(prompt, checkout, model, harness, harness_name):
            seen.append(harness.get("effort"))
            return inner(prompt, checkout, model, harness, harness_name)

        return for_

    return SimpleNamespace(seen=seen, watching=watching)


def test_a_critique_turn_runs_at_the_critique_entrys_level(dsn, provisioned, levels):
    provisioned.to(State.CRITIQUE)
    step(dsn, provisioned.task, fresh.critique_runner(levels.watching({"verdict": "sound", "findings": []})))
    assert levels.seen == ["low"]


def test_review_and_docs_turns_run_at_their_own_entrys_levels(dsn, provisioned, levels):
    provisioned.to(State.CHECKS)
    step(dsn, provisioned.task, fresh.review_runner(levels.watching({"verdict": "pass", "findings": []})))
    docs = fresh.docs_runner(levels.watching({"verdict": "updated", "findings": []}, commit=True))
    step(dsn, provisioned.task, docs)
    assert levels.seen == ["high", "medium"]


# -- a check runs the spec's commands as they are now, against the branch the head merged --


def spec_file(projects: Path, origin: Path, setup: str) -> None:
    (projects / "app.toml").write_text(
        f'name = "app"\nrepo = "{origin}"\nkind = "plain"\nbranch = "main"\n'
        f'setup = ["{setup}"]\nsuite = "echo now > {{junit}}.cmd"\nlint = "echo lint now"\n'
    )


@pytest.fixture
def renamed(tmp_path, monkeypatch):
    """A repository whose `old/` its main branch renamed to `new/` after a
    task started at the commit before; the task's head merged main past
    the rename. The spec on disk already says `cd new`."""
    monkeypatch.setattr(workspace, "_valor_key", lambda: None)
    monkeypatch.setattr(workspace, "sandboxed", lambda profile, mark, *argv: list(argv))
    ws, origin = scripted.workspace(tmp_path)
    scripted.commit(ws, "old/x.txt", "x\n", "old layout")
    git(ws, "push", "-q", "origin", "HEAD:refs/heads/main")
    base = git(ws, "rev-parse", "HEAD")
    work, projects = tmp_path / "work", tmp_path / "projects"
    projects.mkdir()
    with bridges.configure(projects_dir=str(projects), work_dir=str(work)):
        spec = workspace.Spec(name="app", repo=str(origin), kind="plain", suite="old suite",
                              setup=("cd old && true",), lint="old lint")  # fmt: skip
        task = ledger.new_id()
        made = workspace.provision(task, spec, {}, work=work)
        lay = workspace.layout(task, work)
        # The task's own commit, then main renames old/ to new/.
        scripted.commit(ws, "task.txt", "t\n", "the task's work")
        own = git(ws, "rev-parse", "HEAD")
        git(ws, "checkout", "-q", "-b", "main-now", base)
        git(ws, "mv", "old", "new")
        git(ws, "commit", "-qm", "rename old to new")
        git(ws, "push", "-q", "origin", "HEAD:refs/heads/main")
        rename = git(ws, "rev-parse", "HEAD")
        git(ws, "checkout", "-q", own)
        git(ws, "merge", "-q", "--no-edit", rename)
        head = git(ws, "rev-parse", "HEAD")
        git(lay.mirror, "fetch", "-q", str(ws), f"+{head}:refs/valor/candidates/c", f"+{own}:refs/valor/own")
        spec_file(projects, origin, "cd new && true")
        b = SimpleNamespace(mirror=str(lay.mirror), base_sha=base, project=made.project)
        yield SimpleNamespace(lay=lay, b=b, base=base, own=own, rename=rename, head=head, projects=projects)


def run_suite(lay, b, sha, role):
    async def go():
        stop = asyncio.create_task(asyncio.sleep(3600))
        try:
            return await checks.suite(SimpleNamespace(task_id=lay.root.name), lay, b, sha, role, stop,
                                      digest="d", lint=True)  # fmt: skip
        finally:
            stop.cancel()

    return asyncio.run(go())


def test_a_check_runs_the_setup_suite_and_lint_the_spec_gives_now(renamed):
    r = renamed
    # The copy made at provisioning fails setup on the renamed directory.
    stale = run_suite(r.lay, r.b, r.head, "head")
    assert stale["cause"] == "commit" and "cd old && true exited 1" in stale["why"], stale
    now = SimpleNamespace(**{**vars(r.b), "project": workspace.commands_now(r.b.project)})
    assert now.project["ports"] == r.b.project["ports"]  # the rest stays as provisioned
    ran = run_suite(r.lay, now, r.head, "head")
    assert ran["setup"]["ok"] and ran["command"] == "echo now > {junit}.cmd", ran
    assert ran["lint"]["command"] == "echo lint now", ran["lint"]
    # The changed setup changes the digest: the stale run is never reused.
    bin_dir = r.lay.root.parent / "bin"
    assert checks.environment_digest(r.b.mirror, r.head, r.b.project, bin_dir, {}) != (
        checks.environment_digest(now.mirror, r.head, now.project, bin_dir, {})
    )


def test_the_base_is_the_newest_branch_commit_the_head_merged_and_runs_the_new_setup(renamed):
    r = renamed
    with bridges.configure(projects_dir=str(r.projects), work_dir=str(r.lay.root.parent)):
        assert checks.test_base(r.b, None, r.head) == r.rename
        # A head that never merged the branch is compared with its own fork point.
        assert checks.test_base(r.b, None, r.own) == r.base
        # A head the branch already holds is never its own base.
        assert checks.test_base(r.b, None, r.rename) == r.base
    now = SimpleNamespace(**{**vars(r.b), "project": workspace.commands_now(r.b.project)})
    assert run_suite(r.lay, now, r.rename, "base")["setup"]["ok"]


def test_a_base_whose_setup_failed_charges_mains_red_tests_to_the_head():
    """What `test_base` spares a head that merged main: with no base results,
    a test already red on main counts as the candidate's failure."""
    base = {"cause": "commit", "exit": 1, "tests": None, "why": "setup failed at base"}
    head = {
        "cause": None,
        "exit": 1,
        "tests": {"passed": ["t::a"], "failed": ["t::red"], "errored": [], "skipped": []},
    }
    lists = checks.compare(base, head, lambda tid: False)
    assert lists["failures"] == ["t::red"] and lists["failing_at_base"] == []


def _ran(passed=(), errored=()):
    return {
        "cause": None,
        "exit": 1 if errored else 0,
        "tests": {"passed": list(passed), "failed": [], "errored": list(errored), "skipped": []},
    }


def test_a_head_that_ran_no_tests_is_pre_existing_when_base_ran_none_either():
    """Collection broken at base: head's subset of base's errors is not the candidate's failure."""
    lists = checks.compare(
        _ran(errored=["m.a", "m.b", "m.c", "m.d"]), _ran(errored=["m.b", "m.c", "m.d"]), lambda tid: False
    )
    assert lists["failures"] == []
    assert lists["failing_at_base"] == [checks.NO_TESTS_BOTH, "m.b", "m.c", "m.d"]


def test_a_new_collection_error_still_fails_when_neither_side_ran_tests():
    lists = checks.compare(_ran(errored=["m.a"]), _ran(errored=["m.a", "m.new"]), lambda tid: False)
    assert lists["failures"] == ["m.new"]
    assert checks.NO_TESTS_BOTH in lists["failing_at_base"]


@pytest.mark.parametrize("base", [_ran(passed=["t::a"]), {"cause": "commit", "exit": 1, "tests": None}])
def test_a_head_that_ran_no_tests_fails_where_base_ran_some_or_has_no_report(base):
    lists = checks.compare(base, _ran(errored=["m.a"]), lambda tid: False)
    assert checks.NO_TESTS in lists["failures"]
    assert checks.NO_TESTS_BOTH not in lists["failing_at_base"]


def test_a_suite_gets_the_change_and_says_what_cannot_run_on_this_mac(made):
    """Task 4cf8265e804b (2026-12-09): a Rust workspace whose crates/runner
    builds only on Linux failed every check from a Mac. A suite scopes itself
    to the change from `{base}` and `{head}`, as its CI does, and exits 77
    for what this Mac cannot run: not the commit's failure."""
    lay, sha = made
    ran = suite(lay, sha, "echo change {base}..{head}; echo 'runner: Linux only'; exit 77")
    assert ran["command"] == f"echo change {sha}..{sha}; echo 'runner: Linux only'; exit 77"
    assert ran["exit"] == checks.NOT_HERE and ran["cause"] is None and ran["why"] == "runner: Linux only"
    lists = checks.compare(ran, ran, lambda tid: False)
    assert lists["failures"] == [] and lists["failing_at_base"] == ["not run on this Mac: runner: Linux only"]


def test_what_ran_beside_what_could_not_is_still_compared():
    here = {"exit": checks.NOT_HERE, "why": "runner: Linux only"}
    base = {**_ran(passed=["t::a", "t::b"]), **here}
    head = {
        "cause": None,
        **here,
        "tests": {"passed": ["t::a"], "failed": ["t::b"], "errored": [], "skipped": []},
    }
    lists = checks.compare(base, head, lambda tid: False)
    assert lists["failures"] == ["t::b"] and lists["failing_at_base"] == [
        "not run on this Mac: runner: Linux only"
    ]
    empty = {"cause": None, **here, "tests": {"passed": [], "failed": [], "errored": [], "skipped": []}}
    assert checks.compare(base | {"tests": None}, empty, lambda tid: False)["failures"] == []
    # A head that cannot run where base ran tests has lost them.
    assert (
        "t::a"
        in checks.compare(_ran(passed=["t::a"]), {**here, "tests": None}, lambda tid: False)["failures"]
    )


def test_a_base_run_is_reused_only_for_the_same_change():
    rows = [{"type": checks.SUITE, "id": 1, "payload": {
        "commit": "b", "role": "base", "command": checks.command_for("s {base} {head}", "b", "h1"), "digest": "d"}}]  # fmt: skip
    assert checks.reusable(rows, "b", checks.command_for("s {base} {head}", "b", "h1"), "d", "base")
    assert not checks.reusable(rows, "b", checks.command_for("s {base} {head}", "b", "h2"), "d", "base")
