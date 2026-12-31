"""The ledger: one append-only events table, written by the kernel.

`append` never opens or commits a transaction. The caller's transaction is
the unit of durability, so rows written together land together or not at
all. Readers order by `id`.
"""

import hashlib
import json
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

# The rows appended in this context, by id, with their type and payload,
# when a caller collects them (the kernel, around one step of a task).
WRITTEN: ContextVar[dict[int, dict[str, Any]] | None] = ContextVar("ledger_written", default=None)


def provenance(by: str, via: str, role_played: bool) -> dict[str, Any]:
    """Who wrote a row Tom (or someone for him) writes: `by`, the surface
    it came `via`, `at`, and `role_played`, true when someone stood in for
    Tom."""
    return {"by": by, "via": via, "role_played": role_played, "at": datetime.now(UTC).isoformat()}


# One answer, by every path (Tom, Slack DM thread 1798619625.579599, 2026-12-30, 08:47 UTC: "the exact
# words in and out of the human that decided at the time. And only what a human read and said can be
# entered in the decision log"; docs/plans/d985751b-verbatim-answers.md).
REACH = "Only these words are decided; anything more is not approved: ask again."
CUT = "The card cut {field} at {n} characters; the rest was behind Open the thread."


def said(
    shown: str,
    gave: str,
    *,
    chose: bool,
    reacted: bool = False,
    spoken: bool = False,
    by: str,
    via: str,
    at: datetime | str | None = None,
    cut: tuple[str, ...] | list[str] = (),
    cut_at: int = 0,
    identity: str = "",
    note: str = "",
) -> dict[str, Any]:
    """The record of one answer: the words `shown` to the person, verbatim,
    and the words or the button they `gave`, verbatim (`chose`: a button or
    option; `reacted`, a reaction on the post; `spoken`, lines a call transcribed; else words they wrote; `note`, words written beside a button), who, how and when, the fields the
    card `cut` (at `cut_at` characters), and the answer's `identity` (one
    answer reaching by two paths is the same one). Nothing a session wrote
    goes in it."""
    when = at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if isinstance(at, datetime) else str(at or "")
    return {
        "shown": shown, "gave": gave, "chose": chose, "reacted": reacted, "spoken": spoken, "by": by, "via": via, "at": when,
        "cut": list(cut), "cut_at": cut_at, "identity": identity, "note": note,
    }  # fmt: skip


def heard(s: dict[str, Any]) -> str:
    """An answer as what waits on it reads it, and as the decision log
    holds it: the pair, verbatim, then that only these words are decided."""
    where = ", ".join(x for x in (s.get("via"), s.get("at")) if x)
    lines = [f"Shown to {s['by']}" + (f" ({where})" if where else "") + ":", s["shown"].strip() or "(nothing)"]
    lines += [CUT.format(field=f, n=s.get("cut_at") or 0) for f in s.get("cut") or ()]
    gave = s["gave"].strip()
    if s.get("reacted"):
        lines.append(f"{s['by']} reacted {gave}.")
    elif s.get("spoken"):
        lines += [f"{s['by']} said, as transcribed:", gave]
    elif s["chose"]:
        lines.append(f'{s["by"]} chose the button "{gave}".')
    else:
        lines += [f"{s['by']} wrote:", gave]
    if (s.get("note") or "").strip():
        lines += [f"{s['by']} also wrote:", s["note"].strip()]
    return "\n".join([*lines, REACH])


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def canonical(value: Any) -> bytes:
    """One byte string per value: sorted keys, no spaces."""
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


# Rows the kernel writes beside a task without anything having happened to it.
QUIET = (
    # The kernel's notices before 2026-11-01 (`core/notices.py`).
    "notice.requested",
    "notice.sent",
    "notice.undeliverable",
    "gateway.opened",
    "gateway.refused",
    "gateway.charged",
    # The reconciler's record and the writer's label and placement
    # (docs/plans/ask-reconciliation.md): they order the queue, never step a task.
    "reconcile.decided",
    "shape.confirmed",
    "task.placed",
    # A team chat's message that does not wake its chat session: it reaches
    # the session with the next one that does (`core/intake.py`).
    "message.heard",
    # A steer a running turn took after a step (`core/runs.py`): it spends
    # the steer once that turn finishes, and moves nothing.
    "message.delivered",
    # What a Meet call heard and who came (`core/call.py`): its transcript.
    "call.heard",
    "call.participant",
    # The judgement fallback's answer to a judgement the primary already
    # answered (`core/judgement.py`): it may land after the step that asked
    # has failed, and is a record for comparison, never a step.
    "judgement.shadowed",
    # The grader's reads, notes and receipts, 2026-12-29 to 2026-12-30, until
    # it was taken out (Tom, 2026-12-30); their rows stay in the ledger.
    "grader.read",
    "grader.noted",
    "grader.taken",
    # A low disk's removal of an open task's cargo output (`Kernel.reclaim`):
    # housekeeping, never a step or activity that keeps a workspace.
    "workspace.target_cleared",
    # The send check's record of each check (`core/send_check.py`): beside
    # the turn, it wakes no session.
    "send.checked",
)

# Judgement sites whose rows sit beside a task's work without moving it:
# the reaction questions, `response.shape`, which picked a reaction for a message until
# 2026-10-17, and `meet.speak`, a call's whether to speak until the call's
# own model took it on (2026-11-05; their rows stay in the ledger), decide nothing;
# `intake.addressed` asks of a heard message beside a chat session's work, and
# the send check's `send.sort` of a send beside its turn.
QUIET_SITES = ("reaction.handling", "reaction.completed", "response.shape", "meet.speak", "intake.addressed",
               "send.sort")  # fmt: skip


def quiet(row: dict[str, Any]) -> bool:
    """Whether a row was written beside a task without anything having
    happened to it: a `QUIET` type, a reaction row, a row whose payload says
    `quiet` (a routine's result, `core/notices.py`), or a judgement of a
    `QUIET_SITES` site. The readers that ask for a task's latest row (its
    retry, its failed step, the resident loop's scheduling) skip these."""
    kind = row["type"]
    if kind in QUIET or kind.startswith("reaction.") or (row.get("payload") or {}).get("quiet") is True:
        return True
    return kind.startswith("judgement.") and (row.get("payload") or {}).get("site") in QUIET_SITES


DATA_REFUSED = ("22", "54")  # SQLSTATE classes: data exception, program limit exceeded
UNSTORABLE = "the ledger's JSON (Postgres jsonb) cannot store it"


def refused(exc: BaseException) -> str | None:
    """Why Postgres jsonb (or Python's encoder, adapting a value for it)
    refused a value, from the error it raised, or None when `exc` is not
    such a refusal. A data exception or a program limit exceeded is
    Postgres's answer, as is nesting past what Python's encoder recurses
    through. The reason is Postgres's primary message, which names the
    limit or the kind of character, never the value."""
    if isinstance(exc, RecursionError):
        return "RecursionError, serializing it"
    if isinstance(exc, psycopg.Error) and (exc.sqlstate or "")[:2] in DATA_REFUSED:
        return f"{type(exc).__name__} ({exc.diag.message_primary})"
    return None


async def unstorable(conn, value: Any) -> str | None:
    """Why Postgres jsonb refuses `value` as a row holds it, or None: asked
    of Postgres, adapted as `append` adapts a payload, inside a savepoint so
    a refusal leaves a caller's transaction usable. What jsonb refuses (a
    NUL character, a NaN or infinite number, nesting past the server's
    stack depth) is Postgres's to say, never predicted here; any error that
    is not such a refusal is raised."""
    try:
        async with conn.transaction():
            await conn.execute("SELECT %s::jsonb", (Jsonb(value),))
    except (RecursionError, psycopg.Error) as exc:
        why = refused(exc)
        if why is None:
            raise
        return why
    return None


async def try_append(conn, task_id: str, type: str, payload: dict[str, Any]) -> tuple[int | None, str | None]:
    """`append` inside a savepoint: the row's id, or None and why Postgres
    jsonb refused the payload. A refusal rolls back to the savepoint, so
    the caller's transaction stays usable and the caller writes the row it
    can store instead. Any other error is raised."""
    try:
        async with conn.transaction():
            return await append(conn, task_id, type, payload), None
    except (RecursionError, psycopg.Error) as exc:
        why = refused(exc)
        if why is None:
            raise
        return None, why


async def append(conn, task_id: str, type: str, payload: dict[str, Any]) -> int:
    cur = await conn.execute(
        "INSERT INTO events (task_id, type, payload) VALUES (%s, %s, %s) RETURNING id",
        (task_id, type, Jsonb(payload)),
    )
    row_id = (await cur.fetchone())[0]
    written = WRITTEN.get()
    if written is not None:
        written[row_id] = {"type": type, "payload": payload}
    return row_id


async def read(conn, task_id: str) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, task_id, type, payload, at FROM events WHERE task_id = %s ORDER BY id",
            (task_id,),
        )
        return await cur.fetchall()


async def lock(conn, key: str) -> None:
    """A transaction-scoped advisory lock. Needs no table privilege, so the
    kernel role keeps its insert-and-select grant."""
    await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (key,))


def render(rows: list[dict[str, Any]]) -> str:
    """The ledger as text, one line per row, each payload whole."""
    lines = []
    for row in rows:
        payload = json.dumps(row["payload"], sort_keys=True)
        lines.append(f"{row['id']:>5}  {row['type']:<18} {payload}")
    return "\n".join(lines)
