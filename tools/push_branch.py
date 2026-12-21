"""Pushing a task's commits: `push_branch` for a turn's own branch, and
`merge`, the kernel's push of a passed candidate onto the target branch.

Both are `act` and push to the origin URL the kernel recorded when the task
started (`Brief.origin_url`), never to whatever the workspace's config names
now: the turn owns that config. The push carries
`<head_sha>:refs/heads/<branch>` and never `--force`: a branch that moved
under the broker is Tom's to read, not the broker's to overwrite. The
performers run in the kernel's process, outside the turn's sandbox, which is
what lets them write a remote the turn cannot. `lookup` asks the remote what
the branch holds, which is how a dangling intent is reconciled.

`push_branch` names its branch as its target and its commit as `head_sha`,
so the request's digest binds both, and it refuses the task's target
branch: the only way onto that branch is the merge and its predicate.
`merge` is offered to no turn; its payload carries the URL, the target
branch, the head, and the candidate, so the request binds all four, and
`Merge` is built from the task's Brief, so it refuses a payload naming any
other URL or branch: the URL and target branch the kernel recorded at start
from the project spec, which no turn changes. What the push can reach
beyond that is bounded by the GitHub credential's own reach (docs/machine.md,
Where a merge lands). A task with a kernel mirror pushes from the mirror with the GitHub credential, a per-call config
file (`core.credentials.header_file`); no other push carries it.

`PullRequestMerge` is the merge of a project whose spec sets `merge =
"pr"`: it lands the head through the task's GitHub pull request, squashed
by gh once the pull request's checks have passed, and never pushes the
target branch (docs/machine.md, Where a merge lands).

Every method is a coroutine; git runs in a worker thread
(`core.git.threaded`) until it exits, and cancelling the coroutine (a stop,
or an interrupt of the kernel) kills the git it runs. A perform's thread
holds the effect's lock file and hands it to every git it runs
(`core.performing.in_thread`), so `broker.reconcile` reads the remote only
after the push was reaped.
"""

from pathlib import Path

from core import broker, credentials, git, targets
from core.verdicts import CHECKS_FAILED, WAITING


class PushBranch:
    action_type = "push_branch"
    effect_class = "act"
    usage = (
        '`push_branch`: target the branch name, payload `{"head_sha": "<full sha>"}`; pushes that '
        "commit to that branch of the task's origin when you request it. Not the branch merges land on."
    )

    def __init__(self, workspace: str | Path, url: str | None = None, protected: str | None = None):
        self.workspace = Path(workspace)
        self.url = url  # None for a task started before origin URLs were recorded: read at push time
        self.protected = protected

    async def refuse(self, conn, action) -> str | None:
        """Checked at request, before the intent."""
        if self.protected and action.target == self.protected:
            return f"{self.protected} is the task's target branch; only the merge lands there"
        return None

    def destination(self, action) -> tuple[str, str]:
        return self.url or git.push_url(self.workspace), action.target

    async def perform(self, action, key: str) -> dict:
        return await git.threaded(self._perform, action)

    async def lookup(self, action, key: str) -> dict | None:
        """Present (the remote branch holds the commit, at its tip or below
        it): the result. Absent: None. Unknown (the remote cannot be read): `broker.Unknown`."""
        return await git.threaded(self._lookup, action)

    def _perform(self, action) -> dict:
        if self.protected and action.target == self.protected:
            raise ValueError(f"{self.protected} is the task's target branch; only the merge lands there")
        url, branch = self.destination(action)
        git.push(self.workspace, url, action.payload["head_sha"], branch)
        return {"remote": url, "branch": branch, "sha": action.payload["head_sha"]}

    def _lookup(self, action) -> dict | None:
        try:
            url, branch = self.destination(action)
            sha = action.payload.get("head_sha")
            if sha and git.holds(self.workspace, url, branch, sha):
                return {"remote": url, "branch": branch, "sha": sha}
            return None
        except git.GitError as exc:
            raise broker.Unknown(str(exc)) from None


ROTATE = "GitHub refused the credential; rotate it"
# GitHub's words refusing a push that changes .github/workflows to a token without that scope.
WORKFLOW_SCOPE = "without `workflow` scope"
# Git's own phrases for a refused credential, never a bare status code: a
# rejected push prints full SHAs, and a SHA can hold "401" or "403".
_REFUSED = (
    "The requested URL returned error: 401",
    "The requested URL returned error: 403",
    "could not read Username",
    "Authentication failed",
    "Invalid username or password",
    WORKFLOW_SCOPE,
)


class Merge(PushBranch):
    """The kernel's merge for one task, built from its Brief: `url` and
    `branch` are the Brief's origin URL and target branch, `repo` the
    kernel mirror (or the workspace, for a `--workspace` task), and
    `credential` the GitHub key file, given only with a mirror. `loopback`
    lets the header file name a loopback http URL, for tests only."""

    action_type = "merge"
    usage = None

    def __init__(
        self,
        repo: str | Path,
        *,
        url: str | None,
        branch: str | None,
        credential: str | Path | None = None,
        loopback: bool = False,
    ):
        self.workspace = Path(repo)
        self.url = url
        self.branch = branch
        self.credential = credential
        self.loopback = loopback
        self.protected = None

    async def refuse(self, conn, action) -> str | None:
        p = action.payload
        if not p.get("url") or p.get("target_branch") != action.target or not p.get("head_sha"):
            return "a merge names its URL, target branch, and head"
        if p["url"] != self.url or p["target_branch"] != self.branch:
            return (
                f"the merge names {p['url']} {p['target_branch']}; the task's Brief names "
                f"{self.url} {self.branch}"
            )
        return None

    def destination(self, action) -> tuple[str, str]:
        return action.payload["url"], action.payload["target_branch"]

    def _with_credential(self, url: str, call):
        """Run `call(credential_path_or_None)`: with a fresh header file for
        a remote target of a task with a mirror, else with none."""
        if self.credential is None or targets.local(url):
            return call(None)
        with credentials.header_file(self.credential, url, loopback=self.loopback) as path:
            return call(path)

    def _perform(self, action) -> dict:
        url, branch = self.destination(action)
        if url != self.url or branch != self.branch:
            raise ValueError(
                f"the merge names {url} {branch}; the task's Brief names {self.url} {self.branch}"
            )
        sha = action.payload["head_sha"]
        try:
            self._with_credential(url, lambda c: git.push(self.workspace, url, sha, branch, c))
        except git.GitError as exc:
            if self.credential is not None and any(m in str(exc) for m in _REFUSED):
                raise git.GitError(f"{ROTATE}: {exc}") from None
            raise
        return {"remote": url, "branch": branch, "sha": sha}

    def _lookup(self, action) -> dict | None:
        try:
            url, branch = self.destination(action)
            sha = action.payload.get("head_sha")
            if sha and self._with_credential(url, lambda c: git.holds(self.workspace, url, branch, sha, c)):
                return {"remote": url, "branch": branch, "sha": sha}
            return None
        except (git.GitError, credentials.CredentialError) as exc:
            raise broker.Unknown(str(exc)) from None


# gh's own words for a token GitHub refused or that lacks the rights a pull
# request needs; never a bare status code, which a SHA can hold.
_GH_REFUSED = ("HTTP 401", "Bad credentials", "HTTP 403: Resource not accessible")
PR_CREDENTIAL = "GitHub refused the credential: the token lacks pull-request rights or was refused"
# A rollup entry that failed, or has yet to finish: a check run's
# conclusion or status, or a commit status's state.
_FAILED = {"FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"}
_PENDING = {"QUEUED", "IN_PROGRESS", "WAITING", "PENDING", "REQUESTED", "EXPECTED"}
_MERGEABLE = {"CLEAN", "HAS_HOOKS", "UNSTABLE"}
# How long a new pull request with no checks yet waits for them to register.
CHECKS_REGISTER_S = 120


def repo_slug(url: str) -> str:
    """`OWNER/REPO` of a GitHub merge URL; any other URL is a `ValueError`."""
    prefix = "https://github.com/"
    slug = url[len(prefix) :].removesuffix(".git") if url.startswith(prefix) else ""
    if slug.count("/") != 1 or not all(slug.split("/")):
        raise ValueError(f"{url} is not a GitHub repository URL; a pull-request merge needs one")
    return slug


class PullRequestMerge(Merge):
    """The kernel's merge for a project whose spec sets `merge = "pr"`:
    the head lands on the target through the task's GitHub pull request,
    squashed by gh once the pull request's own checks have passed, and the
    target is never pushed (docs/machine.md, Where a merge lands)."""

    def __init__(
        self, repo, *, url, branch, task_id: str, credential=None, gh: str | None = None, loopback=False
    ):
        super().__init__(repo, url=url, branch=branch, credential=credential, loopback=loopback)
        self.task_id = task_id
        self.gh = gh

    # -- gh -------------------------------------------------------------------------

    def _gh(self, *args: str, body: str | None = None) -> str:
        """gh with the repository named, the token as `GH_TOKEN`, from a
        directory outside any repository, so gh reads and changes no local
        branch. A refused token raises `PR_CREDENTIAL`; any other refusal
        `GitError` with gh's words."""
        if not self.gh:
            raise git.GitError("no gh found on PATH; a pull-request merge needs it")
        environ = {k: v for k, v in git.env().items() if not k.startswith("GH_")}
        environ.update({"GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1"})
        if self.credential is not None:
            environ["GH_TOKEN"] = credentials.read_key(self.credential, credentials.GITHUB_KEY, "github-key")
        argv = [self.gh, *args]
        if body is not None:
            argv += ["--body", body]
        done = git.program(argv, environ, cwd="/")
        if done.returncode != 0:
            said = f"gh {' '.join(args[:2])}: {(done.stderr or done.stdout).strip()}"
            if any(m in said for m in _GH_REFUSED):
                raise git.GitError(f"{PR_CREDENTIAL}: {said}")
            raise git.GitError(said)
        return done.stdout

    def _json(self, *args: str):
        import json

        return json.loads(self._gh(*args) or "null")

    def _merged_pr(self, slug: str, sha: str, branch: str) -> dict | None:
        """The merged pull request into `branch` whose head is `sha`, or None."""
        try:
            pulls = self._json("api", f"repos/{slug}/commits/{sha}/pulls")
        except git.GitError as exc:
            if "No commit found" in str(exc) or "HTTP 422" in str(exc):
                return None  # GitHub has no such commit yet
            raise
        for pr in pulls or ():
            if pr.get("merged_at") and pr["base"]["ref"] == branch and pr["head"]["sha"] == sha:
                return pr
        return None

    # -- the merge ------------------------------------------------------------------

    def _landed(self, action, c) -> dict | None:
        """The merge already on the target, with nothing to do: the target
        holds the head, or a pull request at the head or the candidate was
        merged into it (the task merged its own). None otherwise."""
        url, branch = self.destination(action)
        head, candidate = action.payload["head_sha"], (action.payload.get("candidate") or {}).get("sha")
        found = {"remote": url, "branch": branch, "sha": head}
        if git.holds(self.workspace, url, branch, head, c):
            return found
        slug = repo_slug(url)
        for sha in dict.fromkeys(s for s in (head, candidate) if s):
            pr = self._merged_pr(slug, sha, branch)
            if pr is not None:
                left = (
                    []
                    if sha == head
                    else git.out(self.workspace, "rev-list", "--reverse", f"{sha}..{head}").split()
                )
                return {**found, "pr": pr["html_url"], "squash_sha": pr.get("merge_commit_sha"), "left": left}
        return None

    def _task_prs(self, slug: str, branch: str, head: str, earlier: list[str]) -> tuple[list, dict | None]:
        """The open pull requests into `branch`, and of them the task's own:
        from this repository, at a commit the task added (reachable from
        `head` or an earlier head of the task, and not from the target tip
        the lookup fetched), the one `head` fast-forwards first."""
        prs = self._json(
            "pr", "list", "-R", slug, "--base", branch, "--state", "open",
            "--json", "number,url,title,headRefName,headRefOid,isDraft,isCrossRepository",
        )  # fmt: skip
        ours = []
        for pr in prs or ():
            sha = pr["headRefOid"]
            if pr["isCrossRepository"] or not git.has_commit(self.workspace, sha):
                continue
            if git.is_ancestor(self.workspace, sha, git.LOOKUP_REF):
                continue
            if any(git.is_ancestor(self.workspace, sha, h) for h in (head, *earlier)):
                ours.append(pr)
        ours.sort(key=lambda pr: not git.is_ancestor(self.workspace, pr["headRefOid"], head))
        return prs or [], ours

    def _perform(self, action) -> dict:
        url, branch = self.destination(action)
        if url != self.url or branch != self.branch:
            raise ValueError(
                f"the merge names {url} {branch}; the task's Brief names {self.url} {self.branch}"
            )
        try:
            return self._with_credential(url, lambda c: self._through_pr(action, c))
        except git.GitError as exc:
            if self.credential is not None and any(m in str(exc) for m in _REFUSED):
                raise git.GitError(f"{ROTATE}: {exc}") from None  # git's push or fetch was refused
            raise

    def _through_pr(self, action, c) -> dict:
        url, branch = self.destination(action)
        p = action.payload
        head = p["head_sha"]
        landed = self._landed(action, c)
        if landed is not None:
            return landed
        slug = repo_slug(url)
        prs, ours = self._task_prs(slug, branch, head, list(p.get("earlier") or ()))
        reuse = ours[0] if ours and git.is_ancestor(self.workspace, ours[0]["headRefOid"], head) else None
        pr_branch = reuse["headRefName"] if reuse else f"valor/{self.task_id[:8]}"
        lease = reuse["headRefOid"] if reuse else git.remote_sha(self.workspace, url, pr_branch, c)
        if lease != head:
            git.push_pr_branch(self.workspace, url, head, pr_branch, lease, c)
        pr = reuse or next(
            (x for x in prs if x["headRefName"] == pr_branch and not x["isCrossRepository"]), None
        )
        # The delivery's title for the whole change; a delivery without one
        # (written before it was asked for) keeps its last commit's subject.
        title = p.get("pr_title") or git.out(
            self.workspace, "log", "-1", "--format=%s", (p.get("candidate") or {}).get("sha") or head
        )
        if pr is None:
            made = self._gh(
                "pr", "create", "-R", slug, "--base", branch, "--head", pr_branch, "--title", title,
                body=p.get("pr_body") or f"Valor task {self.task_id}.",
            ).strip()  # fmt: skip
            number = int(made.rstrip("/").rsplit("/", 1)[-1])
            pr = {"number": number, "url": made, "isDraft": False, "title": title}
        elif p.get("pr_title") and pr.get("title") != title:
            self._gh("pr", "edit", str(pr["number"]), "-R", slug, "--title", title)
            pr["title"] = title
        for old in ours:
            if old["number"] != pr["number"] and old["headRefName"] != pr_branch:
                self._gh(
                    "pr", "close", str(old["number"]), "-R", slug, "--comment", f"Superseded by {pr['url']}."
                )
        number = str(pr["number"])
        if pr.get("isDraft"):
            self._gh("pr", "ready", number, "-R", slug)
        self._ready(slug, number)
        self._gh(
            "pr", "merge", number, "-R", slug, "--squash", "--delete-branch", "--match-head-commit", head,
            "--subject", pr.get("title") or title,
        )  # fmt: skip
        squash = (
            self._json("pr", "view", number, "-R", slug, "--json", "mergeCommit").get("mergeCommit") or {}
        )
        squash_sha = squash.get("oid")
        git.out(self.workspace, "fetch", "--no-tags", "--no-recurse-submodules", "--no-write-fetch-head",
                "--upload-pack=git-upload-pack", url, f"+refs/heads/{branch}:{git.LOOKUP_REF}",
                credential=c, url=url)  # fmt: skip
        return {"remote": url, "branch": branch, "sha": head, "pr": pr["url"], "squash_sha": squash_sha}

    def _ready(self, slug: str, number: str) -> None:
        """Return when the pull request may merge: its checks passed and
        GitHub calls it clean. Else raise: failing checks name themselves
        and the pull request (`CHECKS_FAILED`, which sends the work to patch);
        a conflict carries git's `non-fast-forward`, so the merge takes the
        moved target's path; anything still running, or not yet computed,
        raises `WAITING`. The order matters: GitHub reports failing required
        checks as BLOCKED, the same state as pending ones."""
        from datetime import UTC, datetime

        v = self._json(
            "pr",
            "view",
            number,
            "-R",
            slug,
            "--json",
            "mergeable,mergeStateStatus,statusCheckRollup,createdAt",
        )
        rollup = v.get("statusCheckRollup") or []

        def said(r, keys):
            return next((str(r[k]).upper() for k in keys if r.get(k)), "")

        failed = [
            r.get("name") or r.get("context") for r in rollup if said(r, ("conclusion", "state")) in _FAILED
        ]
        if failed:
            raise git.GitError(
                f"pull request https://github.com/{slug}/pull/{number}'s {CHECKS_FAILED}: "
                + ", ".join(map(str, failed))
            )
        pending = [r.get("name") or r.get("context") for r in rollup if said(r, ("status", "state")) in _PENDING
                   and said(r, ("conclusion",)) == ""]  # fmt: skip
        if pending:
            raise git.GitError(f"{WAITING}: #{number}'s checks are running: {', '.join(map(str, pending))}")
        created = datetime.fromisoformat(v["createdAt"])
        if not rollup and (datetime.now(UTC) - created).total_seconds() < CHECKS_REGISTER_S:
            raise git.GitError(f"{WAITING}: #{number} has no checks yet")
        if v.get("mergeable") == "CONFLICTING":
            raise git.GitError(
                f"pull request #{number} conflicts with its base ([rejected] non-fast-forward)"
            )
        if v.get("mergeStateStatus") not in _MERGEABLE:
            raise git.GitError(f"{WAITING}: #{number} is {v.get('mergeStateStatus')}")

    def _lookup(self, action) -> dict | None:
        try:
            return self._with_credential(self.url, lambda c: self._landed(action, c))
        except (git.GitError, credentials.CredentialError, ValueError) as exc:
            raise broker.Unknown(str(exc)) from None
