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
task's PR was open, green and reviewed at `00b8a9d`. Effect 1 pushed it and
git rejected a non-fast-forward (target moved from base `95f9d83` to
`581691a6e`); `merge_failure` read `moved`, `_carry` replayed candidate and
docs head onto `581691a6e` (`bf549ed`, `bdf6edb`), and effect 2 pushed
`bdf6edb` at 10:12 UTC, through the bypass; required checks started at
10:13. An earlier docs task landed by effect 1 alone.

## What will be built

1. **Spec.** `merge = "pr"` (absent: today's push), validated in
   `Spec.from_dict`. Read **live** in `_performers`, so running tasks use it;
   URL and branch stay the Brief's. A spec that does not load gives a
   `Merge` that fails every try with the spec's error and pushes nothing.
2. **`Merge` PR mode** (`tools/push_branch.py`). `OWNER/REPO` from
   `merge_url` (strip `https://github.com/`, `.git`; other hosts fail), for
   `-R` and `gh api repos/OWNER/REPO/...`; gh from `binaries.which("gh")`,
   `GH_TOKEN` from the same key file. `H` is the payload head, `C` the
   candidate.
   1. *Already landed* (done, nothing pushed): the target holds `H`
      (`squash_sha` absent), or a merged PR into the target has head `H`,
      `C`, or the PR head sha this merge pushed earlier (`commits/{sha}/pulls`;
      `squash_sha` is its `merge_commit_sha`). When only `C`'s PR merged, the
      docs commits above it are listed as `left` in the report; no second PR.
   2. *The PR head* `P`: `H`, or, when an earlier merge of this task
      squashed (`squash_sha` S at head H₀, from the ledger), `H₀..H`
      replayed onto S (`git.replay` given an explicit base: S's tree is H₀'s
      plus others' changes, so only this round's commits show and the patch
      is unchanged). The work branch still builds on H₀ (`merged_into_work`
      unchanged).
   3. *The task's PR*: `gh pr list --base <target> --state open --json
      number,headRefName,headRefOid,isDraft`; the one whose head is `C` or
      an ancestor of `P` in the mirror (fetched by sha) is the task's. Push
      `P` to its branch when a fast-forward, else to `valor/<task id[:8]>`
      and close the superseded PR with a comment naming the new one. A new
      `git.push_pr_branch` pushes with
      `--force-with-lease=refs/heads/<b>:<git.remote_sha or empty>`, and
      refuses any branch the task's target is; `git.push` stays never-force.
      No PR on the branch: `gh pr create` (title C's subject, body the
      delivery summary and review verdict, added to the payload). A draft is
      marked ready (`gh pr ready`): the kernel's delivery is the readiness.
   4. *Its checks*, from `gh pr view N --json
      mergeable,mergeStateStatus,statusCheckRollup,createdAt`, in order:
      any rollup conclusion FAILURE, CANCELLED, TIMED_OUT or ACTION_REQUIRED
      → `GitError` naming the checks (transient); any entry queued or in
      progress, or an empty rollup on a PR under 120 s old → waiting;
      `mergeable` CONFLICTING → git's `non-fast-forward` phrase (moved);
      `mergeStateStatus` CLEAN, HAS_HOOKS or UNSTABLE → merge; else
      (`UNKNOWN`, `BLOCKED`, …) → waiting. Waiting raises opening `the pull
      request is waiting:` with the state.
   5. `gh pr merge N --squash --delete-branch --match-head-commit P`; a
      refusal raises with gh's words. gh's `HTTP 401`, `Bad credentials` and
      `HTTP 403: Resource not accessible` raise a credential error saying
      the token lacks pull-request rights or was refused (not only "rotate
      it"), so the credential path runs (Tom told once, tried every 10 min).
   6. Result `{remote, branch, sha: H, pr, pr_head: P, squash_sha}`;
      `_lookup` runs step 1.
3. **Waiting.** `merge_failure` reads `waiting`: tried again every
   `MERGE_BACKOFF_S`, not counted in `MERGE_TRIES`; the task ends (kind
   `merge`, GitHub's state) `MERGE_WAIT_MAX_S` (2 h) after the first
   waiting try for the current candidate (a carry or rebase restarts it).
4. **What a squash leaves.** `outcomes.merges` and `done_merges` carry the
   outcome's `result.squash_sha`; `outcomes.revert` reads `on_branch` from
   it when present and matches a revert of it in `reverted_by`.
5. **Docs.** `docs/machine.md` "Where a merge lands"; `projects/README.md`
   (`merge`); `tools/push_branch.py`'s docstring.
6. **Client spec** (private): `~/Desktop/Valor/projects/<client>.toml` is
   the live copy (no `VALOR_PROJECTS` in launchd; synced to every Mac). The
   builder adds `merge = "pr"` citing Tom 2026-11-24; old kernels ignore it.
   The token cannot be tried from a turn (key file unreadable here,
   observed); the first client merge after update is the evidence.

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
  under the lease refused; the target refused.
- Already landed: H on target (no `squash_sha`); merged PR at H; at C with
  docs above (`left`, `squash_sha` its merge commit); `_lookup` agrees.
- Second merge of a task after a squash: PR shows only round two's
  commits, merges clean.
- `401`/`Bad credentials`/`403: Resource not accessible` → credential; a
  SHA containing 403 does not. `owner/repo` from URL; non-GitHub fails.
- Spec: `"pr"` loads, others refused; broken spec's `Merge` pushes nothing;
  absent keeps the push (existing pipeline tests).
- `revert` after a squash: `on_branch` true; a revert of `squash_sha` found.

Stakes: the kernel's merge path; a mistake lands unchecked code on a
client's main or stalls every merge: 2 critique rounds, 1 review round.
