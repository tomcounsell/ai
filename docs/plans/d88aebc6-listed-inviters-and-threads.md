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

   An event on a shared calendar has that calendar as its organizer
   (`@group.calendar.google.com`), so its `creator` stands in as the
   organizer; the replay found a client's weekly call made this way. Any
   other event is left, and `Ran` counts the ones left.
2. **Inviter present.**
   - **Recording the inviter.** `calendar.woke` also records the call code
     (`tools.meet.code_of`, the code `meet.join` derives) and the inviter:
     the organizer's address and name (calendar `displayName`, else the
     address's words, `ana.reyes@` giving "Ana Reyes").
   - **Handing it to the call.** `call.begin` puts in the call marker the
     inviter of the latest `calendar.woke` whose `session` is the asking
     session and whose code is the call's.
   - **Calls with no inviter.** An event Valor or a spec's `google` account
     organized records none, nor does a call a chat asked for. Those calls
     run as today.
   - **In the call.** A participant is the inviter when their display name
     matches in full, on first and last word, or on first word when the
     inviter's name is one word, ignoring case (`is_inviter`). `watch` sets
     `inviter_here` while one is present. While it is clear:
     - `hear` and `chat` drop what comes in, so Live hears nothing;
     - the post drain (`posts_lane`) holds every post, including the join
       line;
     - `_say` refuses audio;
     - the worker lane (`work`) holds its asks.

     What is held when Valor leaves without the inviter is dropped.
   - **No-show.** If the inviter never comes within `ALONE_S`, Valor leaves
     with "the person who invited Valor did not come".
   - **Inviter leaves.** After `EMPTY_S` away, Valor leaves with "the person
     who invited Valor left".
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

   Any other sender's email is bound `none`, and is recorded but not
   acted on. It does not fall through to the sender's own project. The
   thread's chat id is X's, and `open_session` finds a chat's session by
   that id alone. A session opened under another project for X's thread
   would later take X's own people's replies, or an existing X thread
   session would be steered again.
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
  - Sender listed for A in X's thread: `none`, with no `message.steered`
    on X, before or after X's session ends.
  - Unlisted sender: `none`.
  - `valor`-owned thread:
    - Answered by a recipient of Valor's send there: steers.
    - Answered by a sender another project lists who was not a
      recipient: `none`.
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
