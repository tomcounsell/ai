# Email: listed senders only, and every project's email is ops

Tom, 2026-12-04, #valor-dev, message 1796397849.410209: "Email for whitelisted
addresses per project are all ops. Never read email from non-whitelist senders."

## Before

`bridges/email/imap.poll` searched `UNSEEN SINCE`, peeked every match's
`From`/`Message-ID`/`References`, and kept what `intake.takes_email` accepted.
Two paths took anyone's mail: a thread whose root carries this Mac's tag, and
mail to a project's own Google mailbox (since 2026-11-24, but Google's notices).
Three private specs set `chat_roles.email = "teammate"`.

The invites routine reads calendar events, not mail. It is unchanged: it acts
only on events whose people a spec's `invites` lists.

## Change

1. **The server picks the mail.** `imap.search(conn, since, senders)` sends
   `UNSEEN SINCE d` with `OR FROM "<entry>" ...`, each term quoted, and no `OR`
   for one entry. With no entries it sends no search. The senders come from
   `intake.listed_senders(mailbox)`: Tom's (`operator_email`, plus the `valor`
   spec's `email:` entries, so every Mac knows them) and every spec's `email:`
   entries; for a project's own mailbox, that project's entries only. An
   unlisted sender's mail is never fetched, not even its headers, so it stays
   unread in the mailbox. `takes_email` still checks the exact address or
   domain of what the search returned.
2. **`takes_email` takes listed senders only, on every path.** Tagged threads
   go to their Mac, and a project mailbox to its project. `GOOGLE_NOTICES`
   goes. `_bind` is unchanged.
3. **Specs** (private folder, backed up first to
   `projects-backup-2026-12-04-email`):
   - Drop the three `chat_roles.email = "teammate"` entries; the default is ops.
     Drop "as a teammate" from their `rooms.email`.
   - List the people the rule would otherwise drop: Tom's address in `valor`, a
     teammate each project copies on every send (`email_cc`), and the own
     domain of the project that has its own mailbox.
4. **Docs:** `docs/bridges/email.md` (Listed senders), `projects/README.md`,
   `ONTOLOGIES.md`, `skills/sdlc/roles/teammate.md`, `docs/routines.md`.

## Grant

Tom's written rule above is the grant for this instance. Ledgered as
`core/guards.py` `mail.listed_senders`:

- **Mission item:** 6.
- **Expires:** 2027-03-04.
- **Incident:** from 2026-11-26 to 2026-12-02, a project's own mailbox
  recorded six emails from a vendor's update list that no spec lists. Each was
  a steer on that project's email session (a Mac's ledger).

## Tests (made-up names)

- A listed sender's mail reaches its project as ops.
- An unlisted sender's mail gets no `FETCH` and no `\Seen`, writes no row, and
  saves no attachment, even in this Mac's own thread.
- A look-alike that the search returns has its headers read, but its body is
  never fetched.
- The exact `SEARCH` command for one entry, several entries, and none.
- A tagged thread from a sender another Mac lists (Tom on Mac B).
- A project mailbox refuses another project's senders, Google's notices, and
  Valor's own addresses.

## Rollout and report

Merge. Check that each Mac sees the specs, then run each Mac's own update job.
Then confirm on each Mac:

- the email bridge restarted on the new code;
- the search returns listed senders' mail, with Gmail matching `@domain` terms
  (checked before the merge: `FROM "@<client domain>"` returned 36 on the
  Mac running that client);
- every project's email role is ops.

The report names what the rule stops: outside senders to a project's own
mailbox, and replies from anyone unlisted to mail Valor sent. Reading the inbox
through `gws` in a turn is out of scope.
