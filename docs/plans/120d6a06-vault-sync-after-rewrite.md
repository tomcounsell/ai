# Vault sync strands a clone after a history rewrite (task 120d6a06)

**Incident (observed, 2026-12-11).** Tom's Mac has not synced the work vault
since the 2026-12-09 rewrite that removed a leaked env backup (task cb41861a).
Its last heartbeat on origin is 2026-12-09 10:51 UTC; the Valor Macs were
re-cloned, Tom's was not. Its notes from 10-11 Dec are committed locally (the
job commits before it fetches) but never pushed, and origin's commits since
never reached it.

**Cause (reproduced in temp repos).** `.sync/vault-sync.sh` in the work vault
runs `git rebase "$REMOTE/$BRANCH"`. With an explicit upstream, git does not
use the fork point, so the rebase replays every old pre-rewrite commit that
is not patch-identical to its rewritten copy. The commit that carried the
leaked file is never identical, and replaying it onto the moved tip
conflicts; the job aborts, alerts at most every 12 h, and exits before its
heartbeat, every 5 minutes for good. Had it not conflicted, it would have
pushed the leaked file back. `git rebase --fork-point` (what
`git pull --rebase` does) takes the old upstream tip from the
`origin/main` reflog and replays only the clone's own commits: in the
reproduction the local note reached origin, origin's commit reached the
clone, and the removed file stayed out of origin's history.

**Stakes.** Notes Tom wrote in two days and his view of the work are both at
stake, and the vault's history once held live credentials; nothing is lost
or re-leaked as long as nobody force-pushes and only local commits replay.

## Build

1. **The fix** (work vault, `.sync/vault-sync.sh`): the rebase gets
   `--fork-point`. On a clone with no reflog entry it falls back to the
   merge base, today's behaviour. The conflict alert's advice
   (`git pull --rebase`) stays: it is the same operation.
2. **The test** (work vault, `.sync/test-vault-sync.sh`, plain bash and git,
   temp dirs, no network, no filter-repo): a bare origin, a "Mac" clone run
   through the real script with `VAULT_HOST` set.
3. **Land it** in the work vault from this Mac, by a normal commit and push
   to `main` (no force). The Valor Macs pick it up on their next run.
4. **Tom's Mac.** It is on the tailnet but takes no SSH (port 22 times out),
   so I can't run anything there. The delivery gives Tom four commands,
   for after the fix lands: copy `~/work-vault` aside, `git fetch origin`,
   `git log --oneline $(git merge-base --fork-point origin/main HEAD)..HEAD` to show the commits to be sent,
   `git rebase --fork-point origin/main`. The job pushes on its next run; then
   check `git status` says up to date and SYNC-STATUS.md shows his heartbeat. Delete the
   copy once synced: it still holds the removed file.
5. **Verify from here** once Tom has run it: his heartbeat ref moves, his
   commits are on origin, the removed path is still absent from origin's
   history (`git log --all -- <path>` empty).

## Out of scope

Any change in this repository beyond this plan; re-cloning or force-pushing
anything; changing the snapshot routine; new alerts or checks. No governance
is added: the fix corrects how an existing rebase picks its base.

## Tests (`.sync/test-vault-sync.sh`)

- Rewrite: origin history rewritten to drop a file (filter-branch), force-
  pushed, origin moves on; the clone has a new local file. One run: exit 0,
  local file on origin, origin's new commit in the clone, dropped file
  absent from every origin ref, heartbeat ref pushed.
- Same scenario with the old line reproduces the stranding (asserted once
  by hand at build, not kept).
- Ordinary divergence (no rewrite): local and origin both commit different
  files; one run rebases and pushes, both commits on origin.
- Real conflict (same line edited on both sides): exit 1, rebase aborted,
  local commit still on the clone's `main`, nothing pushed.
- Fresh clone with no reflog history: a local edit is pushed.
