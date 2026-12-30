"""Every routine states its purpose and a review date (docs/routines.md,
Expiry; Tom, 2026-12-28, thread 1798464597.212289, item 18): `load` reads
them, the expiry fold lists a routine past its review date apart from its
ninety days, and the expiry run puts that list to the `valor` chat's
session on the Mac that project is placed on, once."""

import asyncio
import json
from datetime import UTC, date, datetime, timedelta

import pytest

from core import db, ledger, routines
from core.routines import Refused
from tests import bridges

pytestmark = pytest.mark.spend(usd=0)

TOML = 'name = "{name}"\nrunner = "{runner}"\nceiling = "act"\nmodel = "frontier"\nmission_item = "7"\n'
TOML += 'need = ["Tom asked"]\ncreated = 2026-10-01\ninstruction = "x"\n{more}\n[schedule]\nhour = 4\n'
NOW = datetime.now(UTC)
PAST, FUTURE = (NOW - timedelta(days=3)).date(), (NOW + timedelta(days=30)).date()
CHAT = "-1009"


def routine(root, name: str, more: str = "", runner: str = "task") -> None:
    (root / name).mkdir(parents=True, exist_ok=True)
    (root / name / "routine.toml").write_text(TOML.format(name=name, runner=runner, more=more))


def reviewed(day: date) -> str:
    return f'purpose = "for a test"\nreview = {day.isoformat()}'


async def registered_long_ago(conn, name: str) -> None:
    """A registration a hundred days old, so the ninety-day rule reaches it."""
    payload = {"name": name, "ceiling": "act", "objective": f"obj-{name}", "need": [], "mission_item": "7"}
    await conn.execute(
        "INSERT INTO events (task_id, type, payload, at) VALUES ('routines', 'routine.registered', %s, %s)",
        (json.dumps(payload), NOW - timedelta(days=100)),
    )


async def swept(conn, *keys: tuple[str, str]) -> None:
    await ledger.append(
        conn, "sweep-1", "task.started", {"sweep": "expiry", "due": [{"kind": k, "id": i} for k, i in keys]}
    )


def test_load_reads_purpose_and_review_and_refuses_a_review_that_is_not_a_date(tmp_path):
    routine(tmp_path, "a", reviewed(PAST))
    routine(tmp_path, "b")
    routine(tmp_path, "c", 'review = "soon"')
    routine(tmp_path, "d", "purpose = 3")
    a = routines.load("a", tmp_path)
    assert (a.purpose, a.review) == ("for a test", PAST)
    assert (routines.load("b", tmp_path).purpose, routines.load("b", tmp_path).review) == (None, None)
    with pytest.raises(Refused, match="review is a date"):
        routines.load("c", tmp_path)
    with pytest.raises(Refused, match="purpose is text"):
        routines.load("d", tmp_path)


def test_every_routine_in_the_checkout_states_a_purpose_and_a_review_date():
    # Presence and type only: a date passing never turns the suite red.
    for name in routines.names():
        r = routines.load(name)
        assert r.purpose and isinstance(r.purpose, str), name
        assert isinstance(r.review, date), name


def test_a_review_listing_and_a_ninety_day_listing_never_hide_each_other(fresh, tmp_path):
    root = tmp_path / "routines"
    routine(root, "a", reviewed(PAST))
    routine(root, "d", reviewed(PAST))
    routine(root, "later", reviewed(FUTURE))
    routine(root, "none")
    routine(root, "expiry", reviewed(PAST), runner="expiry")
    with bridges.operator(tmp_path, routines_dir=str(root)):

        async def go():
            async with await db.connect(fresh) as conn:
                for name in ("a", "d", "expiry"):
                    await registered_long_ago(conn, name)
                # Guards are tests/test_guard_terms.py's: their dates pass while this file stands still.
                found = {
                    (i["kind"], i["id"])
                    for i in (await routines.due(conn, NOW))["items"]
                    if i["kind"] != "guard"
                }
                assert found == {
                    ("routine", "a"), ("routine", "d"),
                    ("review", f"a@{PAST}"), ("review", f"d@{PAST}"), ("review", f"expiry@{PAST}"),
                }  # fmt: skip
                # A recent sweep listed a's ninety days and d's review date.
                await swept(conn, ("routine", "a"), ("review", f"d@{PAST}"))
                found = {(i["kind"], i["id"]) for i in (await routines.due(conn, NOW))["items"]}
                assert ("review", f"a@{PAST}") in found and ("routine", "a") not in found
                assert ("routine", "d") in found and ("review", f"d@{PAST}") not in found
                # d's date moved and passed again: listed, well within ninety days.
                moved = PAST + timedelta(days=1)
                routine(root, "d", reviewed(moved))
                found = {(i["kind"], i["id"]) for i in (await routines.due(conn, NOW))["items"]}
                assert ("review", f"d@{moved}") in found

        asyncio.run(go())


def test_the_expiry_run_puts_review_dates_to_the_valor_chat_once_and_only_where_valor_is_placed(
    fresh, tmp_path
):
    root = tmp_path / "routines"
    routine(root, "a", reviewed(PAST))
    routine(root, "old")
    routine(root, "expiry", reviewed(FUTURE), runner="expiry")
    spec = tmp_path / "projects" / "valor.toml"
    with bridges.operator(tmp_path, routines_dir=str(root)):
        spec.write_text(
            f'name = "valor"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\nchats = ["telegram:{CHAT}"]\n'
        )

        async def reports(conn) -> list[dict]:
            rows = await (
                await conn.execute("SELECT payload FROM events WHERE type = 'child.reported' AND payload->>'kind' = 'expiry' "
                "AND payload->>'about_key' NOT LIKE 'expiry:guard:%'")
            ).fetchall()  # fmt: skip
            return [r[0] for r in rows]

        def ctx(conn) -> routines.Context:
            return routines.Context(
                conn=conn, routine=routines.load("expiry"), objective="obj-expiry", now=NOW, last=None
            )

        async def go():
            async with await db.connect(fresh) as conn:
                await registered_long_ago(conn, "old")
                ran = await routines.expiry_runner(ctx(conn))
                # The summary renders a ninety-day item and a review item side by side.
                assert (
                    "- routine old:" in ran.summary
                    and f"- review a: past its review date {PAST}" in ran.summary
                )
                assert "purpose: for a test" in ran.summary
                made = await reports(conn)
                assert (
                    len(made) == 1
                    and f"a@{PAST}" in made[0]["about_key"]
                    and "old" not in made[0]["about_key"]
                )
                assert "Routines past their review date" in made[0]["text"] and not made[0].get("quiet")
                await routines.expiry_runner(ctx(conn))
                assert len(await reports(conn)) == 1  # the same list, once
                # Only ninety-day items: the record only, no report.
                routine(root, "a")
                await routines.expiry_runner(ctx(conn))
                assert len(await reports(conn)) == 1
                # The valor project on another Mac: listed here, reported there.
                routine(root, "a", reviewed(PAST - timedelta(days=1)))
                spec.write_text(spec.read_text() + 'machine = "m-far"\n')
                ran = await routines.expiry_runner(ctx(conn))
                assert "- review a:" in ran.summary and len(await reports(conn)) == 1

        asyncio.run(go())
