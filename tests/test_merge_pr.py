"""A project's merge through its GitHub pull request (`merge = "pr"`,
`tools/push_branch.PullRequestMerge`): on real git, a bare repository
standing in for GitHub, and a fake gh at the boundary (`tests/fake_gh.py`)
that would accept any merge, so each test that holds one back shows the
kernel held it.

No model call. Live spend: none.
"""

import asyncio
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import broker, db, ledger, machine, outcomes, verdicts, workspace
from core import git as gitlib
from core.machine import State
from core.settings import settings
from tests import scripted
from tests.scripted import commit, git
from tools import push_branch
from tools.push_branch import PullRequestMerge, repo_slug

pytestmark = pytest.mark.spend(usd=0)

URL = "https://github.com/acme/app.git"
TASK = "abcdef0123456789"


class Hub:
    """A bare repository playing GitHub at `URL`, a kernel mirror that
    reaches it there, and the fake gh's state."""

    def __init__(self, tmp: Path, monkeypatch):
        self.remote, self.mirror, self.state = tmp / "github.git", tmp / "mirror", tmp / "gh.json"
        subprocess.run([settings.git_bin, "init", "-q", "--bare", str(self.remote)], check=True)
        subprocess.run([settings.git_bin, "init", "-q", "-b", "work", str(self.mirror)], check=True)
        git(self.mirror, "config", f"url.{self.remote}.insteadOf", URL)
        self.base = commit(self.mirror, "app.txt", "one\ntwo\nthree\n", "base")
        git(self.mirror, "push", "-q", URL, "HEAD:refs/heads/main")
        gh = tmp / "bin" / "gh"
        gh.parent.mkdir()
        gh.write_text(f'#!/bin/sh\nexec {sys.executable} -I {Path(__file__).parent / "fake_gh.py"} "$@"\n')
        gh.chmod(0o755)
        self.gh = str(gh)
        monkeypatch.setenv("FAKE_GH_STATE", str(self.state))
        monkeypatch.setenv("FAKE_GH_GIT", settings.git_bin)
        self.write({"repo": str(self.remote), "slug": "acme/app", "prs": []})

    def read(self) -> dict:
        return json.loads(self.state.read_text())

    def write(self, state: dict) -> None:
        self.state.write_text(json.dumps(state))

    def set(self, **kw) -> None:
        self.write({**self.read(), **kw})

    def main(self) -> str:
        return git(self.remote, "rev-parse", "main")

    def calls(self, verb: str) -> list:
        return [c for c in self.read().get("log", []) if c[:2] == ["pr", verb]]

    def performer(self) -> PullRequestMerge:
        return PullRequestMerge(self.mirror, url=URL, branch="main", task_id=TASK, gh=self.gh)

    def action(self, head: str, candidate: str | None = None, **more) -> broker.Action:
        return broker.Action("merge", "main", {
            "url": URL, "target_branch": "main", "head_sha": head,
            "candidate": {"sha": candidate or head, "turn_id": "t1"}, "pr_body": "the work", **more,
        })  # fmt: skip

    def open_pr(self, branch: str, sha: str, **more) -> None:
        git(self.mirror, "push", "-q", "-f", URL, f"{sha}:refs/heads/{branch}")
        state = self.read()
        n = len(state["prs"]) + 1
        state["prs"].append({"number": n, "url": f"https://github.com/acme/app/pull/{n}", "state": "OPEN",
                             "base": "main", "headRefName": branch, "title": "task's own", "isDraft": False,
                             "isCrossRepository": False, "createdAt": "2026-12-01T00:00:00Z", **more})  # fmt: skip
        self.write(state)


@pytest.fixture
def hub(tmp_path, monkeypatch):
    return Hub(tmp_path, monkeypatch)


GREEN = [{"__typename": "CheckRun", "name": "test", "status": "COMPLETED", "conclusion": "SUCCESS"}]


def fail(said: str) -> str:
    """How the kernel reads the error, as the broker records it."""
    return verdicts.merge_failure(verdicts.MergeTry("e", "failed", repr(gitlib.GitError(said)), None))


# -- landing through the pull request ---------------------------------------------------


def test_a_fresh_merge_opens_the_tasks_pull_request_and_squashes_it(hub):
    head = commit(hub.mirror, "app.txt", "one\nTWO\nthree\n", "change two")
    hub.set(view={"statusCheckRollup": GREEN})
    done = hub.performer()._perform(hub.action(head))
    main = hub.main()
    assert done == {"remote": URL, "branch": "main", "sha": head, "pr": "https://github.com/acme/app/pull/1",
                    "squash_sha": main}  # fmt: skip
    assert git(hub.remote, "rev-parse", "main^") == hub.base  # one commit, the squash
    assert git(hub.remote, "rev-parse", "main^{tree}") == git(hub.mirror, "rev-parse", f"{head}^{{tree}}")
    (pr,) = hub.read()["prs"]
    assert (
        pr["headRefName"] == f"valor/{TASK[:8]}" and pr["title"] == "change two" and pr["body"] == "the work"
    )
    assert "--delete-branch" in hub.calls("merge")[0]
    assert gitlib.remote_sha(hub.mirror, URL, f"valor/{TASK[:8]}") is None
    assert gitlib.has_commit(hub.mirror, main)  # fetched, for the next round to build on


@pytest.mark.parametrize(
    "view",
    [
        {"mergeStateStatus": "BLOCKED", "statusCheckRollup": GREEN},
        {"mergeStateStatus": "UNKNOWN", "statusCheckRollup": GREEN},
        {"statusCheckRollup": [{"name": "test", "status": "IN_PROGRESS", "conclusion": ""}]},
        {"statusCheckRollup": [{"context": "ci", "state": "PENDING"}]},
        {"statusCheckRollup": []},  # a new pull request whose checks have not registered
    ],
)
def test_a_pull_request_not_ready_is_not_merged_and_the_merge_waits(hub, view):
    head = commit(hub.mirror, "app.txt", "x\n", "change")
    hub.set(view=view)
    with pytest.raises(gitlib.GitError) as raised:
        hub.performer()._perform(hub.action(head))
    assert str(raised.value).startswith(verdicts.WAITING) and fail(str(raised.value)) == "waiting"
    assert hub.calls("merge") == [] and hub.main() == hub.base


def test_an_old_pull_request_with_no_checks_merges(hub):
    head = commit(hub.mirror, "app.txt", "x\n", "change")
    hub.set(created_at="2026-12-01T00:00:00+00:00", view={"statusCheckRollup": []})
    assert hub.performer()._perform(hub.action(head))["squash_sha"] == hub.main()


def test_failing_checks_fail_the_merge_at_once_though_github_says_blocked(hub):
    head = commit(hub.mirror, "app.txt", "x\n", "change")
    red = [GREEN[0], {"name": "admin-e2e", "status": "COMPLETED", "conclusion": "FAILURE"},
           {"name": "lint", "status": "IN_PROGRESS"}]  # fmt: skip
    hub.set(view={"mergeStateStatus": "BLOCKED", "statusCheckRollup": red})
    with pytest.raises(gitlib.GitError, match="checks failed: admin-e2e") as raised:
        hub.performer()._perform(hub.action(head))
    assert "https://github.com/acme/app/pull/1" in str(raised.value)
    assert fail(str(raised.value)) == "checks" and hub.main() == hub.base


def test_a_conflicting_pull_request_takes_the_moved_targets_path(hub):
    head = commit(hub.mirror, "app.txt", "x\n", "change")
    hub.set(view={"mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY", "statusCheckRollup": GREEN})
    with pytest.raises(gitlib.GitError) as raised:
        hub.performer()._perform(hub.action(head))
    assert fail(str(raised.value)) == "moved" and hub.main() == hub.base


def test_a_refused_token_takes_the_credential_path_and_a_sha_holding_403_does_not(hub):
    head = commit(hub.mirror, "app.txt", "x\n", "change")
    hub.set(fail={"pr create": "HTTP 401: Bad credentials (https://api.github.com/graphql)"})
    with pytest.raises(gitlib.GitError) as raised:
        hub.performer()._perform(hub.action(head))
    assert push_branch.PR_CREDENTIAL in str(raised.value) and fail(str(raised.value)) == "credential"
    hub.set(fail={"pr create": "GraphQL: No commits between main and 4031ab403e (createPullRequest)"})
    with pytest.raises(gitlib.GitError) as raised:
        hub.performer()._perform(hub.action(head))
    assert fail(str(raised.value)) == "transient"


# -- the task's own pull request ---------------------------------------------------------


def test_the_tasks_pull_request_at_the_candidate_is_fast_forwarded_and_merged(hub):
    """The client case: the task opened its PR at the candidate and the
    docs check committed above it. One PR merges; none is left open."""
    candidate = commit(hub.mirror, "app.txt", "x\n", "the change")
    head = commit(hub.mirror, "docs.md", "docs\n", "docs")
    hub.open_pr("valor/eng-1", candidate, isDraft=True)
    hub.set(view={"statusCheckRollup": GREEN})
    done = hub.performer()._perform(hub.action(head, candidate))
    (pr,) = hub.read()["prs"]
    assert done["pr"] == pr["url"] and pr["state"] == "MERGED" and pr["merged_head"] == head
    assert hub.calls("create") == [] and hub.calls("ready")  # the draft was marked ready


def test_a_superseded_pull_request_is_closed_naming_the_new_one(hub):
    """A carried candidate no longer descends from the task's old PR head."""
    old = commit(hub.mirror, "app.txt", "x\n", "the change")
    hub.open_pr("valor/eng-1", old)
    git(hub.mirror, "checkout", "-q", "-b", "other", hub.base)
    commit(hub.mirror, "theirs.txt", "t\n", "theirs")
    git(hub.mirror, "push", "-q", URL, "HEAD:refs/heads/main")
    head = commit(hub.mirror, "app.txt", "x\n", "the change, carried")
    hub.set(view={"statusCheckRollup": GREEN})
    hub.performer()._perform(hub.action(head, earlier=[old]))
    first, second = hub.read()["prs"]
    assert first["state"] == "CLOSED" and first["comment"] == f"Superseded by {second['url']}."
    assert second["state"] == "MERGED" and second["headRefName"] == f"valor/{TASK[:8]}"


def test_other_pull_requests_are_left_alone(hub):
    """A stale PR whose head is already on the target, and a fork's PR at
    the candidate, are not the task's."""
    hub.open_pr("someone/stale", hub.base)
    head = commit(hub.mirror, "app.txt", "x\n", "change")
    hub.open_pr("fork/main", head, isCrossRepository=True, headRefOid=head)
    hub.set(view={"statusCheckRollup": GREEN})
    hub.performer()._perform(hub.action(head))
    stale, fork, mine = hub.read()["prs"]
    assert stale["state"] == fork["state"] == "OPEN" and mine["state"] == "MERGED"


# -- the title: what the whole change does, from the delivery -------------------------------

TITLE = "Pin every GitHub Action to a commit SHA"


@pytest.mark.parametrize("n", [1, 3])
def test_the_pull_request_and_its_squash_take_the_deliverys_title_not_the_last_commits(hub, n):
    """The popoto case (2026-12-22): a squash titled for the last commit's
    small fix. With one commit GitHub would title the squash for it too,
    unless the merge names the subject."""
    for i in range(n):
        head = commit(hub.mirror, "app.txt", f"{i}\n", f"CLAUDE.md: move a paragraph {i}")
    hub.set(view={"statusCheckRollup": GREEN})
    hub.performer()._perform(hub.action(head, pr_title=TITLE))
    (pr,) = hub.read()["prs"]
    assert pr["title"] == TITLE and git(hub.remote, "log", "-1", "--format=%s", "main") == TITLE


def test_a_reused_pull_request_is_retitled_only_when_its_title_differs(hub):
    candidate = commit(hub.mirror, "app.txt", "x\n", "the change")
    head = commit(hub.mirror, "docs.md", "docs\n", "docs")
    hub.open_pr("valor/eng-1", candidate)  # titled "task's own"
    hub.set(view={"statusCheckRollup": GREEN})
    hub.performer()._perform(hub.action(head, candidate, pr_title=TITLE))
    (pr,) = hub.read()["prs"]
    assert pr["title"] == TITLE and len(hub.calls("edit")) == 1
    assert git(hub.remote, "log", "-1", "--format=%s", "main") == TITLE

    again = commit(hub.mirror, "b.txt", "y\n", "again")
    hub.open_pr("valor/eng-2", again, title=TITLE)
    hub.performer()._perform(hub.action(again, pr_title=TITLE))
    assert len(hub.calls("edit")) == 1


def test_a_delivery_without_a_title_keeps_the_old_titles(hub):
    """A merge requested before the title was asked for: a new pull request
    takes the candidate's subject; a reused one keeps its own title."""
    commit(hub.mirror, "app.txt", "x\n", "first")
    head = commit(hub.mirror, "app.txt", "y\n", "the change")
    hub.set(view={"statusCheckRollup": GREEN})
    hub.performer()._perform(hub.action(head))
    assert git(hub.remote, "log", "-1", "--format=%s", "main") == "the change"
    other = commit(hub.mirror, "b.txt", "z\n", "one")
    head = commit(hub.mirror, "b.txt", "w\n", "two")
    hub.open_pr("valor/eng-1", other)
    hub.performer()._perform(hub.action(head, other))
    assert git(hub.remote, "log", "-1", "--format=%s", "main") == "task's own" and hub.calls("edit") == []


def _fold(summary: str | None):
    return SimpleNamespace(
        delivery={"summary": summary}, checks={machine.Check.DOCS: SimpleNamespace(payload={})}, carried=[],
        candidate=SimpleNamespace(sha="c" * 40, turn_id="t1"),
    )  # fmt: skip


@pytest.mark.parametrize(
    "line",
    [
        f"Title: {TITLE}",
        f"**Title:** {TITLE}",
        f"  **Title**: `{TITLE}`",
        f'title: "{TITLE}"',
        f"_Title:_ {TITLE}",
    ],
)
def test_the_merge_reads_the_title_from_the_report_as_a_model_writes_it(line):
    from core.tasks import Brief

    b = Brief("do it", workspace="/x", origin_url=URL, target_branch="main")
    done = f"Title: the note is not the title\n---\n{line}\n\nWhat was delivered."
    p = verdicts.merge_action(_fold(done), b).payload
    assert p["pr_title"] == TITLE
    assert p["pr_body"].startswith("What was delivered.") and "Title" not in p["pr_body"]


def test_a_report_without_a_title_requests_none_and_a_long_one_is_cut():
    from core.tasks import Brief

    b = Brief("do it", workspace="/x", origin_url=URL, target_branch="main")
    p = verdicts.merge_action(_fold("Note.\n---\nWhat was delivered."), b).payload
    assert "pr_title" not in p and p["pr_body"].startswith("What was delivered.")
    long = verdicts.merge_action(_fold("Note.\n---\nTitle: " + "x" * 300), b).payload
    assert long["pr_title"] == "x" * 200


# -- already landed ------------------------------------------------------------------------


def test_a_head_already_on_the_target_is_done_with_nothing_merged(hub):
    head = commit(hub.mirror, "app.txt", "x\n", "change")
    git(hub.mirror, "push", "-q", URL, "HEAD:refs/heads/main")
    p = hub.performer()
    assert p._perform(hub.action(head)) == {"remote": URL, "branch": "main", "sha": head}
    assert p._lookup(hub.action(head)) == {"remote": URL, "branch": "main", "sha": head}
    assert hub.read().get("log", []) == []


def test_a_pull_request_the_task_merged_itself_is_not_merged_twice(hub):
    """Its PR merged at the candidate; the docs check's commit above it is
    named as left, and no second PR is opened."""
    candidate = commit(hub.mirror, "app.txt", "x\n", "the change")
    head = commit(hub.mirror, "docs.md", "docs\n", "docs")
    p = hub.performer()
    assert p._lookup(hub.action(head, candidate)) is None
    hub.open_pr("valor/eng-1", candidate)
    hub.set(view={"statusCheckRollup": GREEN})
    git_merge = subprocess.run([hub.gh, "pr", "merge", "1", "--squash", "--match-head-commit", candidate],
                               capture_output=True, text=True, check=False)  # fmt: skip
    assert git_merge.returncode == 0
    squash = hub.main()
    done = p._perform(hub.action(head, candidate))
    assert done["squash_sha"] == squash and done["left"] == [head] and done["pr"].endswith("/pull/1")
    assert p._lookup(hub.action(head, candidate))["squash_sha"] == squash
    assert hub.main() == squash and len(hub.calls("merge")) == 1 and hub.calls("create") == []


# -- the branch the pull request is pushed to --------------------------------------------


def test_a_pull_request_branch_is_pushed_under_an_explicit_lease(hub):
    one = commit(hub.mirror, "app.txt", "1\n", "one")
    gitlib.push_pr_branch(hub.mirror, URL, one, "valor/x", None)  # a new branch
    two = commit(hub.mirror, "app.txt", "2\n", "two")
    gitlib.push_pr_branch(hub.mirror, URL, two, "valor/x", one)  # a fast-forward
    git(hub.mirror, "checkout", "-q", "-b", "again", hub.base)
    three = commit(hub.mirror, "app.txt", "3\n", "three")
    gitlib.push_pr_branch(hub.mirror, URL, three, "valor/x", two)  # a rebased replacement
    assert gitlib.remote_sha(hub.mirror, URL, "valor/x") == three
    with pytest.raises(gitlib.GitError, match="stale info"):
        gitlib.push_pr_branch(hub.mirror, URL, one, "valor/x", two)  # moved under the lease
    with pytest.raises(gitlib.GitError):
        gitlib.push_pr_branch(hub.mirror, URL, one, "valor/y", three)  # expected a branch that is not there
    assert gitlib.remote_sha(hub.mirror, URL, "valor/x") == three


# -- a later round, after a squash ----------------------------------------------------------


def test_a_second_round_after_a_squash_carries_only_its_own_commits(hub, tmp_path, monkeypatch):
    """Round two changes the line round one changed. Its work branch is
    moved onto the squash commit, so its PR holds round two alone."""
    from core import binaries

    # A turn cannot nest sandbox-exec: the stand-in runs what follows `-f <profile>`.
    shim = tmp_path / "sandbox-exec"
    shim.write_text('#!/bin/sh\nwhile [ "$1" != "-f" ]; do shift; done\nshift 2\nexec "$@"\n')
    shim.chmod(0o755)
    require = binaries.require
    monkeypatch.setattr(
        binaries, "require", lambda p: str(shim) if p == binaries.SANDBOX_EXEC else require(p)
    )
    origin = tmp_path / "origin.git"
    subprocess.run([settings.git_bin, "init", "-q", "--bare", str(origin)], check=True)
    work = tmp_path / "work"
    subprocess.run([settings.git_bin, "clone", "-q", "-b", "work", str(hub.mirror), str(work)], check=True)
    git(work, "checkout", "-q", "-b", "valor/w")
    h0 = commit(work, "app.txt", "one\nTWO\nthree\n", "round one")
    git(hub.mirror, "fetch", "-q", str(work), f"{h0}:refs/valor/candidates/1")
    hub.set(view={"statusCheckRollup": GREEN})
    squash = hub.performer()._perform(hub.action(h0))["squash_sha"]
    profile = tmp_path / "turn.sb"
    workspace.bring_merged(work, hub.mirror, origin, h0, "main", profile, "t-merged", squash=squash)
    assert git(work, "rev-parse", "HEAD") == squash
    workspace.bring_merged(
        work, hub.mirror, origin, h0, "main", profile, "t-merged", squash=squash
    )  # idempotent
    h1 = commit(work, "app.txt", "one\nTwo, again\nthree\n", "round two")
    git(hub.mirror, "fetch", "-q", str(work), f"{h1}:refs/valor/candidates/2")
    done = hub.performer()._perform(hub.action(h1))
    assert git(hub.remote, "rev-list", "--count", f"{squash}..main") == "1"
    assert git(hub.remote, "show", "main:app.txt") == "one\nTwo, again\nthree"
    assert done["pr"].endswith("/pull/2")
    commit(work, "app.txt", "past\n", "past the merge")
    with pytest.raises(gitlib.GitError, match="commits past"):
        workspace.bring_merged(
            work, hub.mirror, origin, h1, "main", profile, "t-merged", squash=done["squash_sha"]
        )


def test_revert_reads_a_squash_landed_merge(tmp_path):
    cache = tmp_path / "cache"
    subprocess.run([settings.git_bin, "init", "-q", "-b", "main", str(cache)], check=True)
    commit(cache, "app.txt", "one\n", "base")
    squash = commit(cache, "app.txt", "two\n", "the change (#1)")
    git(cache, "revert", "--no-edit", squash)
    mirror = tmp_path / "w" / "task" / "mirror.git"
    mirror.mkdir(parents=True)
    brief = SimpleNamespace(push_url="/origin", origin_url=URL, mirror=str(mirror))
    target = outcomes._target_cache(brief)
    target.parent.mkdir(parents=True, exist_ok=True)
    cache.rename(target)
    merge = {
        "head_sha": "f" * 40,
        "squash_sha": squash,
        "target_branch": "main",
        "landed": {"commits": ["e" * 40]},
    }
    reading, why = outcomes.revert(brief, merge)
    assert why is None and reading["on_branch"] is True
    assert [r["reverts"] for r in reading["reverted_by"]] == [[squash]]


# -- the spec ------------------------------------------------------------------------------


def spec(**more) -> dict:
    return {"name": "acme", "repo": URL, "kind": "plain", "suite": "true", **more}


def test_the_spec_sets_the_merge_through_the_pull_request():
    assert workspace.Spec.from_dict(spec(merge="pr")).merge == "pr"
    assert workspace.Spec.from_dict(spec()).merge is None
    for bad in ("push", 1):
        with pytest.raises(workspace.Refused, match="merge is"):
            workspace.Spec.from_dict(spec(merge=bad))


def test_the_merge_follows_the_spec_as_it_reads_now(tmp_path):
    from core.__main__ import _performers
    from core.tasks import Brief
    from tests import bridges

    with bridges.configure(projects_dir=str(tmp_path)):
        _follows(tmp_path, _performers, Brief)


def _follows(tmp_path, _performers, Brief):
    b = Brief("x", workspace=str(tmp_path), origin_url=URL, target_branch="main", project={"name": "acme"})
    lines = 'name = "acme"\nrepo = "x"\nkind = "plain"\nsuite = "true"\n'
    (tmp_path / "acme.toml").write_text(lines)
    assert type(_performers(b).get("merge")) is push_branch.Merge
    (tmp_path / "acme.toml").write_text(lines + 'merge = "pr"\n')
    assert type(_performers(b).get("merge")) is PullRequestMerge
    (tmp_path / "acme.toml").unlink()  # a spec gone from the folder leaves the Brief's copy
    b.project["merge"] = "pr"
    assert type(_performers(b).get("merge")) is PullRequestMerge


def test_repo_slug():
    assert repo_slug(URL) == "acme/app" and repo_slug("https://github.com/acme/app") == "acme/app"
    for bad in ("https://gitlab.com/acme/app.git", "/tmp/origin.git", "https://github.com/acme"):
        with pytest.raises(ValueError):
            repo_slug(bad)


# -- waiting on the checks, in the task -----------------------------------------------------


# GitHub's answer to a direct push on a branch whose ruleset takes only pull
# requests, as recorded on 2026-12-09.
GH013 = """remote: error: GH013: Repository rule violations found for refs/heads/main.
remote: - Changes must be made through a pull request.
remote: - 2 of 2 required status checks are expected.
To https://github.com/acme/app.git
 ! [remote rejected] 1234abcd -> main (push declined due to repository rule violations)
error: failed to push some refs to 'https://github.com/acme/app.git'"""


def test_a_push_the_repository_rules_refused_is_read_as_rules_not_transient_or_moved():
    assert fail(GH013) == "rules"
    assert (
        fail(" ! [remote rejected] main -> main (push declined due to repository rule violations)") == "rules"
    )
    assert fail(" ! [rejected] main -> main (GH013)") == "rules"  # not a moved target
    assert fail("fatal: unable to access: Could not resolve host: github.com") == "transient"
    assert fail(" ! [rejected] main -> main (non-fast-forward)") == "moved"
    assert fail(push_branch.PR_CREDENTIAL) == "credential"


def test_a_red_ci_reads_checks_and_every_other_reason_reads_as_before():
    red = "pull request https://github.com/acme/app/pull/3's checks failed: test"
    assert fail(red) == "checks"
    assert fail(f"{verdicts.WAITING}: #3's checks are running: test") == "waiting"
    assert fail(f"{push_branch.PR_CREDENTIAL}: checks failed") == "credential"
    assert fail("pull request #3 conflicts with its base ([rejected] non-fast-forward)") == "moved"
    assert fail("gh pr merge: HTTP 502") == "transient"
    refused = verdicts.MergeTry("e", "refused", "checks failed", None)
    assert verdicts.merge_failure(refused) == "refused"


def test_a_red_ci_sends_the_work_to_patch_once_with_a_prompt_to_fix_rerun_or_stop(dsn, tmp_path, monkeypatch):
    from core import session
    from tests.test_pipeline import drive, fold, to_checks

    pr = "https://github.com/acme/app/pull/7"

    def red(self, action):
        raise gitlib.GitError(f"pull request {pr}'s checks failed: test, lint")

    monkeypatch.setattr(push_branch.Merge, "_perform", red)
    ws, _ = scripted.workspace(tmp_path)

    async def go():
        task = await to_checks(dsn, ws)
        await scripted.checks(dsn, task)  # the merge is asked for; the PR's CI is red
        async with await db.connect(dsn) as conn:
            assert await scripted.ensure_merge(conn, task) is None  # no second try asked
            assert await scripted.ensure_merge(conn, task) is None
            rows = await ledger.read(conn, task)
            f = machine.fold(rows)
            prompt = session._entry_prompt(f.entry, rows)
        monkeypatch.undo()  # the next merge lands
        await drive(dsn, task)  # the patch turn's candidate goes to its checks
        await scripted.checks(dsn, task)
        return f, rows, prompt, await fold(dsn, task)

    f, rows, prompt, after = asyncio.run(go())
    (row,) = [r["payload"] for r in rows if r["type"] == "checks.failed"]
    assert row["pr"] == pr and "test, lint" in row["reason"] and row["target_branch"] == "main"
    assert f.state is State.PATCH and f.counts == machine.FRESH_COUNTS  # no round spent
    assert not [r for r in rows if r["type"] == "task.ended"]
    assert len([r for r in rows if r["type"] == "effect.outcome"]) == 1
    for said in (pr, "gh pr checks", "gh run view RUN -R acme/app --log-failed",
                 "gh run rerun RUN --failed -R acme/app", "no new commit", "done.md", "stop.md"):  # fmt: skip
        assert said in prompt
    assert after.state is State.MERGED


def test_checks_failed_outside_merge_is_an_error_row():
    rows = [{"id": 1, "type": "task.started", "payload": {"sdlc": 1, "instruction": "x"}},
            {"id": 2, "type": "checks.failed", "payload": {"reason": "checks failed"}}]  # fmt: skip
    f = machine.fold(rows)
    assert f.state is State.JUDGE and f.ignored


def test_a_rules_refusal_ends_the_task_at_its_first_try_saying_a_pull_request_is_needed(
    dsn, tmp_path, monkeypatch
):
    from core import notices
    from tests.test_pipeline import to_checks

    def refused(self, action):
        raise gitlib.GitError(GH013)

    monkeypatch.setattr(push_branch.Merge, "_perform", refused)
    ws, _ = scripted.workspace(tmp_path)

    async def go():
        task = await to_checks(dsn, ws)
        await scripted.checks(dsn, task)  # the merge is asked for, and refused
        async with await db.connect(dsn) as conn:
            later = datetime.now(UTC) + timedelta(seconds=verdicts.MERGE_BACKOFF_MAX_S + 1)
            await verdicts.ensure_merge(conn, await scripted._of(conn, task), task, now=later)
            rows = await ledger.read(conn, task)
        return machine.fold(rows), rows

    f, rows = asyncio.run(go())
    (ended,) = [r["payload"] for r in rows if r["type"] == "task.ended"]
    assert f.state is State.ENDED and ended["kind"] == "merge" and ended["why"] == "rules"
    assert "GH013" in ended["reason"]
    assert len([r for r in rows if r["type"] == "effect.outcome"]) == 1  # no second try
    assert "through a pull request" in notices.ended_text(f, None)


def test_a_waiting_merge_spends_no_try_and_ends_after_its_cap(dsn, tmp_path, monkeypatch):
    from tests.test_pipeline import fold, to_checks

    def waiting(self, action):
        raise gitlib.GitError(f"{verdicts.WAITING}: #1 is BLOCKED")

    monkeypatch.setattr(push_branch.Merge, "_perform", waiting)
    ws, _ = scripted.workspace(tmp_path)

    async def go():
        task = await to_checks(dsn, ws)
        await scripted.checks(dsn, task)  # the merge is asked for, and waits
        start = datetime.now(UTC)
        async with await db.connect(dsn) as conn:
            for n in range(1, verdicts.MERGE_TRIES + 2):
                due = await scripted.ensure_merge(conn, task)
                assert due is not None and due.kind == "unknown"  # not yet due
                now = datetime.now(UTC) + timedelta(seconds=verdicts.MERGE_BACKOFF_S + 1)
                await verdicts.ensure_merge(conn, await scripted._of(conn, task), task, now=now)
            assert (await fold(dsn, task)).state is State.MERGE
            late = start + timedelta(seconds=verdicts.MERGE_WAIT_MAX_S + 60)
            await verdicts.ensure_merge(conn, await scripted._of(conn, task), task, now=late)
            rows = await ledger.read(conn, task)
        return machine.fold(rows), rows

    f, rows = asyncio.run(go())
    ended = [r["payload"] for r in rows if r["type"] == "task.ended"]
    assert f.state is State.ENDED and ended[-1]["why"] == "waiting" and "BLOCKED" in ended[-1]["reason"]
    tries = [r for r in rows if r["type"] == "effect.outcome"]
    assert len(tries) > verdicts.MERGE_TRIES


def test_a_push_refused_for_the_workflow_scope_takes_the_credential_path_and_says_so(
    dsn, monkeypatch, tmp_path
):
    """Observed 2026-12-08 (a weekly review's fix pinning a client's
    GitHub Actions): GitHub refused the push of .github/workflows to a
    token without `workflow` scope; read as transient, the task would end
    on git's first line, a grafts hint. It is the credential Tom fixes."""
    said = (
        "git push ... hint: Support for <GIT_DIR>/info/grafts is deprecated\n"
        " ! [remote rejected]   174493c15c -> main (refusing to allow a Personal Access Token to create "
        "or update workflow `.github/workflows/black.yml` without `workflow` scope)"
    )

    def refused(*a, **kw):
        raise gitlib.GitError(said)

    monkeypatch.setattr(push_branch.git, "push", refused)
    merge = push_branch.Merge(
        tmp_path, url=str(tmp_path / "origin.git"), branch="main", credential=tmp_path / "key"
    )
    with pytest.raises(gitlib.GitError) as raised:
        merge._perform(
            broker.Action("merge", "main", {"url": merge.url, "target_branch": "main", "head_sha": "a" * 40})
        )
    assert fail(str(raised.value)) == "credential"
    assert fail(said.replace("without `workflow` scope", "without a reason")) == "transient"

    async def go():
        async with await db.connect(dsn) as conn:
            from core import notices, tasks

            task = await tasks.start(conn, tasks.Brief(instruction="pin the actions"))
            await notices.credential(conn, task, "abc", missing=False, said=str(raised.value))
            return await ledger.read(conn, await notices.hears(conn, task, "credential") or task)

    (row,) = [r for r in asyncio.run(go()) if r["type"] == "child.reported"]
    assert "lacks the `workflow` scope" in row["payload"]["text"]
