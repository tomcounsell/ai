"""A task routine's run cannot start a task from its turn, so its `Done:`
note's `FIX <routine>:<key> ...` lines start the fixes at the next firing
(`findings.harvest_runs`, the `sentry` routine's path): once per note, none
for a key a task holds, none outside the routine's prefix, none from a run
that ended without a note. Tasks start on the test database, unprovisioned.
Live spend: none."""

import asyncio
from datetime import UTC, datetime

import pytest

from core import db, routines
from tests import test_audit_routine as audit_test
from tests.test_audit_routine import ROOM, Started, _chat_of, end, holder, spec

pytestmark = pytest.mark.spend(usd=0)
here = audit_test.here  # the projects directory fixture

PH, PJ = "sentry:VALOR-PH", "sentry:VALOR-PJ"
NOTE = (
    "Done: filed #1 and #2\n"
    f"FIX {PH} week Fix #1 [VALOR-PH]: pg_ctl's wait; the fix commit closes #1.\n"
    f"FIX {PJ} week Fix #2 [VALOR-PJ]: a race.\n"
    "FIX security:acme/app:x week another routine's key\n"
)


def fire(dsn, started, hour):
    now = datetime(2026, 12, 10, hour, tzinfo=UTC)

    async def go():
        async with await db.connect(dsn) as conn:
            await routines.run(conn, "sentry", {"task": routines.task_runner}, now=now, start_project=started)
            objective = (await routines.registrations(conn, "sentry"))[-1]["objective"]
            return (await routines.runs(conn, [objective]))[-1]

    return asyncio.run(go())


def runs_of(s):
    return [c for c in s.calls if "finding" not in c["marker"]]


def test_a_runs_fix_lines_start_one_fix_each_in_the_dev_room_once(fresh, here):
    spec(here, "valor", "acme/ai", f'chats = ["slack:{ROOM}"]\nboard = "slack:{ROOM}"')
    s = Started()
    fire(fresh, s, 6)
    assert not s.fixes()
    end(fresh, runs_of(s)[0]["task"], NOTE)
    ran = fire(fresh, s, 7)
    fixes = s.fixes()
    assert [c["marker"]["finding"]["keys"] for c in fixes] == [[PH], [PJ]]
    assert "fixes started 2, held 0" in ran["summary"] and ran["run"] == runs_of(s)[1]["task"]
    assert all(c["project"] == "valor" for c in fixes)
    assert (
        "Fix #1 [VALOR-PH]" in fixes[0]["instruction"]
        and "the fix commit closes #1" in fixes[0]["instruction"]
    )
    (parent,) = {c["parent"] for c in fixes}
    assert asyncio.run(_chat_of(fresh, parent)) == ROOM
    # Read once: the next firing starts no fix again.
    fire(fresh, s, 8)
    assert len(s.fixes()) == 2
    # A later run that lists a held key again starts nothing for it.
    end(fresh, fixes[1]["task"], "Done: blocked")
    end(fresh, runs_of(s)[-1]["task"], f"Done:\nFIX {PJ} week again\n")
    ran = fire(fresh, s, 9)
    assert len(s.fixes()) == 2 and "held 1" in ran["summary"] and holder(fresh, PJ) == fixes[1]["task"]
    # Its FIXED line clears the ended task's key.
    end(fresh, runs_of(s)[-1]["task"], f"Done:\nFIXED {PJ}\n")
    ran = fire(fresh, s, 10)
    assert ran["cleared"] == [PJ] and holder(fresh, PJ) is None


def test_no_dev_room_starts_under_the_objective_and_a_run_without_a_note_starts_nothing(fresh, here):
    spec(here, "valor", "acme/ai")
    s = Started()
    fire(fresh, s, 6)
    end(fresh, runs_of(s)[0]["task"], kind="stopped")
    fire(fresh, s, 7)
    assert not s.fixes()
    end(fresh, runs_of(s)[1]["task"], NOTE)
    fire(fresh, s, 8)
    assert {c["parent"] for c in s.fixes()} == {runs_of(s)[0]["parent"]}


def test_the_sentry_instruction_asks_for_fix_lines_not_a_task_start():
    r = routines.load("sentry")
    assert r.runner == "task" and "FIX sentry:VALOR-N week" in r.instruction
    assert "start a fix task" not in r.instruction
