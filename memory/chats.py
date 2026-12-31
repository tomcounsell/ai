"""Chats saved as facts (docs/memory.md, Chat facts).

The port hands over each chat message as plain data: a person's message a
task was bound to, a send of Valor's that went out, or a notice Valor
posted, with the project and client of its task, its chat, its time, its
message id and the one it replies to. `take` keeps each, its first
`TURN_CHARS` characters, as a `ChatTurn`
in its thread: the thread of the turn it replies to, else the run of its
chat's turns of the same project and client, cut after two hours without
one. A thread quiet for fifteen minutes is `due`; `consolidate` runs
popoto's `consolidate_thread` on it, which asks the model only when the
thread changed since its last run, and `write` makes each fact a recall
`Record` (origin `chat_fact`) of the thread's project and client, keyed
`<ledger id of the thread's last turn>.<n>` with that ledger id, so a task
that began before the thread's last turn never recalls it, replacing the
Records the thread wrote before.
"""

from datetime import UTC, datetime
from typing import Any

from popoto.recipes.consolidation import ChatExtractionProvider, consolidate_thread, thread_turns

from memory.records import ChatThread, ChatTurn, Ingested, Record, moved, use

ORIGIN = "chat_fact"
# A thread is consolidated once it has had no turn for this long.
QUIET = 900
# A chat's turns that reply to none are one run until a gap this long.
GAP = 7200
# Of each message the model reads its first this many characters, as tested.
TURN_CHARS = 1500


def take(dsn: str, ledger: str, rows: list[dict[str, Any]]) -> int:
    """Keep each row as a turn of its thread, then mark it taken; a row
    with no project or no text is only marked taken. Returns the turns
    kept."""
    use(dsn)
    kept = 0
    for row in sorted(rows, key=lambda r: r["id"]):
        if row.get("project") and (row.get("text") or "").strip():
            project = moved(row["project"])
            client = row.get("client") or ""
            agent = f"{ledger}|{row['chat']}|{project}|{client}"
            thread = _thread(ledger, agent, row)
            ChatTurn.create(
                agent_id=agent,
                thread=thread,
                mid=str(row.get("mid") or ""),
                row=row["id"],
                content=row["text"].replace("\x00", "")[:TURN_CHARS],
                speaker=row.get("speaker") or "someone",
                occurred_at=datetime.fromtimestamp(row["at"], UTC),
            )
            found = ChatThread.query.filter(ledger=ledger, agent_id=agent, thread=thread)
            t = (
                found[0]
                if found
                else ChatThread(
                    ledger=ledger,
                    agent_id=agent,
                    thread=thread,
                    chat=row["chat"],
                    project=project,
                    client=client,
                )
            )
            if row["id"] > t.last_id:
                t.last_id, t.last_at = row["id"], float(row["at"])
            t.save()
            kept += 1
        Ingested.create(ledger=ledger, ledger_id=str(row["id"]))
    return kept


def _thread(ledger: str, agent: str, row: dict[str, Any]) -> str:
    parent = str(row.get("parent") or "")
    if parent:
        hits = ChatTurn.query.filter(agent_id=agent, mid=parent)
        return hits[0].thread if hits else f"t{parent}"
    runs = [t for t in ChatThread.query.filter(ledger=ledger, agent_id=agent) if t.thread.startswith("r")]
    last = max(runs, key=lambda t: t.last_at, default=None)
    if last is not None and 0 <= row["at"] - last.last_at <= GAP:
        return last.thread
    return f"r{row['id']}"


def due(dsn: str, ledger: str, now: float) -> list[dict[str, str]]:
    """The threads of `ledger` with a turn not yet consolidated and none in
    the last `QUIET` seconds."""
    use(dsn)
    return [
        {"agent_id": t.agent_id, "thread": t.thread}
        for t in ChatThread.query.filter(ledger=ledger)
        if t.last_id != t.done and t.last_at <= now - QUIET
    ]


def consolidate(dsn: str, thread: dict[str, str], complete) -> dict[str, Any] | None:
    """Popoto's consolidation of one thread with `complete(prompt) -> text`:
    its facts, each with its text, date and its source turns' ledger ids,
    and the ledger id and time of the last turn it read; None when the provider failed, which wrote
    nothing."""
    use(dsn)
    agent, name = thread["agent_id"], thread["thread"]
    turns = thread_turns(ChatTurn, agent, name)
    result = consolidate_thread(ChatTurn, agent, name, ChatExtractionProvider(complete))
    if result.status == "failed":
        return None
    by_key = {t.db_key.redis_key: t for t in turns}
    facts = []
    for key in result.fact_keys:
        fact = ChatTurn.query.get(redis_key=key)
        if fact is None:
            continue
        sources = sorted(by_key[k].row for k in fact.derived_from or [] if k in by_key)
        facts.append({"text": fact.content, "at": _iso(fact.occurred_at), "sources": sources})
    end = max(turns, key=lambda t: t.row, default=None)
    return {
        **thread,
        "facts": facts,
        "last": end.row if end else 0,
        "last_at": end.occurred_at.timestamp() if end and end.occurred_at else 0.0,
    }


def _iso(value: Any) -> str:
    return value.isoformat() if isinstance(value, datetime) else str(value or "")


def write(dsn: str, ledger: str, made: dict[str, Any]) -> int:
    """Replace the thread's Records with one per fact of `made`
    (`consolidate`'s), under the project its project was moved to, and
    mark the thread consolidated at the last turn read. Returns the
    Records written."""
    use(dsn)
    found = ChatThread.query.filter(ledger=ledger, agent_id=made["agent_id"], thread=made["thread"])
    if not found:
        return 0
    t = found[0]
    for key in t.keys or []:
        for old in Record.query.filter(ledger=ledger, key=key):
            old.delete()
    last = made["last"]
    keys = []
    for n, fact in enumerate(made["facts"]):
        key = f"{last}.{n}"
        Record.create(
            key=key,
            ledger=ledger,
            client=t.client,
            project=moved(t.project),
            ledger_id=last,
            origin=ORIGIN,
            text=fact["text"],
            meta={
                "chat": t.chat,
                "thread": t.thread,
                "sources": fact["sources"],
                "occurred_at": fact["at"],
                "ledger_at": made["last_at"],
            },
        )
        keys.append(key)
    t.keys, t.done = keys, last
    t.save()
    return len(keys)
