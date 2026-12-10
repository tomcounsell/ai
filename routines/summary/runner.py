"""The `summary` routine: a page per project on where it stands, rebuilt
on a night after work on it, on top of the previous summary (Macro's
nightly memory, issue #3679), for Valor's own sessions (Tom, 2026-11-16:
not posted to the team or to Tom).

For each `Spec.here()`, the window is the Bangkok days after the last
summary's `through` (at most `DAYS` back) to yesterday, and its material
is the record over the project's reach: each day's deliveries, merges and
ended reports first and whole (`reports`), then its blocks (`record.blocks`:
the hours, the instructions of the tasks worked on, and what their turns
said), cut to what `MATERIAL` leaves, with a line where a day is cut. A project with no block in its window gets no call and no row, so a
quiet week adds nothing; no project with one starts no run.

Otherwise one run, and per project one call on the routine's seat through a
gateway this runner starts, metered on the run, given the previous summary
and the window. Its reply is a `summary.written` row on the run (`project`,
`through`, `text`); the latest is the one each of the project's sessions'
Briefs carries (`core/record.py`, `summary`). A failed call is
`summary.unwritten`, so `through` stays and the next night covers the days
again; the other projects go on.
"""

import asyncio
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from core import ledger, outcomes, record, routines, tasks, workspace
from core.gateway import ClaudeLogin, Gateway, Unanswered, ask
from core.record import TZ, Block
from core.routines import Context, Ran
from core.settings import resolve_model, settings

DAYS = 7
SAID, MATERIAL, PREVIOUS = 1500, 40000, 12000
SYSTEM = """You keep Valor's private summary of one project: what Valor, an AI developer and the project's ops lead, reads first when it starts work on the project. You are given the previous summary and the record of the work since. Write the new summary in markdown, about one page, and nothing else.

## Where it stands
Rewritten each time: the open work and its stage, what is waiting on whom and since when, the decisions in force and their reasons, and how Tom wants things done on this project. Keep what is still true, drop what the record no longer supports, and leave out detail a search of the record finds when needed. State only what the material says; never guess a role, a date or a reason.

## Progress
Entries newest first, each headed by its date or date range (YYYY-MM-DD, or YYYY-MM-DD to YYYY-MM-DD), each as long as the progress in it is large. A day that delivered, merged or decided something gets its own entry. A day of little progress joins the latest entry when that entry is a stretch of little progress begun within seven days; otherwise it starts one. Never one entry per day for its own sake. Compress older entries to a line or two; drop what is no longer worth knowing."""


def _window(through: date | None, today: date) -> tuple[date, date]:
    first = today - timedelta(days=DAYS)
    if through is not None:
        first = max(first, through + timedelta(days=1))
    return first, today - timedelta(days=1)


CUT = "[cut: {n} of {m} characters of this day's record not shown; its deliveries, merges and ended reports are whole above]"


async def reports(conn, task_ids: list[str], first: date, last: date) -> dict[date, list[str]]:
    """Each Bangkok day's deliveries (`task.delivered`'s summary), merges
    (`outcomes.merges`, read over the task's whole ledger, since a merge's
    intent can predate the window) and ended reports (`task.ended`, its
    text or reason) of `task_ids` in the window, in time order."""
    lo, hi = record._midnight(first), record._midnight(last + timedelta(days=1))
    found = await (
        await conn.execute(
            "SELECT DISTINCT task_id FROM events WHERE task_id = ANY(%s) AND at >= %s AND at < %s "
            "AND type IN ('task.delivered', 'task.ended', 'effect.outcome')",
            (task_ids, lo, hi),
        )
    ).fetchall()
    dated: list[tuple[datetime, str]] = []
    for (t,) in found:
        rows = await ledger.read(conn, t)
        for r in rows:
            p, at = r["payload"], r["at"].astimezone(TZ)
            if not lo <= at < hi:
                continue
            if r["type"] == "task.delivered":
                dated.append(
                    (at, f"Task {t} delivered ({p.get('outcome')}) at {at:%H:%M}: {p.get('summary') or ''}")
                )
            elif r["type"] == "task.ended":
                said = p.get("text") or p.get("reason") or ""
                dated.append((at, f"Task {t} ended ({p.get('kind')}) at {at:%H:%M}: {said}"))
        for m in outcomes.merges(rows):
            at = datetime.fromisoformat(m["merged_at"]).astimezone(TZ)
            if lo <= at < hi:
                sha = m["squash_sha"] or m["head_sha"]
                dated.append((at, f"Task {t} merged {sha} to {m['target_branch']} at {at:%H:%M}"))
    days: dict[date, list[str]] = {}
    for at, line in sorted(dated, key=lambda x: x[0]):
        days.setdefault(at.date(), []).append(line)
    return days


def material(
    previous: dict[str, Any] | None,
    first: date,
    last: date,
    found: list[Block],
    bodies,
    reported: dict[date, list[str]] | None = None,
) -> str:
    """What the call is given: the previous summary, then each day: its
    deliveries, merges and ended reports whole, then its blocks. The blocks
    share what `MATERIAL` leaves after the rest, each day an equal share
    (a short day's unused share passing on); a day cut to its share keeps
    its start and says how much was not shown (`CUT`)."""
    reported = reported or {}
    head = [f"# Previous summary (through {previous['through']})", "", previous["text"][:PREVIOUS]] if previous else [
        "# Previous summary", "", "(none: this is the first)"]  # fmt: skip
    head += ["", f"# The record from {first} to {last}"]
    worked: dict[date, list[str]] = {}
    for b in found:
        lines = worked.setdefault(b.start.date(), [])
        lines += ["", f"### {b.start:%H:%M}-{b.end:%H:%M} ({b.shown()['hours']}h)"]
        for t in b.tasks:
            body = bodies.get(t) or {}
            if not body.get("chat"):  # a chat session's instruction is its chat's id
                lines.append(f"Task {t}: {str(body.get('instruction') or '')[:SAID]}")
        lines += [s[:SAID] for s in b.said]
    days = sorted(set(worked) | set(reported))
    tops = {
        d: ["", f"## {d}"] + (["", "### Delivered, merged and ended", *reported[d]] if d in reported else [])
        for d in days
    }
    texts = {d: "\n".join(worked.get(d, [])) for d in days}
    budget = max(0, MATERIAL - len("\n".join(head)) - sum(len("\n".join(x)) for x in tops.values()))
    shares, left = {}, budget
    for i, d in enumerate(sorted(days, key=lambda d: len(texts[d]))):
        shares[d] = min(len(texts[d]), left // (len(days) - i))
        left -= shares[d]
    out = head
    for d in days:
        out += tops[d]
        text = texts[d]
        if len(text) > shares[d]:
            text = text[: shares[d]] + "\n" + CUT.format(n=len(text) - shares[d], m=len(text))
        if text:
            out.append(text)
    return "\n".join(out)


def runner(
    *,
    projects: Callable[[], list[workspace.Spec]] = workspace.Spec.here,
    claude: str | None = None,
    gateway: Callable[[str | None], Gateway] = lambda dsn: Gateway(dsn, credential=ClaudeLogin()),
):
    """The `summary` runner. `claude` and `gateway` default to the kernel's
    own; tests give theirs."""

    async def run(ctx: Context) -> Ran:
        today = ctx.now.astimezone(TZ).date()
        due = []
        for spec in projects():
            previous = await record.latest_summary(ctx.conn, spec.name)
            first, last = _window(date.fromisoformat(previous["through"]) if previous else None, today)
            bodies = await record.reach(ctx.conn, spec)
            found = await record.blocks(ctx.conn, list(bodies), first, last) if first <= last else []
            if found:
                reported = await reports(ctx.conn, list(bodies), first, last)
                due.append((spec, last, material(previous, first, last, found, bodies, reported)))
        if not due:
            return Ran(None, "nothing_due", "no project placed here had work since its summary")
        run_id = await tasks.start_child(
            ctx.conn,
            ctx.objective,
            ceiling=ctx.routine.ceiling,
            marker={"objective": ctx.routine.name},
            by="routine",
            via=f"python -m core routine {ctx.routine.name}",
            instruction=f"routine {ctx.routine.name}: {today}",
            model=resolve_model(ctx.routine.model),
            routine=ctx.routine.name,
        )
        # The calls' home, removed with the run's directory when the run
        # ends: the run is never provisioned, so reclaim never sees it.
        run_dir = Path(settings.work_dir).expanduser() / run_id
        home = run_dir / "summaries"
        home.mkdir(parents=True, exist_ok=True)
        written = []
        try:
            gw = gateway(ctx.dsn)
            await gw.start()
            base = gw.issue(run_id, "summaries")
            try:
                # The gateway records this lock as each call's holder.
                async with routines.holding(ctx.conn, f"run:{run_id}"):
                    for spec, last, text in due:
                        try:
                            said = await ask(
                                claude or settings.claude, base, home, ctx.routine.model, SYSTEM, text
                            )
                        except Unanswered as exc:
                            await ledger.append(
                                ctx.conn, run_id, "summary.unwritten", {"project": spec.name, "why": str(exc)}
                            )
                            continue
                        row = {"project": spec.name, "through": last.isoformat(), "text": said}
                        await ledger.append(ctx.conn, run_id, "summary.written", row)
                        written.append(spec.name)
                    await gw.drain(run_id)
            finally:
                await gw.close()
        finally:
            await asyncio.to_thread(workspace.rmtree, run_dir)
        return Ran(
            run_id, "finished", f"{len(written)} of {len(due)} summaries written: {', '.join(written)}"
        )

    return run
