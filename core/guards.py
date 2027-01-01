"""Guards: every checkpoint that holds or redirects work, ledgered with the
incident it prevents, the mission item it serves, and its term.

The four granted with the pipeline on 2026-10-01, and the web guard granted on
2026-10-16 (docs/plans/orchestration.md), the update room granted on
2026-10-20 (docs/plans/update.md), the session-only send granted on
2026-11-01 (docs/plans/one-voice.md), and the read-only mail sign-in
granted the same day (docs/plans/one-voice-mail.md), and the listed-senders
mail rule granted on 2026-12-04 (docs/plans/201adcb7-email-listed-senders.md), and the
verbatim answer and its reach granted on 2026-12-30
(docs/plans/d985751b-verbatim-answers.md), and the send check granted on
2026-12-30 (docs/plans/e54b8f2a-send-check.md), and the listed organizer, the
inviter present and the listed thread sender granted on 2027-01-01
(docs/plans/d88aebc6-listed-inviters-and-threads.md), are seeded by `db.migrate` on the
`guards` stream, once each. A granted change to one (the web agent's model,
2026-12-28) is its own `guard.amended` row, once per guard and date.

Each guard has a term by what is at stake and no expiry (the governance
paragraph; Tom, 2026-12-30, messages 1798628019.735069 and 1798628105.642979,
and 11:20 message 1798629613.801209, and his correction of 2026-12-31,
message 1798691661.477149; docs/plans/c7053358-model-change-review.md):
`permanent` when it protects clients or outsiders, `trial` otherwise, the
term Valor gives each one here by that rule (Tom set the two answer guards'
himself). A trial lasts until the next model-change review. Each guard's
term is its own `guard.amended` row, by Valor, dated by its `term_at`
(`TERMS_AT` unless the entry carries one, as a guard the review makes
permanent does), once per guard, date and term. The expiry routine (`core/routines.py`) puts one review to
the `valor` session when the main model (`settings.SEATS["frontier"]`) is
not in `REVIEWED_MODELS`.
"""

from datetime import date
from typing import Any

from core import machine

STREAM = "guards"
GRANTED = date(2026, 10, 1)
# The main models whose model-change review is done; the review's task adds the new one.
REVIEWED_MODELS = ("claude-opus-5-5",)
NOTE = (
    "Every stage is a checkpoint. The plan sets the loops (0, 1, or 2 critique rounds and 0 or 1 "
    "review round, from the stakes). Test, review, and docs run in parallel on every candidate. "
    "(Tom's pipeline decision of 2026-10-01, docs/sdlc-state-machine.md, The pipeline Tom set.)"
)

PERMANENT, TRIAL = "permanent", "trial"
TERMS_AT = "2026-12-31"
TERMS_VIA = "docs/plans/c7053358-model-change-review.md, Grant"
TERMS_NOTE = (
    "Valor's term by the governance paragraph's rule (permanent when it protects clients or outsiders, a "
    "trial otherwise). Tom, 2026-12-30, thread 1798041512.183639, message 1798629613.801209: \"don't make "
    "new ones permanent by default unless the it's high stakes\"; his correction of 2026-12-31, message "
    "1798691661.477149: \"I didn't say that every check today is permanent. what I did say is that while "
    "quickly browsing the list in the sheet I didn't see any that were obviously wrong or need to be "
    'expired."'
)

# An answer is what the person read and gave, verbatim, and covers only that (Tom, 2026-12-30).
INCIDENT_ANSWER = (
    "2026-12-29: Tom tapped Approve on a Desk card whose recommendation granted two read permissions; it was "
    'recorded as "Approved: <the recommendation>" and a session started task c1e44ed9e87d to build what the '
    "card never named, which merged and went live"
)
NOTE_ANSWER = (
    'Tom, Slack DM thread 1798619625.579599, 2026-12-30 08:47 UTC: "What is sent back as an answer is Instead, '
    "the exact words in and out of the human that decided at the time. And only what a human read and said "
    "can be entered in the decision log. So, when a situation happens like this, the gap is identified and it "
    'does not count as an approval"'
)

# Outsiders pulling Valor into a client's work by naming addresses (Tom, 2027-01-01).
SOURCE_LISTED = "docs/plans/d88aebc6-listed-inviters-and-threads.md, Grant"
NOTE_LISTED = (
    "Tom, #valor-dev thread 1798735437.000429, 2027-01-01 09:05 UTC: \"So I think the obvious fix is that the "
    "from address for both calendar invites and email reply threads needs to match the whitelist of users the "
    "Valor is allowed to work with and take instruction from. For meetings it's important that the person who "
    'invited you also shows up to that meeting and is always present"'
)
INCIDENT_INVITE = (
    "2026-12-31: the security review reproduced a stranger's calendar invite naming one client attendee being "
    "accepted, and that client's call chat woken with its context to prep and join"
)

SEEDED: tuple[dict[str, Any], ...] = (
    {
        "guard_id": machine.GUARD_JUDGE,
        "term": TRIAL,
        "name": "the request judge: a request judged thin goes to clarify",
        "incident": (
            "fabrikam #894 (task 32f800bce8a2: two feedback rounds for three decisions one message "
            "would have settled); library project #191 bare (fidelity 1, 3 of 11 hidden tests); #188 bare "
            "(built a feature Tom did not want)"
        ),
        "mission_items": [3, 6],
        "source": "docs/sdlc-state-machine.md, judge, Guard record; docs/judgement-layer.md, The guard entry",
    },
    {
        "guard_id": machine.GUARD_BREADTH,
        "term": TRIAL,
        "name": "the test-breadth check: a green suite with untested behaviors is gaps",
        "incident": (
            "every replay wrote fewer tests than its reference: #872 missed the archived-team guards, "
            "#191 the list key name and hash exclusion, the demonstration 10 tests against the "
            "reference's 35; on library project #633 the clarify arm broke a bound in an existing test and was "
            "accepted"
        ),
        "mission_items": [1],
        "source": "docs/sdlc-state-machine.md, checks.test, Why and Guard record for breadth",
    },
    {
        "guard_id": machine.GUARD_CRITIQUE,
        "term": TRIAL,
        "name": "the critique loop: a revise sends the plan back to plan",
        "incident": (
            "library project #633: the clarify arm built on a wrong premise nothing read before code existed, "
            "and correctness fell from 5 to 2"
        ),
        "mission_items": [1],
        "source": "docs/sdlc-state-machine.md, critique, Why",
    },
    {
        "guard_id": machine.GUARD_REVIEW,
        "term": TRIAL,
        "name": (
            "the review checkpoint: a join sends work to patch on review changes, a red test, or "
            "docs changes, within the plan's rounds; the round count is Tom's 2026-10-01 pipeline decision"
        ),
        "incident": (
            "library project #633: the stale-cache bug was moved, not removed, and a lenient Sonnet stand-in "
            "accepted it (rebuild-baseline.md, Review rounds). Review sends work back at most once"
        ),
        "mission_items": [1],
        "source": "docs/sdlc-state-machine.md, checks.review, Why; rebuild-baseline.md, Review rounds",
    },
    {
        "guard_id": machine.GUARD_RESTATED,
        "term": TRIAL,
        "name": "the builder's restatement: a raising restatement adds the review round",
        "incident": (
            'd0ec204a0, subject ending "(Tom, team chat 2026-10-29; prompt only)", plan 15141b3ae '
            '"(prompt only)", whose plan said "Tags are in the prompt only"; the build added an '
            "intake.root_of call in session._send_places that failed chat turns (fixed in 3cf7b882c). "
            "The extra round is Tom's grant on top of that incident"
        ),
        "mission_items": [1],
        "source": "docs/plans/restated-stakes.md, Governance",
        "granted_at": "2026-10-30",
        "note": (
            "Tom, 2026-10-30: \"the builder should be able to change the description from 'prompt "
            'only\' to something more accurate once the build is done." "Because it can add a review '
            "round it is governance: Tom's grant is this request.\""
        ),
        "via": "docs/plans/restated-stakes.md, Governance",
    },
    {
        "guard_id": "web.agent_only",
        "term": PERMANENT,
        "name": (
            "the web agent: in a Claude Code turn, WebFetch and WebSearch run only inside the valor:web "
            "agent, a leaf any agent at any depth can start (skills/valor/hooks/web_only.py)"
        ),
        "incident": (
            "injection through inbound and retrieved content: the old system's inbound injection "
            "inspection (#3648); a page read by a working agent puts its text in that agent's context"
        ),
        "mission_items": [4],
        "source": "docs/plans/orchestration.md, Tom's grants",
        "granted_at": "2026-10-16",
        "note": (
            'Tom, 2026-10-16: "for web fetch, I recommend a dedicated subagent that must be used." '
            '"subagents can create subagents to unlimited degree. so web fetch is only ever another '
            'subagent away."'
        ),
        "via": "the 2026-10-16 orchestration rulings, seeded by migrate",
        # It fires inside a turn, which cannot reach the ledger.
        "firing_record": False,
        "amended": (
            {
                "at": "2026-12-28",
                "change": (
                    "the agent behind the guard moves from claude-haiku-5-5 to claude-sonnet-5-5 and quotes "
                    "the page, with its URL, for every fact it reports; the hook is unchanged"
                ),
                "evidence": (
                    "six past web asks, graded blind against the source pages: 158 of 158 facts correct "
                    "against 143 of 145, 10 omissions against 15, median $0.12 against $0.03 per ask "
                    "(docs/plans/efb15a3a-web-agent-sonnet.md, Results)"
                ),
                "note": (
                    'Tom, 2026-12-28, thread 1798041512.183639: "2 and 3 are approved"; item 3: "try Sonnet '
                    'for my web agent, quoting pages word for word, instead of Haiku summarizing them."'
                ),
                "via": "docs/plans/efb15a3a-web-agent-sonnet.md, Grant",
            },
        ),
    },
    {
        "guard_id": "update.room",
        "term": PERMANENT,
        "name": "/update binds only in Valor's engineering room (core/intake.py, the valor spec's update_chat)",
        "incident": "none; accepted by Tom 2026-10-20",
        "mission_items": [1],
        "source": "docs/plans/update.md, Grant",
        "granted_at": "2026-10-20",
        "note": (
            "Tom, 2026-10-20: the room restriction granted, any verified member of the room may /update. "
            "The risk, from the round-2 critique: a stranger restarting the kernel by DM or email and "
            "cancelling background turns."
        ),
        "via": "docs/plans/update.md, Grant",
        # The firing fold reads only pipeline verdict rows (`machine.VERDICT_ROWS`),
        # and a refused `/update` is an ordinary message: a row of its own would be
        # code for no use.
        "firing_record": False,
    },
    {
        "guard_id": "send.sessions_only",
        "term": PERMANENT,
        "name": (
            "only a chat session's turn is offered or may request a send or canvas write; any other task "
            "reports to its session (core/__main__.py _performers, core/notices.py)"
        ),
        "incident": (
            "2026-10-31: the nightly Sentry routine's report reached Tom's Slack DM as kernel text no "
            "session wrote; his two questions in its thread were bound as feedback and the routine re-sent "
            "its report twice, unanswered"
        ),
        "mission_items": [6],
        "source": "docs/plans/one-voice.md, Grant",
        "granted_at": "2026-11-01",
        "note": (
            'Tom, 2026-11-01: "No routine or system should be impersonating you." "How can I trust '
            "anything coming from you if something else might be able to speak for you without your "
            'permission." Confirmed with a :+1: at 04:34 UTC on the design post.'
        ),
        "via": "docs/plans/one-voice.md, Grant",
        # A task's turn is never offered a send, so there is nothing to refuse and no firing.
        "firing_record": False,
    },
    {
        "guard_id": "mail.sessions_only",
        "term": PERMANENT,
        "name": (
            "Valor's Google sign-in for gws reads mail and cannot send it (gmail.readonly), and no "
            "mailbox password is in a vault a turn reads: mail as Valor leaves only as a chat session's "
            "email.send (docs/rollout.md step 6, docs/machine.md)"
        ),
        "incident": (
            "2026-10-31: the nightly Sentry routine's report reached Tom's Slack DM as kernel text no "
            "session wrote; after one-voice closed the kernel's sends, any task or routine could still "
            "email people as Valor through gws with gmail.modify or the vault's SMTP_PASSWORD"
        ),
        "mission_items": [6],
        "source": "docs/plans/one-voice-mail.md, Grant",
        "granted_at": "2026-11-01",
        "note": (
            'Tom, 2026-11-01: "No routine or system should be impersonating you." Confirmed with a :+1: '
            'at 04:34 UTC; "Agreed" at 05:37 UTC to closing email the same way.'
        ),
        "via": "docs/plans/one-voice-mail.md, Grant",
        # Google refuses the send; nothing in the kernel fires.
        "firing_record": False,
    },
    {
        "guard_id": "nightly.hold",
        "term": TRIAL,
        "name": (
            "a Mac the watch finds broken, and the Mac watching it, skip the nightly Homebrew upgrade "
            "while the hold file stands (routines/watch, ~/.config/brew-nightly/hold-<host>); the "
            "main Mac upgrades an hour after the others"
        ),
        "incident": (
            "2026-11-13: the 04:00 nightly upgraded postgresql@18 under the running server on all four "
            "Macs at once; every ledger write failed for 5 to 12 hours"
        ),
        "mission_items": [6],
        "source": "docs/plans/a4601299-db-self-recovery.md, Governance",
        "granted_at": "2026-11-13",
        "note": (
            "Tom, 2026-11-13, #see-issue-63: the main Mac should update last, since it is the one with "
            'tailscale access to help the others; "i\'m also trying to prevent getting me involved at all."'
        ),
        "via": "docs/plans/a4601299-db-self-recovery.md, Governance",
        # Each hold the watch writes, a `watch.held` row, is its firing (`routines.due`).
    },
    {
        "guard_id": "mail.listed_senders",
        "term": PERMANENT,
        "name": (
            "the email bridge asks the server only for listed senders' mail, so an unlisted sender's is "
            "never fetched, recorded or read (bridges/email/imap.py search, core/intake.py listed_senders)"
        ),
        "incident": (
            "2026-11-26 to 2026-12-02: a project's own mailbox, taken from any sender since 2026-11-24, "
            "recorded six emails from a vendor's product-update list that no project lists, each one a "
            "steer on the project's email session"
        ),
        "mission_items": [6],
        "source": "docs/plans/201adcb7-email-listed-senders.md, Grant",
        "granted_at": "2026-12-04",
        "note": (
            'Tom, 2026-12-04, message 1796397849.410209: "Email for whitelisted addresses per project are '
            'all ops. Never read email from non-whitelist senders"'
        ),
        "via": "docs/plans/201adcb7-email-listed-senders.md, Grant",
        # An unlisted sender's mail is never fetched, so there is nothing to record.
        "firing_record": False,
    },
    {
        "guard_id": "send.check",
        "term": PERMANENT,
        "name": (
            "the send check: before a chat session's message goes, one send.sort judgement; a message that "
            "is not simple without the writing pass, or promises with nothing scheduled behind it, comes back "
            "to the turn, and so does a send whose payload does not set its done field "
            "(claims_done_only_on_what_was_tried_since_the_last_change) true; one line per problem, at most "
            "twice a turn; fail-open (core/send_check.py, skills/valor/hooks/send_check.py)"
        ),
        "incident": (
            "2026-11-10: a send said \"I'll report back here when it's through\" with nothing scheduled "
            "behind it; stories 3, 5, 7 and 8 of task 48937c932e05: done, live or ready said of work nobody "
            "had tried (the Macs' key, the production runbook, the vault token, the PDFs)"
        ),
        "mission_items": [1, 6],
        "source": "docs/plans/e54b8f2a-send-check.md, Grant",
        "granted_at": "2026-12-30",
        "note": (
            'Tom, 2026-12-30, relayed in #valor-dev message 1798627448.030989: "that hook on message sends '
            "that essentially forces running of the content-editor skill and additional checks is a critical "
            "element I want carefully restored. it should be a separate SDLC from the rest of these. that hook "
            "is meant to give quick feedback if necessary. a decision model (quick jev-style classifier) can "
            "be employed so that short simple messages don't get slowed down by this bureaucracy\". Permanent, "
            "Valor's pick: it protects the people who read a false promise or claim; its editor-pass part checks "
            "Valor's own work, so the guard sits in between."
        ),
        "via": "docs/plans/e54b8f2a-send-check.md, Grant",
        # Each check is a `send.checked` row; a send-back is its firing.
    },
    {
        "guard_id": "answer.verbatim",
        "term": PERMANENT,
        "name": (
            "a person's answer to a task, a task started from it and a decision fact are only the record of "
            "what they read and gave, verbatim; a session's own words for them are refused "
            "(tools/chat_tasks.py refuse, core/record.py decision)"
        ),
        "incident": INCIDENT_ANSWER,
        "mission_items": [1],
        "source": "docs/plans/d985751b-verbatim-answers.md, Request and grant",
        "granted_at": "2026-12-30",
        "note": NOTE_ANSWER,
        "via": "docs/plans/d985751b-verbatim-answers.md, Request and grant",
        # A refusal is the broker's answer to the act; permanent, so no expiry reads a firing.
        "firing_record": False,
    },
    {
        "guard_id": "answer.reach",
        "term": PERMANENT,
        "name": (
            "work started or steered from an answer goes no further than its words; where it needs more, the "
            "gap is named, is no approval, and is asked again or put on the person's desk (persona/conduct.md, "
            "Reading the answer)"
        ),
        "incident": INCIDENT_ANSWER,
        "mission_items": [1],
        "source": "docs/plans/d985751b-verbatim-answers.md, Request and grant",
        "granted_at": "2026-12-30",
        "note": NOTE_ANSWER,
        "via": "docs/plans/d985751b-verbatim-answers.md, Request and grant",
        # A rule each session follows in its turn; a re-ask's `Again:` line on a desk shows each time it held.
        "firing_record": False,
    },
    *(
        {
            "guard_id": guard_id,
            "term": PERMANENT,
            "name": name,
            "incident": incident,
            "mission_items": [1],
            "source": SOURCE_LISTED,
            "granted_at": "2027-01-01",
            "note": NOTE_LISTED,
            "via": SOURCE_LISTED,
            # Its catches are on the rows it already writes (named in its `name`); no firing row of its own.
            "firing_record": False,
        }
        for guard_id, name, incident in (
            (
                "invite.listed_organizer",
                (
                    "an invite is accepted and woken only when its organizer is Tom, at own's domain, one of "
                    "Valor's accounts or listed by its project (routines/invites/runner.py organizer_listed; each "
                    "one left is counted in the routine's summary)"
                ),
                INCIDENT_INVITE,
            ),
            (
                "invite.inviter_present",
                (
                    "in an invited call Valor hears, says, posts and asks nothing while its inviter is away, and "
                    "leaves without them (core/call.py; its call.ended reason names it)"
                ),
                INCIDENT_INVITE,
            ),
            (
                "email.thread_listed",
                (
                    "an email in a thread a task here sent takes instruction only from Tom, those Valor's mail "
                    "in it went to, and those its project lists (core/intake.py _on_thread; any other is bound none)"
                ),
                (
                    "2026-12-31: the security review reproduced a sender listed for one project replying in "
                    "another project's email thread and steering that project's session"
                ),
            ),
        )
    ),
)


TERMS = {
    PERMANENT: "permanent: kept at each model-change review unless the new model plainly makes it redundant",
    TRIAL: "trial: until the next model-change review; permanent then if it caught something, else removed",
}


def amendments(guard: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    """A seeded guard's granted changes: its own, then its term, dated by
    its `term_at` (a guard the review makes permanent carries the review's
    date), else `TERMS_AT`."""
    labelled = {"at": guard.get("term_at", TERMS_AT), "term": guard["term"], "change": TERMS[guard["term"]],
                "note": TERMS_NOTE, "via": TERMS_VIA, "by": "valor"}  # fmt: skip
    return (*guard.get("amended", ()), labelled)


def seeded_payload(guard: dict[str, Any]) -> dict[str, Any]:
    """A seeded guard's row: the pipeline's grant date, note and provenance
    unless the entry carries its own. No guard expires by the calendar."""
    entry = {k: v for k, v in guard.items() if k not in ("via", "amended", "term_at")}
    granted = entry.setdefault("granted_at", GRANTED.isoformat())
    entry.setdefault("note", NOTE)
    return {
        **entry,
        "provenance": {
            "by": "tom",
            "via": guard.get("via", "the 2026-10-01 pipeline decision, seeded by migrate"),
            "role_played": False,
            "at": granted,
        },
    }


def amended_payload(guard_id: str, change: dict[str, Any]) -> dict[str, Any]:
    """A granted change to a seeded guard: its own `guard.amended` row, since
    the grant row is never changed."""
    entry = {k: v for k, v in change.items() if k not in ("via", "by")}
    return {
        "guard_id": guard_id,
        **entry,
        "provenance": {
            "by": change.get("by", "tom"),
            "via": change["via"],
            "role_played": False,
            "at": change["at"],
        },
    }


def seed(conn) -> int:
    """Seed the granted guards, and their granted changes (`amendments`), that
    the ledger does not hold yet, as the owner, synchronously. Returns how
    many rows were written."""
    from psycopg.types.json import Jsonb

    written = 0
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (STREAM,))
        for guard in SEEDED:
            found = conn.execute(
                "SELECT 1 FROM events WHERE type = 'guard.granted' AND payload->>'guard_id' = %s",
                (guard["guard_id"],),
            ).fetchone()
            if found is None:
                conn.execute(
                    "INSERT INTO events (task_id, type, payload) VALUES (%s, 'guard.granted', %s)",
                    (STREAM, Jsonb(seeded_payload(guard))),
                )
                written += 1
            for change in amendments(guard):
                found = conn.execute(
                    "SELECT 1 FROM events WHERE type = 'guard.amended' AND payload->>'guard_id' = %s "
                    "AND payload->>'at' = %s AND payload->>'term' IS NOT DISTINCT FROM %s",
                    (guard["guard_id"], change["at"], change.get("term")),
                ).fetchone()
                if found is None:
                    conn.execute(
                        "INSERT INTO events (task_id, type, payload) VALUES (%s, 'guard.amended', %s)",
                        (STREAM, Jsonb(amended_payload(guard["guard_id"], change))),
                    )
                    written += 1
    return written
