# `update --wait` reads the request's latest state

**Case (observed 2026-12-31, valor-the-cowboy).** The Mac's update failed at
fetch from 08:05 UTC: its kernel GitHub token was refused, and the key file
was rewritten at 08:16. The next fetch passed and the request went to
`rollout.held` (row 305759, after `rollout.failed` row 305458). A
`python -m core update --wait` at 08:30 joined the still-open request and
exited 1 at once with the 08:05 fetch failure. `_update` takes the *first*
`rollout.failed` row of the request, so a joined request that once failed
always reads as failed, even while its rollout is held or restarting. Every
self-heal task is told to confirm a Mac with this command.

**Fix.** In `core/__main__._update`, decide on the request's latest row among
`rollout.held`, `rollout.failed`, `rollout.restarting` and `rollout.ended`:
ended prints as now; failed exits 1 with its step and reason; held or
restarting keeps waiting. The ended report's `from` still falls back to the
restarting row. The kernel writes no new failed row while the step and reason
stay the same (`Kernel._failed`), so a failure that persists still reads as
the latest row and exits at once, as it does today.

**Out of scope.** The kernel's rollout and its failure rows. The cowboy's
repair needs no code change: its fetch works with the new key.

**Tests** (`tests/test_rollout.py`, on the ledger):
- failed, then held: `--wait` keeps waiting and exits "still open", not
  "failed";
- failed, then held, then restarting and ended: it prints the outcome and
  the restarted services;
- failed as the latest row: it exits 1 with that step and reason;
- the existing deadline test is unchanged.

Stakes: a reader-only change to a command's report; the rollout is untouched.
