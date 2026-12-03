# A project's merge lands through its GitHub pull request

Carries out Tom's decision of 2026-11-24 that every change to a client's
monorepo goes through a real GitHub PR: push the branch, open the PR,
checks, a fresh review in the PR, then Valor merges its own. The merge waits
on the PR's own checks because that decision names them, not because GitHub
enforces them for Valor: the client's only rule on its target branch is a
ruleset of required checks (no PR or review rule, not strict) whose bypass
list holds the repository admin role, and Valor's account bypasses it
(observed via `gh api`, 2026-12-03). Waiting on checks the decision already
requires adds no approval of Valor's own; a project gets it only by setting
it in its spec.

## How the merge lands today (observed 2026-12-03)

`verdicts.merge_action` builds `merge` with the Brief's `origin_url` (the
spec's `merge_url`) and `target_branch`; `tools/push_branch.Merge._perform`
pushes `head:refs/heads/<target>` with the GitHub key's header. No PR is
involved. The client case: the task's own PR was open, green and reviewed
at `00b8a9d`. Effect 1 pushed `00b8a9d` and git rejected it as
non-fast-forward (the target had moved from the task's base `95f9d83` to
`581691a6e`); `merge_failure` read `moved`, `_carry` replayed the candidate
and docs head onto `581691a6e` (`bf549ed`, `bdf6edb`), and effect 2 pushed
`bdf6edb` at 10:12 UTC, a fast-forward the bypass let through; the required
checks only started at 10:13. An earlier docs task landed by effect 1 alone.

## What will be built

1. **Spec.** `merge = "pr"` (absent: today's push), validated in
   `Spec.from_dict`; another value is the spec's error, as for any field.
   Read **live** in `_performers` (`Spec.load(b.project["name"])`), so a
   running task merges through its PR too; URL and branch stay the Brief's.
   A spec that does not load gives a `Merge` that fails every try with the
   spec's error and pushes nothing (no fallback to the direct push); every
   other performer is built as now.
2. **`Merge` in PR mode** (`tools/push_branch.py`). `OWNER/REPO` is derived
   from `merge_url` (strip `https://github.com/` and `.git`; any other host
   fails the merge) for `-R` and `gh api repos/OWNER/REPO/...`. gh is
   `binaries.which("gh")`, run with `GH_TOKEN` from the same key file.
   1. *Already landed*, nothing pushed, done: the target holds `head`
      (`git.holds`), or a merged PR into the target has `head.sha` equal to
      `head` or to the payload's candidate sha (`commits/{sha}/pulls`).
      When only the candidate's PR merged and `head` adds the docs check's
      commits above it, the merge is done and its result lists those
      commits as `left`, which the merge's report names; no second PR.
   2. *Its PR*: an open PR into the target with `head.sha == head` is
      reused. Else `head` is pushed to `valor/<task id[:8]>` on `merge_url`
      (`--force-with-lease` on that branch only, so a rebased candidate
      replaces its own PR branch; the target is never pushed) and that
      branch's PR is reused or opened (`gh pr create`, title the candidate
      commit's subject, body the delivery summary and review verdict, both
      added to the payload by `merge_action`).
   3. *Its checks*: `gh pr view N --json mergeable,mergeStateStatus,statusCheckRollup,createdAt`.
      Merge only when `mergeStateStatus` is `CLEAN`, `HAS_HOOKS` or
      `UNSTABLE`, no rollup entry is queued or in progress, and the rollup
      is non-empty or the PR is over 120 s old (a change no workflow runs
      on). `mergeable: CONFLICTING` raises with git's `non-fast-forward`
      phrase, so the existing `moved` path runs (carry, else rebase). Any
      other state (`UNKNOWN`, `BLOCKED`, pending) raises `GitError` opening
      `the pull request is waiting:` with the state; failing required checks
      raise with their names.
   4. `gh pr merge N --squash --match-head-commit <head>`; a refusal raises
      with gh's words. gh's `Bad credentials`/401/403 are raised as `ROTATE`,
      so a token without PR rights takes the credential path (Tom asked,
      tried every 10 min), never five failures and an end.
   5. Result `{remote, branch, sha: head, pr, squash_sha}`. `_lookup` runs
      step 1 and also reports present when the PR is merged.
3. **Waiting.** `merge_failure` reads `the pull request is waiting` as
   `waiting`: tried again every `MERGE_BACKOFF_S` without counting toward
   `MERGE_TRIES`, and the task ends (kind `merge`, GitHub's state as the
   reason) once it has waited `MERGE_WAIT_MAX_S` (2 h). Failing checks and
   gh refusals stay `transient` (existing backoff, 5 tries, then end).
4. **What a squash leaves.** `outcomes.merges` and `done_merges` carry the
   outcome row's `result.squash_sha`; `outcomes.revert` reads `on_branch`
   from `squash_sha` when present, and `reverted_by` also matches a commit
   reverting `squash_sha`.
5. **Docs.** `docs/machine.md` "Where a merge lands" (the PR mode, live
   read, waiting, squash, already merged, the client bypass);
   `projects/README.md` (`merge`); `tools/push_branch.py`'s docstring.
6. **The client spec** (private, not in this repo):
   `~/Desktop/Valor/projects/<client>.toml` is the live copy (launchd sets
   no `VALOR_PROJECTS`, so `projects_dir` is `~/Desktop/Valor/projects`,
   synced to every Mac). The builder adds `merge = "pr"` citing Tom
   2026-11-24; an old kernel ignores unknown keys. The token cannot be
   tried from a turn (the key file is the kernel's, unreadable here,
   observed); a missing PR right lands on the credential path above, and
   the first client merge after the update is the evidence, named in the
   delivery.

## Out of scope

Posting the kernel's review as a PR review; a second PR for docs commits
left above a self-merged PR (named in the report instead); the client
repo's CLAUDE.md line telling tasks to open PRs themselves (step 2.2 reuses
those PRs, so both paths land once); removing Valor's ruleset bypass.

## Tests (fake `gh` on `PATH`, real local bare repos)

The fake keeps PRs in a JSON file, reports a scripted
`mergeStateStatus`/rollup/mergeable, accepts any `pr merge` it is given
(squashing with `git commit-tree`), and logs every call.

- Fresh: head pushed to `valor/<id>`, one PR, CLEAN → one squash commit
  with head's tree on the target; the kernel never pushes the target;
  result carries `pr` and `squash_sha`.
- `BLOCKED`, `UNKNOWN`, a pending rollup, an empty rollup on a new PR →
  no `pr merge` call (though the fake would accept), target unchanged,
  `waiting`; an empty rollup on an old PR merges. `CONFLICTING` → `moved`.
  Failing check → `transient`. `Bad credentials` → `credential`.
- Waiting tries do not count toward `MERGE_TRIES`; past `MERGE_WAIT_MAX_S`
  the task ends.
- Reuse: an open PR at head is merged, none created.
- Already landed: head on the target; a merged PR at head; a merged PR at
  the candidate with a docs commit above it (done, `left` names it). No
  merge call, target unchanged; `_lookup` agrees; absent with no PR.
- Rebased candidate replaces the PR branch; target untouched.
- `owner/repo` from the URL; a non-GitHub URL fails.
- Spec: `"pr"` loads, `"push"` or `1` refused; a broken spec's `Merge`
  fails and pushes nothing; absent keeps the push (existing pipeline tests).
- `revert` on a squash-landed merge: `on_branch` true; a revert of
  `squash_sha` is in `reverted_by`.

Stakes: the kernel's merge path; a mistake lands unchecked code on a
client's main or stalls every merge: 2 critique rounds, 1 review round.
