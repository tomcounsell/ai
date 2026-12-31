"""The weekly compaction of the pages on people (docs/memory.md, People;
Tom, 2026-12-30: "a scheduled pruner should compact those sheets so they
can't grow indefinitely"): a merge supersedes several facts at once, a page
over the limit is compacted on the light seat by merges and shortenings
that keep confirmed and `team` facts as they are, and a merge is undone
with every row still in the ledger. Real Postgres, made-up people."""

import json
from datetime import UTC, datetime

import psycopg
import pytest

from core import memory, routines
from routines.pages import runner as pages_runner
from tests import bridges
from tests.test_facts import _mdsn, about, person, read, rows, run, spec, world, write

pytestmark = pytest.mark.spend(usd=0)
assert world  # the fixture, imported

MERGE = "2026-12-31"


def supersede(old, claim: str, kind: str = "style", **more) -> dict:
    return {"op": "supersede", "old": old, "kind": kind, "claim": claim, "source": "task:t1",
            "since": MERGE, "reason": "merged", "about": ["Kim"], **more}  # fmt: skip


def history(dsn: str, name: str) -> list[dict]:
    return read(dsn, "a", history=name)["facts"]


def live(dsn: str, kind: str) -> list[str]:
    return [f["claim"] for f in read(dsn, "a", kind=kind)["facts"]]


def test_a_merge_supersedes_several_facts_each_history_ends_at_it_and_a_rebuild_keeps_it(world):
    dsn = world
    n = write(dsn, "a", person("Kim Ash", "Kim"),
              about("Kim", "style", "short messages", "2026-10-01", **{"as": "s1"}),
              about("Kim", "style", "keep it short", "2026-10-02", **{"as": "s2"}),
              about("Kim", "style", "figures first", "2026-10-03", **{"as": "s3"}))  # fmt: skip
    m = write(dsn, "a", supersede([n["s1"], n["s2"], n["s3"]], "short, figures first", **{"as": "m"}))["m"]
    assert live(dsn, "style") == ["short, figures first"]
    for s in ("s1", "s2", "s3"):
        h = history(dsn, n[s])
        assert h[-1]["fact"] == m and next(f for f in h if f["fact"] == n[s])["superseded_by"] == m
    # The note's own history runs back through the first it merged.
    (first, note) = history(dsn, m)
    assert (first["fact"], note["supersedes"], note["merges"]) == (n["s1"], n["s1"], [n["s1"], n["s2"], n["s3"]])
    # Its page entry stays short: no list of what it merged.
    assert n["s2"] not in note["entry"] and n["s3"] not in note["entry"]
    # A source already merged, or one of another project, is refused, as one old is.
    with pytest.raises(memory.Refused, match=f"superseded by {m}; supersede that"):
        write(dsn, "a", supersede([m, n["s2"]], "again"))
    other = write(dsn, "b", {"op": "entity", "kind": "person", "name": "Kim"},
                  about("Kim", "style", "elsewhere", "2026-10-01", **{"as": "o"}))["o"]  # fmt: skip
    with pytest.raises(memory.Refused, match="no fact"):
        write(dsn, "a", supersede([m, other], "across"))
    before = [history(dsn, x) for x in (m, n["s1"], n["s2"], n["s3"])]
    with psycopg.connect(run(dsn, lambda conn: _mdsn(conn)), autocommit=True) as db:
        for (table,) in db.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'memory'").fetchall():
            db.execute(f'DROP TABLE IF EXISTS memory."{table}" CASCADE')
    memory.reset()
    run(dsn, memory.ingest)
    assert [history(dsn, x) for x in (m, n["s1"], n["s2"], n["s3"])] == before


def kim(dsn: str, style: int = 40) -> dict[str, str]:
    """Kim's page, far over the limit: `style` near-repeats, and what is
    never sent: a team mark, a confirmed rule, a held question, a decision,
    and another Mac's fact."""
    n = write(dsn, "a", person("Kim Ash", "Kim"),
              about("Kim", "team", "internal", "2026-09-01"),
              about("Kim", "role", "head of operations at the client", "2026-09-01"),
              about("Kim", "rules", "never message the client's staff directly", "2026-09-02", **{"as": "r"}),
              about("Kim", "question", "which day the report goes out", "2026-09-03"),
              about("Kim", "decision", "the report covers every site", "2026-09-04"),
              *(about("Kim", "style", f"prefers short messages with the figures first, said again on day {d}",
                      f"2026-10-{d % 28 + 1:02d}", **{"as": f"s{d}"}) for d in range(1, style + 1)))  # fmt: skip
    write(dsn, "a", {"op": "confirm", "fact": n["r"], "answer": "Another Mac/valor/42"})
    with bridges.configure(machine="m-other"):
        write(dsn, "a", about("Kim", "style", "another Mac's note on Kim", "2026-10-05"))
    return n


def page(dsn: str, name: str = "a", who: str = "Kim Ash") -> dict:
    return next(p for p in run(dsn, lambda conn: memory._people_pages(conn, spec(name))) if p["name"] == who)


def compact(dsn: str, replies: list, name: str = "a") -> tuple[list[dict], list[str]]:
    sent: list[str] = []

    async def word(system, text):
        assert system == memory.COMPACTING
        sent.append(text)
        reply = replies[len(sent) - 1]
        if isinstance(reply, Exception):
            raise reply
        return "```json\n" + json.dumps(reply) + "\n```"

    done = run(dsn, lambda conn: memory.compact(conn, spec(name), word, source="task:t1", since=MERGE))
    return done, sent


def test_a_page_over_the_limit_is_compacted_under_it_and_what_is_not_its_to_merge_is_never_sent(world):
    dsn = world
    kim(dsn)
    write(dsn, "a", person("Lee Park", "Lee"), about("Lee", "style", "no emoji", "2026-10-01"))
    write(dsn, "b", person("Kim Ash", "Kim"),
          *(about("Kim", "style", f"another project's note number {d}, kept long enough to count", "2026-10-01")
            for d in range(40)))  # fmt: skip
    was = page(dsn)
    assert memory.size(was) > memory.LIMIT
    replies = [{
        "style": [
            {"claim": "short messages, figures first", "from": [1, 2]},
            {"claim": "a note reusing a merged one", "from": [2, 3]},  # 2 is taken: refused, the rest go on
            {"claim": "short messages, figures first (said often)", "from": list(range(3, 41))},
        ],
        "role": [{"claim": "made up", "from": [99]}],  # no such number in its group: nothing
    }]
    (done,), (text,) = compact(dsn, replies)
    assert (done["person"], done["notes"], len(done["refused"])) == ("Kim Ash", 2, 1)
    assert done["error"] is None and done["before"] == memory.size(was)
    now = page(dsn)
    assert done["after"] == memory.size(now) <= memory.LIMIT < done["before"]
    for never in ("internal", "never message the client's staff", "which day", "covers every site",
                  "another Mac's note"):  # fmt: skip
        assert never not in text, never
    assert "head of operations" in text and "Write at most" in text
    assert sorted(live(dsn, "style")) == sorted(["another Mac's note on Kim", "no emoji", "short messages, figures first",
                                                 "short messages, figures first (said often)"])  # fmt: skip
    assert live(dsn, "role") == ["head of operations at the client"]
    for kind in ("team", "rules", "question", "decision"):
        assert len(live(dsn, kind)) == 1, kind
    # A 38-source note's entry is shorter than the 38 entries it replaced.
    big = next(f for f in now["shown"] if f["claim"].endswith("(said often)"))
    assert len(big["entry"]) < sum(len(f["entry"]) for f in was["shown"] if f["fact"] in big["merges"]) / 10
    # Lee is under the limit (no call); the other project's Kim is not this project's.
    assert len(page(dsn, "b")["shown"]) == 40


def test_a_page_still_over_after_one_pass_gets_another_and_a_failed_call_changes_nothing(world):
    dsn = world
    kim(dsn)
    shortened = {"style": [{"claim": "short, figures first", "from": [1]}, {"claim": "short", "from": [2, 3, 4]}]}
    merged = {"style": [{"claim": "short messages, figures first", "from": list(range(1, 41))}]}
    (done,), sent = compact(dsn, [shortened, merged])
    # The second pass numbers what the first left: 36 originals and its two notes.
    assert "38. " in sent[1] and "39. " not in sent[1]
    assert len(sent) == 2 and done["notes"] == 3 and done["after"] <= memory.LIMIT
    # Another project's Kim, whose call fails: facts as they were, the failure reported.
    write(dsn, "c", person("Kim Ash", "Kim"),
          *(about("Kim", "style", f"a long and repeated note on Kim, number {d}, to pass the limit", "2026-10-01")
            for d in range(40)))  # fmt: skip
    count = rows(dsn)
    (failed,), _ = compact(dsn, [RuntimeError("the light seat is down")], name="c")
    assert failed["error"] and failed["notes"] == 0 and failed["after"] == failed["before"] > memory.LIMIT
    assert rows(dsn) == count


def test_a_merge_undone_puts_each_fact_back_and_is_never_merged_together_again(world):
    dsn = world
    kim(dsn)
    compact(dsn, [{"style": [{"claim": "short messages, figures first", "from": list(range(1, 41))}]}])
    (note,) = [f for f in page(dsn)["shown"] if f.get("merges")]
    count = rows(dsn)
    first = write(dsn, "a", {"op": "unmerge", "fact": note["fact"]})["1"]
    # Every row kept: the undo only appends.
    assert rows(dsn) == count + 40
    after = page(dsn)
    restored = [f for f in after["shown"] if f.get("undoes") == note["fact"]]
    assert len(restored) == 40 and not any(f["fact"] == note["fact"] for f in after["shown"])
    assert {f["claim"] for f in restored} == {
        f"prefers short messages with the figures first, said again on day {d}" for d in range(1, 41)
    }
    assert memory.size(after) > memory.LIMIT
    # The first restored fact's history runs back through the note to the original.
    h = history(dsn, first)
    assert [f["fact"] for f in h] == [note["merges"][0], note["fact"], first]
    assert all(f["undoes"] == note["fact"] for f in restored)
    # The next compaction names them as split by an undo.
    _, (text,) = compact(dsn, [{"style": []}])
    assert "Split by an undo: " + ", ".join(str(i) for i in range(1, 41)) + "." in text
    # A plain fact is not a merge.
    with pytest.raises(memory.Refused, match="is not a merge"):
        write(dsn, "a", {"op": "unmerge", "fact": first})


def test_the_weekly_routine_compacts_each_project_here_and_reports_each_person(world):
    dsn = world
    kim(dsn)
    calls: list = []

    def word(ctx):
        async def say(text, system=None):
            calls.append(system)
            return json.dumps({"style": [{"claim": "short messages, figures first", "from": list(range(1, 41))}]})

        return say

    run_ = pages_runner.runner(projects=lambda: [spec("a"), spec("b")], word=word)
    now = datetime(2026, 12, 27, 3, 0, tzinfo=UTC)  # a Sunday, after every fact

    async def go(conn):
        said = await routines.run(conn, "pages", {"pages": run_}, now=now, dsn=dsn)
        objective = (await routines.ensure(conn, routines.load("pages")))[0]
        got = await (await conn.execute(
            "SELECT payload FROM events WHERE task_id = %s AND type = 'routine.ran' ORDER BY id", (objective,)
        )).fetchall()  # fmt: skip
        return said, got[-1][0]

    _, ran = run(dsn, go)
    assert calls == [memory.COMPACTING] and ran["outcome"] == "finished"
    assert ran["summary"].startswith("a: Kim Ash ") and "1 notes" in ran["summary"]
    assert memory.size(page(dsn)) <= memory.LIMIT
    # The next week: no page over the limit, so nothing due and no call.
    _, ran = run(dsn, go)
    assert ran["outcome"] == "nothing_due" and len(calls) == 1
