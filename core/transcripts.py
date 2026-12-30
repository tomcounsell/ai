"""Transcript copies: each turn's Claude Code session file, and its
subagents' files, kept in the store with a digest.

A workspace turn writes its session under its own config directory
(`<anchor>/claude/projects/<dir>/<session_id>.jsonl`, subagents under
`<session_id>/subagents/agent-*.jsonl`). The anchor (`<task>/state/work`,
or `<task>/checks/<name>`) is the kernel's; everything below it is the
turn's. So the kernel opens the anchor itself, walks `claude` and
`projects` without following a link (`workspace.open_turn_dir`), lists
`projects/` and takes the one child directory holding the session file
the kernel named (`--session-id`), and opens each file with
`workspace.open_turn_file`: a regular file with one link that is not
sparse, or nothing and a reason. A file is named by its path under
`projects/<dir>`.

A Codex turn (`layout="codex"`) writes its session under its own home
(`<anchor>/codex/sessions/<y>/<m>/<d>/rollout-<time>-<session_id>.jsonl`,
a resumed session appending to the same file) and names the session
itself, so the kernel reads the id from the turn's output and takes the
one rollout file naming it, walked the same way, named by its path under
`sessions`.

Copied after the turn's processes are reaped, stopped turns included,
before `turn.ended`. Stored as documents of kind `transcript`, id
`<turn_id>/<name>/<n>`, body `{turn_id, name, offset, chunk, base64}`:
base64 of the raw bytes, `CHUNK` raw bytes per document, no size cap. Each
file is streamed from its descriptor one chunk at a time, every read,
digest, base64 encoding, and JSON dump in a worker thread, so the event
loop never waits on the disk or on a chunk's encoding. A
file the task's last copy covers is stored from where that copy ended,
when its first bytes still hash to that copy's digest; otherwise whole,
with `prefix_changed`. `sha256` and `bytes` are always the whole file's.

The documents are written in their own transaction; when that or the read
fails, nothing is stored and `turn.ended` says `no_transcript`. Nothing
here decides anything: a transcript is a record.
"""

import asyncio
import base64
import contextlib
import hashlib
import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CHUNK = 64 * 1024 * 1024
KIND = "transcript"


@dataclass(frozen=True)
class Transcript:
    """Where a turn's session file is: `anchor`, the kernel's directory
    holding the config root; `root`, the config root's name in it;
    `session_id`, the id the kernel gave the session, or None when the
    harness names it, until the turn's output says which; `layout`, the
    harness whose layout it is."""

    anchor: str
    root: str
    session_id: str | None
    layout: str = "claude_code"


def collect(t: Transcript, sub_suffix: str = ".jsonl") -> tuple[list[tuple[str, int]], list[dict[str, str]]]:
    """The session's files as (name, open descriptor), the caller closing
    each, and the files skipped with why: the session file and each
    subagent's `agent-*<sub_suffix>`. Raises `LookupError` when no
    project directory holds the session file."""
    from core import workspace

    anchor = os.open(t.anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        if t.layout == "codex":
            return _collect_codex(anchor, t)
        projects, why = workspace.open_turn_dir(anchor, f"{t.root}/projects")
        if projects is None:
            raise LookupError(f"no projects directory: {why or f'{t.root}/projects does not exist'}")
        try:
            return _collect(projects, t.session_id, sub_suffix)
        finally:
            os.close(projects)
    finally:
        os.close(anchor)


def _collect(projects: int, session_id: str, sub_suffix: str = ".jsonl"):
    from core import workspace

    session = f"{session_id}.jsonl"
    holding, refused = [], []
    for entry in sorted(os.listdir(projects)):
        fd, why = workspace.open_turn_dir(projects, entry)
        if fd is None:
            if why is not None:
                refused.append(why)
            continue
        try:
            os.stat(session, dir_fd=fd, follow_symlinks=False)
            holding.append(entry)
        except FileNotFoundError:
            pass
        finally:
            os.close(fd)
    if len(holding) != 1:
        found = "no project directory holds" if not holding else f"{len(holding)} project directories hold"
        raise LookupError(f"{found} {session}" + (f" ({'; '.join(refused)})" if refused else ""))
    fd, why = workspace.open_turn_dir(projects, holding[0])
    if fd is None:
        raise LookupError(why or f"{holding[0]} does not exist")
    files: list[tuple[str, int]] = []
    skipped: list[dict[str, str]] = []

    def take(name: str, dir_fd: int, entry: str) -> None:
        opened, why = workspace.open_turn_file(dir_fd, entry)
        if opened is not None:
            files.append((name, opened))
        elif why is not None:
            skipped.append({"name": name, "why": why})

    try:
        take(session, fd, session)
        sub_dir = f"{session_id}/subagents"
        sub, why = workspace.open_turn_dir(fd, sub_dir)
        if sub is None:
            if why is not None:
                skipped.append({"name": sub_dir, "why": why})
            return files, skipped
        try:
            for entry in sorted(os.listdir(sub)):
                if entry.startswith("agent-") and entry.endswith(sub_suffix):
                    take(f"{sub_dir}/{entry}", sub, entry)
        finally:
            os.close(sub)
    except BaseException:
        _close(files)
        raise
    finally:
        os.close(fd)
    return files, skipped


def _collect_codex(anchor: int, t: Transcript):
    from core import workspace

    sessions, why = workspace.open_turn_dir(anchor, f"{t.root}/sessions")
    if sessions is None:
        raise LookupError(f"no sessions directory: {why or f'{t.root}/sessions does not exist'}")
    try:
        found = _rollouts(sessions, f"-{t.session_id}.jsonl", 3)
        if len(found) != 1:
            raise LookupError(f"{len(found)} rollout files name session {t.session_id}")
        fd, why = workspace.open_turn_file(sessions, found[0])
        return ([(found[0], fd)], []) if fd is not None else ([], [{"name": found[0], "why": why}])
    finally:
        os.close(sessions)


def _rollouts(dir_fd: int, suffix: str, depth: int) -> list[str]:
    """The rollout files ending `suffix`, `depth` directories below `dir_fd`."""
    from core import workspace

    if depth == 0:
        return [e for e in os.listdir(dir_fd) if e.startswith("rollout-") and e.endswith(suffix)]
    found = []
    for entry in sorted(os.listdir(dir_fd)):
        fd, _ = workspace.open_turn_dir(dir_fd, entry)
        if fd is not None:
            try:
                found += [f"{entry}/{f}" for f in _rollouts(fd, suffix, depth - 1)]
            finally:
                os.close(fd)
    return found


def _close(files: list[tuple[str, int]]) -> None:
    for _, fd in files:
        with contextlib.suppress(OSError):
            os.close(fd)


async def _last_copies(conn, task_id: str) -> dict[str, dict[str, Any]]:
    """Each name's entry in the task's latest `turn.ended` that recorded it."""
    rows = await (
        await conn.execute(
            "SELECT payload->'transcript'->'files' FROM events WHERE task_id = %s "
            "AND type = 'turn.ended' AND payload ? 'transcript' ORDER BY id",
            (task_id,),
        )
    ).fetchall()
    last: dict[str, dict[str, Any]] = {}
    for (files,) in rows:
        for f in files or []:
            last[f["name"]] = f
    return last


def _hash_prefix(fd: int, length: int):
    """The digest of the file's first `length` bytes, read in pieces."""
    h, pos = hashlib.sha256(), 0
    while pos < length:
        piece = os.pread(fd, min(1 << 20, length - pos), pos)
        if not piece:
            break
        h.update(piece)
        pos += len(piece)
    return h, pos


def _read_chunk(fd: int, pos: int, n: int, whole, turn_id: str, name: str) -> tuple[int, str | None]:
    """Read, digest, base64-encode, and serialize one chunk, all in the
    caller's worker thread: its length, and its document body as JSON text
    (None at the end of the file)."""
    chunk = os.pread(fd, CHUNK, pos)
    if not chunk:
        return 0, None
    whole.update(chunk)
    body = {
        "turn_id": turn_id,
        "name": name,
        "offset": pos,
        "chunk": n,
        "base64": base64.b64encode(chunk).decode(),
    }
    return len(chunk), json.dumps(body)


async def _store(conn, turn_id: str, name: str, fd: int, prev: dict[str, Any] | None) -> dict[str, Any]:
    """Stream one file into documents; returns its `turn.ended` record."""
    size = (await asyncio.to_thread(os.fstat, fd)).st_size
    whole, offset, changed = hashlib.sha256(), 0, prev is not None
    if prev is not None and size >= prev["bytes"]:
        prefix, read = await asyncio.to_thread(_hash_prefix, fd, prev["bytes"])
        if read == prev["bytes"] and prefix.hexdigest() == prev["sha256"]:
            whole, offset, changed = prefix, prev["bytes"], False
    pos, n = offset, 0
    while True:
        length, body = await asyncio.to_thread(_read_chunk, fd, pos, n, whole, turn_id, name)
        if body is None:
            break
        await conn.execute(
            "INSERT INTO documents (kind, id, body) VALUES (%s, %s, %s::jsonb)",
            (KIND, f"{turn_id}/{name}/{n}", body),
        )
        pos += length
        n += 1
    return {
        "name": name,
        "documents": n,
        "sha256": whole.hexdigest(),
        "bytes": pos,
        "offset": offset,
        "prefix_changed": changed,
    }


async def _opened(read, t: Transcript):
    """`read(t)` in a worker thread that owns the descriptors it opens: it
    hands them to the caller only while the caller still awaits, and
    closes them in its own `finally` otherwise. A caller cancelled after
    the hand-over closes them itself."""
    gate = threading.Lock()
    state: dict[str, Any] = {"cancelled": False, "files": []}

    def run():
        files, skipped = read(t)
        handed = False
        try:
            with gate:
                if not state["cancelled"]:
                    state["files"], handed = files, True
        finally:
            if not handed:
                _close(files)
        return files, skipped

    try:
        return await asyncio.to_thread(run)
    except BaseException:
        with gate:
            state["cancelled"] = True
            _close(state["files"])
        raise


async def copy(conn, task_id: str, turn_id: str, t: Transcript, *, read=collect) -> dict[str, Any]:
    """Copy the turn's files into the store. Returns what `turn.ended`
    gains: `transcript`, or `no_transcript` with the reason."""
    opened: list[tuple[str, int]] = []
    try:
        opened, skipped = await _opened(read, t)
        last = await _last_copies(conn, task_id)
        records = []
        async with conn.transaction():
            for name, fd in opened:
                records.append(await _store(conn, turn_id, name, fd, last.get(name)))
    except Exception as exc:  # noqa: BLE001  a transcript never keeps turn.ended from being written
        return {"no_transcript": f"{type(exc).__name__}: {exc}"}
    finally:
        _close(opened)
    return {"transcript": {"files": records, "skipped": skipped}}


async def joined(conn, turn_id: str, name: str) -> bytes:
    """The bytes one turn stored for one name, its chunks joined."""
    rows = await (
        await conn.execute(
            "SELECT body FROM documents WHERE kind = %s AND body->>'turn_id' = %s AND body->>'name' = %s "
            "ORDER BY (body->>'chunk')::int",
            (KIND, turn_id, name),
        )
    ).fetchall()
    return b"".join(base64.b64decode(r[0]["base64"]) for r in rows)


def anchored(
    config_dir: str | None, session_id: str | None, layout: str = "claude_code"
) -> Transcript | None:
    """The transcript source of a turn whose config directory is
    `config_dir`, or None when it has none."""
    if not config_dir:
        return None
    path = Path(config_dir)
    return Transcript(str(path.parent), path.name, session_id, layout)


# -- the turn's agent tree ------------------------------------------------------------------
#
# Metadata only, from what Claude Code writes: each subagent's
# `agent-<id>.meta.json`, and in every session file the rows' `timestamp`
# and, of assistant rows, `message.id`, `message.model`, `message.usage`
# and the ids of `tool_use` blocks. Rows are decoded in memory and dropped;
# no text, tool input, tool result, description or name is kept.

SYNTHETIC = "<synthetic>"  # a row Claude Code writes itself, not a model call
TOKENS = {
    "input": "input_tokens",
    "cache_write": "cache_creation_input_tokens",
    "cache_read": "cache_read_input_tokens",
    "output": "output_tokens",
}


def agent_meta(m: dict[str, Any]) -> dict[str, Any]:
    """What a subagent's `agent-<id>.meta.json` says of it: its `type`,
    `depth`, whether it `finished`, the `tool_use_id` of the call that
    started it, and the `model` it was asked for (None when unnamed)."""
    return {
        "type": m.get("agentType"),
        "depth": m.get("spawnDepth") or 1,
        "finished": bool(m.get("finished")),
        "tool_use_id": m.get("toolUseId"),
        "model": m.get("model"),
    }


def _new_rows(fd: int, offset: int):
    """The decoded rows of the file past `offset`; a line that does not
    decode (one cut short, or the tail of a row the offset falls inside) is
    skipped."""
    with os.fdopen(os.dup(fd), "rb") as f:
        f.seek(offset)
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


def _read_file(fd: int, offset: int) -> dict[str, Any] | None:
    """One agent's part of the turn: its first and last row's time, its
    steps in order (`message.id` -> model and usage, each once), and the
    step each `tool_use` it made is in. None when the file has no new row."""
    from core import spending

    first = last = None
    steps: dict[str, tuple[int, str, dict]] = {}
    spawned: dict[str, int] = {}
    for row in _new_rows(fd, offset):
        at = row.get("timestamp")
        if isinstance(at, str):
            first, last = first or at, at
        message = row.get("message")
        if row.get("type") != "assistant" or not isinstance(message, dict):
            continue
        mid, model = message.get("id"), message.get("model")
        if not isinstance(mid, str) or not isinstance(model, str) or model == SYNTHETIC:
            continue
        if mid not in steps:
            usage = message.get("usage")
            steps[mid] = (len(steps) + 1, model, usage if isinstance(usage, dict) else {})
        step = steps[mid][0]
        for block in message.get("content") if isinstance(message.get("content"), list) else ():
            if (
                isinstance(block, dict)
                and block.get("type") == "tool_use"
                and isinstance(block.get("id"), str)
            ):
                spawned[block["id"]] = step
    if first is None and not steps:
        return None
    tokens = dict.fromkeys(TOKENS, 0)
    usd, unpriced = 0, False
    for _, model, usage in steps.values():
        for k, field in TOKENS.items():
            tokens[k] += int(usage.get(field) or 0)
        price, stand_in = spending.charge_prices(model)
        usd += spending.cost(usage, price)
        unpriced = unpriced or stand_in
    return {
        "started": first,
        "ended": last,
        "steps": len(steps),
        "model": next(reversed(steps.values()))[1] if steps else None,
        "tokens": tokens,
        "usd_micros": usd,
        "unpriced": unpriced,
        "spawned": spawned,
    }


def _holds(fd: int, needle: bytes, end: int) -> bool:
    """Whether the file's first `end` bytes hold `needle`, read in pieces."""
    pos, keep = 0, len(needle) - 1
    tail = b""
    while pos < end:
        piece = os.pread(fd, min(1 << 22, end - pos), pos)
        if not piece:
            break
        if needle in tail + piece:
            return True
        tail = piece[-keep:] if keep else b""
        pos += len(piece)
    return False


def _agent_id(name: str) -> str:
    return name.rsplit("/", 1)[-1].removeprefix("agent-").removesuffix(".meta.json").removesuffix(".jsonl")


def read_agents(
    t: Transcript, copied: list[dict[str, Any]], earlier: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """The turn's agent tree from its session directory, reading each file
    past the offset its copy this turn began at (`copied`, `copy()`'s
    records); `earlier`, each subagent id's place in the task's earlier
    `agents` records. Blocking: run in a thread."""
    offsets = {f["name"]: f["offset"] for f in copied}
    main_name = f"{t.session_id}.jsonl"
    files: list[tuple[str, int]] = []
    metas: list[tuple[str, int]] = []
    skipped: list[dict[str, str]] = []
    try:
        files, _ = collect(t)
        metas, _ = collect(t, ".meta.json")
        meta: dict[str, dict[str, Any]] = {}
        for name, fd in metas:
            if name == main_name:
                continue
            try:
                with os.fdopen(os.dup(fd), "rb") as f:
                    m = json.load(f)
                meta[_agent_id(name)] = agent_meta(m if isinstance(m, dict) else {})
            except (OSError, ValueError) as exc:
                skipped.append({"id": _agent_id(name), "why": f"meta: {type(exc).__name__}: {exc}"})
        read = {}
        for name, fd in files:
            part = _read_file(fd, offsets.get(name, 0))
            if part is not None:
                read["main" if name == main_name else _agent_id(name)] = part
        started_by = {u: (who, step) for who, part in read.items() for u, step in part["spawned"].items()}
        agents = []
        for who, part in read.items():
            del part["spawned"]
            entry: dict[str, Any] = {
                "id": who, "parent": None, "depth": 0, "type": None, "parent_step": None, "finished": None,
            }  # fmt: skip
            if who != "main":
                m = meta.get(who)
                if m is None:
                    entry["depth"] = None
                    if not any(s["id"] == who for s in skipped):
                        skipped.append({"id": who, "why": "no meta file"})
                else:
                    entry.update(type=m["type"], depth=m["depth"], finished=m["finished"])
                    part["model"] = part["model"] or m["model"]
                    _place(entry, m["tool_use_id"], started_by, earlier.get(who), files, offsets, skipped)
            agents.append({**entry, **part})
    finally:
        _close(files)
        _close(metas)
    agents.sort(key=lambda a: (a["id"] != "main", a["started"] or ""))
    return {"agents": agents, **({"agents_skipped": skipped} if skipped else {})}


def _place(entry, tool_use_id, started_by, before, files, offsets, skipped) -> None:
    """A subagent's parent and the parent's step that started it: from this
    turn's rows; for one continued from an earlier turn, from that turn's
    record (with `started_in`), else from a byte search of the files' older
    parts for the call's id, its step unknown."""
    who = entry["id"]
    if tool_use_id in started_by:
        entry["parent"], entry["parent_step"] = started_by[tool_use_id]
        return
    if before is not None:
        entry.update(parent=before.get("parent"), parent_step=before.get("parent_step"))
        entry["started_in"] = before.get("started_in")
        return
    if tool_use_id:
        needle = tool_use_id.encode()
        for name, fd in files:
            other = "main" if "/" not in name else _agent_id(name)
            if other != who and _holds(fd, needle, offsets.get(name, 0)):
                entry["parent"] = other
                return
    skipped.append({"id": who, "why": "no row names the call that started it"})


async def _earlier(conn, task_id: str) -> dict[str, dict[str, Any]]:
    """Each subagent's place in the task's earlier `agents` records: its
    parent, the parent's step, and the turn it began in."""
    rows = await (
        await conn.execute(
            "SELECT payload->>'turn_id', payload->'agents' FROM events WHERE task_id = %s "
            "AND type = 'turn.ended' AND payload ? 'agents' ORDER BY id",
            (task_id,),
        )
    ).fetchall()
    found: dict[str, dict[str, Any]] = {}
    for turn_id, agents in rows:
        for a in agents or []:
            if a.get("id") != "main" and a["id"] not in found:
                found[a["id"]] = {
                    "parent": a.get("parent"),
                    "parent_step": a.get("parent_step"),
                    "started_in": a.get("started_in") or turn_id,
                }
    return found


async def agents(conn, task_id: str, t: Transcript, copied: list[dict[str, Any]]) -> dict[str, Any]:
    """What `turn.ended` gains of the turn's agent tree: `agents` (and
    `agents_skipped`), or `no_agents` with the reason."""
    try:
        earlier = await _earlier(conn, task_id)
        return await asyncio.to_thread(read_agents, t, copied, earlier)
    except Exception as exc:  # noqa: BLE001  the tree never keeps turn.ended from being written
        return {"no_agents": f"{type(exc).__name__}: {exc}"}
