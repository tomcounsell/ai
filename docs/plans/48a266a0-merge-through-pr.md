# A project's merge lands through its GitHub pull request

Carries out Tom's decision of 2026-11-24 that every change to a client's
monorepo goes through a real GitHub PR (push the branch, open the PR,
checks, a fresh review in the PR, then Valor merges its own). Adds no check,
gate or approval of Valor's own: what GitHub enforces on the PR is the
repository owner's, and the project opts in by its spec.

## How the merge lands today (observed 2026-12-03)

`verdicts.merge_action` builds `merge` with the Brief's `origin_url` (the
spec's `merge_url`) and `target_branch`; `tools/push_branch.Merge._perform`
runs `git.push(mirror, url, head, branch)`, a plain `head:refs/heads/main`
push with the GitHub key's header. No PR is involved, whatever the task did.

The client case: the task's own PR was open, green and reviewed at head
`00b8a9d`. Effect 1 pushed `00b8a9d` to `main` and git rejected it as
non-fast-forward: `main` had moved from `95f9d83` (the task's base) to
`581691a6e`. `merge_failure` read that as `moved`, `_carry` replayed the
candidate and its docs head onto `581691a6e` (`bf549ed`, `bdf6edb`), and
effect 2 pushed `bdf6edb`, a fast-forward, at 10:12 UTC. The task then
closed its PR unmerged. An earlier docs task's merge was effect 1 alone.

## What will be built

1. **Spec.** `merge = "pr"` (absent means today's push). Parsed in
   `workspace.Spec.from_dict`; any other value is the spec's error, as for
   its other fields. Read **live** at merge time, like `email_cc` and
   `links`: `_performers` reads `Spec.load(b.project["name"]).merge`, so a
   task already running when the spec changes merges through its PR too.
   URL and branch stay the Brief's, as now.
2. **`Merge` in PR mode** (`tools/push_branch.py`), given `gh`
   (`binaries.which("gh")`) and run with `GH_TOKEN` from the same key file
   the push header uses, `-R <merge_url>`:
   1. *Already landed* → done, nothing pushed: `git.holds(url, target,
      head)` (a merge-commit PR), or a merged PR for `head` into the target
      (`gh api repos/{repo}/commits/{head}/pulls`, `merged_at` set,
      `base.ref == target`, `head.sha == head`). The result names that PR.
   2. *Its PR*: an open PR from that list with `head.sha == head` and
      base the target is reused. Else the kernel pushes `head` to
      `valor/<task id[:8]>` on `merge_url` (`--force-with-lease` on that
      branch only, so a rebased candidate replaces its own PR branch; the
      target is never pushed or forced) and opens or reuses that branch's
      PR into the target with `gh pr create`: title the candidate commit's
      subject, body the delivery summary and the review check's verdict
      (both added to the merge payload by `merge_action`).
   3. `gh pr merge N --squash --match-head-commit <head>`. A refusal raises
      `GitError` with gh's own words (checks failing or pending, review
      required, rules), so nothing reaches the target. A PR GitHub reports
      `CONFLICTING` raises with git's `non-fast-forward` phrase, so the
      existing `moved` path runs (carry, else `rebase.requested`).
   4. Result: `{remote, branch, sha: head, pr: url, landed: <squash sha>}`.
   `_lookup` does step 1, so a dangling intent reconciles to the PR.
3. **What a squash merge leaves.** `outcomes.landed` reads the result's
   `landed` sha when present for "still on its branch" and reverts, since
   the squash commit, not `head`, is on the target.
4. **Retries.** Unchanged: gh's refusal is `transient`, tried again on the
   existing backoff (60 s doubling, 5 tries, ~31 min; the client's CI takes
   ~5 min), then the task ends with GitHub's reason in its report.
5. **Docs.** `docs/machine.md` "Where a merge lands" (the PR mode, live
   read, squash, already-merged); `projects/README.md` (`merge`, and that it
   is read live); the module docstring of `tools/push_branch.py`.
6. **The client spec** (private, not in this repo):
   `~/Desktop/Valor/projects/<client>.toml` is the live copy (the kernel's
   launchd env sets no `VALOR_PROJECTS`, so `settings.projects_dir` is
   `~/Desktop/Valor/projects`, synced to every Mac). The builder adds
   `merge = "pr"` with a comment citing Tom 2026-11-24. An old kernel
   ignores the key (`from_dict` reads only keys it knows), so it is safe
   before the update; it takes effect when the placed Mac updates.

## Out of scope

Posting the kernel's review as a PR review (the body carries its verdict);
changing the client repo's own CLAUDE.md line that tells tasks to open PRs
themselves (a task in that project, once this is live; reuse in step 2.2
makes both paths land once); any project but the one that opts in.

## Tests (fake `gh` on `PATH` at the boundary, real local bare repos)

The fake keeps PRs in a JSON file and squashes onto the bare repo's target
with `git commit-tree`, or exits 1 with a configured message.

- PR mode, fresh: head pushed to `valor/<id>`, one PR opened, squash lands
  one commit whose tree is head's; target never pushed by the kernel;
  result carries `pr` and `landed`.
- Reuse: an open PR at head is merged, none created.
- Already merged: a merged PR at head, or head an ancestor of the target →
  done, no gh merge, target unchanged; `_lookup` present for both, absent
  with no PR.
- Refused: gh exits 1 ("required status check ... failing") → `GitError`
  with that text, target unchanged, `merge_failure` `transient`;
  `CONFLICTING` → `moved`.
- Rebased candidate: a second head not descending from the first replaces
  the PR branch; the target is untouched.
- Spec: `merge = "pr"` loads; `"push"` or a number is refused; absent keeps
  today's push (the existing pipeline merge tests).
- `outcomes.landed` with a `landed` sha reads it on the branch.

Stakes: the kernel's merge path for every project; a mistake lands
unreviewed code on a client's main or stalls every merge, so 2 critique
rounds and 1 review round.
