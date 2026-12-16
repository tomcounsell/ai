# Merged plans name no client projects (task 3110ca2a)

Security review finding `security:tomcounsell/ai:config:public-repo-client-details`
(observed in the tree at 5180b6ec0): the repo is public, and two merged plans
name client projects, their channels and their Slack workspace and channel ids.
Real specs live in `~/Desktop/Valor/projects`.

## Cause

The rule is already written: `skills/sdlc/plan.md` and `skills/sdlc/build.md`
("A public repository", since 184f0588a, 2026-10-29) forbid client names,
chat or user ids and people in a public repo's plans, tests and commits. The
two plans (57c544403, 559616d1a) slipped past it. Fixing the cause is removing
the instances; no second mechanism (rule 4) and no hook or check (governance).

## What is built

1. `docs/plans/ops-hears-shipped.md`, every client mention replaced by a role:
   - item 1's sub-project example: "a sub-project's merges reach its parent's
     room with no line in the sub-project's spec";
   - the Rollout paragraph: the four client projects, their `slack:T…/C…` and
     channel ids, their channel names, the client product whose items share a
     Sheet, and "the next … merge" become "each client project's product room,
     set in its private spec", "a client's own Slack", "the next client merge";
   - the case counts stay (they name no one).
2. `docs/plans/720929c0-audit-one-mac-per-repo.md`: the Out-of-scope line's two
   client project names become "a client repo's 404" and "`now` misuse on one
   client project". work-vault, yudame-legal and yudame-services stay: they are
   Tom's and Yudame's own.
3. Test fixtures that use real client people's first names (in
   `tests/test_board.py`, `tests/test_kernel.py` and
   `tests/test_email_thread_owner.py`) are renamed to made-up ones, the same
   made-up id across files. Behaviour unchanged. Commit messages name no value.

A last `git grep -i` over the tree for the client spec names in
`~/Desktop/Valor/projects`, the client people named in those specs' comments
and rooms, the client channel names, and `[TC]0[A-Z0-9]{8,}` ids finds only
Yudame's own names and made-up ones.

## Out of scope

Purging from history. History also holds the October client specs themselves
(projects/*.toml before d34de8cb6) and many commit messages; the stage-3
rewrite planned in October (`docs/plans/private-projects.md`) never ran.
Rewriting only these files would leave the rest public, so the question goes
to Tom in the delivery.

## Tests

- `tests/test_board.py`, `tests/test_kernel.py`,
  `tests/test_email_thread_owner.py` and `tests/test_shipped.py` pass.
- Full suite under 5 minutes; `ruff check` clean.
- The widened grep above.
