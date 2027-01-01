# Desk: an exact name resolves the person; one bad desk stops no other (task ec3714c8)

A bug fix. This file exists only because the plan stage needs one (rule 9 says a bug fix has no plan). That is the kernel's routing debt, not this change's.

## Defect (observed)

`~/Library/Logs/valor/routine-watch.log`, from 2026-12-29: 172 watch passes died with
`LookupError: '<first name>' fits more than one person: <first name>, <first name> <surname>; name one`, raised in
`core/desk.py` `_person` and reached through `keep` -> `asks`. One project of a client has a
person whose name is a bare first name. Another project of the same client has that first name as an alias of a person with the full name.
`_person` puts both in `exact`, keyed by their different names, so it sees two people.
`keep` loops over the desks with no per-desk handling, and `routines/watch/runner.py` `_laptop`
calls `keep` before `pass_on`, `_pages` and `memory.start_due`. So one bad desk stopped every
other person's desk, and the read-back of answers on those desks (`write_items` -> `reconcile_items`),
client board answers, people pages, and chat-fact starts. Tom's Desk is written before `keep`
and was not affected.

## Fix

1. `_person`: rank the matches **name > alias > every word**. When `asked` is exactly one person's
   own name (folded) in any of the client's specs, that person wins over people who only carry it as an alias.
   The existing loop after that (`_dossier(spec, name)` per spec) then also picks up the dossier in the other
   project where the name is an alias, so the desk covers both projects' dossiers. Two different
   people who both *hold* the name, or (with no name holder) two different people who both carry it as an alias,
   still raise `LookupError`: the name really is ambiguous there. Docstring updated.
2. `keep`: each desk is written on its own. A desk that raises gets `log.exception` (logger
   `valor.desk`, as in `desk_answer`, which goes to Sentry), and the loop goes on to the next desk. No
   re-raise, so `pass_on`, `_pages` and `start_due` run in that pass too. This is error handling for a
   failure that already happened, not a new check.

No new check, gate, guard or validator. No data or spec change: the two records stay as they are.

## Out of scope

Merging or renaming the two dossiers in memory. Other callers of `_person` (`rows`, `open_desk`)
get the new ranking automatically and otherwise don't change.

## Tests (tests/test_desk.py, fake `Memory` as in the existing desk tests)

- Made-up names. Project a: "Jo" is a person. Project b (same client): "Jo Park" with alias "Jo". A wait
  `Desk: Jo` in each project. `keep` writes one desk holding both rows, and `rows(conn, "a", "Jo")` resolves
  without error.
- Two people both named "Jo" in different projects of one client still raise `fits more than one person`.
  Two people whose only match is the alias "Jo" also still raise. The existing `park` partial-match case stays.
- `keep` over two desks whose first one raises: the second desk is still written, and the error is logged.
- Full suite green, under 5 minutes.

## Live check after merge and this Mac's update

The next watch pass in `routine-watch.log` finishes with no `fits more than one person`, and the client desk
named in the task has its expected rows. The turn's sandbox can't reach the kernel's Postgres
(port 5433: "Operation not permitted"), so the check uses the log and the Sheet, read as the project's
Google account.
