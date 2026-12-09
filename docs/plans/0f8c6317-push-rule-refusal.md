# A push refused by repository rules ends the merge as refused (task 0f8c6317)

Bug, recorded 2026-12-09 (observed in two tasks' ledgers): a client project's
spec had no `merge = "pr"`, so the kernel pushed the target branch directly.
GitHub answered `GH013: Repository rule violations found for refs/heads/main.
Changes must be made through a pull request` (`! [remote rejected] ... (push
declined due to repository rule violations)`). `verdicts.merge_failure` read
that as `transient`; the kernel tried five times with backoff and ended both
tasks as "the merge kept failing on errors from GitHub or the network".

## Cause

1. The project's spec (private, `~/Desktop/Valor/projects/`, not in this
   repo) lands by push, but its repository's ruleset requires a pull request
   (squash only, no approvals) and two status checks. Checked with
   `gh api repos/<owner>/<repo>/rules/branches/main`; Valor has push, not
   admin.
2. `merge_failure` (`core/verdicts.py`) knows git's words for a moved target
   and a refused credential, but not GitHub's words for a ruleset refusal,
   which no retry changes.

## Fix

- Spec (outside the repo, not committed): add `merge = "pr"` with a comment
  naming the 2026-12-09 case, the same form the projects that already land by pull request use. The kernel
  reads it live at each merge try (`core/__main__._performers`), so running
  tasks follow it; `tools/push_branch.PullRequestMerge` opens the pull
  request from the task branch, waits for GitHub's checks, and squashes,
  which is the one method the ruleset allows. No kernel change for this.
- `core/verdicts.py`: a `RULES` tuple of GitHub's words, `"GH013"` and
  `"repository rule violations"`, next to `MOVED`; `merge_failure` returns
  `refused` when a failed try's reason holds one. It is checked before
  `MOVED`, so a ruleset refusal that also says `[rejected]` is not taken for
  a moved target. A `refused` merge already ends the task with
  `notices.MERGE_WHY["refused"]` and the raw first line, so no other change.
- Docstring of `merge_failure` names the case in a phrase.

Not here: no new check, gate or retry rule (no governance); no change to
`PullRequestMerge`; no landing of the client tasks (Valor does not push to
or open pull requests on that repository from this task).

## Tests (`tests/test_merge_pr.py`, next to `fail()`)

- GitHub's recorded GH013 output as a `GitError` → `refused`.
- `push declined due to repository rule violations` alone → `refused`.
- The same text alongside `[rejected]` → `refused`, not `moved`.
- Unchanged: a plain network error → `transient`; `non-fast-forward` →
  `moved`; the credential words → `credential`.
- `ensure_merge` end to end, if an existing test drives a failed try: one
  GH013 failure ends the task with `why = "refused"` on its first try, not
  after `MERGE_TRIES`.

Full suite and `ruff` before commit. The delivery says what the two ended
tasks and the lockfile task need to land (restart them under the new spec;
GitHub's `build` and `ratchets` checks must pass on their pull requests).
