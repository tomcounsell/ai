"""Delegation, aggregated over a window, for the dashboard's Delegation page
(docs/plans/delegation-page.md; Tom, #valor-dev, 2026-12-30).

Valor delegates two ways: subagents inside a turn (each Claude Code turn's
`agents` on `turn.ended`, docs/harnesses.md, Transcripts) and tasks started
from a chat or another task (`parent_id`). `facts` reads one Mac's record
as metadata only: tasks by a local number (never their id), with parent,
project and kind; each turn in the window with its times, metered cost,
tokens, and its agent tree with each agent's id replaced by its place in
the tree. No instruction, prompt, output or description is read. Each Mac
answers its own over ssh (`python -m core delegation`), and `gather` reads
every Mac the project specs name, live: nothing is copied or kept.
`summary` aggregates the facts under the page's filters.

A request is a task started from a chat, or a task with no parent that is
not a chat session, with every task below it. A turn's kind is its task's:
`chat` (a chat session), `routine` (a routine's run) or `task`; a
request's is where it came from (`chat` when a chat started it).
"""

import asyncio
import json
import math
from collections import Counter, defaultdict
from datetime import UTC, datetime
from typing import Any

from core import remote, workspace
from core.settings import settings

# The step a subagent passes or stays within (Tom's 08:36 post: "before
# or after a subagent's tenth step, which is where the PDF proposed memory
# notes should start").
TENTH = 10
TOKENS = ("input", "cache_write", "cache_read", "output")
# How long the page waits on another Mac's answer.
PEER_TIMEOUT_S = 20


def kind_of(chat: Any, routine: Any) -> str:
    return "chat" if chat else "routine" if routine else "task"


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(UTC).isoformat() if value else None


def _tokens(raw: Any) -> dict[str, int]:
    raw = raw if isinstance(raw, dict) else {}
    return {k: int(raw.get(k) or 0) for k in TOKENS}


def _usage(raw: Any) -> dict[str, int] | None:
    """Claude Code's result `usage` in the tree's token names."""
    if not isinstance(raw, dict):
        return None
    return _tokens({
        "input": raw.get("input_tokens"), "cache_write": raw.get("cache_creation_input_tokens"),
        "cache_read": raw.get("cache_read_input_tokens"), "output": raw.get("output_tokens"),
    })  # fmt: skip


def _tree(agents: Any) -> list[dict[str, Any]] | None:
    """A recorded tree, each agent's id its place (`main` is 0), only the
    fields the page counts."""
    if not isinstance(agents, list):
        return None
    place = {a.get("id"): i for i, a in enumerate(agents) if isinstance(a, dict)}
    return [
        {
            "id": place[a.get("id")],
            "parent": place.get(a.get("parent")),
            "depth": 0 if a.get("id") == "main" else a.get("depth"),
            "type": a.get("type"),
            "steps": int(a.get("steps") or 0),
            "tokens": _tokens(a.get("tokens")),
            "usd_micros": int(a.get("usd_micros") or 0),
            "parent_step": a.get("parent_step"),
            "started": a.get("started"),
            "ended": a.get("ended"),
        }
        for a in agents
        if isinstance(a, dict)
    ]


async def facts(conn, since: datetime, until: datetime) -> dict[str, Any]:
    """This Mac's delegation record for turns started in [since, until)."""
    docs = await (
        await conn.execute(
            "SELECT id, body->>'parent_id', body->'project'->>'name', "
            "jsonb_typeof(body->'chat') = 'object', body->>'routine', created_at "
            "FROM documents WHERE kind = 'task' AND created_at < %s ORDER BY created_at",
            (until,),
        )
    ).fetchall()
    key = {d[0]: i for i, d in enumerate(docs)}
    started = await (
        await conn.execute(
            "SELECT task_id, payload->>'turn_id', at FROM events "
            "WHERE type = 'turn.started' AND at >= %s AND at < %s ORDER BY id",
            (since, until),
        )
    ).fetchall()
    ended = {
        r[0]: r[1:]
        for r in await (
            await conn.execute(
                "SELECT payload->>'turn_id', at, payload->'agents', payload->'metered_usd_micros', "
                "payload->'result'->'usage' FROM events WHERE type = 'turn.ended' AND at >= %s",
                (since,),
            )
        ).fetchall()
    }
    turns = []
    for task_id, turn_id, at in started:
        if task_id not in key:
            continue
        end, agents, metered, usage = ended.get(turn_id, (None, None, None, None))
        tree = _tree(agents)
        turns.append({
            "task": key[task_id], "started": _iso(at), "ended": _iso(end),
            "usd_micros": int(metered or 0),
            "tokens": {k: sum(a["tokens"][k] for a in tree) for k in TOKENS} if tree else _usage(usage),
            "agents": tree,
        })  # fmt: skip
    first = await (
        await conn.execute("SELECT min(at) FROM events WHERE type = 'turn.ended' AND payload ? 'agents'")
    ).fetchone()
    return {
        "machine": settings.machine,
        "tree_since": _iso(first[0]),
        "tasks": [
            {"key": key[i], "parent": key.get(parent), "project": project, "kind": kind_of(chat, routine)}
            for i, parent, project, chat, routine, _ in docs
        ],
        "turns": turns,
    }


def machines() -> list[str]:
    """The Macs the project specs place projects on."""
    return sorted({s.machine or settings.default_machine for s in workspace.Spec.all()} | {settings.machine})


async def gather(conn, since: datetime, until: datetime, ssh=remote.ssh) -> dict[str, Any]:
    """This Mac's facts and, read at once over ssh, every other Mac's:
    `macs`, the facts read, and `unreached`, each Mac that did not answer
    in `PEER_TIMEOUT_S` or failed, with why."""

    async def peer(mac: str) -> dict[str, Any]:
        command = f"{remote.KERNEL} delegation --since {since.isoformat()} --until {until.isoformat()}"
        status, out = await ssh(remote.host(mac), command, timeout=PEER_TIMEOUT_S)
        lines = out.strip().splitlines()
        if status == 0 and lines:
            try:
                return json.loads(lines[-1])
            except ValueError:
                pass
        return {"machine": mac, "unreached": (lines[-1] if lines else f"exit {status}")[-200:]}

    others = [m for m in machines() if m != settings.machine]
    read = [await facts(conn, since, until), *await asyncio.gather(*(peer(m) for m in others))]
    return {
        "macs": [r for r in read if "unreached" not in r],
        "unreached": [{"machine": r["machine"], "why": r["unreached"]} for r in read if "unreached" in r],
    }


def shape(values: list[int]) -> dict[str, Any]:
    """How many, the share that are zero, and the median, 90th percentile
    and maximum (nearest rank)."""
    s = sorted(values)
    rank = lambda q: s[max(0, math.ceil(q * len(s)) - 1)] if s else None
    return {
        "n": len(s),
        "none": sum(v == 0 for v in s) / len(s) if s else None,
        "median": rank(0.5),
        "p90": rank(0.9),
        "max": s[-1] if s else None,
    }


def _most_at_once(spans: list[tuple[str | None, str | None]]) -> int:
    edges = sorted(
        (when, step) for start, end in spans if start and end for when, step in ((start, 1), (end, -1))
    )
    most = now = 0
    for _, step in edges:  # an end sorts before a start at the same time
        now += step
        most = max(most, now)
    return most


def _turn(agents: list[dict[str, Any]]) -> dict[str, Any]:
    subs = [a for a in agents if a["id"] != 0]
    children = Counter(a["parent"] for a in subs if a["parent"] is not None)
    return {
        "subagents": len(subs),
        "depth": max((a["depth"] or 1 for a in subs), default=0),
        "breadth": max(children.values(), default=0),
        "at_once": _most_at_once([(a["started"], a["ended"]) for a in subs]),
    }


def _add(total: dict[str, int], tokens: dict[str, int] | None) -> None:
    for k in TOKENS:
        total[k] += (tokens or {}).get(k, 0)


def summary(
    macs: list[dict[str, Any]],
    *,
    mac: str | None = None,
    kind: str | None = None,
    project: str | None = None,
    type: str | None = None,
    steps: str | None = None,
) -> dict[str, Any]:
    """The page's numbers over `gather`'s facts. `mac`, `kind` and
    `project` choose the turns and requests counted; `type` (an agent
    type) and `steps` (`within` or `past` the tenth step) choose the
    subagents counted, within each turn's tree."""

    def keep(a: dict[str, Any]) -> bool:
        if a["id"] == 0:
            return True
        return (type is None or a["type"] == type) and (
            steps is None or (a["steps"] <= TENTH) == (steps == "within")
        )

    options: dict[str, set] = {"mac": set(), "project": set(), "type": set()}
    turns: list[dict[str, Any]] = []
    requests: list[dict[str, Any]] = []
    agents: list[dict[str, Any]] = []
    tokens = {
        "main": dict.fromkeys(TOKENS, 0),
        "subagents": dict.fromkeys(TOKENS, 0),
        "untreed": dict.fromkeys(TOKENS, 0),
    }
    usd = {"metered": 0, "main": 0, "subagents": 0}
    by_project: dict[str, Counter] = defaultdict(Counter)
    for m in macs:
        options["mac"].add(m["machine"])
        tasks = {t["key"]: t for t in m["tasks"]}
        for t in m["turns"]:
            options["project"].add(tasks[t["task"]]["project"])
            options["type"].update(a["type"] for a in t["agents"] or [] if a["id"] != 0)
        if mac and m["machine"] != mac:
            continue
        below: dict[int, list[int]] = defaultdict(list)
        for t in tasks.values():
            if t["parent"] in tasks:
                below[t["parent"]].append(t["key"])
        own: dict[int, list[dict[str, Any]]] = defaultdict(list)
        # When each task ran: its first turn's start to its last turn's end.
        spans: dict[int, tuple[str, str]] = {}
        for t in m["turns"]:
            first, last = spans.get(t["task"], (t["started"], t["started"]))
            spans[t["task"]] = (min(first, t["started"]), max(last, t["ended"] or t["started"]))
        for t in m["turns"]:
            task = tasks[t["task"]]
            row = {"task": t["task"], "project": task["project"], "usd_micros": t["usd_micros"]}
            kept = [a for a in t["agents"] if keep(a)] if t["agents"] is not None else None
            if kept is not None:
                row |= _turn(kept)
            # A request counts every turn of its tasks; the kind and project filters choose requests by their root.
            own[t["task"]].append(row)
            if (kind and task["kind"] != kind) or (project and task["project"] != project):
                continue
            usd["metered"] += t["usd_micros"]
            if kept is not None:
                for a in kept:
                    side = "main" if a["id"] == 0 else "subagents"
                    _add(tokens[side], a["tokens"])
                    usd[side] += a["usd_micros"]
                    if a["id"] != 0:
                        agents.append({**a, "under_subagent": a["parent"] not in (None, 0)})
            else:
                _add(tokens["untreed"], t["tokens"])
            turns.append(row)
            p = by_project[task["project"] or ""]
            p["turns"] += 1
            p["usd_micros"] += t["usd_micros"]
            if "subagents" in row:
                p["treed"] += 1
                p["subagents"] += row["subagents"]
                p["deepest"] = max(p["deepest"], row["depth"])
        # Requests: each root of a tree of tasks, a chat session's children roots of their own.
        for t in tasks.values():
            parent = tasks.get(t["parent"])
            if t["kind"] == "chat" or (parent and parent["kind"] != "chat"):
                continue
            origin = "chat" if parent else t["kind"]
            if (kind and origin != kind) or (project and t["project"] != project):
                continue
            levels, stack = {}, [(t["key"], 0)]
            while stack:
                k, level = stack.pop()
                if k not in levels:
                    levels[k] = level
                    stack += [(c, level + 1) for c in below[k]]
            if not any(own.get(k) for k in levels):
                continue
            requests.append({
                "project": t["project"],
                "origin": origin,
                "tasks": len(levels),
                "depth": max(level + max((r.get("depth", 0) for r in own.get(k, [])), default=0)
                             for k, level in levels.items()),
                "breadth": max(len(below[k]) for k in levels),
                "at_once": max(_most_at_once([spans[c] for c in below[k] if c in spans]) for k in levels),
                "usd_micros": sum(r["usd_micros"] for k in levels for r in own.get(k, [])),
                "subagents": sum(r.get("subagents", 0) for k in levels for r in own.get(k, [])),
            })  # fmt: skip
            by_project[t["project"] or ""]["requests"] += 1
            by_project[t["project"] or ""]["child_tasks"] += len(levels) - 1

    treed = [r for r in turns if "subagents" in r]
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for a in agents:
        by_type[a["type"] or "unknown"].append(a)
    tenth = {}
    for side, inside in (("within", True), ("past", False)):
        group = [a for a in agents if (a["steps"] <= TENTH) == inside]
        tenth[side] = {
            "subagents": len(group),
            "tokens": sum(sum(a["tokens"].values()) for a in group),
            "usd_micros": sum(a["usd_micros"] for a in group),
        }
    under = [a for a in agents if a["under_subagent"]]
    tenth["started_by_subagent"] = {
        "before": sum(a["parent_step"] is not None and a["parent_step"] <= TENTH for a in under),
        "after": sum(a["parent_step"] is not None and a["parent_step"] > TENTH for a in under),
        "unknown": sum(a["parent_step"] is None for a in under),
    }
    return {
        "options": {k: sorted(v - {None}) for k, v in options.items()},
        "tree_since": {m["machine"]: m["tree_since"] for m in macs},
        "turns": len(turns),
        "treed_turns": len(treed),
        "turn": {k: shape([r[k] for r in treed]) for k in ("subagents", "depth", "breadth", "at_once")},
        "turn_depths": dict(sorted(Counter(r["depth"] for r in treed).items())),
        "turn_breadths": dict(sorted(Counter(r["breadth"] for r in treed).items())),
        "requests": len(requests),
        "from_chat": sum(r["origin"] == "chat" for r in requests),
        "request": {k: shape([r[k] for r in requests]) for k in ("tasks", "depth", "breadth", "at_once")},
        "request_none": sum(r["tasks"] == 1 and r["subagents"] == 0 for r in requests) / len(requests)
        if requests
        else None,
        "request_depths": dict(sorted(Counter(r["depth"] for r in requests).items())),
        "tokens": tokens,
        "usd_micros": usd,
        "tenth": tenth,
        "by_type": {
            k: {
                "subagents": len(v),
                "steps": shape([a["steps"] for a in v]),
                "deepest": max(a["depth"] or 1 for a in v),
                "tokens": sum(sum(a["tokens"].values()) for a in v),
                "usd_micros": sum(a["usd_micros"] for a in v),
            }
            for k, v in sorted(by_type.items(), key=lambda kv: -len(kv[1]))
        },
        "by_project": {k: dict(v) for k, v in sorted(by_project.items(), key=lambda kv: -kv[1]["turns"])},
    }
