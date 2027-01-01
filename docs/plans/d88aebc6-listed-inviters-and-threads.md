# Invites and email threads take instruction only from listed people

Security review finding item 1 (`invite-attendee-match`, `email-thread-steer`),
task d88aebc6.

**Problem.**
- **Invites:** `match` (`routines/invites/runner.py`) picks a call's project
  from the organizer and every attendee. A stranger's invite that lists one
  client address is accepted, and that client's call chat is woken with its
  context to prep and join.
- **Email:** `_bind` (`core/intake.py`) gives any email in a thread a task
  here sent to that project (`_thread_owner`), whoever sent it. A sender
  listed for project A who replies in project B's thread steers B's session.

**Build.**
1. **Invites: the organizer must be listed for the project.** After `match`
   picks a project, the event is handled only if its organizer is Tom
   (`operator_email`), one of Valor's own accounts, or listed by that
   project's spec: an `invites` entry or an `email:` entry, as the exact
   address or, for an address outside our own domain, its `@domain`. Any
   other event is neither accepted nor woken. `Ran`'s summary counts those
   left. Matching itself is unchanged.
2. **Invites: the inviter must be in the call.** `calendar.woke` records
   the link and the inviter: the organizer's address and calendar
   `displayName`, else the name on the person's page for
   `email:<address>`. `call.begin` copies the inviter from the session's
   latest `calendar.woke` for the same link into the call marker, so this
   doesn't depend on the woken turn passing it. In `Call.watch`, a person
   whose display name matches the inviter's (case-insensitive, full name,
   or first and last word) is the inviter. **My reading of "always
   present":** Valor is in the call only while the inviter is.
   - It says and posts nothing until the inviter is seen: `_speak` and
     `_say_in_chat` send nothing while the inviter is away.
   - It leaves with "the person who invited Valor did not come" after
     `ALONE_S` if the inviter never appears.
   - It leaves with "the person who invited Valor left" after `EMPTY_S` of
     the inviter being gone. That grace period is the one already used for
     a dropped connection.
   - A call with no inviter recorded (one a chat asked for) behaves as
     today.
3. **Email: a thread takes instruction only from its project's list.** In
   `_bind`, an email in a thread `_thread_owner` gives to project X steers
   X's session, or its thread session, only when the sender is Tom or
   listed by X: the same per-project list `listed_senders` already builds
   for a project's own mailbox, reused rather than written again. Anyone
   else's email is recorded and bound `none`, as an unowned sender's is
   today. Mail to a project's own mailbox and the sender-owner path are
   unchanged.
4. **Docs:** the runner docstring, `core/intake.py`'s email-thread
   paragraph and bind table, `docs/routines.md` (invites),
   `docs/bridges/email.md`, `projects/README.md` (`invites`, `email:`), and
   `core/call.py`'s leave reasons.

## Grant

Tom, 2027-01-01 09:05 UTC, in #valor-dev (thread 1798735437.000429),
answering the post that explained the two ways in:

> So I think the obvious fix is that the from address for both calendar invites and email reply threads needs to match the whitelist of users the Valor is allowed to work with and take instruction from. For meetings it's important that the person who invited you also shows up to that meeting and is always present

This is the grant for all three refusals, each ledgered in `core/guards.py`
and seeded once by `db.migrate`:

| Guard | Term | Mission item | Incident |
|---|---|---|---|
| `invite.listed_organizer` | permanent (protects clients) | 1 | the 2026-12-31 security review reproduced a stranger's invite naming one client address being accepted and woken with that client's context |
| `invite.inviter_present` | permanent (protects clients) | 1 | same review; Tom's requirement that the inviter attends |
| `email.thread_listed` | permanent (protects clients) | 1 | the same review reproduced a sender listed for one project steering another project's session by replying in its thread |

No real use of either way in was found. The review's reproduction is the
case, and Tom granted on it.

## Out of scope

- A forged From or organizer. Item 5, the DMARC/DKIM check, is its own task.
- Review items 2 to 4 wait for Tom.
- No new lists. Teammates not named in any spec are not added: an invite a
  teammate organizes who is listed nowhere is now left unanswered, and
  naming them in the spec is the fix for that.
- No spec edits.

## Tests (made-up names)

- **Invites:**
  - A stranger organizing an invite with one client attendee: not accepted,
    not woken, and counted.
  - Tom organizing with a client attendee: accepted and woken, as today.
  - A client-domain organizer: handled.
  - A teammate named exactly in the spec's `invites`: handled.
  - A teammate at our domain named in no spec: left.
  - A sender listed for project A organizing a call that matches project B:
    left.
  - Valor's own event with another person: handled.
  - Organizer listed only by the spec's `email:` entry: handled.
  - No match, so `valor`, with a stranger organizing: left.
- **Inviter recorded:** `calendar.woke` carries the inviter, and `begin`
  copies it into the marker for that link only, not for another link the
  same session joins.
- **`Call.watch` with a fake page:**
  - The inviter never comes: leaves after `ALONE_S`, silent throughout.
  - The inviter arrives late: speech starts then.
  - The inviter leaves while others stay: leaves after `EMPTY_S`.
  - The inviter drops and comes back within `EMPTY_S`: stays.
  - The name matches by first and last word, case-insensitively.
  - No inviter recorded: today's rules.
- **Email:**
  - A sender listed for the thread's project steers, as today.
  - A sender listed only for another project: bound `none`, with no
    `message.steered` row on either project's session.
  - Tom in any project's thread steers.
  - The same cases on a thread whose sending session has ended.
  - Project-mailbox mail is unchanged.
- The full suite, `tests/test_bloat.py`, and ruff.

## Rollout

Merged by the kernel. Then `update` on the four Macs. Then a read-only
replay of the next week's real invites through the new rule, to confirm
none of Tom's or the listed teammates' calls are now left.
