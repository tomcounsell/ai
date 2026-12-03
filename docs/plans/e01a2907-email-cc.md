# Copied on an email: Tom's rule, and the session can see it

Task e01a2907c928. Tom, #valor-product, 2026-12-03 04:33 UTC: when Valor
is only CC'd at the start of an email thread it generally does not reply;
only an obvious critical correction, or context a decision maker needs,
is a reason ("critical", not "nice to have").

## The case (from Valor's mailbox, 2026-12-03)

A client support thread on 30 Nov – 1 Dec: a teammate's email opened it
to the client with Valor in Cc. Valor replied to all twice, 30 Nov 15:56
UTC (a fix-is-live note) and 1 Dec 13:56 UTC, answering a question the
client had put to Tom, with Valor only in Cc; Tom answered the same
question himself an hour later. The 1 Dec send is the likely prompt. A
2 Dec thread where Valor was only in Cc got no reply (correct).

## What a session sees today

The bridge records `headers.to`, `headers.cc` and `headers.mailbox` (the
mailbox that received it) on `message.received`. But an email to an open
session reaches it through `intake._chat`, which writes
`message.steered`/`message.heard` with only its `keep` fields: no
`headers`, no `channel`. `session.py` renders those rows with
`intake.chat_line`, which prints no To or Cc anyway. converse.md and the
roles say nothing about To vs Cc. So the session cannot tell it was only
copied. That is a bug; it gets a fix.

## Build (one commit, no new check)

1. `core/intake.py`: `copied(p)`, true for an email whose receiving
   mailbox (`headers.mailbox`, else `settings.email_address`,
   case-insensitive) is in its Cc and not its To. `_chat` stores
   `copied: true` on the steered/heard payload, as it stores `addressed`.
   `chat_line` adds `; you are in Cc, not To` when the row says `copied`
   or, for a history row from `message.received`, `copied(row)` holds.
   Nothing is filtered or held; the line only says what the headers say.
2. `skills/sdlc/converse.md`, one paragraph with the email-thread
   guidance (after the `email.send` / reply-to-all paragraph),
   **Copied on an email** (Tom, 2026-12-03): on a thread you were only
   in Cc on from its first email, you generally do not reply; reply only
   with an obvious critical correction, or context a decision maker is
   missing and needs; nice-to-have information is no reason, and a
   question put to someone else is theirs. Otherwise silence is the
   answer, no acknowledgement. Someone naming you or asking you, or a
   later email with you in To, is ordinary. The one place the rule lives.
3. `docs/bridges/email.md`, one sentence under One session per thread:
   the line's Cc marker and where it comes from.

## Tests (documented behaviour)

Made-up addresses only.
- `copied`: Valor's address in Cc only, true; in To, or in To and Cc,
  false; in neither (Bcc), false; a project mailbox (`headers.mailbox`)
  in Cc only, true; Valor's own address in Cc while the receiving mailbox
  is in To, false; mixed case matches; a Slack message with headers, false.
- Through intake (the existing email thread-session test path, real
  ledger): an email to an open email session with Valor only in Cc; the
  steered row carries `copied`, and the line the session reads
  (`chat_line` of that row) has the marker; one with Valor in To does not.
- A new thread's session: `_chat_start`'s history line for a copied
  email shows the marker.
- converse.md carries the rule: dated, "critical", no acknowledgement, To
  later is ordinary.
Then the full suite.

## Out of scope

No filter, classifier or hold on CC'd mail; the bridge still receives and
the session still decides. Bcc and aliases are not marked. Roles and
persona are not edited (one place).

## Ship

Merge; roll out to the four Macs through each Mac's own update job (not
`core update` over ssh, which hits the wrong database), and confirm each
head. The change takes effect at a chat session's next prompt.

Stakes: wording and one prompt marker, fully reversible; a mistake means
Valor speaks or stays quiet on a copied email.
