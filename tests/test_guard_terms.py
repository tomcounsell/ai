"""Guard terms (Tom, 2026-12-30, messages 1798628019.735069 and
1798628105.642979, and 11:20 message 1798629613.801209;
docs/plans/c7053358-model-change-review.md): each seeded guard has its
term by what it protects (permanent for clients or outsiders, a trial
otherwise, Valor's labels; Tom's correction of 2026-12-31, message
1798691661.477149) and none expires by the calendar; when the main model changes, the
expiry routine puts one review, with each guard's catches, to the `valor`
session, once per model; and `migrate` withdraws the correction 1 it seeded
(docs/plans/03b3580b-guard-terms.md)."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from core import corrections, db, guards, ledger, routines, tasks
from core import settings as settings_module
from core.settings import settings
from tests import bridges

pytestmark = pytest.mark.spend(usd=0)

AT = datetime(2027, 4, 1, tzinfo=UTC)  # past every expiry the old trial guards carried
CHAT = "-1010"


TRIAL = {"intake.underspecified", "checks.test.breadth", "critique.loop", "review.loop", "build.restated",
         "nightly.hold"}  # fmt: skip


def test_each_seeded_guard_has_its_term_by_what_is_at_stake_and_none_expires():
    """Permanent where it protects clients or outsiders, a trial otherwise
    (Tom's correction, 2026-12-31, message 1798691661.477149): the pipeline
    checks on Valor's own work and the Homebrew hold on Valor's own Macs are
    trials; the term rows are Valor's, not Tom's."""
    assert {g["guard_id"] for g in guards.SEEDED if g["term"] == guards.TRIAL} == TRIAL
    assert {g["term"] for g in guards.SEEDED} == {guards.PERMANENT, guards.TRIAL}
    assert not any("expires" in guards.seeded_payload(g) for g in guards.SEEDED)
    for g in guards.SEEDED:
        row = guards.amended_payload(g["guard_id"], guards.amendments(g)[-1])
        assert (row["term"], row["provenance"]["by"]) == (g["term"], "valor") and "1798691661.477149" in row[
            "note"
        ]
    # A guard added later as a trial is weighed at the next model-change review, not on a date.
    later = {"guard_id": "made.up", "term": guards.TRIAL, "name": "n", "incident": "i", "mission_items": [1]}
    assert "expires" not in guards.seeded_payload(later)
    # One the review makes permanent carries the review's date on its term row.
    promoted = {**later, "term": guards.PERMANENT, "term_at": "2027-06-01"}
    assert guards.amendments(promoted)[-1]["at"] == "2027-06-01" and "term_at" not in guards.seeded_payload(
        promoted
    )
    assert guards.amendments(later)[-1]["at"] == guards.TERMS_AT == "2026-12-31"


async def guard_ids(conn, now) -> set[str]:
    return {i["id"] for i in (await routines.due(conn, now))["items"] if i["kind"] == "guard"}


async def at(conn, kind: str, payload: dict, when: datetime, task: str = "obj-watch") -> None:
    await conn.execute(
        "INSERT INTO events (task_id, type, payload, at) VALUES (%s, %s, %s, %s)",
        (task, kind, json.dumps(payload), when),
    )


def test_no_guard_falls_due_by_the_calendar(fresh):
    async def go():
        async with await db.connect(fresh) as conn:
            # Tonight's run (1 Jan 04:00 UTC+7), the first day past the old trials' 2026-12-30, and years on.
            for now in (datetime(2026, 12, 31, 21, tzinfo=UTC), AT, AT + timedelta(days=3650)):
                assert await guard_ids(conn, now) == set()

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
                assert await guard_ids(conn, now) == set()

    asyncio.run(go())


def test_old_grader_rows_are_quiet():
    for kind in ("grader.read", "grader.noted", "grader.taken"):
        assert ledger.quiet({"type": kind, "payload": {}})


def expiry_routine(tmp_path):
    root = tmp_path / "routines"
    (root / "expiry").mkdir(parents=True)
    (root / "expiry" / "routine.toml").write_text(
        'name = "expiry"\nrunner = "expiry"\nceiling = "act"\nmodel = "frontier"\nmission_item = "5"\n'
        'need = ["x"]\ncreated = 2026-10-01\ninstruction = "x"\npurpose = "p"\nreview = 2099-01-01\n'
        "[schedule]\nhour = 4\n"
    )
    return root


def test_a_change_of_main_model_reaches_the_valor_session_once_with_the_catches(fresh, tmp_path, monkeypatch):
    root = expiry_routine(tmp_path)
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

        def main_model(model):
            monkeypatch.setitem(settings_module.SEATS, "frontier", ("claude_code", model))

        async def go():
            async with await db.connect(fresh) as conn:
                chat = await tasks.start(
                    conn, tasks.Brief(instruction="chat", chat={"channel": "slack", "chat_id": "T/C"})
                )
                routine = await tasks.start(conn, tasks.Brief(instruction="nightly", routine="sentry"))
                # Counted against the report rows' own times, which the database writes now.
                base = datetime.now(UTC)
                critique = {"guard_id": "critique.loop", "verdict": "revise"}
                await at(conn, "critique.decided", critique, base - timedelta(days=5), chat)
                await at(conn, "critique.decided", critique, base - timedelta(days=4), routine)
                await at(conn, "watch.held", {"host": "m2", "detail": "db down"}, base - timedelta(days=3))
                # The send check: a check that sent a message back is a catch, one that passed is not.
                back = {"guard_id": "send.check", "messages": [{"result": "pass"}, {"result": "back"}]}
                await at(conn, "send.checked", back, base - timedelta(days=2), chat)
                await at(conn, "send.checked", {"guard_id": "send.check", "messages": [{"result": "pass"}]},
                         base - timedelta(days=1), chat)  # fmt: skip
                # The baseline model: tonight's run (1 Jan, 04:00 UTC+7) puts nothing about guards.
                main_model("claude-opus-5-5")
                ran = await sweep(conn, datetime(2026, 12, 31, 21, tzinfo=UTC))
                assert await reports(conn) == {} and ran.outcome == "nothing_due"
                # A new main model: one report, the review of agent contexts with the catch table.
                main_model("claude-opus-6")
                await sweep(conn, AT)
                made = await reports(conn)
                assert set(made) == {"expiry:model:claude-opus-6"}
                text = made["expiry:model:claude-opus-6"]["text"]
                assert text.startswith(routines.MODEL_HEAD) and "Tom's Desk as one item" in text
                for part in ("persona/", "skills/sdlc/", "corrections in force", "REVIEWED_MODELS"):
                    assert part in routines.MODEL_HEAD
                assert (
                    "- guard critique.loop (trial): caught 1, last "
                    + (base - timedelta(days=5)).date().isoformat()
                    in text
                )
                assert "- guard nightly.hold (trial): caught 1," in text
                assert (
                    "- guard send.check (permanent): caught 1, last "
                    + (base - timedelta(days=2)).date().isoformat()
                    in text
                )
                assert f"- guard web.agent_only (permanent): {routines.WRITES_NOTHING}" in text
                assert "- guard checks.test.breadth (trial): caught 0" in text
                assert "- critique.decided: 2," in text  # every row kind, for the checks outside the ledger
                # The same model again: nothing more.
                await sweep(conn, AT + timedelta(days=1))
                assert set(await reports(conn)) == set(made)
                # A third model: one more, counted only since the previous report.
                main_model("claude-opus-7")
                await sweep(conn, AT + timedelta(days=200))
                later = await reports(conn)
                assert set(later) - set(made) == {"expiry:model:claude-opus-7"}
                assert (
                    "- guard critique.loop (trial): caught 0" in later["expiry:model:claude-opus-7"]["text"]
                )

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


def test_seed_writes_each_term_once_and_relabels_a_guard_merged_as_permanent(fresh, monkeypatch):
    """The ledgers that took the build of 2026-12-31 hold a permanent term row
    of that date for every guard; seed adds the trial row beside it, once."""
    monkeypatch.setattr(guards, "TERMS_AT", "2027-02-01")  # a date this ledger holds no term row for
    breadth = next(g for g in guards.SEEDED if g["guard_id"] == "checks.test.breadth")
    with owner(fresh) as conn:
        monkeypatch.setitem(breadth, "term", guards.PERMANENT)  # as that build seeded it
        assert guards.seed(conn) == len(guards.SEEDED)
        monkeypatch.setitem(breadth, "term", guards.TRIAL)
        assert guards.seed(conn) == 1
        assert guards.seed(conn) == 0
        terms = conn.execute(
            "SELECT payload->>'guard_id', payload->>'term' FROM events WHERE type = 'guard.amended' "
            "AND payload->>'at' = %s ORDER BY id",
            ("2027-02-01",),
        ).fetchall()
    assert dict(terms) == {g["guard_id"]: g["term"] for g in guards.SEEDED}  # the latest row per guard wins
    assert len(terms) == len(guards.SEEDED) + 1
