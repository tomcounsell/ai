# Merged plans name no client projects (task 3110ca2a)

Security review finding `security:tomcounsell/ai:config:public-repo-client-details`
(observed in the tree at 5180b6ec0): the repo is public, and two merged plans
name client projects and their Slack workspace and channel ids. Real specs live
in `~/Desktop/Valor/projects`; the repo names roles, as c461aa485 settled.

## What is built

1. `docs/plans/ops-hears-shipped.md`: the Rollout paragraph's four client
   projects and their `slack:T…/C…` ids become roles ("each client project's
   product room, set in its private spec"). The sub-project example in item 1
   reads "a sub-project's merges reach its parent's room with no line in the
   sub-project's spec". "mastery's room is the client's Slack" reads "one
   client's room is in the client's own Slack". The case counts stay.
2. `docs/plans/720929c0-audit-one-mac-per-repo.md`: the Out-of-scope line's two
   client project names become "a client repo's 404" and "`now` misuse on one
   client project". The work-vault, yudame-legal and yudame-services names
   stay: they are Tom's and Yudame's own.
3. Two test fixtures carry real first names of people on client projects:
   `tests/test_board.py`'s `ULEWIS` becomes `UPAT`, and
   `tests/test_email_thread_owner.py`'s `bryan@client.test` / "Bryan" become
   `pat@client.test` / "Pat". Behaviour unchanged.

A last `git grep` over the tree for every spec name in `~/Desktop/Valor/projects`
that is a client's, and for `[TC]0[A-Z0-9]{8,}` ids, finds only Yudame's own and
the made-up example's.

## Out of scope

Purging these mentions from history. History still holds the October client
specs themselves (projects/*.toml before d34de8cb6) and many commit messages;
the stage-3 rewrite planned in October (`docs/plans/private-projects.md`) never
ran. Rewriting only these two files would leave the rest public, so the
question goes to Tom in the delivery, not built here. No hook or check against
committing client names (that would be governance).

## Stakes

Text in docs and two test fixtures; a mistake is a wording slip, undone by a
commit.

## Tests

- `tests/test_board.py` and `tests/test_email_thread_owner.py` pass unchanged
  in behaviour with the renamed fixtures; `tests/test_shipped.py` (it cites the
  plan by path) passes.
- Full suite under 5 minutes; `ruff check` clean.
- The grep above finds no client name or real Slack id in the tree.
