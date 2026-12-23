# popoto lands through pull requests; a red CI goes back to the task

Task f66fa252. Tom, popoto's Slack room, 2026-12-17: "yeah, we should
probably move back to PRs".

## What is there today (read, not assumed)

- The per-project setting already exists: a spec with `merge = "pr"` makes
  the kernel's merge `tools/push_branch.PullRequestMerge` (cd6797b97,
  plan 48a266a0). It pushes the head to `valor/<task8>` (or the task's
  open PR branch), opens the PR against the target with `gh pr create`,
  waits on the PR's own checks, then `gh pr merge --squash --delete-branch
  --match-head-commit`. The target is never pushed. The spec is read live at
  each merge try (`core/__main__.py:265`), so running tasks follow it.
  a client project's spec already uses it, so every Mac's kernel knows the key.
- popoto's spec (`~/Desktop/Valor/projects/popoto.toml`, private) has
  `merge_url` and no `merge`, so it lands by direct push to `main`. That is
  why `guard-main-push.yml` went red: the guard exempts only a commit that a
  merged PR into `main` holds (`commits/<sha>/pulls`), and a squash merge
  through a PR passes it (read from the workflow on 2026-12-17).
- The gap: `_ready` raises "pull request #N's checks failed: …", and
  `verdicts.merge_failure` reads that as `transient`. Every red CI is retried
  on backoff and the fifth try ends the task. The red CI never reaches the
  working session to fix.

## What will be built

1. **The popoto spec:** add `merge = "pr"` with a comment citing Tom's
   2026-12-17 answer. Load it with `workspace.Spec.load` and put the diff and
   the load result in the delivery (projects/README.md, Editing a spec).
   This is per project. Other projects are unchanged.
2. **A red CI is a failure to fix:**
   - `verdicts.CHECKS_FAILED` holds the words `_ready` already raises
     ("checks failed"). `_ready` also names the PR URL, the same way
     `WAITING` is shared.
   - `merge_failure` reads a failed try carrying it as `checks`, ahead of
     `moved`.
   - In `ensure_merge`, `checks` appends a new ledger row
     `checks.failed` `{effect_id, target_branch, pr, reason}` under the
     task's lock. The row is only appended while the task is still in
     `merge` on that candidate, with the same guard `_rebase` uses.
   - `machine.fold`: `checks.failed` moves `merge` to `patch` and spends no
     round. In any other state it is an error row, like
     `rebase.requested`. It goes in `router`'s set of kinds that step a task.
   - `session` gives the patch turn this prompt: "# The pull request's
     checks failed", with the PR, the failing checks, how to read them
     (`gh pr checks N -R OWNER/REPO`, `gh run view RUN --log-failed`), and
     the steps: fix on the work branch, test, commit, write `done.md`. If
     the failure is not this work's, write `stop.md` saying so.
   - The next candidate passes the kernel's checks again. Its merge then
     fast-forwards the same PR branch (`_task_prs` reuse), so CI reruns on
     the same PR.

   This is one mechanism for every `merge = "pr"` project: the change is to
   what the PR merge does with a red CI, not a second path.
3. **Docs:**
   - `docs/machine.md`, Where a merge lands: "a failed check fails the try"
     becomes "sends the work to patch".
   - `docs/sdlc-state-machine.md`: the merge step and patch's entry.
   - `core/README.md`, the merge-failure line.
   - `tools/README.md` and the `push_branch.py` docstring, if they say
     backoff.

## Out of scope

- popoto's repository and workflows: nothing there is touched.
- **The two stuck popoto changes** (6c6a3c80aef7 SHA pinning; c0261b6be44e
  lock update):
  - Once this is live on the Cowboy, the reporting session resumes each one
    with `python -m core feedback <task> "..."`. Feedback is accepted from
    `ended` and `merged`, and their merge then goes through a PR. The
    delivery names this as the next step, and that first popoto PR is the
    "done means used".
  - Risk named for it: the SHA-pinning PR edits `.github/workflows`. A
    token without the `workflow` scope takes the existing credential path,
    which says so (test_merge_pr.py:466).
- **No cap on red-CI rounds.** A cap is a limit with no incident behind it.
  The turn's `stop.md` is the exit, the same as for a moved target.
- No handling for flaky checks beyond what the turn can do with gh itself.

## Stakes

This is a kernel change to how every PR-merging project's merge fails. A
mistake could strand tasks in `merge` or loop them through patch.

## Tests

In `tests/test_merge_pr.py`, `tests/test_machine.py` and
`tests/test_session.py` (or wherever the `rebase.requested` prompt is
tested):

- A failed try whose reason says checks failed reads `checks`. Waiting,
  conflict (moved), credential, rules and plain transient reasons read as
  before. A *refused* try that mentions checks stays `refused`.
- `_ready` raising on failed checks names the PR URL and the check names.
  It fails even when GitHub says BLOCKED, which is the existing test,
  updated.
- With a red-CI try on record, `ensure_merge` appends `checks.failed`,
  requests no merge, and the fold is in `patch` with no review round spent.
  A second step does not append it twice. A task that already left `merge`
  gets no row.
- Transient (non-check) failures still back off and end at `MERGE_TRIES`.
  A run with red CI then transient errors counts only the transient ones.
- `checks.failed` in a state other than `merge` is an error row (the kinds
  list in test_machine.py:362).
- The patch prompt for `checks.failed` names the PR, the checks, the gh
  commands, `done.md` and `stop.md`.
- After patch, the new candidate's merge reuses the same PR branch by
  fast-forward (existing reuse test, extended to a head past a red one).
- The full suite stays under 5 minutes.

## Debt

None added. The red-CI row pays the debt of the retry-then-end path, which
spent five tries on something no try could change.
