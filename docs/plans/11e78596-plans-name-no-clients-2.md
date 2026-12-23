# Three more public-repo spots name no clients

**Finding** (security:tomcounsell/ai:config:client-names, observed 2026-12-23 by the
weekly security review). The repo is public. Three files merged after 903a9b978 name
client projects again:

- `docs/plans/valorengels-portfolio.md:20-21`: the six-client list for the site's
  clients section. The real list already lives in the private clients fragment the
  same plan points to (line 23 on).
- `tests/test_desk.py:714-716`: a fixture's docstring, project and ask key name a
  client project and its stage key.
- `docs/plans/f66fa252-popoto-through-prs.md:15,31`: a client project named as the
  other project whose spec uses `merge = "pr"`. popoto is Tom's own open-source
  project and stays.

**Cause.** Slips against the public-repository rule the plan and build stages already
carry. The fix is the text; no check, hook or gate is added (none is granted).

## What will be built

1. Portfolio plan: replace the list with "the six clients yuda.me names" and keep the
   rest of the bullet (framing, read live from yuda.me, copy its claims, no more).
2. `tests/test_desk.py`: the docstring says "one ask twice, a hand row and the DM
   session's"; the hand row's project becomes the made-up `acme` and its key
   `hand:ask:roll-key`. Nothing else in the test reads those values, so it asserts
   the same behaviour.
3. f66fa252 plan: "mastery's spec" becomes "a client project's spec"; "mastery is
   unchanged" becomes "Other projects are unchanged".
4. One commit, landed the way 903a9b978 landed: committed on the task branch, merged
   by the kernel. The dev room hears it in the end note.

## Out of scope

- Purging git history: Tom already holds that question (task 3110ca2a, 2026-12-16);
  not asked again.
- Mentions the review did not flag. A closing grep over the repo for the client names
  in the private specs (`~/Desktop/Valor/projects/*.toml`) lists any left; any hit is
  named in the delivery, fixed in this commit if it is plainly a client.

## Tests

- `pytest tests/test_desk.py` passes, including the renamed fixture's test.
- Full suite passes (under 5 minutes), `ruff check` clean.
- `git grep -i` for each client name from the private specs and the portfolio list
  returns no hit in the three files, with any remaining repo-wide hit accounted for.

Stakes: text-only, reversible; a slip leaves a name public a little longer.
Critique rounds 0, review rounds 0.
