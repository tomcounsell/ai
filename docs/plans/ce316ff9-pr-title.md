# A task's pull request is titled for the whole change, not its last commit (task ce316ff9)

Bug, observed 2026-12-22 on a project that lands by pull request
(`merge = "pr"`): three squash commits on its main carry the subject of the
pull request's last commit, not what the change does. One PR that pinned
every GitHub Action was titled for a CLAUDE.md paragraph move. One lock-file
update was titled for a test id fix. One round that added a reranker was
titled "Round 3: observations removed (...)". Each PR had 4 to 13 commits.

## Cause

- `PullRequestMerge._through_pr` (`tools/push_branch.py:333`) titles a new
  pull request `git log -1 --format=%s <candidate>`: the last commit's subject.
- `gh pr merge --squash` passes no `--subject`, so GitHub picks the squash
  title. With the repository's `COMMIT_OR_PR_TITLE` setting (checked with
  `gh api repos/<owner>/<repo>`), a PR with more than one commit gets the PR
  title, and a PR with one commit gets that commit's subject.
- A reused pull request keeps the title it was opened with, even after a
  patch round changes the delivery.

## Fix

- **The title comes from the delivery.** In `skills/sdlc/build.md` and
  `patch.md`, the report below `---` in `done.md` opens with a line
  `Title: <what the change does as a whole, one line>`. That line becomes the
  pull request's title and its squash commit's title. A patch writes it again
  for the whole change, not for the patch.
- `core/verdicts.py`: `merge_action` adds `pr_title` next to `pr_body`, read
  from that line by a small `_pr_title(f)` (the first `Title:` line of the
  report, stripped, capped at 200 chars). With no such line (a delivery
  written before this change), `pr_title` is absent. `_pr_body` drops that
  line from the body so the body doesn't repeat it.
- `tools/push_branch.py`: the title is `p.get("pr_title")`, falling back to
  today's last-commit subject only when the delivery has none. A reused PR
  whose title differs is retitled with `gh pr edit --title` (the `pr list`
  query adds `title`). `gh pr merge --squash` passes `--subject <title>`, so
  the squash title is ours whatever the repository's setting or commit count.
- `tests/fake_gh.py`: accepts `pr edit --title` and honours `--subject` on a
  squash, as GitHub does.
- `docs/machine.md` (Where a merge lands) and `core/signals.py`'s `done.md`
  line say where the title comes from, in a phrase each.

## Not here

No new check, gate, validator or retry: a delivery without a title line still
merges, under the old title. No change to popoto or its history; the three
titles already on its main stay. Direct-push projects are unchanged; their
commits land as written.

## Tests (`tests/test_merge_pr.py`, plus a `verdicts` case)

1. A fresh PR is opened under the delivery's title, not the last commit's
   subject, and squashes under it (with several commits, and with one commit,
   where GitHub would otherwise use the commit subject).
2. A reused PR with an older title is retitled before merging, and one
   already under the title is not edited.
3. A delivery with no `Title:` line falls back to the last commit's subject
   (in-flight tasks keep merging).
4. `merge_action` reads `Title:` from the report below `---`, not from a
   `Title:` in the note above it. The body leaves the line out, and the title
   is cut to 200 chars.

The full suite stays green and under 5 minutes.

## Loops

A bug fix (CLAUDE.md hard rule 9): no critique round, no separate review
round. It is reversible: one revert, and a missing title falls back to
today's behaviour.
