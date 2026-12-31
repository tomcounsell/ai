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

**Fix.**
1. `core/__main__._update` decides on the request's latest row among
   `rollout.held`, `rollout.failed`, `rollout.restarting` and
   `rollout.ended`: ended prints as now; failed exits 1 with its step and
   reason; held or restarting keeps waiting. The ended report's `from` still
   falls back to the restarting row.
2. `Kernel._failed` (core/serve.py) dedupes against the effect's latest
   held, failed or restarting row, as `_held` does, not against its latest
   failed row only. A failure after a hold (failed R, held, failed R again)
   then writes a new `rollout.failed` row, so the latest row reads as the
   failure and `--wait` exits 1 at once instead of waiting 900 s. A failure
   repeated with nothing between still writes one row.

**Out of scope.** The rollout's steps and notices.

**Tests** (`tests/test_rollout.py`, on the ledger):
- failed, then held: `--wait` keeps waiting and exits "still open", not
  "failed";
- failed, then held, then restarting and ended: it prints the outcome and
  the restarted services;
- failed as the latest row: it exits 1 with that step and reason;
- failed(fetch, R), held, then the kernel's `_failed` on the same fetch and
  R: a second failed row is written and `--wait` exits 1 with
  "failed at fetch: R";
- the same failure twice with nothing between: one failed row;
- the existing deadline test is unchanged.

**On the Mac, after the merge.** Once the change lands, run
`cd ~/src/ai && .venv/bin/python -m core update --wait` on valor-the-cowboy
over ssh, and confirm it ends `done` at main's tip with its services listed
as restarted. Its fetch already works with the new key, so the Mac itself
needs no code change. If it fails again, diagnose from its kernel.log and
rollout rows before ending.

Stakes: what one command reports, and one more ledger row in a rare
sequence. A mistake misreports an update and is undone by a revert.
