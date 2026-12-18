# Each Mac reviews its open work nightly; Tom's Desk holds every wait on Tom

Task f5683c8d. Tom, via the operator at the Cowboy, 2026-12-18: "all open
questions need to be synced with Tom's Desk google sheet"; "a daily routine
that reviews the active threads (each machine reviews its own) and decides
whether it should stay open or not, and if staying open, that it's properly
noted on the Tom's Desk sheet (at least for things waiting for Tom). Other
people by default usually get reminded by Valor in DMs"; "Valor closes
because he has the context needed to decide"; "at night". A wait on a person
never stops other work, and a question's stated default is acted on once its
deadline passes (c0261b6b held 22 h: "the default is to keep holding").
Rule 2, mission item 6. Nothing here blocks, refuses or approves: no
governance is added, and two mechanisms are removed.

**Premise, checked 2026-12-18 (Cowboy, `valor-record waits`, the code).**
- *Observed:* the asks the Desk had to hide come from chat sessions that
  ended. #valor-dev's session bcfdda8e1251 ended 2026-11-20 (kernel, usage
  limit) holding four post wakes on Tom from 3-14 Nov. `serve` settles a
  terminal task and never steps it, so they will never fire. `record.waits`
  drops only *stopped* sessions, so it still lists them. That is why
  `todo.asks` cuts post waits at `board.STALE_DAYS`: the cut also hides live
  asks a session stopped re-setting.
- In a live session, a due wake is given to the next turn and spent there
  (`session.owed`, `woke`). A settled wake not yet due cannot be cleared:
  `wake.md` has no clear (the draft's "cleared by setting none" is not in the
  code).
- `notices.hears` sends a report to a task's nearest chat-session ancestor,
  even when that session has ended, so nobody reads it.
- The draft puts `review` in `ACTED`. That sets `child_id`, and `ACTED` has
  nothing to do with quiet (`RESULTS` does).

## What is built

1. **`routines/review`** (02:00 Mac time, every Mac, `ceiling = "read"`,
   starts no turn). Its runner reads this Mac's record for every spec,
   wherever it is placed (`Spec.all()`, since this Mac's ledger also holds
   tasks of projects placed elsewhere, like b0f888c6): open tasks from
   `tasks.open_ids`, and each spec's post wakes from `record.waits` over
   `record.reach`, which already lists the wakes of every session not
   stopped, ended ones included (`open_ids` returns no ended session). First it finds each report's
   hearer, opening a chat's session where one is needed, outside any
   transaction (as `shipped` does). Then it writes every `review` report in
   one transaction (`notices.request` with `session=`, about key
   `review:<Bangkok date>`), so each session takes one turn:
   - **each open task that is not a chat session, call or routine run**, when
     it waits on a question or its last row is a day old. The task is the
     reporter, so its `child_id` gives the hearer reach to answer, steer or
     stop it. The text gives the request, the state, the started and last-row
     times, the open question with its wall-clock and Tom-working hours
     waited, and the project's Mac when that is not this one;
   - **each live chat session with pending post wakes, or whose project is
     placed on another Mac** (b0f888c6, opened on the Cowboy only because a
     report landed there), from itself (no `child_id`): each post, its link,
     when it was set and is due, and its note, and the project's Mac. A
     session on another Mac's project ends itself (`stop.md`) unless it is
     still talking. A live session with no wakes on a project of this Mac
     is the chat's current session, which the next message wakes anyway: it
     is left out on purpose. Before it ends, it drops its settled wakes; any
     still open are handed on by the next review (below);
   - **each ended chat session holding pending post wakes**, once per
     session ever (about key `wakes:<session>`): for a project placed here,
     to its chat's live session (opened when it has none), which sets again
     the wakes still open; for a project placed on another Mac, to the
     operator session here.
   **A chat whose project is placed on another Mac is never opened here**,
   on any path. Its reports go to the operator session, which closes what
   is settled, and keeps a wait on Tom as its own wake (the operator chat is
   placed here, so the wait reaches the Desk). Or it hands the asking message
   to that project's chat (`act steer --in --from`), whose Mac asks again.
   `review` joins `ACTED`. In `request`, `child_id` is never the hearer
   itself.
2. **`notices.hears`**: a terminal chat session, whether it is the reporter
   or the nearest ancestor, resolves to its chat's live session.
   `hears` only looks it up (`intake.chat_session`); it never opens one,
   because `record.waits` calls it on a read path (`valor-record waits`, the
   Desk sync). `request`, and the review runner before its transaction, open
   it (`intake.session_for`) when the lookup finds none, but only for a
   project placed here; for one placed elsewhere the hearer is the operator
   session. `ended` keeps its
   rule that it is heard only when a message is unanswered.
3. **`record.waits`** lists no wake of a terminal session once its
   `wakes:<id>` report exists. Before that, the wake stays listed, so it
   stays on the Desk until it is handed on.
4. **Desk** (`core/desk.py` after 6aaf3f4b lands, `core/todo.py` before):
   `asks` drops the `board.STALE_DAYS` cut. A row stays while its wake is
   pending in a live session.
5. **Closing a wait**: a `wake.md` section `drop post: <id>` (or
   `drop name: <word>`) removes that pending wake (`session._one_wake`,
   `wakes`).
6. **The 7-day stale flow goes** (one mechanism per concern): the `stale:`
   report in `notices.owe` (`STALE`), the stale branches and the docstring
   in `board.py` `text`/`snapshot`, and the converse sentences on `stale`.
   The board session keeps its `covers` stop.
7. **`skills/sdlc/converse.md`**, one paragraph on a `review` report. For
   each item, decide and act, posting nothing at night unless an item needs
   it now, with one line per item in the turn's note:
   - **settled, moot or superseded**: `act stop` it, or `drop` its wake;
   - **another Mac's project**: hand on to that project's chat
     (`act steer --in <chat> --from <record>`, where the record is the
     message that asked for the task, read with `valor-record messages`),
     with `--text` holding the open question, its stated default and its
     deadline. Then stop the task here. The receiving session, on the
     project's Mac, asks Tom again there and sets a wake naming him, so the
     ask reaches the Desk from that Mac (`asks` covers only `Spec.here()`);
   - **waiting on Tom**: its wake note is his Desk row (first line,
     `Recommend:`, and what Valor does if he leaves it, by when), re-set a
     day on;
   - **waiting on someone else**: a wake to remind them in their DM in their
     daytime;
   - **a question past its deadline** (stated, else one working day of the
     person it waits on: Tom's 9 working hours, anyone else 24 h): answer it
     with its stated defaults (`act answer --by valor --via "nightly
     review"`) and say so where it was asked. A one-way door keeps waiting,
     on the Desk;
   - **working**: nothing.
   A default is an action. "Keep waiting" is never one, and a task blocked
   on a question goes on with the rest of its work.

**Out of scope**, named in the delivery: the draft's item 5, a `TaskStart`
for a project placed on another Mac (its own bug-fix commit, as a separate
task); changes to the Desk tabs (6aaf3f4b's work); any new check.

**Order.** Build on whatever main holds when the build starts: `core/todo.py`
now, `core/desk.py` once 6aaf3f4b lands (then rebase). Rollout's Done waits
on 6aaf3f4b being live, since only it names the tab "At Tom's laptop".

**Lag accepted.** A default is acted on at the first nightly review after
its deadline, up to about a day late (a question to Tom at 03:00 Bangkok,
due after 9 working hours, is answered the next night at 02:00). The
delivery says so.

**For Tom, in the delivery.** The 7-day "still worth doing?" follow-up was
his own ask (2026-11-06). It is removed because the nightly review replaces
it (rule 4), and the delivery names that removal for him (rule 2).

## Tests

- **Runner:**
  - a waiting task gets one report on its hearer, with `child_id`, not
    quiet;
  - a task with a row an hour old gets none, and a routine run and a call
    get none;
  - a chat session with a post wake gets one report from itself, with no
    `child_id`; a named wake and a no-post wake are not listed;
  - a second run on the same date writes nothing new, and the next date
    writes again;
  - a project placed on another Mac is named;
  - a live session of a project placed on another Mac gets a report, even
    with no wakes;
  - the sessions it needs are opened before the transaction, and all the
    reports go in one transaction.
- **Another Mac's project:** an ended session of a project placed
  elsewhere, holding post wakes, opens no session here: its `wakes:` report
  is on the operator session. The same holds for `request` on a task under
  such a session.
- **Deadlines in the text:** the report for a question to Tom gives its
  wall-clock hours, its Tom-working hours and its deadline (9 working
  hours, or the stated one); for anyone else, its hours and the 24 h
  deadline. Both say a one-way door keeps waiting past it.
- **Ended session:** its wake is listed by `waits` before the review and not
  after. Its `wakes:` report goes to the chat's live session, or to one
  opened, once ever.
- **`hears`:**
  - a task under an ended session gets the chat's live session;
  - `record.waits` and `todo.asks` open no session when a question's hearer
    has ended and the chat has none; `request` does open one;
  - `ended` still needs an unanswered message.
- **`drop`:** `drop post:` and `drop name:` each remove only that wake; a
  malformed `drop` is refused like any bad line.
- **Desk:** a post wait set 8 days ago in a live session is still a row.
- **Stale flow gone:**
  - `owe` on an old question makes only `question:`;
  - the board text has no stale line (the existing stale tests are rewritten,
    not extended).
- **Converse:** `test_kernel` asserts that the converse text names the
  review paragraph and `drop`.

## Rollout and done

Merge, `/update` on the four Macs (which installs the routine's launchd job),
then at once run `python -m core routine review` by hand on each Mac. The
cut's removal shows the old orphaned rows on the Desk from the first watch
sync. The hand-run removes the ended sessions' wakes at once, and each live
session drops its settled wakes on the turn its report wakes, within
minutes. Tom is asked to open the Desk only after those turns have run and
the Desk has been read back. The delivery says a Desk opened in that window
may show old rows. Done when a nightly run on each Mac has closed or kept every
item, and Tom has opened Tom's Desk and found every wait on him there,
recorded with the date (rule 5).

Stakes: the review lets sessions stop tasks and answer Tom's questions with
their defaults at night, so a wrong stop loses a task's work and a wrong
default builds what Tom did not choose. A misrouted report leaves an ask
unseen. The code is undone with a revert; a stop or an answer already made
is not. The tests cover the runner and routing only, not what the converse
paragraph makes a session do, so the review stage reads that paragraph
closely: when to stop, when a default applies, and that a one-way door keeps
waiting.
