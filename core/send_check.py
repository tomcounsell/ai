"""The send check: quick feedback on a chat session's messages before they go
(guard `send.check`, Tom's grant of 2026-12-30; docs/plans/e54b8f2a-send-check.md).

Valor's plugin hook (`skills/valor/hooks/send_check.py`) asks it at a chat
turn's Stop, over the turn's send effects, and before a Slack MCP post; the
gateway answers on the turn's grant (`Gateway.sendcheck`), on its own loop.
Each message:

- is sorted by one judgement, `send.sort`, on its text alone: simple, a
  promise. Simple with no promise goes, once its field holds (below).
- not simple: this turn's transcript shows the writing skill
  (`yudame:writing`; for an email, `yudame:email`), or it comes back.
- a promise: something is scheduled behind it (a wake this turn writes, a
  task action its effect files request, or an open task this turn started,
  steered or answered, or whose report reached the session since the
  previous turn), or it comes back.
- a send effect carries the field `claims_done_only_on_what_was_tried_since_the_last_change`
  (`bridge.FIELDS`, named in each send's usage) set true, or it comes back
  naming it (Tom's Desk, 2026-12-31: "Switch on with the done field"). A
  Slack MCP post carries no field, so its done claims are not checked.

The feedback names the problem, never a wording that passes, and never
changes the text. Two send-backs in a turn, then everything goes and a
remaining problem is recorded `missed`; a message that already passed
unchanged this turn is not asked again. A judgement both legs failed, or
one past `BUDGET_S`, lets the message go, `unjudged`. Each check writes one
quiet `send.checked` row on the session.
"""

import asyncio
import contextlib
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from core import db, judgement, ledger, machine, tasks, transcripts, workspace
from core.bridge import FIELD_SENDS as SENDS
from core.bridge import FIELDS
from core.judgement_tasks import SORT

GUARD = "send.check"
ROW = "send.checked"
BUDGET_S = 8.0
# The whole check's answer, under the hook's 12 s wait (`Gateway._sendcheck`).
TOTAL_S = 10.0
# The session's rows a check reads (`turn_starts`, `earlier`, `behind`).
READS = ("turn.started", ROW, "effect.intent", "effect.outcome", "child.reported")
ROUNDS = 2
EDITOR = {False: "yudame:writing", True: "yudame:email"}
HEAD = "Send check: not sent yet. Each line names a problem with a message; the text is yours to change."
LINES = {
    "editor": "{name}: the writing pass (yudame:writing) has not run on it in this turn.",
    "editor_email": "{name}: the email flow (yudame:email) has not run on it in this turn.",
    "promise": "{name}: it promises something later, and nothing is scheduled behind it.",
}
FIELD_LINE = "{name}: {field} is not true."
OPEN_SETTLED = (machine.State.MERGED, machine.State.ENDED, machine.State.STOPPED)

# The judgements still running when a check returned: kept so they finish and write their rows.
_running: set[asyncio.Task] = set()


def messages_of(body: dict[str, Any]) -> list[dict[str, str]]:
    """The hook's messages that are sends: `{name, action_type, text}`, a
    send type of `bridge.FIELD_SENDS` (or the Slack MCP post) with text."""
    out = []
    for m in body.get("messages") or ():
        if not isinstance(m, dict):
            continue
        kind = m.get("action_type")
        if kind not in (*SENDS, "slack.post") or not isinstance(m.get("text"), str) or not m["text"].strip():
            continue
        entry = {"name": str(m.get("name") or kind), "action_type": kind, "text": m["text"]}
        if isinstance(m.get("fields"), dict):
            entry["fields"] = {f: m["fields"].get(f) for f in FIELDS}
        out.append(entry)
    return out


def digest(m: dict[str, str]) -> str:
    return ledger.digest({"channel": m["action_type"].split(".")[0], "text": m["text"]})


def _stamp(entry: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(str(entry.get("timestamp")))
    except ValueError:
        return None


def since(lines: list[str], at: datetime | None) -> list[str]:
    """The transcript lines written at or after `at` (all, with no `at`)."""
    if at is None:
        return lines
    out = []
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        stamp = _stamp(e) if isinstance(e, dict) else None
        if stamp is not None and stamp >= at:
            out.append(line)
    return out


def skill_ran(lines: list[str], email: bool) -> bool:
    """Whether the main agent called the editor skill in these lines."""
    want = EDITOR[email]
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("isSidechain") or e.get("type") != "assistant":
            continue
        for c in (e.get("message") or {}).get("content") or ():
            if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "Skill":
                name = str((c.get("input") or {}).get("skill") or "")
                if name in (want, want.split(":")[1]):
                    return True
    return False


def feedback(checked: list[dict[str, Any]]) -> str | None:
    """One line per problem, under one head; None when none came back."""
    lines = [
        FIELD_LINE.format(name=c["name"], field=p) if p in FIELDS else LINES[p].format(name=c["name"])
        for c in checked
        if c["result"] == "back"
        for p in c["problems"]
    ]
    return "\n".join([HEAD, *lines]) if lines else None


# -- the record -------------------------------------------------------------------------------


def turn_starts(rows: list[dict], turn_id: str) -> tuple[datetime | None, datetime | None]:
    """When this turn started, and the working turn before it."""
    starts = [r for r in rows if r["type"] == "turn.started" and not r["payload"].get("fresh")
              and not r["payload"].get("compaction")]  # fmt: skip
    i = next((i for i, r in enumerate(starts) if r["payload"].get("turn_id") == turn_id), None)
    if i is None:
        return None, None
    return starts[i]["at"], starts[i - 1]["at"] if i else None


def earlier(rows: list[dict], turn_id: str) -> tuple[int, set[str]]:
    """This turn's earlier checks: how many sent something back, and the
    digests of messages that went."""
    mine = [r["payload"] for r in rows if r["type"] == ROW and r["payload"].get("turn_id") == turn_id]
    back = sum(any(m.get("result") == "back" for m in p.get("messages") or ()) for p in mine)
    went = {m["digest"] for p in mine for m in p.get("messages") or () if m.get("result") != "back"}
    return back, went


def wake_written(cwd: str | None) -> bool:
    """Whether the turn's `.valor/wake.md` sets a wake, read as the session
    reads it (`session._wake`): a valid file with a section that is not a `drop`."""
    if not cwd:
        return False
    try:
        text = (Path(cwd) / ".valor" / "wake.md").read_text(errors="replace")
    except OSError:
        return False
    from core import session

    got, _ = session._wake(text)
    return any(not w.get("drop") for w in (got if isinstance(got, list) else [got] if got else []))


TASK_ACTS = ("task.start", "task.steer", "task.answer")


def behind(rows: list[dict], turn_id: str, before: datetime | None) -> set[str]:
    """The tasks that could carry a promise made now: each this turn started,
    steered or answered (a `valor-record act` done, request `<turn>/act/...`,
    its outcome naming the task), and each whose report reached the session
    since the previous turn began, which the message may be relaying. A wake
    or wait the session already held is not one: it was set for something else."""
    acts = {r["payload"].get("effect_id") for r in rows if r["type"] == "effect.intent"
            and r["payload"].get("action_type") in TASK_ACTS
            and str(r["payload"].get("request_id") or "").startswith(f"{turn_id}/act/")}  # fmt: skip
    found = set()
    for r in rows:
        p = r["payload"]
        if r["type"] == "effect.outcome" and p.get("effect_id") in acts and p.get("kind") == "done":
            found.add((p.get("result") or {}).get("task_id"))
        elif r["type"] == "child.reported" and before is not None and r["at"] >= before:
            found.add(p.get("child_id"))
    return {t for t in found if isinstance(t, str) and t}


async def backed(dsn: str, task_id: str, rows: list[dict], cwd: str | None, turn_id: str,
                 before: datetime | None, acts: bool = False) -> bool:  # fmt: skip
    """Something real scheduled behind a promise: a wake this turn writes, a
    task action its effect files request (`acts`, performed when the turn
    ends), or an open task among those `behind` names."""
    if acts or wake_written(cwd):
        return True
    ids = behind(rows, turn_id, before)
    if not ids:
        return False
    async with await db.connect(dsn, application_name="valor-sendcheck") as conn:
        for t in ids:
            if machine.fold(await ledger.read(conn, t)).state not in OPEN_SETTLED:
                return True
    return False


def transcript_lines(task_id: str, path: str | None) -> list[str]:
    """The live main transcript the hook named, opened as the kernel opens
    every file under a turn's config directory, and only when it is this
    task's (`transcripts.collect`); none otherwise. Blocking: run in a thread."""
    if not path:
        return []
    p = Path(path)
    if p.suffix != ".jsonl" or not re.fullmatch(r"[0-9A-Za-z-]{8,64}", p.stem):
        return []
    try:
        anchor = workspace.layout(task_id).work_state
    except workspace.Refused:
        return []
    try:
        files, _ = transcripts.collect(transcripts.Transcript(str(anchor), "claude", p.stem))
    except LookupError, OSError:
        return []
    try:
        fd = next((fd for name, fd in files if name == p.name), None)
        if fd is None:
            return []
        return os.pread(fd, os.fstat(fd).st_size, 0).decode(errors="replace").splitlines()
    finally:
        for _, fd in files:
            with contextlib.suppress(OSError):
                os.close(fd)


def _settled(job: asyncio.Task) -> None:
    """A check's judgement has finished; one that raised is logged, never lost."""
    _running.discard(job)
    if not job.cancelled() and job.exception() is not None:
        print(f"send check: a judgement failed: {job.exception()!r}", flush=True)


# -- the check --------------------------------------------------------------------------------


class Context:
    """What a check reads of the record, each part once and only when asked."""

    def __init__(
        self, dsn: str, task_id: str, rows: list[dict], turn_id: str, path: str | None, cwd: str | None,
        acts: bool = False,
    ):  # fmt: skip
        self.acts = acts
        self.dsn, self.task_id, self.rows, self.path, self.cwd = dsn, task_id, rows, path, cwd
        self.turn_id = turn_id
        self.at, self.before = turn_starts(rows, turn_id)
        self._lines: asyncio.Task | None = None
        self._backed: asyncio.Task | None = None

    async def lines(self) -> list[str]:
        if self._lines is None:
            self._lines = asyncio.ensure_future(asyncio.to_thread(transcript_lines, self.task_id, self.path))
        return await self._lines

    async def backed(self) -> bool:
        if self._backed is None:
            self._backed = asyncio.ensure_future(
                backed(self.dsn, self.task_id, self.rows, self.cwd, self.turn_id, self.before, self.acts)
            )
        return await self._backed


def _labels(j) -> dict[str, str] | None:
    return dict(j.action) if j.answered else None


async def one(port, ctx: Context, m: dict[str, Any], ref: dict[str, Any]) -> dict[str, Any]:
    """One message's labels and problems; `unjudged` when the sort failed and
    nothing else came back. A send's fields (`FIELDS`) are read from its
    payload whatever the sort says; a post with none has no field to hold."""
    email = m["action_type"] == "email.send"
    message = f"{m['action_type'].split('.')[0]}: {m['text']}"
    unset = [f for f in FIELDS if m["fields"].get(f) is not True] if "fields" in m else []
    sort = _labels(await port.judge(SORT, {"message": message}, task_id=ctx.task_id, ref=ref, dsn=ctx.dsn))
    if sort is None:
        return {"labels": None, "problems": unset, "unjudged": not unset}
    out = []
    if sort["simple"] == "caution" and not skill_ran(since(await ctx.lines(), ctx.at), email):
        out.append("editor_email" if email else "editor")
    if sort["promise"] == "caution" and not await ctx.backed():
        out.append("promise")
    return {"labels": sort, "problems": out + unset}


async def rows_of(conn, task_id: str) -> list[dict[str, Any]]:
    """The session's rows of the kinds a check reads (`READS`), in order."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, task_id, type, payload, at FROM events WHERE task_id = %s AND type = ANY(%s) ORDER BY id",
            (task_id, list(READS)),
        )
        return await cur.fetchall()


async def check(port, dsn: str, task_id: str, turn_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """The check of one hook call: `{feedback}`, text for the turn or None.
    Writes one `send.checked` row when the call carried a send."""
    started = time.monotonic()
    found = messages_of(body)
    if not found:
        return {"feedback": None}
    async with await db.connect(dsn, application_name="valor-sendcheck") as conn:
        rows = await rows_of(conn, task_id)
        b = await tasks.brief(conn, task_id)
        if not b.chat:
            return {"feedback": None}
        back, went = earlier(rows, turn_id)
        acts = any(a in TASK_ACTS for a in body.get("acts") or ())
        ctx = Context(dsn, task_id, rows, turn_id, body.get("transcript_path"), b.workspace, acts)
        jobs = {}
        for i, m in enumerate(found):
            if digest(m) in went:
                continue
            ref = {"turn_id": turn_id, "name": m["name"], "round": back}
            job = asyncio.ensure_future(one(port, ctx, m, ref))
            _running.add(job)
            job.add_done_callback(_settled)
            jobs[i] = job
        if jobs:
            await asyncio.wait(jobs.values(), timeout=BUDGET_S)
        checked = []
        for i, m in enumerate(found):
            entry: dict[str, Any] = {"name": m["name"], "action_type": m["action_type"], "digest": digest(m)}
            job = jobs.get(i)
            if job is None:
                checked.append({**entry, "result": "seen", "problems": []})
                continue
            if not job.done() or job.cancelled() or job.exception() is not None:
                # Past the budget, or raised: the message goes. One still running writes its rows.
                checked.append({**entry, "result": "unjudged", "problems": [], "labels": None})
                continue
            got = job.result()
            if got.get("unjudged"):
                result = "unjudged"
            elif not got["problems"]:
                result = "pass"
            else:
                result = "back" if back < ROUNDS else "missed"
            checked.append({**entry, "result": result, "problems": got["problems"], "labels": got["labels"]})
        payload = {"guard_id": GUARD, "turn_id": turn_id, "kind": body.get("kind") or "stop", "round": back,
                   "messages": checked, "elapsed_ms": round((time.monotonic() - started) * 1000)}  # fmt: skip
        await ledger.append(conn, task_id, ROW, payload)
    return {"feedback": feedback(checked)}


# -- replay -----------------------------------------------------------------------------------


class Direct:
    """The judgement port as a replay asks it, writing nothing: both legs at
    once, the primary's confident answers standing, the fallback's taken
    where it abstained or failed (`judgement._merge`), and how long the
    judgement took as the live port would return it."""

    def __init__(self, legs):
        self.legs = legs
        self.elapsed_ms: list[int] = []

    async def _attempt(self, task, inputs, leg, role) -> dict[str, Any]:
        got = await leg.ask(task, inputs)
        if not isinstance(got, judgement.LegAnswer):
            return {"answers": None}
        checked, _ = judgement.check_answer(task, got)
        if checked is None:
            return {"answers": None}
        return {"answers": {q.id: {**judgement.decide(q, checked[q.id], task.floor[role]), "leg": role}
                            for q in task.questions}}  # fmt: skip

    async def judge(self, task, inputs, *, task_id, ref, dsn=None):
        started = time.monotonic()
        primary, fallback = (self.legs[n] for n in judgement.route(task))
        second = asyncio.ensure_future(self._attempt(task, inputs, fallback, "fallback"))
        first = await self._attempt(task, inputs, primary, "primary")
        if judgement._need_fallback(task, first):
            attempts = [first, await second]
        else:
            attempts = [first, {"answers": None}]
            second.cancel()
        self.elapsed_ms.append(round((time.monotonic() - started) * 1000))
        answers, _ = judgement._merge(task, attempts)
        action = {q: "caution" if a["decision"] in ("caution", "abstain") else "proceed"
                  for q, a in (answers or {}).items()}  # fmt: skip
        return judgement.Judgement("replay", task.site, answers is not None, answers or {}, action, (), None,
                                   None, 0, ())  # fmt: skip


class Recorded:
    """A recorded send's context for `one`: its turn's transcript lines and
    what was scheduled behind it then."""

    def __init__(self, c: dict[str, Any]):
        self.task_id, self.dsn = "replay", None
        self.at = datetime.fromisoformat(c["turn_at"]) if c.get("turn_at") else None
        self.before = datetime.fromisoformat(c["before_at"]) if c.get("before_at") else None
        self._lines, self._backed = c.get("lines") or [], any((c.get("backing") or {}).values())

    async def lines(self) -> list[str]:
        return self._lines

    async def backed(self) -> bool:
        return self._backed


async def replay(cases: list[dict[str, Any]], legs) -> list[dict[str, Any]]:
    """The check on recorded sends (`gather` cases: `id`, `group`,
    `action_type`, `text`, `turn_at`, `before_at`, `lines`, `backing`), each
    with its result, problems, labels and the delay the check added."""
    out = []
    for c in cases:
        port = Direct(legs)
        m = {"name": c["id"], "action_type": c["action_type"], "text": c["text"]}
        started = time.monotonic()
        try:
            got = await asyncio.wait_for(one(port, Recorded(c), m, {"replay": c["id"]}), BUDGET_S)
        except TimeoutError:
            got = {"labels": None, "problems": [], "unjudged": True}
        delay = round((time.monotonic() - started) * 1000)
        result = "unjudged" if got.get("unjudged") else "back" if got["problems"] else "pass"
        out.append({"id": c["id"], "group": c.get("group"), "result": result, "problems": got["problems"],
                    "labels": got["labels"], "delay_ms": delay, "calls": len(port.elapsed_ms)})  # fmt: skip
    return out


# -- report -----------------------------------------------------------------------------------


def _pct(values: list[int], q: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


async def report(conn, since: str | None = None) -> dict[str, Any]:
    """Each chat's checks, by result, and the delay a check added, p50 and
    p95: on checks whose every message was simple with no promise or claim,
    and on the rest."""
    rows = await (
        await conn.execute(
            "SELECT task_id, payload FROM events WHERE type = %s AND at >= %s ORDER BY id",
            (ROW, since or "2026-12-30"),
        )
    ).fetchall()
    chats: dict[str, dict[str, int]] = {}
    simple, rest = [], []
    for task_id, p in rows:
        b = await tasks.brief(conn, task_id)
        key = f"{b.chat['channel']}:{b.chat['chat_id']}" if b.chat else task_id
        counts = chats.setdefault(key, {})
        for m in p.get("messages") or ():
            counts[m.get("result")] = counts.get(m.get("result"), 0) + 1
        plain = all(m.get("labels") and all(v == "proceed" for v in m["labels"].values())
                    for m in p.get("messages") or ())  # fmt: skip
        (simple if plain else rest).append(p.get("elapsed_ms") or 0)
    return {
        "chats": chats,
        "delay_ms": {
            "simple": {"n": len(simple), "p50": _pct(simple, 0.5), "p95": _pct(simple, 0.95)},
            "rest": {"n": len(rest), "p50": _pct(rest, 0.5), "p95": _pct(rest, 0.95)},
        },
    }
