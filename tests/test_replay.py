"""The kernel's replay of a verified candidate onto a moved target
(`core.git.replay`, which `verdicts._carry` runs): a candidate that deletes
files carries like any other, in the bare kernel mirror and in a work-tree
workspace.

No model call. Live spend: none.
"""

import subprocess

import pytest

from core import git as gitlib
from core.settings import settings
from tests.scripted import commit, git

pytestmark = pytest.mark.spend(usd=0)


def _never(path: str) -> bool:
    return False


def _moved(tmp_path):
    """A bare origin whose main moved past the candidate's base, and a work
    clone holding a candidate that deletes `old.txt` and `a*.txt` (beside
    `ab.txt`, which stays) and changes `app.txt`."""
    origin, ws = tmp_path / "origin.git", tmp_path / "ws"
    subprocess.run([settings.git_bin, "init", "-q", "--bare", str(origin)], check=True)
    git(origin, "symbolic-ref", "HEAD", "refs/heads/main")
    subprocess.run([settings.git_bin, "init", "-q", "-b", "main", str(ws)], check=True)
    for name in ("old.txt", "a*.txt", "ab.txt", "app.txt"):
        commit(ws, name, f"{name}\n", f"add {name}")
    git(ws, "remote", "add", "origin", str(origin))
    git(ws, "push", "-q", "origin", "HEAD:refs/heads/main")
    git(ws, "checkout", "-q", "-b", "work")
    git(ws, "rm", "-q", "--", "old.txt", ":(literal)a*.txt")
    git(ws, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "delete two")
    sha = commit(ws, "app.txt", "changed\n", "change app")
    git(tmp_path, "clone", "-q", str(origin), str(other := tmp_path / "other"))
    tip = commit(other, "theirs.txt", "landed first\n", "theirs")
    git(other, "push", "-q", "origin", "HEAD:main")
    return origin, ws, sha, tip


def test_a_candidate_that_deletes_files_replays_in_the_bare_mirror_and_merges(tmp_path):
    origin, ws, sha, tip = _moved(tmp_path)
    mirror = tmp_path / "mirror.git"
    git(tmp_path, "clone", "-q", "--mirror", str(ws), str(mirror))
    git(mirror, "fetch", "-q", str(origin), "main:refs/valor/tip")
    assert git(mirror, "rev-parse", "--is-bare-repository") == "true"

    done, why = gitlib.replay(mirror, sha, sha, tip, _never, kernel=True)

    assert why is None and done is not None and done.tip == tip and done.head == done.sha
    git(mirror, "push", "-q", str(origin), f"{done.head}:refs/heads/main")  # a fast-forward: the merge
    landed = git(origin, "ls-tree", "--name-only", "main").split("\n")
    assert landed == ["ab.txt", "app.txt", "theirs.txt"]
    assert git(origin, "show", "main:app.txt") == "changed"
    assert git(origin, "rev-parse", "main~2") == tip
    assert git(origin, "diff", "--name-status", f"{tip}..main").split("\n") == [
        "D\ta*.txt",
        "M\tapp.txt",
        "D\told.txt",
    ]


def test_the_same_replay_in_a_workspace_deletes_and_leaves_its_files_alone(tmp_path):
    _, ws, sha, tip = _moved(tmp_path)
    git(ws, "fetch", "-q", "origin", "main")
    (ws / "app.txt").write_text("edited, uncommitted\n")

    done, why = gitlib.replay(ws, sha, sha, tip, _never, kernel=False)

    assert why is None and done is not None
    assert git(ws, "ls-tree", "--name-only", done.head).split("\n") == ["ab.txt", "app.txt", "theirs.txt"]
    assert (ws / "app.txt").read_text() == "edited, uncommitted\n"
    assert git(ws, "rev-parse", "HEAD") == sha  # the workspace's own branch is not moved
    again, _ = gitlib.replay(ws, sha, sha, tip, _never, kernel=False)
    assert again == done  # the same replay makes the same ids
