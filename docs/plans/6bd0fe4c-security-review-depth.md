# Weekly security review: old code, proof, open issues (P-058)

Tom, #valor-product, 2026-12-29 03:23 UTC. A five-minute search found an
account-takeover hole in a client's sign-up that the weekly review could not
find: it reads only the week's diff, checks permissions only when routes
change, confirms by reading, never reads open security issues, and its ASVS
chapter is monthly (first due 6 Jan). Mission item: P-058 (Tom's ask, rule 2).
No check, gate or merge blocker is added; the review reports and starts fix
tasks as before.

## What changes

`routines/security/routine.toml`, the instruction. Goal unchanged. New ground,
before the cadence table:
1. **One area of existing code, read in full, every week, every repository**,
   commits or none. The first pass is the ways in: sign-up, sign-in,
   invitations, sign-in codes, account merging, roles. After it, the next
   area not yet read (the note keeps a cumulative `Areas read:` line, and the
   runner already passes last week's note).
2. **Three actors per area**: a stranger, an ordinary user, a removed user.
   What can each reach that is not theirs? Follow each request through the
   shared helpers to where it signs someone in, gives access or saves data.
3. **Proof**: each finding gets a throwaway test on the local copy against
   the repository's own local test database, never a live, staging or remote
   site or service; nothing committed or pushed. Each finding is marked
   `proven` (the test and what it reached) or `read, not run`.
4. **After a finding**: every other caller of the same code, and everything
   else that code saves.
5. **Open security issues**: every open issue or PR describing a weakness,
   whatever its label, with its age in days; `FIX <prefix>issue:<n> week ...`
   for each with no fix under way (the runner's key hold makes it once).
6. **One ASVS 5.0 chapter a week**, named by the runner.
- The note gives each finding a severity (critical, high, medium, low) and
  ends with one `Counts:` line by severity, proven and read-not-run.
- The quiet-repository early stop (`Done: nothing new`) goes for security.
- `now` also covers a proven way into another person's account or data.
- Table: S4 becomes "endpoints and permissions, the week's area: weekly";
  S15 becomes "the week's ASVS chapter: weekly". The other rows stay.

`routines/audit/runner.py`: `chapter(day)`, the ASVS chapter for the week of
`day`: V6 Authentication, V7 Session Management, V8 Authorization first, then
V1-V5, V9-V17, one per Monday-starting week from the week of 2026-12-28,
cycling every 17. `instruction()` adds "This week's ASVS chapter: ..." for
`security` only. `docs/routines.md` says the above.

## Out of scope

The dependency review; the fix tasks' mechanism; any client fix (the two
holes and the open invitation issue go to the client's dev room via Tom).
No client name, finding or commit in this repo, its tests or this plan.

## Tests (`tests/test_audit_routine.py`)

- `chapter`: the week of 2026-12-30 is V6, the next two V7, V8; 17 weeks
  cover all 17 once, week 18 is V6 again; a Monday and a Sunday of one week
  get the same chapter.
- The security review's instruction names the week's chapter; the
  dependency review's names none.
- The security instruction carries each of Tom's six items (ways-in first
  pass, three actors, proof with "read, not run", other callers, open issues
  with age, chapter per week) and no quiet-repo early stop; the existing
  cadence-table test updated for S4 and S15.
- An `issue:<n>` FIX line starts one fix; the same line next week starts none.
- `instruction()` with a last note holding `Areas read: ways in` carries that
  line to the reviewer.
- The security instruction names the local copy's own test database and
  forbids live, staging and remote targets.
- Full suite, `tests/test_bloat.py`, under 5 minutes.

## Live checks (after build, before 30 Dec 12:00 UTC)

1. **Blind test**, on the Mac holding the client project: `core start
   --project <it> --base <pre-fix prod commit> --parent <this task>`, the
   instruction the runner would build for 30 Dec, no last note. No `audit`
   marker, so harvest and `_last_note` never see it (they read only
   `payload.audit.routine`); its end report comes to this task, not the dev
   room. Kept from the answer: before its first turn, the workspace's origin
   remote, every ref but the detached base, reflogs and unreachable objects
   are removed (`git remote remove`, `update-ref -d`, `reflog expire`, `gc
   --prune=now`); the instruction adds that the repository is as of the base
   commit's date, that issues and PRs opened after that date, the dev room,
   chat and record memory are out of bounds. Its Claude memory is the task's
   own, empty. Graded by me against the four findings Tom named (from the
   record of yesterday's search), and from the full transcript, not only the
   prompt: any read of later commits, issues, PRs, chat or memory voids the
   run. On a miss, change the method (never the answer) and rerun; every run
   reported.
2. Merge; roll out on all four Macs by kickstarting each Mac's update job in
   its own launchd GUI domain; confirm each head over ssh.
3. Whether the sign-up patch is in production: the client's production
   branch head and its host's deployed commit (prod head was the pre-fix
   commit at 2026-12-29 04:00 UTC).
4. After 30 Dec's run: counts per repository by severity, proven vs read,
   not run, from each review's `Done:` note, with the list of repositories
   that ran. No spec sets `audit_day` today (checked 2026-12-29), so every
   repository is due 30 Dec; any that did not run is named with why.

## The client's two known holes and its open invitation issue

Tom hands these fixes to the client's dev room himself, after the sign-up
patch is live; the 30 Dec review would otherwise start fix tasks for them
there too. Put to Tom first, with this default, no new mechanism: on 30 Dec
before 12:00 UTC, the client's spec gets `audit_day = "off"` (a value every
Mac already parses) and both its reviews start by hand on its Mac with the
runner's instructions and no `audit` marker, parent this task: they report
and start no fix, and the security one gives the first pass's counts. The
spec is restored to the default after 12:00 UTC (its daily KEV match for
30 Dec, skipped while off, is run by hand). From 6 Jan the review lists the
issue; the handoff in the dev room shows its fix under way, so no FIX line.

## Risks

- Cost and time: a full area read plus tests per repo is heavier; spend per
  routine shows in routines.report.
