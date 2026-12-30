"""Guard terms (Tom, 2026-12-30, message 1798610083.188839;
docs/plans/03b3580b-guard-terms.md): every guard is permanent or a trial; a
permanent one never expires; a trial one that fires renews (the Homebrew
hold's `watch.held` rows count); each quiet trial guard goes to the `valor`
session as its own report, once a period; and `migrate` withdraws the
correction 1 it seeded."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from core import corrections, db, guards, ledger, machine, routines, tasks
from core.settings import settings
from tests import bridges

pytestmark = pytest.mark.spend(usd=0)

PERMANENT = {
    "send.sessions_only",
    "mail.sessions_only",
    "mail.listed_senders",
    "web.agent_only",
    "update.room",
    "answer.verbatim",
    "answer.reach",
}
TRIAL = {g["guard_id"] for g in guards.SEEDED} - PERMANENT
AT = datetime(2027, 4, 1, tzinfo=UTC)  # past every trial guard's expiry
CHAT = "-1010"


def test_every_guard_has_its_term_by_what_is_at_stake():
    assert {g["guard_id"]: g["term"] for g in guards.SEEDED} == {
        **{g: "permanent" for g in PERMANENT},
        **{g: "trial" for g in TRIAL},
    }
    assert len(TRIAL) == 6 and "nightly.hold" in TRIAL and "build.restated" in TRIAL


async def guard_ids(conn, now) -> set[str]:
    return {i["id"] for i in (await routines.due(conn, now))["items"] if i["kind"] == "guard"}


async def at(conn, kind: str, payload: dict, when: datetime, task: str = "obj-watch") -> None:
    await conn.execute(
        "INSERT INTO events (task_id, type, payload, at) VALUES (%s, %s, %s, %s)",
        (task, kind, json.dumps(payload), when),
    )


def test_a_permanent_guard_never_falls_due_and_a_trial_one_renews_when_it_fires(fresh):
    async def go():
        async with await db.connect(fresh) as conn:
            # Years past any date, never fired: no permanent guard is listed.
            assert await guard_ids(conn, AT + timedelta(days=3650)) == TRIAL
            assert await guard_ids(conn, AT) == TRIAL
            # A trial guard that fired on Tom's work within ninety days is not due.
            task = await tasks.start(
                conn, tasks.Brief(instruction="chat", chat={"channel": "slack", "chat_id": "T/C"})
            )
            await at(
                conn,
                "critique.decided",
                {"guard_id": machine.GUARD_CRITIQUE, "verdict": "sound"},
                AT - timedelta(days=10),
                task,
            )
            # The Homebrew hold's hold, a hundred days ago, is a firing too long ago...
            await at(conn, "watch.held", {"host": "m2", "detail": "db down"}, AT - timedelta(days=100))
            assert await guard_ids(conn, AT) == TRIAL - {machine.GUARD_CRITIQUE}
            # ...and ten days ago renews it, though the watch is a routine.
            await at(conn, "watch.held", {"host": "m2", "detail": "db down"}, AT - timedelta(days=10))
            assert await guard_ids(conn, AT) == TRIAL - {machine.GUARD_CRITIQUE, "nightly.hold"}
            listed = {i["id"]: i for i in (await routines.due(conn, AT + timedelta(days=95)))["items"]}
            assert listed["nightly.hold"]["last_firing"] == (AT - timedelta(days=10)).date().isoformat()

    asyncio.run(go())


def test_the_grader_guards_taken_out_never_fall_due_though_the_ledger_holds_their_rows(fresh):
    """Tom, 2026-12-30, message 1798619501.978789: grader.start and
    grader.finish are withdrawn by leaving the seed; their old rows stay."""

    async def go():
        async with await db.connect(fresh) as conn:
            assert not {"grader.start", "grader.finish"} & {g["guard_id"] for g in guards.SEEDED}
            for guard_id in ("grader.start", "grader.finish"):
                await at(
                    conn, "guard.granted",
                    {"guard_id": guard_id, "term": "trial", "granted_at": "2026-12-29", "expires": "2027-03-29"},
                    datetime(2026, 12, 30, tzinfo=UTC), guards.STREAM,
                )  # fmt: skip
            task = await tasks.start(
                conn, tasks.Brief(instruction="chat", chat={"channel": "slack", "chat_id": "T/C"})
            )
            await at(
                conn,
                "grader.noted",
                {"guard_id": "grader.start", "quiet": True},
                AT - timedelta(days=200),
                task,
            )
            for now in (AT, AT + timedelta(days=3650)):
                assert await guard_ids(conn, now) == TRIAL

    asyncio.run(go())


def test_old_grader_rows_are_quiet():
    for kind in ("grader.read", "grader.noted", "grader.taken"):
        assert ledger.quiet({"type": kind, "payload": {}})


def test_each_quiet_trial_guard_reaches_the_valor_session_once_a_period(fresh, tmp_path):
    root = tmp_path / "routines"
    (root / "expiry").mkdir(parents=True)
    (root / "expiry" / "routine.toml").write_text(
        'name = "expiry"\nrunner = "expiry"\nceiling = "act"\nmodel = "frontier"\nmission_item = "5"\n'
        'need = ["x"]\ncreated = 2026-10-01\ninstruction = "x"\npurpose = "p"\nreview = 2099-01-01\n'
        "[schedule]\nhour = 4\n"
    )
    spec = tmp_path / "projects" / "valor.toml"
    with bridges.operator(tmp_path, routines_dir=str(root)):
        spec.write_text(
            f'name = "valor"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\nchats = ["telegram:{CHAT}"]\n'
        )

        async def reports(conn) -> dict[str, dict]:
            rows = await (
                await conn.execute("SELECT payload FROM events WHERE type = 'child.reported' AND payload->>'kind' = 'expiry'")
            ).fetchall()  # fmt: skip
            return {r[0]["about_key"]: r[0] for r in rows}

        async def sweep(conn, now):
            ctx = routines.Context(
                conn=conn, routine=routines.load("expiry"), objective="obj-expiry", now=now, last=None
            )
            return await routines.expiry_runner(ctx)

        async def go():
            async with await db.connect(fresh) as conn:
                ran = await sweep(conn, AT)
                made = await reports(conn)
                assert {k.split("@")[0].removeprefix("expiry:guard:") for k in made} == TRIAL
                assert "expiry:guard:checks.test.breadth@2026-12-30#1" in made
                text = made["expiry:guard:checks.test.breadth@2026-12-30#1"]["text"]
                assert text.startswith(routines.GUARD_HEAD) and "Tom's Desk" in text and "never fired" in text
                assert "- guard checks.test.breadth:" in ran.summary
                # The same period, with a routine review now listed beside them: the review alone is new.
                (root / "expiry" / "routine.toml").write_text(
                    (root / "expiry" / "routine.toml").read_text().replace("2099-01-01", "2027-01-01")
                )
                await sweep(conn, AT + timedelta(days=1))
                again = await reports(conn)
                assert set(again) - set(made) == {"expiry:expiry@2027-01-01"}
                # A later period: each kept guard is put again, once.
                await sweep(conn, AT + timedelta(days=91))
                later = await reports(conn)
                assert len(later) == len(again) + len(TRIAL)
                await sweep(conn, AT + timedelta(days=92))
                assert len(await reports(conn)) == len(later)

        asyncio.run(go())


def owner(dsn: str):
    return psycopg.connect(
        settings.dsn(owner=True, database=psycopg.conninfo.conninfo_to_dict(dsn)["dbname"])
    )


@pytest.mark.parametrize(
    ("via", "retired"),
    [
        ("CLAUDE.md, seeded by migrate", True),  # the live ledgers' form
        ("persona/governance.md, seeded by migrate", True),
        ("chat", False),  # one Tom gave himself stays his
    ],
)
def test_migrate_withdraws_the_correction_one_it_seeded_once(fresh, via, retired):
    async def in_force() -> list[int]:
        async with await db.connect(fresh) as conn:
            return [c["number"] for c in await corrections.in_force(conn)]

    assert asyncio.run(in_force()) == []  # a fresh ledger gets no correction 1
    with owner(fresh) as conn:
        conn.execute(
            "INSERT INTO events (task_id, type, payload) VALUES (%s, 'correction.recorded', %s)",
            (
                corrections.STREAM,
                psycopg.types.json.Jsonb(
                    corrections.payload(1, "**Governance is restrained", by="tom", via=via)
                ),
            ),
        )
    name = psycopg.conninfo.conninfo_to_dict(fresh)["dbname"]
    db.migrate(name)
    db.migrate(name)
    assert asyncio.run(in_force()) == ([] if retired else [1])
    with owner(fresh) as conn:
        rows = conn.execute(
            "SELECT payload FROM events WHERE task_id = %s AND type = 'correction.withdrawn'",
            (corrections.STREAM,),
        ).fetchall()
    assert [r[0]["provenance"]["via"] for r in rows] == ([db.RETIRED_VIA] if retired else [])


def test_seed_writes_each_term_once(dsn):
    with owner(dsn) as conn:
        assert guards.seed(conn) == 0
        terms = conn.execute(
            "SELECT payload->>'guard_id', payload->>'term' FROM events WHERE type = 'guard.amended' AND payload->>'at' = %s",
            (guards.TERMS_AT,),
        ).fetchall()
    assert dict(terms) == {g["guard_id"]: g["term"] for g in guards.SEEDED} and len(terms) == len(
        guards.SEEDED
    )
