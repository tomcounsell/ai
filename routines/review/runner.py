"""The `review` routine: each night every Mac reports its open items to the
sessions that hear them, which decide each one (Tom, 2026-12-18: "a daily
routine that reviews the active threads (each machine reviews its own) and
decides whether it should stay open or not"; "Valor closes because he has
the context needed to decide"; docs/plans/f5683c8d-nightly-review.md).

It reads this Mac's record for every spec, wherever it is placed (this
Mac's ledger holds tasks of other Macs' projects too), and writes `review`
reports (`notices.request`, about key `review:<Bangkok date>`), starting no
turn of its own:

- each open task that is no chat session, call or routine run, waiting on a
  question or with no row for `QUIET`: from the task, so its hearer may
  answer, steer or stop it;
- each live chat session with a pending wake on a post, or whose project is
  placed on another Mac: from itself, its waits listed;
- each ended chat session still holding wakes on posts, once ever
  (`wakes:<id>`): from it, so the chat's live session hears it
  (`notices.live`) and sets again what is still open; `record.waits` lists
  them no more.

Each item gives what the session needs to act on its deadline (the stated
one, else `TOM_HOURS` of Tom's working hours for a wait on Tom, `ANY_HOURS`
for anyone else). A report's hearer is found first, opening a chat's session
where one is needed, and then every report is written in one transaction,
so each session takes one turn on all of its items. A chat of a project
placed on another Mac is never opened here (`notices.live`): its item is
the operator session's, and where this Mac has none, it is relayed over ssh
to the project's Mac (`relay`, `python -m core review-relay`), whose first
chat's session hears it there, and a relayed task is stopped here.
"""

import json
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from core import intake, ledger, machine, notices, record, remote, tasks, todo, workspace
from core.machine import State
from core.record import TZ
from core.routines import Context, Ran
from core.settings import settings

QUIET = timedelta(days=1)
TOM_HOURS, ANY_HOURS = 9, 24
HEAD = (
    'Nightly review, {day}: decide each item below as your instructions\' "The nightly review" says. '
    'Close what is settled (`valor-record act stop --by valor --via "nightly review"`, or `drop` its '
    "wake); hand on what belongs to another Mac's project; past its deadline, answer a two-way door with "
    'its stated default (`valor-record act answer --by valor --via "nightly review"`) and say so where '
    "it was asked; keep a wait on Tom as his Desk row; remind anyone else in their DM. A one-way door keeps "
    'waiting past its deadline, and "keep waiting" is never a default. Post nothing tonight unless an '
    "item needs it now."
)

Relay = Callable[[str, dict[str, Any]], Awaitable[None]]


async def ssh_relay(mac: str, body: dict[str, Any]) -> None:
    """The item to `mac`'s kernel (`python -m core review-relay`)."""
    status, out = await remote.ssh(
        remote.host(mac), f"{remote.KERNEL} review-relay", json.dumps(body).encode()
    )
    if status != 0:
        raise RuntimeError(f"{mac}: {out.strip()[-300:]}")


def waited(at: datetime, now: datetime, on_tom: bool) -> str:
    """The hours waited and the deadline the session acts on."""
    w = record._waited(at, now)
    if on_tom:
        past = w["tom_working_hours"] >= TOM_HOURS
        return (
            f"waited {w['hours']} h, {w['tom_working_hours']} of Tom's working hours; deadline unless it "
            f"states one: {TOM_HOURS} of Tom's working hours ({'past' if past else 'not yet'})"
        )
    past = w["hours"] >= ANY_HOURS
    return f"waited {w['hours']} h; deadline unless it states one: {ANY_HOURS} h ({'past' if past else 'not yet'})"


def _placed(spec: workspace.Spec | None) -> str:
    """Where the project is placed, when not here."""
    if spec is None or spec.placed_here:
        return ""
    return f"Project {spec.name} is placed on {spec.machine or settings.default_machine}, not this Mac. "


async def _task_item(
    conn, task_id: str, rows: list[dict[str, Any]], f: machine.Fold, now: datetime
) -> str | None:
    """A non-chat task's item, or None when it is not one to review."""
    b = await tasks.brief(conn, task_id)
    if b.chat or any("call" in r["payload"] for r in rows[:1] if r["type"] == "task.started"):
        return None
    if await tasks.routine_of(conn, task_id) is not None:
        return None
    last = max((r["at"] for r in rows if not ledger.quiet(r)), default=rows[0]["at"])
    asked = next(
        (
            r
            for r in rows
            if r["type"] == "question.asked" and r["payload"].get("question_id") == f.open_question
        ),
        None,
    )
    waiting = f.state is State.WAITING and asked is not None
    if not waiting and now - last < QUIET:
        return None
    lines = [
        f"Task {task_id} ({_placed(notices._spec(b))}state {f.state.value}): {notices.short(b.instruction, 200) or ''}",
        f"Started {rows[0]['at'].astimezone(TZ):%Y-%m-%d %H:%M}, last row {last.astimezone(TZ):%Y-%m-%d %H:%M} Bangkok.",
    ]
    if waiting:
        hearer = await notices.hears(conn, task_id, "question")
        heard = (await tasks.brief(conn, hearer)).chat if hearer else None
        on_tom = heard is None or todo.toms(f"{heard['channel']}:{heard['chat_id']}")
        lines += [
            f"Open question, asked {asked['at'].astimezone(TZ):%Y-%m-%d %H:%M} Bangkok, "
            + waited(asked["at"], now, on_tom)
            + ":",
            str(asked["payload"].get("text") or ""),
        ]
    return "\n".join(lines)


def _post_line(w: dict[str, Any], now: datetime) -> str:
    on_tom = todo.toms(w["chat"]) or todo._mentions_tom(w["note"])
    due = f", due {w['due'].astimezone(TZ):%Y-%m-%d %H:%M}" if w.get("due") else ""
    return "\n".join(
        x
        for x in (
            (
                f"- Wait on post {w['post']} ({w['status']}) in {w['room'] or w['chat']}, "
                f"set {w['since'].astimezone(TZ):%Y-%m-%d %H:%M} Bangkok{due}; {waited(w['since'], now, on_tom)}"
            ),
            w.get("link") and f"  {w['link']}",
            "  note: " + " ".join(str(w["note"] or "").split())[:600],
        )
        if x
    )


def runner(*, relay: Relay = ssh_relay):
    """The `review` runner; tests give their own `relay`."""

    async def run(ctx: Context) -> Ran:
        conn, now = ctx.conn, ctx.now
        day = now.astimezone(TZ).date().isoformat()
        head = HEAD.format(day=day)
        # (reporter, about key, text)
        items: list[tuple[str, str, str]] = []
        found = await tasks.open_ids(conn)
        for task_id, rows, f in found:
            said = await _task_item(conn, task_id, rows, f, now)
            if said:
                items.append((task_id, f"review:{day}", said))
        posts: dict[str, list[dict[str, Any]]] = {}
        for spec in workspace.Spec.all():
            reach = await record.reach(conn, spec)
            for w in await record.waits(conn, spec, reach, {}):
                if w["kind"] == "post":
                    posts.setdefault(w["session"], []).append(w)
        sessions = [
            t
            for t, _, _ in found
            if ((await tasks.brief(conn, t)).chat or {}).get("channel") not in (None, "meet")
        ]
        for session in dict.fromkeys([*posts, *sessions]):
            b = await tasks.brief(conn, session)
            spec = notices._spec(b)
            ended = machine.fold(await ledger.read(conn, session)).state in tasks.TERMINAL
            if not posts.get(session) and (ended or spec is None or spec.placed_here):
                continue
            lines = [_post_line(w, now) for w in posts.get(session, [])]
            if ended:
                text = (
                    f"Session {session} of this chat ended holding these waits; they are now yours: set "
                    "again those still open, drop the rest.\n" + "\n".join(lines)
                )
                items.append((session, f"wakes:{session}", text))
            else:
                where = _placed(spec)
                if where:
                    where += "Drop your wakes, hand on what is still open, and end with stop.md unless the chat is still talking."
                items.append(
                    (
                        session,
                        f"review:{day}",
                        "\n".join(x for x in (where, "Your waits:" if lines else "", *lines) if x),
                    )
                )
        heard: list[tuple[str, str, str, str | None]] = []
        relayed = stopped = 0
        for reporter, key, text in items:
            if await notices._made(conn, reporter, key):
                continue
            hearer = await notices.hears(conn, reporter, "review", opening=True)
            b = await tasks.brief(conn, reporter)
            spec = notices._spec(b)
            if hearer is None and spec is not None and not spec.placed_here:
                mac = spec.machine or settings.default_machine
                try:
                    await relay(mac, {"project": spec.name, "from": settings.machine,
                                      "about_key": f"{key}:{reporter}", "text": f"{head}\n\n{text}"})  # fmt: skip
                except Exception as exc:  # noqa: BLE001 - tried again the next night
                    print(f"review: relaying {reporter} to {mac} failed: {exc}")
                    continue
                relayed += 1
                if not b.chat:
                    await tasks.stop(conn, reporter, reason=f"handed to {mac} by the nightly review",
                                     by="valor", via="nightly review")  # fmt: skip
                    stopped += 1
            heard.append((reporter, key, text, hearer))
        async with conn.transaction():
            made = [
                await notices.request(
                    conn, reporter, kind="review", about_key=key, text=f"{head}\n\n{text}", session=hearer
                )
                for reporter, key, text, hearer in heard
            ]
        told = len({h for *_, h in heard if h})
        summary = f"{sum(1 for m in made if m)} items to {told} sessions" + (
            f"; {relayed} relayed, {stopped} stopped here" if relayed else ""
        )
        return Ran(None, "finished" if heard else "nothing_due", summary)

    return run


async def relayed(conn, body: dict[str, Any]) -> str | None:
    """`python -m core review-relay`: an item another Mac's review relayed,
    as a `review` report on this project's first chat's session (opened
    when it has none) from that Mac's review stream; None when the project
    is not placed here or has no chat."""
    spec = workspace.Spec.load(body["project"])
    if not spec.placed_here or not spec.chats:
        return None
    channel, _, chat_id = spec.chats[0].partition(":")
    session = await intake.session_for(conn, channel, chat_id, spec)
    return await notices.request(conn, f"review:{body['from']}", kind="review", about_key=body["about_key"],
                                 text=body["text"], session=session)  # fmt: skip
