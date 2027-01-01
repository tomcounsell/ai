# Invites and email threads take instruction only from listed people

Security review item 1 (`invite-attendee-match`, `email-thread-steer`),
task d88aebc6.

**Problem.**
- **Invites:** `match` (`routines/invites/runner.py`) picks a project from
  the organizer and every attendee, so a stranger's invite naming one client
  address is accepted and woken with that client's context.
- **Email:** `_bind` (`core/intake.py`) gives every email in a thread a task
  here sent to that project (`_thread_owner`), whoever sent it.

## Build

1. **Listed organizer.** After `match`, an event is accepted and woken only
   if its organizer is one of these:
   - Tom (`operator_email`);
   - an address at Yudame's own domain, which `_own` already treats as
     ours. This includes teammates; a forged one is item 5;
   - one of Valor's or the specs' `google` accounts;
   - listed by the matched spec, in `invites` or `email:`, as an exact
     address or an outside `@domain`.

   Any other event is left. `Ran` counts the ones left.
2. **Inviter present.**
   - **Recording the inviter.** `calendar.woke` also records the call code
     (`zoom.meeting(link)[1]`, else the `MEET_URL` code, as `tools/meet.py`
     computes it) and the inviter: the organizer's address and name. The
     name is the calendar `displayName`, else the person's page, else the
     address's local part.
   - **Handing it to the call.** `call.begin` reads the invites objective's
     `calendar.woke` whose `session` is the asking session and whose code is
     the call's code, and puts the inviter in the call marker.
   - **Calls with no inviter.** An event Valor or a spec's `google` account
     organized records none, nor does a call a chat asked for. Those calls
     run as today.
   - **In the call.** With an inviter recorded, `Call.run` joins and then
     waits, polling `page.state`, until a participant's name matches the
     inviter's: in full or on first and last word, ignoring case. Only then
     do these start: the link copy, `JOIN_LINE`, Live, the mixer and
     `watch`. So before the inviter arrives nothing is heard, said, posted
     or asked.
   - **No-show.** If the inviter hasn't come after `ALONE_S`, Valor leaves
     with "the person who invited Valor did not come".
   - **Inviter leaves.** Later, while the inviter is away, one
     `inviter_here` event holds three places: the post drain
     (`posts_lane`), the audio release (`_say`) and the worker's question
     lane (`work`). Nothing goes out and no worker ask or effect runs. After
     `EMPTY_S` away, Valor leaves with "the person who invited Valor left",
     and the held posts and asks are dropped.
   - **My reading of "always present":** Valor works in the call only while
     the inviter is in it, with the same grace period for a drop as the one
     used today.
3. **Thread sender listed.** An email in a thread `_thread_owner` gives to
   project X steers X's session, or its thread session, only when the
   sender, matched by exact address or `_domain(sender)`, is in one of
   these:
   - **Tom's addresses:** `operator_email` plus the `valor` spec's
     `email:` entries.
   - **The thread's recipients:** the `to` and `cc` of Valor's own
     `email.send` in that thread. These come from the `effect.intent`
     payload whose `effect.outcome` has a `sent` entry with the thread's
     root. So someone Valor wrote to in the thread may answer. They must
     still be on some list, since `takes_email` receives nothing else.
   - **X's entries:** `_email_entries([X])`. For a thread owned by
     `valor`, from Tom's own chats, this adds nothing beyond Tom's
     addresses.

   Any other sender's email is not X's, and `_bind` goes on to its
   existing fall-through: the mailbox's project, else
   `owns()`/`_project_for`.
   - A sender listed for project A reaches A's email session as a new
     thread there, which is the default Tom was shown.
   - A sender listed nowhere is bound `none`.
4. **Docs:** the runner docstring, `core/intake.py`'s email paragraph and
   bind table, `docs/routines.md`, `docs/bridges/email.md`,
   `projects/README.md`, and `core/call.py`'s leave reasons.

## Grant

Tom, 2027-01-01 09:05 UTC, #valor-dev thread 1798735437.000429, answering
the post explaining the two ways in:

> So I think the obvious fix is that the from address for both calendar invites and email reply threads needs to match the whitelist of users the Valor is allowed to work with and take instruction from. For meetings it's important that the person who invited you also shows up to that meeting and is always present

This grants three guards. Each goes in `core/guards.py`, seeded once by
`db.migrate`, with a permanent term because it protects clients, and serves
mission item 1:

- `invite.listed_organizer`
- `invite.inviter_present`
- `email.thread_listed`

**Incident:** the 2026-12-31 security review reproduced both ways in. No
real use was found.

## Out of scope

- **Forged addresses.** A forged organizer or From is item 5, the DMARC
  check.
- **Display names.** The inviter is matched by display name, which anyone
  in the call can set. It holds only because the organizer must already be
  listed.
- **Items 2 to 4,** new lists, and spec edits beyond those the replays show
  are missing.

## Tests (made-up names)

- **Organizer:** each case below, plus the count of invites left.
  - Stranger organizer with a client attendee: left.
  - Tom: handled.
  - Client domain: handled.
  - Exact teammate in `invites`: handled.
  - Teammate at our domain named in no spec: handled.
  - Organizer listed for A when the invite matches B: left.
  - Valor-organized: handled.
  - `email:`-listed organizer: handled.
  - Stranger organizer with no match: left.
- **Inviter hand-off:**
  - `begin` finds the inviter for a Zoom invite whose join URL differs
    from the calendar's (passcode, spelling), by code.
  - Another code gets none.
  - A Valor-organized event gets none.
  - The name fallback chain.
- **`Call.run` with a fake page:**
  - Inviter never comes: no post, audio, Live session or worker ask, then
    leaves after `ALONE_S`.
  - Inviter comes late: everything starts then.
  - Inviter leaves: a worker request made meanwhile produces no effect and
    no post, then leaves after `EMPTY_S`.
  - Drop and rejoin within `EMPTY_S`: stays.
  - No inviter recorded: today's rules.
- **Email:**
  - Listed-for-X sender in X's thread: steers.
  - Tom: steers.
  - Sender listed for A in X's thread: no `message.steered` on X; bound to
    A's email session on the path `_bind` takes.
  - Unlisted sender: `none`.
  - `valor`-owned thread:
    - Answered by a recipient of Valor's send there: steers.
    - Answered by a sender another project lists who was not a
      recipient: not steered; goes to that project.
  - A thread-owning project with no `google` account, where a sender
    listed only for project A writes in X's thread: not steered on X.
  - The same cases after the sending session has ended.
- **Suites:** the full suite, `test_bloat`, ruff.

## Rollout

Before review, two read-only replays, with their results in the delivery:

- **Invites:** the organizer rule and the derived inviter names over the
  next 14 days of every Valor calendar.
- **Email:** the thread rule over the last 7 days of thread emails. The
  ledger query goes to the chat session via `.valor/question.md`.

A missing entry the replays show is added to the private specs. Any other
loss is named in the delivery. After the merge, `update` runs on the four
Macs.
