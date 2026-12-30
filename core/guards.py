"""Guards: every checkpoint that holds or redirects work, ledgered with the
incident it prevents, the mission item it serves, and its term.

The four granted with the pipeline on 2026-10-01, and the web guard granted on
2026-10-16 (docs/plans/orchestration.md), the update room granted on
2026-10-20 (docs/plans/update.md), the session-only send granted on
2026-11-01 (docs/plans/one-voice.md), and the read-only mail sign-in
granted the same day (docs/plans/one-voice-mail.md), and the listed-senders
mail rule granted on 2026-12-04 (docs/plans/201adcb7-email-listed-senders.md), and the
grader's start and finish reads granted on 2026-12-29
(docs/plans/c1e44ed9-grader-first-slice.md), and the verbatim answer and its reach granted on
2026-12-30 (docs/plans/d985751b-verbatim-answers.md), are seeded by `db.migrate` on the
`guards` stream, once each. A granted change to one (the web agent's model,
2026-12-28) is its own `guard.amended` row, once per guard and date.

Each guard has a term (Tom, 2026-12-30, message 1798610083.188839;
docs/plans/03b3580b-guard-terms.md): `permanent` when it protects clients or
outsiders, with no expiry, or `trial` when it checks the quality of Valor's
own work, ninety days that a firing renews. Each guard's term is its own
`guard.amended` row, dated `TERMS_AT`. This module records; the expiry
routine (`core/routines.py`) reads the rows and puts each quiet trial guard
to the `valor` session, which decides it and puts it on Tom's Desk.
"""

from datetime import date, timedelta
from typing import Any

from core import machine

STREAM = "guards"
GRANTED = date(2026, 10, 1)
EXPIRES = GRANTED + timedelta(days=90)  # 2026-12-30
NOTE = (
    "Every stage is a checkpoint. The plan sets the loops (0, 1, or 2 critique rounds and 0 or 1 "
    "review round, from the stakes). Test, review, and docs run in parallel on every candidate. "
    "(Tom's pipeline decision of 2026-10-01, docs/sdlc-state-machine.md, The pipeline Tom set.)"
)

PERMANENT, TRIAL = "permanent", "trial"
TERMS_AT = "2026-12-30"
TERMS_VIA = "docs/plans/03b3580b-guard-terms.md, Grant"
TERMS_NOTE = (
    'Tom, 2026-12-30, thread 1798041512.183639, message 1798610083.188839: "I like options 3, 4, 7, 8 if '
    "they can be combined. and asking me is done by sending to my desk for me to decide on anytime later. "
    "If i never act, the default is let you decide (option 7) with my answering later undo-ing your action "
    'if needed."'
)

# The grader's two reads, one grant each (Tom's Desk, 2026-12-29).
INCIDENT_GRADER = (
    "the 28 stories, task 48937c932e05: kinds 1 (called done, and it wasn't), 2 (one reading, no check) "
    "and 5 (a rule missed under load); Tom found each by looking at the result"
)
NOTE_GRADER = (
    "Tom, Tom's Desk, 2026-12-29, card on the first client slice's two read grants: \"Approved: Grant both "
    "read grants for the [client] slice; grade client messages after they go; cover [client] plus Valor's "
    'deliveries to Tom." Notes only; it never posts, blocks, holds or routes. A firing is a grader.noted row.'
)

# An answer is what the person read and gave, verbatim, and covers only that (Tom, 2026-12-30).
INCIDENT_ANSWER = (
    "2026-12-29: Tom tapped Approve on a Desk card whose recommendation granted two read permissions; it was "
    "recorded as \"Approved: <the recommendation>\" and a session started task c1e44ed9e87d to build what the "
    "card never named, which merged and went live"
)
NOTE_ANSWER = (
    "Tom, Slack DM thread 1798619625.579599, 2026-12-30 08:47 UTC: \"What is sent back as an answer is Instead, "
    "the exact words in and out of the human that decided at the time. And only what a human read and said "
    "can be entered in the decision log. So, when a situation happens like this, the gap is identified and it "
    'does not count as an approval"'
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
        "expires": "2027-01-28",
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
        "expires": "2027-01-14",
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
        "expires": "2027-01-18",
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
        "expires": "2027-01-30",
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
        "expires": "2027-01-30",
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
        "expires": "2027-02-11",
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
        "expires": "2027-03-04",
        "note": (
            'Tom, 2026-12-04, message 1796397849.410209: "Email for whitelisted addresses per project are '
            'all ops. Never read email from non-whitelist senders"'
        ),
        "via": "docs/plans/201adcb7-email-listed-senders.md, Grant",
        # An unlisted sender's mail is never fetched, so there is nothing to record.
        "firing_record": False,
    },
    {
        "guard_id": "grader.start",
        "term": TRIAL,
        "name": (
            "the grader's start read: once a graded turn has shown its reading, a read-only read of it "
            "against the request and Tom's corrections, a note through steering only (core/grader.py)"
        ),
        "incident": INCIDENT_GRADER,
        "mission_items": [1, 6],
        "source": "docs/plans/c1e44ed9-grader-first-slice.md, Grants",
        "granted_at": "2026-12-29",
        "expires": "2027-03-29",
        "note": NOTE_GRADER,
        "via": "docs/plans/c1e44ed9-grader-first-slice.md, Grants",
    },
    {
        "guard_id": "grader.finish",
        "term": TRIAL,
        "name": (
            "the grader's finish read: after a graded chat sends, a read-only read of what it sent as its "
            "reader sees it, a note through steering only (core/grader.py)"
        ),
        "incident": INCIDENT_GRADER,
        "mission_items": [1, 6],
        "source": "docs/plans/c1e44ed9-grader-first-slice.md, Grants",
        "granted_at": "2026-12-29",
        "expires": "2027-03-29",
        "note": NOTE_GRADER,
        "via": "docs/plans/c1e44ed9-grader-first-slice.md, Grants",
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
)


TERMS = {
    PERMANENT: "permanent: it protects clients or outsiders, and has no expiry",
    TRIAL: "trial: it checks the quality of Valor's own work; a firing renews its ninety days",
}


def term(guard_id: str) -> str | None:
    """The checkout's term for a seeded guard; None for one it no longer holds."""
    return next((g["term"] for g in SEEDED if g["guard_id"] == guard_id), None)


def amendments(guard: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    """A seeded guard's granted changes: its own, then its term (Tom, 2026-12-30)."""
    labelled = {"at": TERMS_AT, "term": guard["term"], "change": TERMS[guard["term"]], "note": TERMS_NOTE,
                "via": TERMS_VIA}  # fmt: skip
    return (*guard.get("amended", ()), labelled)


def seeded_payload(guard: dict[str, Any]) -> dict[str, Any]:
    """A seeded guard's row: the pipeline's grant date, expiry, note and
    provenance unless the entry carries its own. A permanent guard has no
    expiry."""
    entry = {k: v for k, v in guard.items() if k not in ("via", "amended")}
    granted = entry.setdefault("granted_at", GRANTED.isoformat())
    if entry["term"] == PERMANENT:
        entry.pop("expires", None)
    else:
        entry.setdefault("expires", EXPIRES.isoformat())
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
    entry = {k: v for k, v in change.items() if k != "via"}
    return {
        "guard_id": guard_id,
        **entry,
        "provenance": {"by": "tom", "via": change["via"], "role_played": False, "at": change["at"]},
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
                    "AND payload->>'at' = %s",
                    (guard["guard_id"], change["at"]),
                ).fetchone()
                if found is None:
                    conn.execute(
                        "INSERT INTO events (task_id, type, payload) VALUES (%s, 'guard.amended', %s)",
                        (STREAM, Jsonb(amended_payload(guard["guard_id"], change))),
                    )
                    written += 1
    return written
