"""A task workspace holds only the task's own: its packages come from the
Mac's caches, and its clone, bare origin and kernel mirror borrow their git
history from the kernel's cache (the Charlie fell to 416 MB free on
2026-11-06 with every task holding its own copy of both)."""

import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from core import ledger, workspace
from core.settings import settings
from tests import scripted

pytestmark = pytest.mark.spend(usd=0)

CACHE_VARS = {"UV_CACHE_DIR", "UV_PYTHON_INSTALL_DIR", "npm_config_cache"}


def git(repo: Path, *args: str) -> str:
    return subprocess.run([settings.git_bin, "-C", str(repo), *args], check=True, capture_output=True,
                          text=True).stdout.strip()  # fmt: skip


def own_objects(repo: Path) -> int:
    """Objects stored in `repo` itself, loose and packed, not borrowed."""
    found = dict(line.split(": ") for line in git(repo, "count-objects", "-v").splitlines())
    return int(found["count"]) + int(found["in-pack"])


@pytest.fixture
def made(tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "_valor_key", lambda: None)
    ws, origin = scripted.workspace(tmp_path)
    for i in range(5):
        scripted.commit(ws, f"f{i}.txt", f"{i}\n", f"history {i}")
    git(ws, "push", "-q", "origin", "HEAD:refs/heads/main")
    work = tmp_path / "work"
    spec = workspace.Spec(name="app", repo=str(origin), kind="plain", suite="true")
    # A fresh id per test: `remove` reaps every process marked with its
    # task's id, so a shared one would kill another xdist worker's provisioning.
    task = ledger.new_id()
    return (
        workspace.provision(task, spec, {}, work=work),
        workspace.layout(task, work),
        ws,
        origin,
        spec,
        work,
        task,
    )


def test_a_workspace_uses_the_macs_package_caches_and_keeps_none_of_its_own(made):
    p, lay, *_ = made
    assert not CACHE_VARS & set(p.harness["env"]) and not (lay.root / "cache").exists()
    for services in (True, False):
        check = workspace.check_harness(lay, lay.checks / "test-x", [], p.harness["env"], services=services)
        assert not CACHE_VARS & set(check["env"])


def test_the_clone_origin_and_mirror_borrow_the_caches_history(made):
    _, lay, _, _, spec, work, _ = made
    cache = workspace.cache_path(spec.repo, work)
    for repo in (lay.repo, lay.origin, lay.mirror):
        git_dir = repo / ".git" if (repo / ".git").exists() else repo
        assert (git_dir / "objects" / "info" / "alternates").read_text().strip() == str(cache / "objects")
        assert own_objects(repo) == 0
        git(repo, "fsck", "--connectivity-only")
    assert own_objects(cache) >= 18  # six commits, their trees and blobs
    # A candidate reaches the mirror with only its own objects, and checks out there.
    sha = scripted.commit(lay.repo, "new.txt", "new\n", "candidate")
    # As `fetch_into_mirror` fetches, less the turn's sandbox (none nests in a turn).
    git(
        lay.mirror,
        "-c",
        "transfer.fsckObjects=true",
        "fetch",
        "-q",
        "--no-tags",
        str(lay.repo),
        f"+{sha}:refs/valor/c",
    )
    assert 0 < own_objects(lay.mirror) < 10  # the candidate's commit, tree and blob, not the history
    git(lay.mirror, "worktree", "add", "-q", "--detach", str(lay.checks / "wt"), sha)
    assert (lay.checks / "wt" / "new.txt").read_text() == "new\n"


def test_an_upstream_force_push_and_gc_in_the_cache_leave_the_workspace_whole(made, tmp_path):
    p, lay, _, origin, spec, work, task = made
    cache = workspace.cache_path(spec.repo, work)
    other = tmp_path / "other"
    subprocess.run([settings.git_bin, "init", "-q", "-b", "main", str(other)], check=True)
    scripted.commit(other, "README.md", "rewritten\n", "a new root")
    git(other, "push", "-q", "--force", str(origin), "HEAD:refs/heads/main")
    workspace._cache(spec, None, work)  # the kernel's next fetch
    git(cache, "gc", "-q")
    assert git(cache, "config", "gc.pruneExpire") == "never"
    for repo in (lay.repo, lay.origin, lay.mirror):
        git(repo, "fsck", "--connectivity-only")
    assert git(lay.repo, "cat-file", "-t", p.base_sha) == "commit"
    # Removing the workspace leaves the cache whole for the next task.
    workspace.remove(task, lay)
    git(cache, "fsck", "--connectivity-only")
    nxt = workspace.provision(ledger.new_id(), spec, {}, work=work)
    assert (Path(nxt.workspace) / "README.md").read_text() == "rewritten\n"


def test_a_cache_made_before_this_change_is_set_to_keep_every_object(made):
    *_, spec, work, _ = made
    cache = workspace.cache_path(spec.repo, work)
    git(cache, "config", "--unset", "gc.pruneExpire")
    workspace._cache(spec, None, work)
    assert git(cache, "config", "gc.pruneExpire") == "never"


def test_a_merge_lands_on_the_projects_repo_never_the_tasks_bare_origin(made, tmp_path):
    """Observed 2026-12-22 (review task 5700a0e4): a spec with no merge_url
    merged into the task's own bare origin, and 30 tasks ended `merged`
    with nothing on the project's GitHub."""
    from core import broker
    from tools import push_branch

    p, lay, _, origin, spec, work, _ = made
    assert spec.merge_url is None and p.origin_url == spec.repo and p.push_url == str(lay.origin)
    # The kernel's merge, built from the Brief as `core/__main__.py` builds it.
    sha = scripted.commit(lay.repo, "fix.txt", "fixed\n", "the fix")
    git(lay.mirror, "fetch", "-q", "--no-tags", str(lay.repo), f"+{sha}:refs/valor/c")
    merge = push_branch.Merge(lay.mirror, url=p.origin_url, branch=p.target_branch)
    merge._perform(
        broker.Action("merge", "main", {"url": p.origin_url, "target_branch": "main", "head_sha": sha})
    )
    assert git(origin, "rev-parse", "refs/heads/main") == sha
    assert git(lay.origin, "rev-parse", "refs/heads/main") != sha
    # A merge_url, when the spec names one, still wins.
    elsewhere = tmp_path / "elsewhere.git"
    subprocess.run([settings.git_bin, "clone", "-q", "--bare", str(origin), str(elsewhere)], check=True)
    named = workspace.provision(ledger.new_id(), replace(spec, merge_url=str(elsewhere)), {}, work=work)
    assert named.origin_url == str(elsewhere)
