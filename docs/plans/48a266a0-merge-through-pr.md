# A project's merge lands through its GitHub pull request

Carries out Tom's decision of 2026-11-24 that every change to a client's
monorepo goes through a real GitHub PR: push the branch, open the PR,
checks, a fresh review in the PR, then Valor merges its own. The merge waits
on the PR's own checks because that decision names them, not because GitHub
enforces them for Valor: the client's only rule on its target is a ruleset
of required checks (no PR or review rule, not strict) that the admin role
bypasses, and Valor's account does (`gh api`, 2026-12-03). It adds no
approval of Valor's own, and a project gets it only by its spec.

## How the merge lands today (observed 2026-12-03)

`verdicts.merge_action` builds `merge` with the Brief's `origin_url` (the
spec's `merge_url`) and `target_branch`; `tools/push_branch.Merge._perform`
pushes `head:refs/heads/<target>`. No PR is involved. The client case: the
task's PR was open, green and reviewed at its docs head. Effect 1 pushed it
and git rejected a non-fast-forward (the target had moved past the task's
base); `merge_failure` read `moved`, `_carry` replayed candidate and docs
head onto the new tip, and effect 2 pushed the replayed head, through the
bypass, before the required checks had started. An earlier docs task landed
by effect 1 alone.

## What will be built

1. **Spec.** `merge = "pr"` (absent: today's push), validated in
   `Spec.from_dict`. Read **live** in `_performers`, so running tasks use it;
   URL and branch stay the Brief's. A spec that does not load gives a
   `Merge` that fails every try with the spec's error and pushes nothing;
   a spec no longer in the folder leaves the Brief's recorded copy.
2. **`Merge` PR mode** (`tools/push_branch.py`). `OWNER/REPO` from
   `merge_url` (strip `https://github.com/`, `.git`; other hosts fail), for
   `-R` and `gh api repos/OWNER/REPO/...`; gh from `binaries.which("gh")`,
   `GH_TOKEN` from the same key file. `H` is the payload head, `C` the
   candidate.
   1. *Already landed* (done, nothing pushed): the target holds `H`
      (`squash_sha` absent), or a merged PR into the target has head `H` or
      `C` (`commits/{sha}/pulls`; `squash_sha` is its `merge_commit_sha`). When only `C`'s PR merged, the
      docs commits above it are listed as `left` in the report; no second PR.
   2. *The task's PR*: `gh pr list --base <target> --state open --json
      number,headRefName,headRefOid,isDraft,isCrossRepository`; the task's
      is the one not cross-repository whose head is `C` or a commit the
      task added (reachable from `H`, not from the target tip, read in the
      mirror after fetching both). Push `H` to its branch when a
      fast-forward, else to `valor/<task id[:8]>` and close the superseded
      PR with a comment naming the new one. A new `git.push_pr_branch`
      pushes with `--force-with-lease=refs/heads/<b>:<git.remote_sha or
      empty>`; `git.push` stays never-force. No PR on the branch: `gh pr
      create` (title C's subject, body the delivery summary and review
      verdict, added to the payload). A draft is marked ready (`gh pr
      ready`): the kernel's delivery is the readiness.
   3. *A later round* needs nothing here: after a squash,
      `session.merged_into_work` brings the target's squash commit `S`, not
      `H₀`, into the work branch (below), so round two's `H` sits on `S`
      and its PR shows only round two.
   4. *Its checks*, from `gh pr view N --json
      mergeable,mergeStateStatus,statusCheckRollup,createdAt`, in order:
      any rollup conclusion FAILURE, CANCELLED, TIMED_OUT or ACTION_REQUIRED
      → `GitError` naming the checks (transient); any entry queued or in
      progress, or an empty rollup on a PR under 120 s old → waiting;
      `mergeable` CONFLICTING → git's `non-fast-forward` phrase (moved);
      `mergeStateStatus` CLEAN, HAS_HOOKS or UNSTABLE → merge; else
      (`UNKNOWN`, `BLOCKED`, …) → waiting. Waiting raises opening `the pull
      request is waiting:` with the state.
   5. `gh pr merge N -R OWNER/REPO --squash --delete-branch
      --match-head-commit H`, every gh call run with a cwd outside any git
      repository (so `--delete-branch` touches no local branch); a refusal
      raises with gh's words. gh's `HTTP 401`, `Bad credentials` and `HTTP
      403: Resource not accessible` raise "GitHub refused the credential:
      the token lacks pull-request rights or was refused", keeping
      `verdicts.CREDENTIAL`'s phrase, so the credential path runs (Tom told
      once, tried every 10 min).
   6. Result `{remote, branch, sha: H, pr, squash_sha}`; the squash commit
      is fetched into the mirror. `_lookup` runs step 1.
3. **Waiting.** `merge_failure` reads `waiting`: tried again every
   `MERGE_BACKOFF_S`, not counted in `MERGE_TRIES`; the task ends (kind
   `merge`, GitHub's state) `MERGE_WAIT_MAX_S` (2 h) after the first
   waiting try for the current candidate (a carry or rebase restarts it).
4. **What a squash leaves.** `outcomes.merges` and `done_merges` carry the
   outcome's `result.squash_sha`; `outcomes.revert` reads `on_branch` from
   it when present and matches a revert of it in `reverted_by`.
   `session.merged_into_work` brings `squash_sha` when present, else the
   head as now: `workspace.bring_merged` pushes it to the bare origin's
   target and, when the work branch is at `H₀` or below it (nothing since the merge, as
   a feedback round starts), moves it to `S` with `git reset --keep S`
   under the turn's profile; otherwise the existing note. `S`'s tree is
   `H₀`'s plus others' changes, so nothing is lost, and a later move of the
   target rebases from `S` with no round-one commits to conflict.
5. **Docs.** `docs/machine.md` "Where a merge lands"; `projects/README.md`
   (`merge`); `tools/push_branch.py`'s docstring.
6. **Client spec** (private): `~/Desktop/Valor/projects/<client>.toml` is
   the live copy (no `VALOR_PROJECTS` in launchd; synced to every Mac). An
   old kernel refuses unknown spec keys (`from_dict`, "unknown project spec
   keys"), so the key goes in only after this merges, every Mac has
   updated, and each is checked running it; until then the builder does not
   touch the spec, and the delivery names the step and its order. The
   token cannot be tried from a turn (key file unreadable here, observed);
   the first client merge after that is the evidence.

## Out of scope

Posting the review as a PR review; a second PR for docs commits left above
a self-merged PR; the client repo's own CLAUDE.md line; Valor's ruleset
bypass (named in the delivery: a task pushing main itself still can).

## Tests (fake `gh` on `PATH`, real local bare repos)

The fake keeps PRs in JSON, reports scripted state, accepts any merge
(squash by `git commit-tree`), and logs calls.

- Fresh: one PR, CLEAN → one squash on target, `--delete-branch`; the
  kernel never pushes the target; result `pr`, `squash_sha`.
- Order: BLOCKED + failing rollup → transient; BLOCKED, UNKNOWN, pending,
  new empty rollup → no merge call, waiting; old empty rollup merges;
  CONFLICTING → moved; draft → `pr ready` then merge.
- Waiting uncounted; ends 2 h after first wait; a new candidate restarts.
- Task's PR open at C with a docs commit above: pushed fast-forward, that
  PR merged, none left open. Diverged task PR: `valor/<id>` opened, old PR
  closed with a comment.
- Lease: new branch, fast-forward, rebased replacement, a branch moved
  under the lease refused.
- Not the task's PR: another open PR whose head is on the target, and a
  cross-repository PR at C, are left alone; a new PR is opened.
- Already landed: H on target (no `squash_sha`); merged PR at H; at C with
  docs above (`left`, `squash_sha` its merge commit); `_lookup` agrees.
- Second merge after a squash: the work branch moves to `S`; round two
  changes a path round one changed; its PR shows only round two and merges
  clean. A work branch with commits past `H₀` gets the note, unmoved.
- `401`/`Bad credentials`/`403: Resource not accessible` → `merge_failure`
  reads `credential`; a SHA containing 403 does not. gh runs outside a repo. `owner/repo` from URL; non-GitHub fails.
- Spec: `"pr"` loads, others refused; broken spec's `Merge` pushes nothing;
  absent keeps the push (existing pipeline tests).
- `revert` after a squash: `on_branch` true; a revert of `squash_sha` found.

Stakes: the kernel's merge path; a mistake lands unchecked code on a
client's main or stalls every merge: 2 critique rounds, 1 review round.
