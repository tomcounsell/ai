"""A stand-in for gh at the boundary: the pull requests of one repository
held in a JSON file (`FAKE_GH_STATE`), over a real bare repository that
plays GitHub. It answers the calls `tools/push_branch.PullRequestMerge`
makes, logs each, and squashes a merge with git's own merge-tree. It
accepts any merge it is given: whether to merge is the kernel's to read
from the pull request's state, which a test scripts in `view`.
"""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime

GIT = os.environ.get("FAKE_GH_GIT", "git")


def git(repo, *args):
    return subprocess.run([GIT, "-C", repo, *args], capture_output=True, text=True, check=True).stdout.strip()


def tip(repo, branch):
    done = subprocess.run([GIT, "-C", repo, "rev-parse", "-q", "--verify", f"refs/heads/{branch}"],
                          capture_output=True, text=True, check=False)  # fmt: skip
    return done.stdout.strip() or None


def flag(args, name, default=None):
    return args[args.index(name) + 1] if name in args else default


def main(argv):
    path = os.environ["FAKE_GH_STATE"]
    with open(path) as f:
        state = json.load(f)
    state.setdefault("log", []).append(argv)
    out = run(state, argv)
    with open(path, "w") as f:
        json.dump(state, f)
    if isinstance(out, BaseException):
        print(str(out), file=sys.stderr)
        return 1
    if out is not None:
        print(out if isinstance(out, str) else json.dumps(out))
    return 0


def live(state, pr):
    """A pull request as gh reports it, its head read from the repository."""
    if pr["state"] == "OPEN" and not pr.get("isCrossRepository"):
        pr["headRefOid"] = tip(state["repo"], pr["headRefName"]) or pr.get("headRefOid")
    return pr


def run(state, argv):
    for key, said in (state.get("fail") or {}).items():
        if " ".join(argv).startswith(key):
            return RuntimeError(said)
    repo, prs = state["repo"], state.setdefault("prs", [])
    if argv[0] == "api":
        sha = argv[1].split("/commits/")[1].split("/")[0]
        return [
            {"html_url": p["url"], "merged_at": p.get("merged_at"), "base": {"ref": p["base"]},
             "head": {"sha": p.get("merged_head") or live(state, p).get("headRefOid")},
             "merge_commit_sha": p.get("merge_commit_sha")}
            for p in prs if (p.get("merged_head") or live(state, p).get("headRefOid")) == sha
        ]  # fmt: skip
    verb, args = argv[1], argv[2:]
    if verb == "list":
        fields = flag(args, "--json").split(",")
        return [{k: live(state, p).get(k) for k in fields} for p in prs
                if p["state"] == "OPEN" and p["base"] == flag(args, "--base")]  # fmt: skip
    if verb == "create":
        n = max([p["number"] for p in prs] or [0]) + 1
        url = f"https://github.com/{state['slug']}/pull/{n}"
        prs.append({"number": n, "url": url, "state": "OPEN", "base": flag(args, "--base"),
                    "headRefName": flag(args, "--head"), "title": flag(args, "--title"),
                    "body": flag(args, "--body"), "isDraft": False, "isCrossRepository": False,
                    "createdAt": state.get("created_at") or datetime.now(UTC).isoformat()})  # fmt: skip
        return url
    pr = next(p for p in prs if p["number"] == int(args[0]))
    if verb == "close":
        pr.update(state="CLOSED", comment=flag(args, "--comment"))
    elif verb == "edit":
        pr["title"] = flag(args, "--title")
    elif verb == "ready":
        pr["isDraft"] = False
    elif verb == "view":
        fields = flag(args, "--json").split(",")
        if fields == ["mergeCommit"]:
            return {"mergeCommit": {"oid": pr["merge_commit_sha"]} if pr.get("merge_commit_sha") else None}
        return {"createdAt": pr["createdAt"], "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN",
                "statusCheckRollup": [], **(state.get("view") or {})}  # fmt: skip
    elif verb == "merge":
        head = live(state, pr)["headRefOid"]
        if flag(args, "--match-head-commit") != head:
            return RuntimeError("GraphQL: Head branch was modified. Review and try the merge again.")
        base = tip(repo, pr["base"])
        tree = git(repo, "merge-tree", "--write-tree", base, head).splitlines()[0]
        # GitHub's default squash title (COMMIT_OR_PR_TITLE): a lone commit's
        # subject, else the pull request's title; `--subject` overrides both.
        commits = git(repo, "rev-list", f"{base}..{head}").split()
        lone = git(repo, "log", "-1", "--format=%s", head) if len(commits) == 1 else None
        squash = git(
            repo, "commit-tree", tree, "-p", base, "-m", flag(args, "--subject") or lone or pr["title"]
        )
        git(repo, "update-ref", f"refs/heads/{pr['base']}", squash, base)
        if "--delete-branch" in args:
            git(repo, "update-ref", "-d", f"refs/heads/{pr['headRefName']}")
        pr.update(state="MERGED", merged_at=datetime.now(UTC).isoformat(), merged_head=head,
                  merge_commit_sha=squash)  # fmt: skip
    return None


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
