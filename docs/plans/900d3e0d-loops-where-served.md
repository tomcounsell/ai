# Open loops reach the project's session wherever it is served (task 900d3e0d)

A defect with a recorded case, so a fix and its test (hard rule 9). This
file holds the builder to the fix; the fix commit removes it.

## The case and the cause

2027-01-01 07:15 UTC, task 345d1149: after `people loops --hand` on the
four Macs, 56 of 174 live `owed`/`ask` were never handed, and popoto's one
was handed to the valor session, which cannot close it. Causes:
`memory.loops` hands only specs `placed_here`, only to a product room
session already open, else this Mac's operator session (project valor);
and a session writes facts only in its own project (`record.spec_of`)
in its own Mac's store (`memory_dsn` unset). Also found: specs that share
a repo share its facts (`f.loops` keys by repo), so the Pirate's 8
work-vault, 8 yudame-legal and 8 yudame-services are one set of 8, and
the case's counts include duplicates. Counts from now on are distinct.

## The fix

1. **One hand-off per repo** (specs grouped by repo and client), to one
   **hearer chat**: a group spec on the holding Mac with a product room,
   else with a single chat (its session closes the facts in its own store,
   as today); else a group spec's product room; else a chat of the
   project that is Tom's own DM (`intake._toms_own`); else its first chat
   naming one chat; else the same for a spec listing it in `projects`
   (which may start tasks under it); else the operator chat. A project's
   own chat is a safe hearer: its session already reads that project's
   memory and the pages of whom it answers, and nothing is posted. The
   operator chat comes last because its session cannot start tasks under
   another project.
2. **The route is the existing hand-on.** `TaskSteer.hand_on`'s transport
   (`intake.receive` here, else `ssh <mac> core receive`) is factored into
   one function both call. The receiving kernel binds it as any hand-on,
   opening the chat's session when none is open. The Inbound: message id
   `loops:<repo digest>:<digest of the facts handed>`, `sender_id`
   `valor`, `sender_name` `Valor`, `handed_on.verified` False, `by`
   `valor`, `chat` `memory on <Mac>`: never Tom, no operator rights.
   The `loops` notice and the operator fallback are removed.
3. **Facts are closed only by a task, a wait or done with evidence.**
   A hearer whose store holds the facts supersedes them itself
   (`delivered`, `decision`, or `moved` naming its task or wake). Any
   other hearer is told to cite each fact's name in what it makes: a task
   (`act start`, instruction quoting it), a named wake (its note naming it,
   who it is on and the date), or, done, a `delivered` fact in its own
   project citing it and the evidence. The holding Mac records each
   hand-off (`loops.handed` on the `memory` stream: fact names, Mac, chat,
   received id) and on each run asks the hearer's Mac over the same route
   (`python -m core people closed`, on stdin the names, locally when the
   Mac is this one) what cites each name; each found is superseded here by
   `moved` naming that task id or wake, or `delivered` with that evidence.
   A fact nothing cites stays live and is reported as handed, not closed.
4. A fact already handed is never handed again; a run hands only live
   facts never handed. Senders with no page: as today, placed specs only.

## Out of scope

Setting `product_room` in private specs; sharing the memory store; any
check, gate or refusal (none is added).

## Tests (`tests/test_facts.py`, with `test_handon.py`'s Mac fixtures)

- Served on another Mac: handed over the route; that Mac opens the chat's
  session; until it cites the fact, a rerun leaves it live and counted as
  handed, not closed; after that session starts a task citing it, a rerun
  supersedes it here naming that task id. Same with a wake, and a
  `delivered` fact with its evidence.
- Placed here, no open session: the chat's session is opened and steered;
  the facts stay live until it supersedes them as a task or wait.
- Shared repo: three specs, one set of facts, handed once.
- Partial close then rerun: closed facts and already-handed ones are not
  handed again; a new fact is handed alone.
- The handed message is recorded as Valor, unverified, never `tom`.
- No route: facts stay live, the reason is reported. `TaskSteer` hand-on
  tests pass on the shared transport.

## Rollout and counts

Merge; each Mac's update job; `people loops --hand` in the kernel job's
environment on each Mac; once the sessions have acted, run it again to
close. Per Mac, distinct facts before and after, closed as task, wait or
done, each traced to its task id, wake or evidence; any still live named.
Docs: `docs/memory.md` "No open loops".
