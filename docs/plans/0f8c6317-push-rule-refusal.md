# A push refused by repository rules ends the merge, saying so (task 0f8c6317)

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
   admin, so no bypass.
2. `merge_failure` (`core/verdicts.py`) knows git's words for a moved target
   and a refused credential, but not GitHub's words for a ruleset refusal,
   which no retry changes.

## Fix

- Spec (outside the repo, not committed): add `merge = "pr"` with a comment
  naming the 2026-12-09 case, the form the projects that already land by
  pull request use. The kernel reads it live at each merge try
  (`core/__main__._performers`), so running tasks follow it;
  `tools/push_branch.PullRequestMerge` opens the pull request from the task
  branch, waits for GitHub's checks, and squashes (the one method the
  ruleset allows). No kernel change for this.
- `core/verdicts.py`: `RULES = ("GH013", "repository rule violations")`
  next to `MOVED`; `merge_failure` returns a new why, `rules`, when a failed
  try's reason holds one, checked before `MOVED` (a rules refusal also says
  `[rejected]`). `ensure_merge` ends the task on it at the first try, as it
  does `refused`.
- `core/notices.py`: `MERGE_WHY["rules"]` says GitHub's rules for the
  repository refused a direct push to the branch, so the project has to land
  through a pull request (`merge = "pr"` in its spec). That is the line the
  chat's ended report carries (`ended_text`), so the real reason reaches it.
- `merge_failure`'s docstring and `core/README.md`'s list of merge failures
  name the rules case in a phrase.

Not here: no new check, gate or retry rule (no governance); no change to
`PullRequestMerge`; no landing of the client tasks (no push to or pull
request on that repository from this task).

## Premises for the pull-request path on the serving Mac

- `gh`: at `/opt/homebrew/bin/gh`, on the running kernel's PATH (checked
  with `launchctl print`). Verified.
- The kernel's push token having pull-request rights on that repository:
  the key file is the kernel's alone, so not checked from a task. Named
  unverified in the delivery; a token without them fails as `credential`
  (`PR_CREDENTIAL`) and the session is told, not retried blind.

## Tests

- `tests/test_merge_pr.py`, beside `fail()`: the recorded GH013 output →
  `rules`; "push declined due to repository rule violations" alone →
  `rules`; with `[rejected]` too → `rules`, not `moved`; a network error
  stays `transient`, `non-fast-forward` `moved`, the credential words
  `credential`.
- `tests/test_merge_pr.py`, beside the scripted `ensure_merge` test at line
  ~398: one GH013 failure ends the task with `why == "rules"` and exactly
  one `effect.outcome`, no second try.
- `ended_text` for a `merge` end with `why = "rules"` says a pull request is
  needed.

Full suite and `ruff` before commit.

## Delivery

Says the classification takes effect only once the serving Mac's kernel runs
the merged commit; the two ended tasks get back to a merge by feedback
from the chat session (`task.steer`: an ended task takes feedback into
`patch`, `core/machine.py`), whose checks run again and whose merge then
opens the pull request; the lockfile task, if still
running, follows the spec at its merge try. Each lands when GitHub's
`build` and `ratchets` checks pass on its pull request.
