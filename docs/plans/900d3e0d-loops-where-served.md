# Open loops reach the project's session wherever it is served (task 900d3e0d)

A defect with a recorded case, so a fix and its test (hard rule 9). This
file only holds the builder to the fix; the fix commit removes it.

## The case

2027-01-01 07:15 UTC, task 345d1149: after `python -m core people loops
--hand` on the four Macs, 56 of 174 live `owed`/`ask` facts were never
handed (41 with no session on the holding Mac, 15 on a Mac that no longer
serves the project), and one more was handed to the operator session of
another project, which cannot supersede it (memory writes are the
session's own project's, `record.spec_of`), so it stayed live.

## The cause

`memory.loops(hand=True)` hands only specs `placed_here`, only to the
product room's *open* session (`intake.chat_session` never opens one),
else the operator session of this Mac, which exists on one Mac and is
project `valor`. Each Mac's memory store is its own (`memory_dsn` unset),
so only the holding Mac can supersede its facts.

## The fix: one route, the existing hand-on

1. **Who hears a project's loops** (`memory._hearer`): the project's
   product room; else the operator chat, when the project takes it; else
   its first chat naming one chat (no `/*` catch, no email domain); else
   the same of the first spec listing it in `projects`; else the operator
   chat under the spec that takes it. Every spec with live loops is
   handed, placed here or not.
2. **How**: as a handed-on message into that chat, by the route
   `TaskSteer.hand_on` already uses: `intake.receive` when the chat's Mac
   is this one, else `ssh <mac> python -m core receive`. That transport is
   factored out of `TaskSteer.hand_on` into one function both call, not
   copied. The receiving kernel binds it as it binds any hand-on, opening
   the chat's session when none is open. Message id
   `loops:<project>:<digest>`, so a rerun with nothing changed records
   nothing (receive is idempotent on it), as the notice key was. The
   `loops` notice and the operator fallback in `loops` go.
3. **Who closes the facts**: when the hearer is the project's own session
   on this Mac, it closes them as today (`delivered`, `decision`, or
   `moved` naming its task or wait). Otherwise it cannot, so once the
   hand-on is received this Mac supersedes each with a `moved` fact naming
   the Mac, chat and received id, and the text tells the hearer to make
   each a task or wait, or say it is done with its evidence.
4. Senders with no page are still named only for a spec placed here.

Why this and not opening a session on the holding Mac: a project placed
elsewhere has its chats bound on its own Mac, so no session of it can
open on the holding Mac, and four projects have no chat at all. The
hand-on already crosses Macs and already opens the receiving chat's
session, so one route covers both cases.

## Out of scope

Setting `product_room` in specs that lack one (private config); sharing
the memory store; any new check, gate or refusal (none is added).

## Tests (`tests/test_facts.py`, with `test_handon.py`'s Mac fixtures)

- A project served on another Mac: its fact is handed there over the
  route, the other Mac's kernel binds it to that chat's session (opened,
  none was open), and the holding Mac's fact is superseded by `moved`
  naming that Mac and received id; live count 0.
- A project placed here with no open session: a session of its chat is
  opened and steered with the facts; the facts stay live until it
  supersedes them; a rerun with nothing changed records nothing.
- A chatless project listed in another spec's `projects` goes to that
  spec's room and is closed as `moved`; an uncovered one to the operator
  chat.
- The existing loops test, moved from the notice to the hand-on; a Mac
  with no route leaves the facts live and says why.
- `TaskSteer` hand-on tests still pass on the shared transport.

## Rollout and counts

Merge; each Mac's update job; then `people loops --hand` in the kernel
job's environment on each Mac, holding Macs first, and per-Mac counts
before and after (live, handed, closed as task, wait, done, moved), read
back from each receiving session's ledger. Docs: `docs/memory.md` "No
open loops".
