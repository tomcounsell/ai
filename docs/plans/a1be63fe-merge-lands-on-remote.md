# A merge lands on the project's remote; a live secret with no dev room wakes Tom (task a1be63fe)

Two defects from the P-057/P-058 review (task 5700a0e4, 2026-12-22). Each is a fix with a test, and neither adds a check.

## 1. "Merged" meant the task's own bare origin

**Cause (observed).** `workspace.provision` sets `origin_url = spec.merge_url or str(lay.origin)`. A spec with no `merge_url` therefore merges into the task's own bare origin on the Mac, and the task ends `merged`.
- Of the live specs, only one had no `merge_url`, and its turns were expected to open their own PR. When a turn didn't, nothing reached GitHub.
- Ledgers on all four Macs show local-path merges that ended `done` for:
  - 30 tasks of that project (28 on the Captain, 2 on the Cowboy, 11-12 to 12-22);
  - 1 task of another project (Bald, 12-03), from before its spec got a `merge_url`.
- The October rehearsal projects were local by design and are not counted.

**Fix.**
- `origin_url = spec.merge_url or spec.repo`. A project's merge always lands on its own repository. The bare origin stays only `push_branch`'s target.
- Update the docs that say "else the task's own bare origin":
  - `core/workspace.py` docstring;
  - `core/__main__.py` help;
  - `projects/README.md`;
  - `docs/machine.md` "Where a merge lands".
- **Spec change (private Valor folder, not committed; Tom's answer 1).** The project's spec gets `merge_url = repo` and `merge = "pr"`, and its comment is rewritten. The kernel opens or reuses the PR into `dev`. The team merges it, so the task ends "not merged, PR waiting on the team" after `MERGE_WAIT_MAX_S`. That is the honest state.

**Tests.**
- A spec with no `merge_url` provisions a Brief whose `origin_url` is `spec.repo`, not the bare origin.
- End to end through the existing scripted pipeline, the merged head is in the spec's repo, and the task's bare origin does not have it on the target branch.
- With `merge_url` set, it still wins.
- Existing tests that read the merge from `lay.origin` are updated to read the spec repo.

## 2. A live secret in a repo with no dev room was held quietly

**Cause (observed, Cowboy ledger).**
- The 12-16 work-vault security review wrote `FIX … now`. work-vault has no board and no engineer chat, so `findings.harvest_note` made fix task f61c6cf7ece6 a child of the routine's objective.
- The task ended at 20:07 +07 with "key live and leaking". `notices.request` marked it `quiet` on Tom's DM session (routine result, parent ≠ hearer), so it waited about 12 hours for his next turn.

**Fix (Tom's answer 2a).**
- In `harvest_note`, a `now` line whose project has no dev room gets the operator session (`intake.operator_session`) as its parent. The objective is used only when there is no operator session.
- Its reports then wake that session at once: the parent is the hearer, so the report is not quiet.
- `week` lines and repos with a dev room are unchanged.
- Update the docstrings in `core/findings.py` and `routines/audit/runner.py`.

**Tests (in `tests/test_audit_routine.py`):**
- With no dev room, a `now` fix task's parent is the operator session, and its `ended` report is not quiet.
- A `week` fix in the same note keeps the objective as parent and stays quiet.
- A repo with a board keeps the board's session for both.

## Out of scope

- Re-raising the lost work. The report lists that project's tasks that never reached GitHub, matched against its PRs, so its room can re-raise them.
- Cross-Mac routing of a secret to the room of the project it belongs to (option b, declined).
- Tracking a PR the team merges later.

## Report

- What broke.
- The counts: 30 tasks of one project, 1 of another.
- Per task of that project: reached GitHub, by PR number, or never reached it.
