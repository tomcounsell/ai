# Take the grader out (task 990a9c6b)

Tom, 2026-12-30, message 1798619501.978789: "it was only proposed from my view, and I
actually do not want it built." This overrides the Tom's Desk approval of 2026-12-29 for
the two read grants. Removing the two guards is his instruction; commits name it as
"Tom, 2026-12-30, message 1798619501.978789".

## Done before this plan (vault, not the repo)

The two `graded` lines and their comments are out of the vault's Solace and Valor specs
(backups beside them in `projects/backups/*.2026-12-30-pre-grader-off`; both specs parse).
With no `graded` entry, `intake.graded` returns nothing, so no read starts on any Mac from
the next turn, before any code moves.

## Build

1. **Revert task c1e44ed9's commits**, newest first, in one working tree:
   `116501cf3 15c9d34d3 f989ee445 c196837b7 33346c80d ccf14e4cc 89e2be7a0 2fb9378aa`
   and the plan's `f8ec6ce61 33b66a639 2ca1ce9c5 e1ef6c961 d1535dfec`
   (`git revert --no-commit`, then resolve). Conflicts come from later work on the same
   lines (guard terms a2f13d99a, its docs fcac3cc00); resolve each by keeping the later
   work and dropping only the grader's part. Gone whole: `core/grader.py`,
   `tests/test_grader.py`, `skills/sdlc/grader-{start,finish,score}.md`,
   `docs/plans/c1e44ed9-grader-first-slice.md`. Restored to pre-grader form: the `grader`
   command in `core/__main__.py`; `intake.graded`; `Spec.graded`/`GRADER_READS` in
   `core/workspace.py`; the advice path in `core/runs.py` (`advising`, `beside`,
   `<id>.advice.md`, `grader.taken`), `core/session.py` and `skills/valor/hooks/steer.py`
   (ordinary steering, `HEAD` and subagent delivery, unchanged from before);
   `routines.due` counts only `machine.VERDICT_ROWS` (plus the later `watch.held`);
   `core/README.md`, `projects/README.md`, `docs/data.md` (three rows),
   `docs/harnesses.md`.
2. **Guards.** `grader.start`, `grader.finish`, `INCIDENT_GRADER`, `NOTE_GRADER` and the
   docstring's grader clause leave `core/guards.py`. Withdrawal uses the mechanism already
   there: `routines.due` skips a `guard.granted` row the checkout no longer seeds
   (`core/routines.py`, "a seeded guard the checkout no longer holds is gone"), the same
   removal the guard-terms plan names. So neither comes back as a trial to review on any
   ledger, and existing rows stay. No new row type.
3. **Guard-terms work kept, grader part out.** `tests/test_guard_terms.py`: drop the
   `grader` import; the renewal example fires a real trial guard through a verdict row
   instead of `grader.noted`; `len(TRIAL) == 6`. `tests/test_orchestration.py`: the two
   ids out of `own`. `docs/plans/03b3580b-guard-terms.md` Build 1: the two ids out of the
   trial list.
4. **Old ledger rows.** `grader.read`/`grader.noted` carry `quiet: true` and stay quiet
   without the `QUIET` entries; `grader.taken` does not. Before dropping its entry, count
   on each Mac's ledger (over ssh) the tasks whose latest non-quiet row is
   `grader.taken`. None: drop all three. Any: keep `"grader.taken"` in `QUIET` with a
   one-line comment naming the removed grader's old rows (a data fact, not code).
5. **The 15 Jan review** lived only in the plan file and the two spec comments, both
   gone. The builder searches the backlog Sheet, Tom's Desk and `valor-record waits`
   for a grader review item and drops any it finds, naming it in the delivery.
6. `git grep -n -i -E 'grader|graded'` on the result matches only the unrelated "graded
   blind" lines (`core/guards.py` web guard note, `docs/plans/efb15a3a-*`), this plan,
   and, if item 4 kept it, the one `QUIET` line.

Out of scope: anything else from the grader proposal (memory recall included); the
vault's 28 stories and replay files; every other guard, the advisor and the review step.
No client names in the repo.

## Tests

- Full suite green under 5 minutes; `tests/test_bloat.py` included (no helper left with no
  caller after the removal).
- New in `tests/test_guard_terms.py`: a ledger holding `guard.granted` rows for
  `grader.start` and `grader.finish` (as live ledgers do) and a `grader.noted` row lists
  neither in `routines.due`, at any date.
- Steering: the existing `steer.py` tests (a steer reaches the main agent and each
  subagent once, under `HEAD`) pass unchanged against the restored hook.
- An old `grader.noted` row on a chat task wakes no session and is not its latest row.

## Rollout and evidence

After the kernel merges: on each Mac (this Cowboy via `ssh localhost`, `valor-the-captain`,
`valor-the-bald`, `valor-the-pirate`) `ssh <mac> 'launchctl kickstart
gui/$(id -u)/com.valor.routine.update'`; confirm `~/src/ai` HEAD contains the merge (an
update waits for running jobs). Then on each ledger: no `grader.read` row after that
Mac's update, and `routines.due` lists neither grader guard.

Rounds: 2 critique, 1 review (it changes the turn runner and the steering hook every
turn uses).
