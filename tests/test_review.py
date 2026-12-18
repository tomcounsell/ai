"""The nightly review (routines/review, docs/plans/f5683c8d-nightly-review.md):
each Mac reports its open items to the sessions that hear them, once a
night; an ended session's waits are handed to its chat's live session once;
a chat of a project placed on another Mac is never opened here, its items
relayed where this Mac has no operator session."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from core import db, intake, ledger, notices, record, routines, tasks, workspace
from routines.review import runner as review
from tests import bridges
from tests.test_board import ask
from tests.test_record import _wakes, session_brief

pytestmark = pytest.mark.spend(usd=0)

SPEC = 'name = "{name}"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\nchats = [{chats}]\n{more}'
TOM, TEAM, ORPHAN, READ = bridges.OPERATOR_CHAT, "-1001", "-1003", "-1004"
FAR, FAR_ORPHAN = "-2001", "-2002"


def specs(tmp_path) -> None:
    here = ", ".join(f'"telegram:{c}"' for c in (TOM, TEAM, ORPHAN, READ))
    (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=here, more=""))
    far = ", ".join(f'"telegram:{c}"' for c in (FAR, FAR_ORPHAN))
    (tmp_path / "projects" / "far.toml").write_text(
        SPEC.format(name="far", chats=far, more='machine = "m-far"\n')
    )


async def end(conn, task_id: str) -> None:
    await ledger.append(conn, task_id, "task.ended", {"by": "kernel", "kind": "step", "reason": "limit"})


async def reports(conn, like: str) -> list[tuple[str, dict]]:
    rows = await (
        await conn.execute(
            "SELECT task_id, payload FROM events WHERE type = 'child.reported' AND payload->>'about_key' LIKE %s "
            "ORDER BY id",
            (like,),
        )
    ).fetchall()
    return [(t, p) for t, p in rows]


def context(conn, now: datetime) -> routines.Context:
    return routines.Context(conn=conn, routine=routines.load("review"), objective="obj", now=now, last=None)


def test_each_open_item_reaches_its_hearer_once_a_night_with_its_deadline(fresh, tmp_path, monkeypatch):
    relayed: list[tuple[str, dict]] = []

    async def relay(mac, body):
        relayed.append((mac, body))

    with bridges.operator(tmp_path):
        specs(tmp_path)
        monkeypatch.setattr(intake, "operator_session", lambda conn: _none())

        async def go():
            async with await db.connect(fresh) as conn:
                t: dict[str, str] = {}
                t["old"] = await tasks.start(conn, session_brief("a", TEAM, tmp_path / "old"))
                await _wakes(conn, t["old"], "1600.1", "Tom: the Meet build, go or no-go?")
                await end(conn, t["old"])
                t["tom"] = await tasks.start(conn, session_brief("a", TOM, tmp_path / "tom"))
                t["team"] = await tasks.start(conn, session_brief("a", TEAM, tmp_path / "team"))
                await _wakes(conn, t["team"], "1700.1", "waits on Kim: the pricing copy")
                t["orphan"] = await tasks.start(conn, session_brief("a", ORPHAN, tmp_path / "orphan"))
                await _wakes(conn, t["orphan"], "1800.1", "Tom: the logo?")
                await end(conn, t["orphan"])
                t["read"] = await tasks.start(conn, session_brief("a", READ, tmp_path / "read"))
                await end(conn, t["read"])
                t["far"] = await tasks.start(conn, session_brief("far", FAR, tmp_path / "far"))
                t["far_old"] = await tasks.start(conn, session_brief("far", FAR_ORPHAN, tmp_path / "farold"))
                await _wakes(conn, t["far_old"], "1900.1", "Tom: rotate the key?")
                await end(conn, t["far_old"])
                kids = {
                    "on_tom": (t["tom"], "a"), "on_kim": (t["team"], "a"), "fresh": (t["team"], "a"),
                    "under_read": (t["read"], "a"), "far_kid": (t["far_old"], "far"),
                }  # fmt: skip
                for k, (parent, project) in kids.items():
                    t[k] = await tasks.start_child(
                        conn, parent, instruction=f"{k} work", project={"name": project}
                    )
                t["routine"] = await tasks.start(
                    conn, tasks.Brief(instruction="r", project={"name": "a"}, routine="x")
                )
            for k in ("on_tom", "on_kim", "under_read", "far_kid", "routine"):
                await ask(fresh, t[k], f"{k}: go ahead?")
            async with await db.connect(fresh) as conn:
                spec = workspace.Spec.load("a")
                before = {
                    w.get("session")
                    for w in await record.waits(conn, spec, await record.reach(conn, spec), {})
                }
                read_hearer = await notices.hears(conn, t["under_read"], "question")
                read_open = await intake.chat_session(conn, "telegram", READ)
                now = datetime.now(UTC) + timedelta(hours=10)
                run = review.runner(relay=relay)
                first = await run(context(conn, now))
                again = await run(context(conn, now))
                after = {
                    w.get("session")
                    for w in await record.waits(conn, spec, await record.reach(conn, spec), {})
                }
                got = await reports(conn, "review:%") + await reports(conn, "wakes:%")
                opened = await intake.chat_session(conn, "telegram", ORPHAN)
                far_opened = await intake.chat_session(conn, "telegram", FAR_ORPHAN)
                far_kid_stopped = await tasks.is_stopped(conn, t["far_kid"])
                later = await run(context(conn, now + timedelta(days=1)))
                return (
                    t,
                    before,
                    read_hearer,
                    read_open,
                    first,
                    again,
                    after,
                    got,
                    opened,
                    far_opened,
                    far_kid_stopped,
                    later,
                )

        (
            t,
            before,
            read_hearer,
            read_open,
            first,
            again,
            after,
            got,
            opened,
            far_opened,
            far_stopped,
            later,
        ) = asyncio.run(go())

    # Reading the waits and the hearer opens no session: a task under an ended session reads that session.
    assert read_hearer == t["read"] and read_open is None
    assert t["old"] in before and t["orphan"] in before
    by = {
        (p.get("from"), p["about_key"].split(":")[0]): (hearer, p) for hearer, p in got if not p.get("quiet")
    }
    day = "review"
    # A waiting task: from the task, on its session, its child_id set, not quiet.
    hearer, p = by[(t["on_tom"], day)]
    assert hearer == t["tom"] and p["child_id"] == t["on_tom"] and p["kind"] == "review"
    assert "9 of Tom's working hours" in p["text"] and "of Tom's working hours;" in p["text"]
    assert "A one-way door keeps waiting past its deadline" in p["text"]
    hearer, p = by[(t["on_kim"], day)]
    assert hearer == t["team"] and "deadline unless it states one: 24 h (not yet)" in p["text"]
    # A fresh task and a routine's run get none.
    assert (t["fresh"], day) not in by and (t["routine"], day) not in by
    # A live session with a post wait: from itself, no child_id.
    hearer, p = by[(t["team"], day)]
    assert (
        hearer == t["team"]
        and p["child_id"] is None
        and "1700.1" in p["text"]
        and "waits on Kim" in p["text"]
    )
    # A live session of a project placed elsewhere: told to hand on and end, with no waits.
    hearer, p = by[(t["far"], day)]
    assert hearer == t["far"] and "placed on m-far" in p["text"] and "stop.md" in p["text"]
    # An ended session's waits: to its chat's live session, or one opened here for a project placed here.
    hearer, p = by[(t["old"], "wakes")]
    assert hearer == t["team"] and "1600.1" in p["text"] and "now yours" in p["text"]
    hearer, p = by[(t["orphan"], "wakes")]
    assert opened is not None and hearer == opened and opened != t["orphan"]
    assert t["old"] not in after and t["orphan"] not in after and t["team"] in after
    # Another Mac's project with no operator session here: relayed, its task stopped, no session opened.
    assert far_opened is None and far_stopped
    assert sorted((mac, b["about_key"].split(":")[0], b["about_key"].rsplit(":", 1)[1]) for mac, b in relayed) == [
        ("m-far", "review", t["far_kid"]), ("m-far", "wakes", t["far_old"])]  # fmt: skip
    assert all(b["project"] == "far" and b["from"] == "m-test" for _, b in relayed)
    assert first.outcome == "finished" and again.outcome == "nothing_due"
    # The next night reports again, never an ended session's waits twice.
    assert later.outcome == "finished"


async def _none():
    return None


def test_an_ended_report_of_another_macs_project_opens_no_session_here(fresh, tmp_path, monkeypatch):
    with bridges.operator(tmp_path):
        specs(tmp_path)
        monkeypatch.setattr(intake, "operator_session", lambda conn: _none())

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("far", FAR_ORPHAN, tmp_path / "s"))
                b = await tasks.brief(conn, s)
                await end(conn, s)
                got = await notices.live(conn, b, opening=True, ended=True)
                return got, await intake.chat_session(conn, "telegram", FAR_ORPHAN)

        assert asyncio.run(go()) == (None, None)


def test_a_relayed_item_reaches_the_projects_first_chat_once(fresh, tmp_path):
    with bridges.operator(tmp_path), bridges.configure(machine="m-far"):
        specs(tmp_path)

        async def go():
            async with await db.connect(fresh) as conn:
                body = {"project": "far", "from": "m-test", "about_key": "review:2026-12-19:abc", "text": "x"}
                made = [await review.relayed(conn, body), await review.relayed(conn, body)]
                session = await intake.chat_session(conn, "telegram", FAR)
                return made, session, await reports(conn, "review:2026-12-19:abc")

        made, session, got = asyncio.run(go())
    assert made == ["review:2026-12-19:abc", None]
    ((hearer, p),) = got
    assert hearer == session and p["from"] == "review:m-test" and p["kind"] == "review" and p["stream"]
