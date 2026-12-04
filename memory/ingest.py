"""Turning ledger rows into records.

The kernel's port hands each row over as plain data (a dict, with the
ledger it came from, the task's client and project, the row's time, and the
bytes of any transcript the row names); nothing here reads the ledger. A
row is one unit: its records are saved, then its id is marked taken, so a
unit cut short is taken again whole and overwrites the same keys.

A `memory.marked` row makes no record: it marks the record it names a
standard of working. A correction that names a record (`memory_record`)
confines that record to its client. A `memory.imported` row is one record
of the old system's memory, carrying its own project and client, and its
date when one was found (`occurred_at`, which is then the record's time).
A later `memory.imported` row of the same old `memory_id` (`first`, the
first such row's id) replaces that row's record under the same key and
ledger id, so marks and confinements naming it still apply and recall's
bound does not move; when it moves the record to a project not served on
the Mac (`served` false) the record is deleted and none is saved.
A fact,
entity, link or source row (`facts.TYPES`) makes no record: `facts.take`
stores it, in the project and client its payload carries.

A `memory.moved` row (`python -m core memory move`) records that a
project's repo moved: every row of the old project, and every row of the
new one stored under a key its fields no longer give (a project changed by
SQL, 2026-12-03), is made again under the new project and the old row
deleted, popoto keying each row by its project. Every row taken after it
for the old project is kept under the new one (`records.moved`).
"""

import json
from datetime import datetime
from typing import Any

from memory import facts
from memory.records import Confined, Ingested, Moved, Record, Standard, moved, use

# The row that marks a standard of working.
MARKED = "memory.marked"
# The row that moves a project's memory to its new repo.
MOVED = "memory.moved"

# The ledger rows memory takes records from, and the origin each one's
# records carry.
ORIGINS = {
    "task.started": "instruction",
    "question.answered": "answer",
    "feedback.given": "feedback",
    "correction.recorded": "correction",
    "turn.ended": "transcript",
    "memory.imported": "imported",
}


def taken(dsn: str, ledger: str) -> set[int]:
    """The ids of `ledger`'s rows already taken."""
    use(dsn)
    return {int(i.ledger_id) for i in Ingested.query.filter(ledger=ledger)}


def entries(unit: dict[str, Any]) -> list[dict[str, Any]]:
    """The records one row makes: its text and the meta its label is
    rendered from. A `turn.ended` row makes one record per text entry of
    its transcript files, in file-name order. A NUL character is dropped:
    Postgres text holds none."""
    payload = unit["payload"]
    origin = ORIGINS[unit["type"]]
    meta: dict[str, Any] = {"task_id": unit["task_id"], "ledger_at": float(unit.get("at") or 0)}
    if origin == "transcript":
        meta["turn_id"] = payload.get("turn_id", "")
        texts = [t for name in sorted(unit.get("files", {})) for t in transcript_texts(unit["files"][name])]
    else:
        provenance = payload.get("provenance") or {}
        meta.update(
            by=str(provenance.get("by", "")),
            via=str(provenance.get("via", "")),
            at=str(provenance.get("at", "")),
            role_played=bool(provenance.get("role_played", False)),
        )
        if origin == "correction":
            meta.update(number=payload.get("number"), source_class=payload.get("source_class", ""))
        if payload.get("occurred_at"):
            meta.update(occurred_at=payload["occurred_at"], dated_by=payload.get("dated_by", ""))
            meta["ledger_at"] = datetime.fromisoformat(payload["occurred_at"]).timestamp()
        texts = [payload.get("instruction" if origin == "instruction" else "text") or ""]
    texts = [t.replace("\x00", "") for t in texts]
    return [
        {"key": f"{unit['id']}.{n}", "origin": origin, "text": text, "meta": meta}
        for n, text in enumerate(t for t in texts if t.strip())
    ]


def transcript_texts(data: bytes) -> list[str]:
    """The text of each user and assistant entry of a Claude Code session
    file, but the first user entry that holds text (the turn's prompt):
    text blocks only, never a tool use or a tool result. A line that is not
    an entry is passed over."""
    out: list[str] = []
    prompt_seen = False
    for line in data.decode("utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("type") not in ("user", "assistant"):
            continue
        content = (entry.get("message") or {}).get("content")
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            text = "\n".join(
                b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"
            )
        else:
            continue
        if not text.strip():
            continue
        if entry["type"] == "user" and not prompt_seen:
            prompt_seen = True
            continue
        out.append(text)
    return out


def save(dsn: str, unit: dict[str, Any]) -> int:
    """Save one row's records, then mark the row taken. Returns the number
    of records."""
    use(dsn)
    unit = {**unit, "project": moved(unit["project"])}
    payload = unit["payload"]
    made = entries(unit) if unit["type"] in ORIGINS else []
    if unit["type"] in facts.TYPES:
        facts.take(unit)
    row = unit["id"]
    if unit.get("first"):
        row = unit["first"]
        for old in Record.query.filter(ledger=unit["ledger"], key=f"{row}.0"):
            old.delete()
        made = [{**e, "key": f"{row}.0"} for e in made] if unit.get("served", True) else []
    for e in made:
        Record.create(
            ledger=unit["ledger"],
            client=unit.get("client") or "",
            project=unit["project"],
            ledger_id=row,
            **e,
        )
    if unit["type"] == MARKED and payload.get("record"):
        Standard.create(record=str(payload["record"]))
    if unit["type"] == "correction.recorded" and payload.get("memory_record"):
        Confined.create(record=str(payload["memory_record"]))
    if unit["type"] == MOVED:
        move(payload["from"], payload["to"])
    Ingested.create(ledger=unit["ledger"], ledger_id=str(unit["id"]))
    return len(made)


def move(old: str, new: str) -> None:
    """Keep project `old`'s rows under `new` from now on, and make each
    row of either stored under a key its fields do not give again under
    `new`; its facts chain by chain (`facts.remake`)."""
    for m in Moved.query.filter(project=new):
        m.delete()
    Moved.create(project=old, to=new)
    stale = []
    for model in (Record, *facts.KEYED):
        for row in [*model.query.filter(project=old), *model.query.filter(project=new)]:
            values = {n: getattr(row, n) for n in row._meta.fields if n not in facts.DERIVED} | {
                "project": new
            }
            if row._redis_key != type(row)(**values).db_key.redis_key:
                stale.append((row, values))
    for row, values in stale:
        row.delete()
        if not isinstance(row, facts.Fact):
            type(row).create(**values)
    facts.remake([values for row, values in stale if isinstance(row, facts.Fact)])
