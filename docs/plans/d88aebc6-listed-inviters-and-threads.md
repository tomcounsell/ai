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
   the link and the inviter, and `call.begin` copies the inviter from the
   session's latest `calendar.woke` for the same link into the call marker.
   - **Who the inviter is.** The organizer. No inviter is recorded, so
     today's rules apply, when the organizer is Valor (`self`), one of
     Valor's accounts, or a spec's `google` account: Valor made the event
     itself. A call a chat asked for has no inviter either.
   - **Their name.** The organizer's calendar `displayName`, else the name
     on the person's page for `email:<address>`, else the address's local
     part split on `.`, `_` and `-` (`ana.reyes@` gives "ana reyes").
   - **Matching a participant.** In `Call.watch`, a participant is the
     inviter when the display name matches case-insensitively in full, or
     on first and last word, or, when the derived name is a single word, on
     first word. The pre-merge replay (Rollout) prints the derived name for
     every real invite, so a name that cannot match shows before merge.
   - **My reading of "always present":** Valor is heard and read in the
     call only while the inviter is in it.
     - Two places wait on an `inviter_here` event while the inviter is
       away: the post drain (`posts_lane`), which every chat post and
       thread copy goes through (join line, written answers, read-backs,
       steered lines, failure lines), and the audio release (`_say`).
     - Anything queued when the call leaves with the inviter absent is
       dropped, not sent.
     - If the inviter never appears, Valor leaves after `ALONE_S` with "the
       person who invited Valor did not come".
     - If the inviter is gone for `EMPTY_S`, Valor leaves with "the person
       who invited Valor left". The same grace period covers a drop and
       rejoin.
3. **Email: a thread takes instruction only from the listed.** In `_bind`,
   the sender of an email in a thread `_thread_owner` gives to project X
   must be listed before it steers X's session or its thread session.
   - **Project threads:** Tom, or a sender X lists. This is the
     per-project list `listed_senders` already builds for a project's own
     mailbox, reused.
   - **Threads owned by `valor`** (Tom's own sessions, where Tom has Valor
     write to anyone): any listed sender, the whole `listed_senders()`
     list. So a client's reply to mail sent from Tom's session still
     reaches it. This stays within Tom's "the whitelist of users Valor is
     allowed to work with".
   - **Anyone else** is recorded and bound `none`, as an unowned sender's
     email is today.
   - **Unchanged:** mail to a project's own mailbox, and the sender-owner
     path.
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
- **Who the inviter is:** none recorded for an event Valor, one of its
  accounts or a spec's `google` account organizes. The name comes from
  `displayName`, else the person's page, else the address's local part.
- **`Call.watch` with a fake page:**
  - The inviter never comes: leaves after `ALONE_S`. No join line, written
    answer, read-back or audio is sent while waiting, and the queue is
    dropped on leaving.
  - The inviter arrives late: held posts and speech go then.
  - The inviter leaves while others stay: leaves after `EMPTY_S`, with
    nothing posted meanwhile.
  - The inviter drops and comes back within `EMPTY_S`: stays.
  - Matching in full, on first and last word, and on a one-word derived
    name.
  - No inviter recorded: today's rules.
- **Email:**
  - A sender listed for the thread's project steers, as today.
  - A sender listed only for another project: bound `none`, with no
    `message.steered` row on either project's session.
  - A `valor`-owned thread answered by a sender another project lists:
    steers. Answered by an unlisted sender: `none`.
  - Tom in any project's thread steers.
  - The same cases on a thread whose sending session has ended.
  - Project-mailbox mail is unchanged.
- The full suite, `tests/test_bloat.py`, and ruff.

## Rollout

Before the candidate goes to review, the build runs two read-only replays
and puts their results in the delivery.

1. **Invites.** The new organizer rule and inviter name over the next 14
   days of every Valor calendar (gws `events list`, no writes), as a table
   of event, organizer, project, handled or left, and derived name.
2. **Email.** The thread rule over the last 7 days of recorded thread
   emails, as steered or `none` for each.
   - The turn cannot reach the kernel's ledger, so the build hands this
     query to the chat session through `.valor/question.md`.

Each real call or email the rule would leave is fixed in the private spec
lists when it is a missing entry. Otherwise it is named in the delivery as
a loss. After the kernel merges, `update` runs on the four Macs.
