# A person's desk delivers only rows a Mac wrote (task 660deecf)

Security finding `desk-typed-row-delivered` (core/desk.py). A defect, not a
bet: `deliver`'s docstring, the module docstring and plan 1df4971b say a row
typed onto a person's Items tab is "never rewritten or delivered". Only the
first half holds.

## The defect (observed in the code, 2026-12-31)

`write_items` passes `reconcile_items`' answers to `deliver(..., by=who)`.
`reconcile_items` returns every answered card row (Type in Approve, Choose,
Do, Input) whose ask is live *or answered within `KEPT` days*. The person is
an editor of their Sheet, so they can type a row with a Type, an Answer and
an Answered at of today, keyed `<this Mac>:...`. `deliver` then:

- `q:<task>:<question>`: answers any task, recorded `by="tom"`;
- `fact:<project>:<fact>`: closes another project's held question and
  reports it to that project's product room;
- `post:<channel>:<chat>:...`: reports into any chat's session.

The existing test's typed row has no Type, so it is dropped by the Type
check and never reaches this path.

## The fix

In `write_items`, deliver only the answers whose key is one of the rows
just written for this person (`rows`' `ASK_KEY`): those are the only keys a
Mac wrote onto this desk. Tom's Desk is unchanged (its `KEPT` window serves
Macs that missed a run; a person's desk is written and delivered by one Mac
in the same pass, so the window buys it nothing). Docstrings of
`write_items` say so. Not a guard: it makes the code do what its documented
behaviour already says.

Cost, accepted: an answer a person gives on a row whose ask ended before
the next pass is no longer reported as unplaced; the ask had already ended
elsewhere.

## Tests

Extend `test_a_persons_desk_is_their_items_tab_kept_by_key_and_every_answer_on_it_reaches_the_record`
with three typed rows, each with a Type, an Answer and today's Answered at,
keyed with this Mac's name and each aimed at a target the old code acts on:

- `q:<task>:<question>`: a real task's pending question; after, still
  pending (no answer event on that task).
- `fact:<other project>:<fact>`: a question live in the fake memory of a
  second project with its own product room; after, no supersede of it.
- `post:<other chat>:...`: a post wait set by another session in another
  chat; after, no report there.

"No report" is asserted over every task's events (no `task_id` filter),
not `_reports(conn, s)`, since the old code reports these to other
sessions. The extended test is run on the unfixed code first and must
fail, then pass with the fix. Full `tests/test_desk.py` and the suite run
green.

## Out of scope

An unanswered typed row keyed `<this Mac>:...` that is not one of this
desk's asks is still closed by `reconcile_items` (R: settled elsewhere),
so "never rewritten" is not quite true either; not a security issue,
recorded, left.
`session.answer(..., by="tom")` naming Tom for a person's live `q:` row (a
person's desk has no `q:` rows today); Tom's Desk sharing.

Stakes: a desk editor could answer, close or post as Valor or Tom anywhere;
small, reversible code change in well-tested code. Critique 0, review 0.
