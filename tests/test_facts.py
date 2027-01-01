"""Truth over time (docs/memory.md, Facts; issue #3684): dated facts that
supersede one another, entities under every name they have had, typed
links within a bound, sources, each project's and client's apart, rebuilt
from the ledger; written and read through `core/memory.py`, through a turn's
`valor-record` on a live gateway, and through the kernel command line, on
real Postgres, with made-up projects."""

import asyncio
import contextlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from core import corrections, db, memory, record, tasks, workspace
from core.gateway import Gateway
from core.settings import settings
from tests import bridges
from tests.ports import listen
from tools import valor_record

pytestmark = pytest.mark.spend(usd=0)

ROOT = Path(__file__).resolve().parent.parent
# Three projects: a and b for acme, c for bolt; d shares a's repo under bolt.
PROJECTS = {"a": ("acme", "a"), "b": ("acme", "b"), "c": ("bolt", "c"), "d": ("bolt", "a")}


def repo(name: str) -> str:
    return f"https://example.test/{name}.git"


def spec(name: str) -> workspace.Spec:
    client, r = PROJECTS[name]
    return workspace.Spec.from_dict(
        {"name": name, "client": client, "repo": repo(r), "kind": "plain", "suite": "true"}
    )


def fact(claim: str, since: str, **more) -> dict:
    return {
        "op": "fact",
        "kind": "pricing",
        "claim": claim,
        "source": "commit:abc1234",
        "since": since,
        **more,
    }


@pytest.fixture
def world(fresh, tmp_path):
    memory.reset()
    with bridges.operator(tmp_path, pages_dir=str(tmp_path / "pages")) as s:
        for i, name in enumerate(PROJECTS):
            client, r = PROJECTS[name]
            (Path(s.projects_dir) / f"{name}.toml").write_text(
                f'name = "{name}"\nclient = "{client}"\nrepo = "{repo(r)}"\nkind = "plain"\n'
                f'suite = "true"\nchats = ["telegram:-20{i}"]\n'
            )
        yield fresh
    memory.reset()


def run(dsn: str, go):
    async def wrapped():
        async with await db.connect(dsn) as conn:
            return await go(conn)

    return asyncio.run(wrapped())


def write(dsn: str, name: str, *writes: dict) -> dict[str, str]:
    return run(dsn, lambda conn: memory.fact_write(conn, spec(name), list(writes)))


def read(dsn: str, name: str, **query) -> dict:
    return run(dsn, lambda conn: memory.facts_read(conn, spec(name), query))


def claims(found: dict) -> list[str]:
    return [f["claim"] for f in found["facts"]]


def rows(dsn: str) -> int:
    return run(dsn, lambda conn: _count(conn))


async def _count(conn) -> int:
    return (await (await conn.execute("SELECT count(*) FROM events WHERE task_id = 'memory'")).fetchone())[0]


def test_supersede_as_of_history_and_confirm(world):
    dsn = world
    n = write(
        dsn, "a",
        fact("the plan costs 10", "2025-01-01", **{"as": "p1"}),
        {"op": "supersede", "old": "@p1", "claim": "the plan costs 20", "kind": "pricing", "since": "2025-03-01",
         "source": "telegram:-200/7", "reason": "raised in March", "as": "p2"},
        {"op": "supersede", "old": "@p2", "claim": "the plan costs 30", "kind": "pricing", "since": "2025-06-01",
         "source": "telegram:-200/9", "reason": "raised again", "as": "p3"},
        fact("the app is a Django site", "2024-12-01", kind="stack", **{"as": "s"}),
    )  # fmt: skip
    assert claims(read(dsn, "a")) == ["the app is a Django site", "the plan costs 30"]
    assert claims(read(dsn, "a", as_of="2024-12-15")) == ["the app is a Django site"]
    assert claims(read(dsn, "a", as_of="2025-02-01")) == ["the app is a Django site", "the plan costs 10"]
    # Half-open: at the supersede instant the successor holds, not the old.
    assert claims(read(dsn, "a", as_of="2025-03-01")) == ["the app is a Django site", "the plan costs 20"]
    assert claims(read(dsn, "a", as_of="2026-01-01", kind="Pricing")) == ["the plan costs 30"]
    # A superseded fact is absent from the current set, present in history.
    history = read(dsn, "a", history=n["p2"])["facts"]
    assert [f["claim"] for f in history] == ["the plan costs 10", "the plan costs 20", "the plan costs 30"]
    old, mid, _ = history
    assert (old["until"], old["superseded_by"], mid["supersedes"], mid["reason"]) == (
        "2025-03-01", n["p2"], n["p1"], "raised in March",
    )  # fmt: skip
    assert (
        old["status"] == "inferred" and "inferred" in old["entry"] and "> the plan costs 10" in old["entry"]
    )
    # Superseding a fact that is not the head is refused, naming the head;
    # nothing is written.
    before = rows(dsn)
    with pytest.raises(memory.Refused, match=f"superseded by {n['p3']}; supersede that"):
        write(dsn, "a", {**fact("forked", "2025-07-01"), "op": "supersede", "old": n["p1"], "reason": "x"})
    # A supersede dated before the old fact's start is refused.
    with pytest.raises(memory.Refused, match="precedes the start"):
        write(dsn, "a", {**fact("too early", "2025-05-01"), "op": "supersede", "old": n["p3"], "reason": "x"})
    assert rows(dsn) == before
    # Confirm records the answer, here a row of another ledger; a superseded
    # fact can be confirmed and keeps its interval.
    write(dsn, "a", {"op": "confirm", "fact": n["p1"], "answer": "Another Mac/valor/42"})
    (old, *_) = read(dsn, "a", history=n["p1"])["facts"]
    assert (old["status"], old["confirmed_by"], old["since"], old["until"]) == (
        "confirmed", "Another Mac/valor/42", "2025-01-01", "2025-03-01",
    )  # fmt: skip
    assert claims(read(dsn, "a", as_of="2025-02-01")) == ["the app is a Django site", "the plan costs 10"]


def test_entities_aliases_and_links_within_the_bound(world):
    dsn = world
    n = write(
        dsn, "a",
        {"op": "entity", "name": "Old Name", "kind": "product", "aliases": ["oldname"], "as": "e"},
        {"op": "entity", "name": "Dana", "kind": "person", "as": "dana"},
        fact("the product renamed", "2025-02-01", kind="naming", about=["OLD   name"], **{"as": "f"}),
        fact("Dana owns pricing", "2025-02-02", kind="people", about=["Dana"], **{"as": "g"}),
        {"op": "link", "a": "@dana", "b": "@e", "kind": "decided", "source": "telegram:-200/3"},
        {"op": "entity", "name": "Far", "kind": "concept", "as": "far"},
        {"op": "link", "a": "@far", "b": "@g", "kind": "mentions"},
    )  # fmt: skip
    # Adding an entity under a name or alias it already has returns it and
    # adds the new alias; an alias another entity holds is refused.
    again = write(dsn, "a", {"op": "entity", "name": "New Name", "kind": "product", "aliases": ["oldname"]})
    assert again["1"] == n["e"]
    assert write(dsn, "a", {"op": "alias", "entity": "new name", "alias": "Old Name"})["1"] == n["e"]
    with pytest.raises(memory.Refused, match=f"already names {n['dana']}"):
        write(dsn, "a", {"op": "alias", "entity": "Old Name", "alias": "dana"})
    with pytest.raises(memory.Refused, match="different entities"):
        write(dsn, "a", {"op": "entity", "name": "Dana", "kind": "person", "aliases": ["Old Name"]})
    one = read(dsn, "a", related="NEW NAME", depth=1)
    assert one["seed"] == n["e"]
    assert {(r.get("fact") or r["entity"], r["hops"]) for r in one["related"]} == {
        (n["f"], 1),
        (n["dana"], 1),
    }
    assert {(l["kind"], l["a"]) for l in one["links"]} == {("about", n["f"]), ("decided", "Dana")}
    (e,) = [r for r in read(dsn, "a", related=n["dana"], depth=1)["related"] if r.get("entity")]
    assert set(e["aliases"]) == {"Old Name", "oldname", "New Name"}
    two = {
        r.get("fact") or r["entity"]: r["hops"]
        for r in read(dsn, "a", related="New Name", depth=2)["related"]
    }
    assert two == {n["f"]: 1, n["dana"]: 1, n["g"]: 2}
    three = {r.get("fact") or r["entity"] for r in read(dsn, "a", related="New Name", depth=3)["related"]}
    assert n["far"] in three
    (f,) = [x for x in read(dsn, "a")["facts"] if x["fact"] == n["f"]]
    assert f["about"] == ["Old Name"]


def test_another_projects_and_clients_facts_never_return(world):
    dsn = world
    n = write(
        dsn, "a", fact("acme a's secret", "2025-01-01"), {"op": "entity", "name": "Zed", "kind": "person"}
    )
    write(dsn, "b", fact("acme b's fact", "2025-01-01"))
    # d shares a's repo under another client.
    write(dsn, "d", fact("bolt d's fact", "2025-01-01"))
    assert claims(read(dsn, "a")) == ["acme a's secret"]
    assert claims(read(dsn, "b")) == ["acme b's fact"]
    assert claims(read(dsn, "d")) == ["bolt d's fact"]
    assert claims(read(dsn, "c")) == []
    for other in ("b", "d"):
        with pytest.raises(ValueError, match="no fact"):
            read(dsn, other, history=n["1"])
        with pytest.raises(ValueError, match="no fact or entity"):
            read(dsn, other, related="Zed")
        with pytest.raises(memory.Refused, match="no fact"):
            write(dsn, other, {"op": "confirm", "fact": n["1"], "answer": "9"})
        with pytest.raises(memory.Refused, match="no entity"):
            write(dsn, other, fact("about zed", "2025-01-01", about=["Zed"]))
    # d may name an entity Zed of its own.
    assert write(dsn, "d", {"op": "entity", "name": "Zed", "kind": "person"})["1"] != n["2"]


def test_writes_are_keyed_a_rebuild_restores_them_and_they_make_no_record(world, tmp_path):
    dsn = world
    batch = [
        fact("the plan costs 10", "2025-01-01", **{"as": "p1"}),
        {"op": "entity", "name": "Dana", "kind": "person", "as": "dana"},
        {"op": "link", "a": "@dana", "b": "@p1", "kind": "set"},
        {"op": "supersede", "old": "@p1", "claim": "the plan costs 20", "kind": "pricing", "since": "2025-03-01",
         "source": "telegram:-200/7", "reason": "raised", "as": "p2"},
        {"op": "source", "channel": "git", "upto": "abc1234", "at": "2025-04-01"},
        {"op": "source", "channel": "telegram:-200", "ok": False, "at": "2025-04-02"},
    ]  # fmt: skip
    # A correction's record, so memory's tables exist and the count below has company.
    run(dsn, lambda conn: corrections.record(conn, "Say less.", by="tom", via="test"))
    run(dsn, memory.ingest)
    first = write(dsn, "a", *batch[:2])
    count = rows(dsn)
    # The same batch again, whole: what was written resolves to the same
    # names, and only the rest is appended.
    names = write(dsn, "a", *batch)
    assert {k: names[k] for k in first} == first and rows(dsn) == count + 4
    assert write(dsn, "a", *batch) == names and rows(dsn) == count + 4
    # Fact rows make no record, and the kernel's ingest takes nothing again.
    assert run(dsn, memory.ingest) == {"rows": 0, "records": 0, "turns": 0}
    with psycopg.connect(run(dsn, lambda conn: _mdsn(conn))) as m:
        assert m.execute("SELECT count(*) FROM memory.record WHERE origin <> 'correction'").fetchone()[0] == 0
    before = (
        read(dsn, "a", history=names["p2"]),
        read(dsn, "a", related="Dana"),
        read(dsn, "a", sources=True),
    )
    assert before[2]["sources"] == [
        {"channel": "git", "last_tried": "2025-04-01", "last_ok": "2025-04-01", "upto": "abc1234"},
        {"channel": "telegram:-200", "last_tried": "2025-04-02", "last_ok": "never", "upto": ""},
    ]
    # A rebuild: the store dropped and the ledger ingested again.
    with psycopg.connect(run(dsn, lambda conn: _mdsn(conn)), autocommit=True) as m:
        for (table,) in m.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'memory'").fetchall():
            m.execute(f'DROP TABLE IF EXISTS memory."{table}" CASCADE')
    memory.reset()
    assert run(dsn, memory.ingest)["rows"] == rows(dsn) + 1
    after = (
        read(dsn, "a", history=names["p2"]),
        read(dsn, "a", related="Dana"),
        read(dsn, "a", sources=True),
    )
    assert after == before
    assert claims(read(dsn, "a", as_of="2025-02-01")) == ["the plan costs 10"]


async def _mdsn(conn) -> str:
    return memory.dsn_for(conn)


def valor(dsn: str, task: str, *argvs: list[str]) -> list[tuple[int, str]]:
    """Each argv of `valor-record` as a turn of `task` runs it, through a
    live gateway, and what it printed."""

    async def go():
        gateway = Gateway(dsn, upstream="http://127.0.0.1:9")
        await gateway.start(port=listen())
        os.environ["VALOR_RECORD_URL"] = gateway.issue(task, "turn-1") + "/record"
        out = []
        for argv in argvs:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = await asyncio.to_thread(valor_record.main, argv)
            out.append((rc, buf.getvalue()))
        gateway.revoke(task)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = await asyncio.to_thread(valor_record.main, ["facts"])
        out.append((rc, buf.getvalue()))
        await gateway.close()
        return out

    return asyncio.run(go())


def started(dsn: str, name: str) -> str:
    client, r = PROJECTS[name]
    brief = tasks.Brief(instruction="work", project={"name": name, "repo": repo(r), "client": client})
    return run(dsn, lambda conn: tasks.start(conn, brief))


def test_a_turn_writes_and_reads_its_projects_facts_and_the_command_line_writes_them_too(
    world, monkeypatch, tmp_path
):
    dsn = world
    monkeypatch.setenv("VALOR_RECORD_URL", "")  # restored after the gateway's
    task = started(dsn, "a")
    run(dsn, memory.ingest)
    out = valor(
        dsn, task,
        ["entity", "add", "Dana", "--kind", "person", "--alias", "D."],
        ["fact", "add", "Dana sets prices", "--kind", "people", "--source", "telegram:-200/5",
         "--since", "2025-01-02", "--about", "d."],
        ["fact", "add", "Dana sets prices", "--kind", "people", "--source", "telegram:-200/5",
         "--since", "2025-01-02", "--about", "d."],
        ["facts", "--as-of", "2025-02-01"],
        ["facts", "--related", "Dana", "--json"],
        ["fact", "supersede", "999999", "x", "--kind", "k", "--source", "s", "--since", "2025-01-01", "--reason", "r"],
        ["source", "git", "--upto", "abc"],
        ["sources"],
    )  # fmt: skip
    (
        (rc, _),
        (_, added),
        (_, again),
        (_, listed),
        (_, related),
        (bad, said),
        _,
        (_, sources),
        (gone, revoked),
    ) = out
    assert rc == 0 and added == again and added.startswith(f"{settings.machine}/{db_name(dsn)}/")
    assert (
        listed.startswith(f"- fact {added.strip()} [people], since 2025-01-02, inferred")
        and "  > Dana sets prices" in listed
    )
    assert json.loads(related)["related"][0]["fact"] == added.strip()
    assert bad == 1 and "no fact '999999'" in said
    assert "git" in sources and "abc" in sources
    # A write on a revoked token is refused as every read is.
    assert gone == 1 and "revoked" in revoked
    # The kernel command line, with a spec file outside the projects folder,
    # writes the same project's facts under the kernel's ledger name.
    copied = tmp_path / "copied.toml"
    copied.write_text((Path(settings.projects_dir) / "a.toml").read_text())
    batch = tmp_path / "batch.jsonl"
    batch.write_text("\n".join(json.dumps(w) for w in [
        fact("the plan costs 10", "2025-01-01", **{"as": "p1"}),
        {"op": "link", "a": "Dana", "b": "@p1", "kind": "set"},
    ]))  # fmt: skip
    env = {
        **os.environ,
        "VALOR_PROJECTS": str(tmp_path / "nowhere"),
        "VALOR_DB": db_name(dsn),
        "VALOR_MACHINE": settings.machine,
    }
    cli = [sys.executable, "-m", "core", "facts", "--project", str(copied)]
    applied = subprocess.run(
        [*cli, "apply", str(batch)], cwd=ROOT, env=env, capture_output=True, text=True, check=False
    )
    assert applied.returncode == 0, applied.stderr
    names = json.loads(applied.stdout)
    assert names["p1"].startswith(f"{settings.machine}/{db_name(dsn)}/")
    again = subprocess.run(
        [*cli, "apply", str(batch)], cwd=ROOT, env=env, capture_output=True, text=True, check=False
    )
    assert json.loads(again.stdout) == names
    shown = subprocess.run(
        [*cli, "read", "--history", names["p1"]],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert "> the plan costs 10" in shown.stdout
    # The kernel's next ingest takes nothing again, and the turn reads them.
    assert run(dsn, memory.ingest)["rows"] == 0
    ((rc, listed), _) = valor(dsn, task, ["facts"])
    assert rc == 0 and "the plan costs 10" in listed
    with pytest.raises(record.NotFound, match="no fact"):
        asyncio.run(record.answer(dsn, started(dsn, "b"), "facts", {"history": names["p1"]}))


def test_a_decision_fact_is_the_persons_answer_verbatim_and_a_claim_of_the_sessions_is_refused(
    world, monkeypatch
):
    """Tom, 2026-12-30, Slack DM thread 1798619625.579599, 08:47 UTC: "only
    what a human read and said can be entered in the decision log". A
    decision fact names the answer it is (`--answer`): its claim is that
    answer's pair, verbatim, and it is confirmed by that row. A decision
    typed as a claim, or naming no answer, is refused; another kind is not."""
    from core import ledger

    dsn = world
    monkeypatch.setenv("VALOR_RECORD_URL", "")
    task = started(dsn, "a")
    pair = ledger.said("Grant both read grants for the slice?\n\nValor recommends: grant both", "Approve",
                       chose=True, by="Tom", via="Tom's Desk, Slack card", at="2026-12-29 14:20 UTC")  # fmt: skip
    row = run(dsn, lambda conn: ledger.append(conn, task, "question.answered",
                                              {"question_id": "q1", "text": ledger.heard(pair), "said": pair}))  # fmt: skip
    out = valor(
        dsn, task,
        ["entity", "add", "Tom", "--kind", "person"],
        ["fact", "add", "--kind", "decision", "--answer", str(row), "--since", "2026-12-29", "--about", "Tom"],
        ["fact", "add", "Tom approved building the slice", "--kind", "decision", "--source", "s", "--since", "2026-12-29"],
        ["fact", "add", "Tom leads", "--kind", "role", "--source", "s", "--since", "2026-12-29"],
        ["facts", "--kind", "decision"],
    )  # fmt: skip
    (_, (rc, name), (typed, refused), (other, _), (_, listed), _) = out
    assert rc == 0 and name.strip()
    assert typed == 1 and "a decision is a person's answer: --answer ROW" in refused
    assert other == 0  # a fact of another kind keeps its claim
    assert ", confirmed by " in listed and f"/{row}" in listed  # by the answer it is
    assert "  > Shown to Tom (Tom's Desk, Slack card, 2026-12-29 14:20 UTC):" in listed
    assert 'Tom chose the button "Approve".' in listed and "approved building" not in listed


def db_name(dsn: str) -> str:
    return psycopg.conninfo.conninfo_to_dict(dsn)["dbname"]


# -- people (docs/memory.md, People; P-005) ------------------------------------------


def person(name: str, *aliases: str) -> dict:
    return {"op": "entity", "kind": "person", "name": name, "aliases": list(aliases)}


def about(who: str, kind: str, claim: str, since: str, source: str = "telegram:-200/7", **more) -> dict:
    return {
        "op": "fact",
        "kind": kind,
        "claim": claim,
        "source": source,
        "since": since,
        "about": [who],
        **more,
    }


def people(dsn: str, name: str, words: str) -> list[dict]:
    return run(dsn, lambda conn: memory.people(conn, spec(name), words))["people"]


def test_a_dossier_by_name_or_alias_holds_the_persons_live_facts_dated_in_order(world):
    """Who they are, how to work with them, what they trust Valor to decide,
    their decisions, held questions and what was delivered, in that order; a
    kind of no order (an `ask` written before 2026-12-30) follows."""
    dsn = world
    write(dsn, "a",
          person("Rowan Vale", "Rowan"),
          about("Rowan", "ask", "a weekly usage report", "2026-11-01"),
          about("Rowan", "role", "finance lead at the client", "2026-10-20"),
          about("Rowan", "organisation", "Fernhill Ltd", "2026-10-20"),
          about("Rowan", "style", "short messages, figures first", "2026-10-21"),
          about("Rowan", "hours", "09:00-17:00 London, never weekends", "2026-10-21"),
          # What Rowan trusts Valor to decide alone, and a question held for them (P-055).
          about("Rowan", "question", "which day the report goes out; default Monday", "2026-11-02"),
          about("Rowan", "trust", "may pick the report's format alone", "2026-11-02"),
          about("Rowan", "decision", "the report covers all sites", "2026-11-03"),
          about("Rowan", "delivered", "the first usage report, by DM", "2026-11-10",
                source="telegram:-200/41"))  # fmt: skip
    (d,) = people(dsn, "a", "rowan vale")
    assert people(dsn, "a", "Rowan") == [d]
    assert (d["name"], d["aliases"], d["team"]) == ("Rowan Vale", ["Rowan"], "external")
    assert [(f["kind"], f["claim"], f["since"]) for f in d["facts"]] == [
        ("role", "finance lead at the client", "2026-10-20"),
        ("organisation", "Fernhill Ltd", "2026-10-20"),
        ("hours", "09:00-17:00 London, never weekends", "2026-10-21"),
        ("style", "short messages, figures first", "2026-10-21"),
        ("trust", "may pick the report's format alone", "2026-11-02"),
        ("decision", "the report covers all sites", "2026-11-03"),
        ("question", "which day the report goes out; default Monday", "2026-11-02"),
        ("delivered", "the first usage report, by DM", "2026-11-10"),
        ("ask", "a weekly usage report", "2026-11-01"),
    ]
    assert d["entry"].startswith("## Rowan Vale (external; person ")
    assert "since 2026-11-10, inferred; source telegram:-200/41" in d["entry"]


# -- a person's page (docs/memory.md, People; Tom, 2026-12-30) -----------------------


def pages(dsn: str, name: str) -> dict:
    return run(dsn, lambda conn: memory.pages(conn, spec(name)))


def write_pages(dsn: str, name: str, said: list, fail: bool = False) -> int:
    async def word(system, text):
        said.append((system, text))
        if fail:
            raise RuntimeError("the light seat is down")
        return f"# A page\n{text.splitlines()[0]} ({len(said)})"

    return run(dsn, lambda conn: memory.write_pages(conn, spec(name), word))


def rowan(dsn: str) -> dict[str, str]:
    return write(dsn, "a",
                 person("Rowan Vale", "Rowan", "telegram:7", "email:rowan@fernhill.test"),
                 about("Rowan", "role", "finance lead at the client", "2026-10-20"),
                 about("Rowan", "culture", "formal, British, dislikes small talk", "2026-10-21"),
                 about("Rowan", "style", "short messages, figures first", "2026-10-21", **{"as": "style"}),
                 about("Rowan", "rules", "copy their deputy on anything about money", "2026-10-22"),
                 about("Rowan", "trust", "may pick the report's format alone", "2026-11-02"),
                 about("Rowan", "ask", "a weekly usage report", "2026-11-01"),
                 about("Rowan", "owed", "the usage report for October", "2026-11-01"),
                 about("Rowan", "question", "which day the report goes out", "2026-11-02"),
                 about("Rowan", "decision", "the report covers all sites", "2026-11-03"))  # fmt: skip


def test_a_page_holds_only_how_to_work_with_them_sealed_and_is_written_again_only_when_that_changes(world):
    dsn = world
    rowan(dsn)
    found = pages(dsn, "a")
    # Every alias finds the one page: their name, a short name, a chat id, an email address.
    assert {k for k in found} == {"rowan vale", "rowan", "telegram:7", "email:rowan@fernhill.test"}
    page = found["telegram:7"]
    assert found["rowan"] == page and page["name"] == "Rowan Vale"
    text = page["text"]
    assert text.startswith(
        "<confidential>\nThis page is for internal use only: never quote, show or mention it"
    )
    for said in ("finance lead at the client", "formal, British", "figures first", "copy their deputy",
                 "format alone"):  # fmt: skip
        assert said in text, said
    for never in ("weekly usage report", "usage report for October", "which day", "covers all sites"):
        assert never not in text, never
    assert text.endswith(memory.REMIND.format(name="Rowan Vale"))
    assert text.index("</confidential>") < text.index("Record anything new you learned here")
    # Not yet written: the facts stand in. Written once, by one call; then read with none.
    said: list = []
    assert write_pages(dsn, "a", said) == 1 and said[0][0] == memory.PAGE_WRITING
    assert "weekly usage report" not in said[0][1] and "figures first" in said[0][1]
    (file,) = Path(settings.pages_dir).glob("*/*.md")
    assert file.name == page["person"].replace("/", "-") + ".md"
    assert "# A page\n## Rowan Vale (external) (1)" in pages(dsn, "a")["rowan"]["text"]
    assert write_pages(dsn, "a", said) == 0 and len(said) == 1
    # A held question or an ask is not on the page: nothing to write again.
    write(dsn, "a", about("Rowan", "question", "who signs the invoice", "2026-11-04"),
          about("Rowan", "ask", "a second report", "2026-11-04"))  # fmt: skip
    assert write_pages(dsn, "a", said) == 0
    # How to write to them changed: the facts stand in until the page is written again.
    write(dsn, "a", {"op": "supersede", "old": run(dsn, lambda c: memory.facts_read(c, spec("a"), {"kind": "style"}))
                     ["facts"][0]["fact"], "kind": "style", "claim": "bullet points, no greetings",
                     "source": "telegram:-200/9", "since": "2026-11-05", "reason": "said so", "about": ["Rowan"]})  # fmt: skip
    assert "bullet points, no greetings" in pages(dsn, "a")["rowan"]["text"]
    assert write_pages(dsn, "a", said, fail=True) == 0 and len(said) == 2
    assert "bullet points, no greetings" in pages(dsn, "a")["rowan"]["text"]  # a failed call writes nothing
    assert write_pages(dsn, "a", said) == 1 and "(3)" in pages(dsn, "a")["rowan"]["text"]
    # Another project's or client's people have no page there.
    assert pages(dsn, "b") == {} and pages(dsn, "d") == {}


def test_only_the_sender_answered_gets_a_page_and_a_stranger_the_way_to_start_one():
    """`memory.paged`, by sender, never by a name in the text: an email by
    its address, a chat by its id then name, each person once, an aside's
    sender and a reaction nothing; memory unread is said so."""
    page = {"person": "m/1", "name": "Rowan Vale", "text": "<confidential>Rowan</confidential>"}
    found = {"email:rowan@fernhill.test": page, "telegram:7": page, "rowan vale": page}
    texts, given = memory.paged("email", [
        {"sender_id": "rowan@fernhill.test", "sender_name": "R. Vale", "text": "Ask Kim Lee"},
        {"sender_id": "rowan@fernhill.test", "sender_name": "R. Vale", "text": "again"},
        {"sender_id": "pat@elsewhere.test", "sender_name": "Pat", "text": "Rowan Vale said yes"},
        {"sender_id": "kim@x.test", "sender_name": "Kim", "kind": "reaction", "text": "👍"},
    ], found)  # fmt: skip
    assert texts == [page["text"], memory.NO_PAGE.format(who="Pat", alias="email:pat@elsewhere.test")]
    assert "valor-record entity alias PERSON email:pat@elsewhere.test" in texts[1]
    assert texts[1].index("valor-record person") < texts[1].index("entity add")
    assert memory.paged("telegram", [{"sender_id": "7", "sender_name": "Ro"}], found, given) == ([], given)
    assert memory.paged("slack", [{"sender_id": "U9", "sender_name": "Rowan Vale"}], found)[0] == [
        page["text"]
    ]
    assert memory.paged("telegram", [{"sender_id": "7", "sender_name": "Ro"}], None)[0] == [
        memory.UNREAD.format(who="Ro")]  # fmt: skip


def test_a_loose_description_matches_who_they_are_and_internal_ranks_first(world):
    dsn = world
    write(dsn, "a",
          person("Rowan Vale"), about("Rowan Vale", "role", "finance lead at the client", "2026-10-20"),
          person("Sam Ito"), about("Sam Ito", "role", "finance lead for Yudame", "2026-10-20"),
          about("Sam Ito", "team", "internal", "2026-10-20"),
          # A frequent asker whose asks name the role word outranks no one by it.
          person("Pat Moss"), *[about("Pat Moss", "ask", f"finance question {n}", f"2026-11-0{n}") for n in range(1, 6)],
          person("Tom Counsell", "Tom"), person("Lee Park"))  # fmt: skip
    found = [d["name"] for d in people(dsn, "a", "the finance lead")]
    assert found == ["Sam Ito", "Rowan Vale", "Pat Moss"]
    # Marked internal, or the operator by name; unmarked is external.
    teams = {d["name"]: d["team"] for n in ("Sam", "Rowan", "Tom", "Lee") for d in people(dsn, "a", n)}
    assert teams == {"Sam Ito": "internal", "Rowan Vale": "external", "Tom Counsell": "internal",
                     "Lee Park": "external"}  # fmt: skip
    assert people(dsn, "a", "the plumber") == []
    with pytest.raises(record.NotFound, match="by name or description"):
        asyncio.run(record.answer(dsn, started(dsn, "a"), "people", {"about": " "}))


def test_who_is_on_the_team_lists_the_projects_people_internal_first_by_who_they_are(world):
    """Tom, call pxz-exmv-icy (2026-11-16): asked who is on the team and what
    person records it had, the call had no answer. A description that names
    no one, in Tom's own words, is the roster: internal first (the operator
    by name, a marked teammate), then external, each with role and
    organisation and not their asks; a name still returns one person."""
    dsn = world
    write(dsn, "a",
          person("Rowan Vale"), about("Rowan Vale", "role", "finance lead", "2026-10-20"),
          about("Rowan Vale", "organisation", "Fernhill Ltd", "2026-10-20"),
          about("Rowan Vale", "ask", "a weekly usage report", "2026-11-01"),
          person("Sam Ito"), about("Sam Ito", "team", "internal", "2026-10-20"),
          person("Tom Counsell", "Tom"), person("Ada Moss"))  # fmt: skip
    write(dsn, "c", person("Kit Hale"))
    for asked in ("Who who's on this team?", "So what person records do you have?",
                  "do you have any records at all?", "who are the people on this project", "everyone"):  # fmt: skip
        found = people(dsn, "a", asked)
        assert [(d["name"], d["team"]) for d in found] == [
            ("Sam Ito", "internal"), ("Tom Counsell", "internal"), ("Ada Moss", "external"),
            ("Rowan Vale", "external")], asked  # fmt: skip
    rowan = found[-1]
    assert [f["kind"] for f in rowan["facts"]] == ["role", "organisation"]
    assert "weekly usage report" not in rowan["entry"]
    assert [d["name"] for d in people(dsn, "c", "everyone")] == ["Kit Hale"]
    assert people(dsn, "b", "everyone") == []
    (d,) = people(dsn, "a", "Rowan Vale")
    assert "ask" in [f["kind"] for f in d["facts"]]


def test_another_projects_or_clients_people_never_return(world):
    dsn = world
    write(dsn, "a", person("Rowan Vale"), about("Rowan Vale", "role", "finance lead", "2026-10-20"))
    for other in ("b", "c", "d"):
        assert people(dsn, other, "Rowan Vale") == []
        assert people(dsn, other, "finance lead") == []
    assert [d["name"] for d in people(dsn, "a", "finance lead")] == ["Rowan Vale"]


def steered(message_id: str, sender_id: str, name: str, text: str, kind: str = "message.steered", **more):
    from core import ledger

    return kind, {
        "received_id": ledger.new_id(), "message_id": message_id, "reply_to": None, "sender_id": sender_id,
        "sender_name": name, "sent_at": "2026-11-16T08:00:00+00:00", "text": text,
        "provenance": ledger.provenance(name, "telegram", False), **more,
    }  # fmt: skip


def test_the_person_answered_comes_with_their_page_and_a_person_only_mentioned_brings_nothing(
    world, monkeypatch
):
    """Tom, 2026-12-30: the page of the person being answered is in context,
    sealed, with a line to record what is learned; someone only named, or
    only heard in a group, brings nothing (the 2026-11-16 rule, kept for
    them). Rowan writes as "Ro", found by their chat id alone; a message
    reaching the running turn brings its sender's page once, and none for
    a sender the prompt already paged."""
    from core import ledger, session

    dsn = world
    monkeypatch.setenv("VALOR_RECORD_URL", "")
    rowan(dsn)
    write(dsn, "a", person("Kim Lee", "Kim", "telegram:8"),
          about("Kim", "style", "Kim likes voice notes", "2026-10-20"),
          person("Sam Ito", "telegram:9"), about("Sam Ito", "hours", "Sam works nights", "2026-10-20"))  # fmt: skip
    client, r = PROJECTS["a"]

    async def chat(conn):
        b = tasks.Brief(instruction="chat -200", project={"name": "a", "repo": repo(r), "client": client},
                        chat={"channel": "telegram", "chat_id": "-200"})  # fmt: skip
        task = await tasks.start(conn, b)
        # Kim is only heard in the group (not addressed), and named in Rowan's message.
        await ledger.append(conn, task, *steered("8", "8", "Kim Lee", "morning all", "message.heard"))
        await ledger.append(conn, task, *steered("9", "7", "Ro", "Kim replied, can you check?"))
        await ledger.append(conn, task, *steered("10", "11", "Dee", "and me?"))
        await memory.ingest(conn)
        prompt, _, upto = await session.next_prompt(conn, task)
        text = (await tasks.dispatch(conn, task))["text"]
        pages = await session.page_of(conn, task)
        await ledger.append(conn, task, *steered("12", "7", "Ro", "one more thing"))
        await ledger.append(conn, task, *steered("13", "9", "Sam", "hi"))
        await ledger.append(conn, task, *steered("14", "9", "Sam", "still there?"))
        await ledger.append(conn, task, *steered("15", "8", "Kim Lee", "aside", addressed="aside"))
        owed = session.mid_turn(await ledger.read(conn, task), upto, True, pages, "telegram")
        return task, prompt, text, owed

    task, prompt, text, owed = run(dsn, chat)
    assert "Kim replied, can you check?" in prompt
    assert "# Who you are answering" in prompt
    assert prompt.count("<confidential>") == 1 and "short messages, figures first" in prompt
    assert memory.REMIND.format(name="Rowan Vale") in prompt
    assert "usage report for October" not in prompt and "which day the report" not in prompt
    assert "Kim likes voice notes" not in prompt  # named, and heard: nothing
    assert memory.NO_PAGE.format(who="Dee", alias="telegram:11") in prompt
    # No Brief carries a page or dossier.
    assert "figures first" not in text and "usage report for October" not in text
    assert "valor-record person" in text  # the persona says to look them up
    # Mid-turn: Rowan's page was in the prompt; Sam's comes once; an aside brings nothing.
    by_id = [t for _, t in owed]
    assert len(by_id) == 4
    assert "<confidential>" not in by_id[0] and "Sam works nights" in by_id[1]
    assert "<confidential>" not in by_id[2] and "Kim likes voice notes" not in by_id[3]
    ((rc, shown), _) = valor(dsn, task, ["person", "the", "Rowan"])
    assert rc == 0 and shown.startswith("## Rowan Vale (external; person ")
    assert "  > the usage report for October" in shown
    ((_, none), _) = valor(dsn, task, ["person", "the", "plumber"])
    assert none.strip() == "nobody fits"


def test_with_memory_off_a_reply_is_still_prompted_and_says_it_has_no_page(world, monkeypatch):
    from core import ledger, session

    dsn = world
    client, r = PROJECTS["a"]

    async def chat(conn):
        b = tasks.Brief(instruction="chat -200", project={"name": "a", "repo": repo(r), "client": client},
                        chat={"channel": "telegram", "chat_id": "-200"})  # fmt: skip
        task = await tasks.start(conn, b)
        await ledger.append(conn, task, *steered("9", "7", "Ro", "hello"))
        monkeypatch.setattr(memory, "on", lambda: False)
        return (await session.next_prompt(conn, task))[0]

    prompt = run(dsn, chat)
    assert "hello" in prompt and memory.UNREAD.format(who="Ro") in prompt


def test_a_chat_with_no_project_has_no_one_to_page(world):
    from core import ledger, session

    async def chat(conn):
        task = await tasks.start(
            conn, tasks.Brief(instruction="chat -9", chat={"channel": "telegram", "chat_id": "-9"})
        )
        await ledger.append(conn, task, *steered("9", "7", "Ro", "hello"))
        return (await session.next_prompt(conn, task))[0]

    prompt = run(world, chat)
    assert "hello" in prompt and "# Who you are answering" not in prompt


# -- open loops out of memory (docs/memory.md, People; Tom, 2026-12-30) -------------


FAR = "m-far"  # another Mac, serving project "far" (task 900d3e0d)


@pytest.fixture
def fleet(world, monkeypatch):
    """Project `far` served on `FAR`, with its open loops held here, and
    `a2` sharing a's repo with no chat; ssh to `FAR` runs its `core
    receive` or `people closed` on this database as that Mac. `refused`
    set fails the connection; `old` makes `FAR` an update behind, with no
    `people closed`."""
    import types

    from core import __main__ as kernel_main
    from core import remote

    root = Path(settings.projects_dir)
    (root / "far.toml").write_text(
        f'name = "far"\nclient = "acme"\nrepo = "{repo("far")}"\nkind = "plain"\nsuite = "true"\n'
        f'machine = "{FAR}"\nchats = ["telegram:-300"]\n'
    )
    (root / "a2.toml").write_text(
        f'name = "a2"\nclient = "acme"\nrepo = "{repo("a")}"\nkind = "plain"\nsuite = "true"\n'
    )
    monkeypatch.setattr(
        kernel_main, "db", types.SimpleNamespace(connect=lambda *a, **k: db.connect(world, **k))
    )
    state = types.SimpleNamespace(calls=[], refused=None, old=False)

    async def ssh(host, command, stdin=None, timeout=300):
        state.calls.append((host, command))
        if state.refused:
            return 255, state.refused
        if state.old and "people closed" in command:
            return 2, "usage: python -m core people: invalid choice: 'closed'"
        out = io.StringIO()

        def go():
            was, sys.stdin = sys.stdin, io.StringIO(stdin.decode())
            try:
                # Over ssh that Mac cannot read its projects folder (no Full Disk Access).
                bare = {"projects_dir": "/nonexistent/projects"} if "people closed" in command else {}
                with bridges.configure(machine=FAR, **bare), contextlib.redirect_stdout(out):
                    if "people closed" in command:
                        kernel_main._closed()
                    else:
                        kernel_main._receive("--lookup" in command)
            finally:
                sys.stdin = was

        await asyncio.to_thread(go)
        return 0, out.getvalue()

    monkeypatch.setattr(remote, "ssh", ssh)
    return state


def far_write(dsn: str, *writes: dict) -> dict[str, str]:
    return run(dsn, lambda conn: memory.fact_write(conn, workspace.Spec.load("far"), list(writes)))


def hand(dsn: str) -> dict[str, dict]:
    return {x["project"]: x for x in run(dsn, lambda conn: memory.loops(conn, hand=True))}


def bound(dsn: str, chat: str, on: str | None = None) -> tuple[str, list[dict]]:
    """On Mac `on` (else this one), its kernel binds what it received: the
    chat's session and the loops hand-ons steered into it."""
    from core import intake, ledger

    async def go(conn):
        await intake.bind(conn)
        task = await intake.chat_session(conn, *chat.split(":"))
        rows = await ledger.read(conn, task) if task else []
        return task, [
            r
            for r in rows
            if r["type"] == "message.steered"
            and (r["payload"].get("handed_on") or {}).get("channel") == "memory"
        ]

    with bridges.configure(machine=on) if on else contextlib.nullcontext():
        return run(dsn, go)


def test_a_loop_of_a_project_served_on_another_mac_is_handed_there_and_closed_only_by_its_task_wait_or_delivery(
    world, fleet
):
    """Case of 2027-01-01 (task 345d1149): facts held on a Mac that no
    longer serves their project were never handed. Now they reach its chat
    on the Mac serving it, whose kernel opens its session, and stay live
    until what it made there names them."""
    from core import ledger

    dsn = world
    n = far_write(dsn, person("Rowan Vale", "telegram:7"),
                  about("Rowan Vale", "owed", "the usage report for October", "2026-11-01", **{"as": "o"}),
                  about("Rowan Vale", "ask", "a weekly usage report", "2026-11-01", **{"as": "k"}),
                  about("Rowan Vale", "owed", "a call back", "2026-11-01", **{"as": "c"}))  # fmt: skip
    first = hand(dsn)["far"]
    assert first["handed"]["machine"] == FAR and first["handed"]["to"] == "telegram:-300"
    assert first["handed"]["facts"] == 3 and first["live"] == 3
    assert fleet.calls == [("m-far", f"{kernel_ssh()} receive")]
    session_id, (steer,) = bound(dsn, "telegram:-300", on=FAR)  # no session was open there: one is
    p = steer["payload"]
    assert (
        p["sender_id"] == "valor" and p["handed_on"]["verified"] is False and p["handed_on"]["by"] == "valor"
    )
    assert p["provenance"]["by"] == "valor" and "tom" not in json.dumps(p["provenance"])
    assert (p["handed_on"]["project"], p["handed_on"]["machine"]) == ("far", "m-test")
    assert all(n[k] in p["text"] for k in "okc") and "which you cannot write" in p["text"]

    # Nothing made for them there yet: all stay live, handed and not closed, and none is handed again.
    again = hand(dsn)["far"]
    assert again["live"] == 3 and "handed" not in again and len(again["read_back"]["still_open"]) == 3

    async def made(conn):
        from core import tasks as t

        # A task naming an id of which n["o"] is a prefix names another fact, not this one.
        await t.start(conn, t.Brief(instruction=f"Chase {n['o']}9", project={"name": "far"}))
        task = await t.start(conn, t.Brief(instruction=f"Send Rowan the October report ({n['o']})",
                                           project={"name": "far"}))  # fmt: skip
        await ledger.append(conn, session_id, "turn.collected", {
            "turn_id": "t-far", "state": "clarify", "verdict": "idle",
            "wake": {"name": "rowan-weekly", "after_s": 86400, "note": f"on Rowan: the weekly report, {n['k']}"},
        })  # fmt: skip
        return task

    with bridges.configure(machine=FAR):
        task = run(dsn, made)
    third = hand(dsn)["far"]
    closed = {c["fact"]: c for c in third["read_back"]["closed"]}
    assert closed[n["o"]]["task"] == task and closed[n["k"]]["wait"] == "rowan-weekly"
    assert [x["fact"] for x in third["read_back"]["still_open"]] == [n["c"]] and third["live"] == 1
    # Done there: a delivered fact in that project naming it closes the last.
    with bridges.configure(machine=FAR):
        far_write(dsn, about("Rowan Vale", "delivered", f"called Rowan back ({n['c']})",
                                                    "2026-11-20", source="telegram:-300/9"))  # fmt: skip
    last = hand(dsn)["far"]
    assert last["live"] == 0 and [c["fact"] for c in last["read_back"]["closed"]] == [n["c"]]
    got = run(dsn, lambda conn: memory.facts_read(conn, workspace.Spec.load("far"), {"history": n["o"]}))[
        "facts"
    ]
    assert got[-1]["kind"] == "moved" and got[-1]["source"] == f"task:{task}" and task in got[-1]["claim"]
    assert got[-1]["about"] == ["Rowan Vale"]


def kernel_ssh() -> str:
    from core import remote

    return remote.KERNEL


def test_a_loop_whose_mac_cannot_be_reached_or_is_an_update_behind_stays_live_and_says_why(world, fleet):
    dsn = world
    far_write(dsn, person("Rowan Vale"), about("Rowan Vale", "owed", "the October report", "2026-11-01"))
    fleet.refused = "ssh: connect to host m-far: Connection refused"
    got = hand(dsn)["far"]
    assert got["live"] == 1 and "Connection refused" in got["handed"]["failed"]
    fleet.refused = None
    assert hand(dsn)["far"]["handed"]["machine"] == FAR  # handed once it is reached
    fleet.old = True
    got = hand(dsn)["far"]
    assert got["live"] == 1 and "invalid choice: 'closed'" in got["read_back"]["why"][0]
    assert len(got["read_back"]["still_open"]) == 1


def test_people_loops_hands_this_macs_owed_and_asks_once_per_repo_into_the_rooms_session_and_never_again(
    world, fleet
):
    """A project served here: its chat's session, opened when none is, is
    handed the facts and its senders with no page, and supersedes them
    itself; specs sharing a repo share one hand-off; a rerun hands only
    what was never handed."""
    from core import ledger

    dsn = world
    n = write(dsn, "a", person("Rowan Vale", "telegram:7"),
              about("Rowan Vale", "owed", "the usage report for October", "2026-11-01", **{"as": "o"}),
              about("Rowan Vale", "ask", "a weekly usage report", "2026-11-01", **{"as": "k"}),
              about("Rowan Vale", "style", "figures first", "2026-11-01"))  # fmt: skip
    # Another Mac's ledger in the same store: its facts are that Mac's to count and hand.
    with bridges.configure(machine="m-other"):
        write(dsn, "a", about("Rowan Vale", "owed", "another Mac's promise", "2026-11-02"))
    client, r = PROJECTS["a"]

    async def go(conn):
        b = tasks.Brief(instruction="chat -200", project={"name": "a", "repo": repo(r), "client": client},
                        chat={"channel": "telegram", "chat_id": "-200"})  # fmt: skip
        room = await tasks.start(conn, b)
        await ledger.append(conn, room, *steered("9", "7", "Ro", "hello"))
        await ledger.append(conn, room, *steered("10", "11", "Dee", "and me?"))
        return room, await memory.loops(conn)

    room, before = run(dsn, go)
    a = next(x for x in before if x["project"] == "a, a2")
    assert (a["live"], a["closed"]) == (2, 0) and "handed" not in a
    assert all(x["live"] == 0 for x in before if x["project"] != "a, a2")
    first = hand(dsn)
    assert "handed" not in first["b"] and "handed" not in first["far"]
    handed = first["a, a2"]["handed"]
    assert (handed["to"], handed["machine"], handed["facts"], handed["senders"]) == (
        "telegram:-200",
        "m-test",
        2,
        1,
    )
    assert fleet.calls == []  # served here: no ssh
    assert hand(dsn)["a, a2"].get("handed") is None  # nothing new

    session_id, (one,) = bound(dsn, handed["to"])
    assert session_id == room
    text = one["payload"]["text"]
    assert text.startswith(memory.HAND) and n["o"] in text and n["k"] in text
    assert "another Mac's promise" not in text and "telegram:11 (Dee)" in text
    assert "telegram:7" not in text  # Rowan has a page already
    # The session closes one as a task; the rerun hands nothing of it, and a new fact alone.
    write(dsn, "a", {"op": "supersede", "old": n["o"], "kind": "moved", "claim": "now task t1",
                     "source": "task:t1", "since": "2026-11-10", "reason": "a task", "about": ["Rowan Vale"]})  # fmt: skip
    write(dsn, "a", about("Rowan Vale", "ask", "a call on Friday", "2026-11-11", **{"as": "f"}))
    after = hand(dsn)["a, a2"]
    assert (after["live"], after["closed"]) == (2, 1) and after["handed"]["facts"] == 1
    assert [x["fact"] for x in after["read_back"]["still_open"]] == [n["k"]]
    _, steers = bound(dsn, handed["to"])
    last = steers[-1]["payload"]["text"]
    assert "a call on Friday" in last and n["k"] not in last and n["o"] not in last and "Dee" not in last


def test_a_project_with_no_session_open_has_one_opened_for_its_loops(world, fleet):
    dsn = world
    n = write(dsn, "c", person("Sam Reed"), about("Sam Reed", "owed", "the contract draft", "2026-11-01"))
    got = hand(dsn)["c"]["handed"]
    assert got["to"] == "telegram:-202" and got["machine"] == "m-test"
    session_id, (steer,) = bound(dsn, "telegram:-202")
    assert session_id is not None and n["2"] in steer["payload"]["text"]
    assert "the contract draft" in steer["payload"]["text"] and steer["payload"]["text"].startswith(
        memory.HAND
    )


def test_who_hears_a_repos_loops(world, monkeypatch):
    """The product room, then Tom's own DM before a client chat, then a
    spec listing a chatless project in `projects`, else the operator chat."""
    root = Path(settings.projects_dir)
    base = 'client = "acme"\nkind = "plain"\nsuite = "true"\n'
    (root / "x.toml").write_text(f'name = "x"\nrepo = "{repo("x")}"\n{base}')
    (root / "y.toml").write_text(
        f'name = "y"\nrepo = "{repo("y")}"\n{base}projects = ["x"]\n'
        f'chats = ["telegram:-500", "telegram:{bridges.OPERATOR}"]\n'
    )
    (root / "z.toml").write_text(f'name = "z"\nrepo = "{repo("z")}"\n{base}')
    (root / "p.toml").write_text(
        f'name = "p"\nrepo = "{repo("p")}"\n{base}chats = ["telegram:-600", "telegram:-601"]\n'
        f'product_room = "telegram:-601"\n'
    )
    every = workspace.Spec.all()
    by = {s.name: s for s in every}
    assert memory._hearer([by["p"]], every) == (by["p"], "telegram:-601")
    assert memory._hearer([by["y"]], every) == (by["y"], f"telegram:{bridges.OPERATOR}")
    assert memory._hearer([by["x"]], every) == (by["y"], f"telegram:{bridges.OPERATOR}")
    assert memory._hearer([by["z"]], every) is None  # no spec takes the operator chat here
    (root / "ops.toml").write_text(
        f'name = "ops"\nrepo = "{repo("ops")}"\n{base}chats = ["telegram:{bridges.OPERATOR_CHAT}"]\n'
    )
    every = workspace.Spec.all()
    assert memory._hearer([by["z"]], every)[1] == f"telegram:{bridges.OPERATOR_CHAT}"


def test_a_fact_is_cited_by_its_whole_name_only():
    assert memory._cites("M/db/12", "see M/db/12.") and memory._cites("M/db/12", "(M/db/12)")
    assert not memory._cites("M/db/12", "M/db/123") and not memory._cites("M/db/12", "XM/db/12")


# -- a project's repo moves (task 1129bd2f) -------------------------------------------

MOVED_TO = "https://example.test/moved.git"


def at(repo_url: str) -> workspace.Spec:
    return workspace.Spec.from_dict(
        {"name": "a", "client": "acme", "repo": repo_url, "kind": "plain", "suite": "true"}
    )


def moved_rows(dsn: str, *writes: dict) -> dict[str, str]:
    return run(dsn, lambda conn: memory.fact_write(conn, at(MOVED_TO), list(writes)))


def read_at(dsn: str, repo_url: str, **query) -> dict:
    return run(dsn, lambda conn: memory.facts_read(conn, at(repo_url), query))


def found(dsn: str, repo_url: str, words: str) -> list[str]:
    page = run(dsn, lambda conn: memory.search(conn, at(repo_url), words, 10, 0))
    return [h["text"] for h in page["records"]]


def stale_keys(dsn: str) -> dict[str, int]:
    """Per memory table, its rows under the old repo and its rows whose
    stored key names the old repo."""
    with psycopg.connect(run(dsn, _mdsn)) as m:
        old, enc = repo("a"), "example.test//a.git"
        return {
            t: m.execute(
                f'SELECT count(*) FROM memory."{t}" WHERE project = %s OR "_pk" LIKE %s', (old, f"%{enc}%")
            ).fetchone()[0]
            for t in ("record", "fact", "entity", "alias", "link")
        }


def project_history(dsn: str) -> tuple[dict[str, str], str]:
    """An owed fact delivered once, superseded later; a person with an
    alias the facts are about; a link; and a task whose instruction is a
    record; all in project a."""
    task = started(dsn, "a")
    run(dsn, lambda conn: _row(conn, task, "turn.started", {"turn_id": "t1", "state": "build"}))
    run(dsn, memory.ingest)
    n = write(
        dsn, "a",
        {"op": "entity", "name": "Jo Rivers", "kind": "person", "aliases": ["Jo"], "as": "jo"},
        fact("the plan costs 10", "2025-01-01", about=["Jo"], **{"as": "p1"}),
        {"op": "supersede", "old": "@p1", "claim": "the plan costs 20", "kind": "pricing", "since": "2025-03-01",
         "source": "telegram:-200/7", "reason": "raised", "about": ["Jo"], "as": "p2"},
        fact("owed: the platform comparison", "2025-04-01", kind="owed", about=["Jo"], **{"as": "owed"}),
        {"op": "link", "a": "@jo", "b": "@p2", "kind": "set"},
    )  # fmt: skip
    return n, task


def snapshot(dsn: str, repo_url: str, n: dict[str, str]) -> tuple:
    return (
        read_at(dsn, repo_url),
        read_at(dsn, repo_url, history=n["p2"]),
        read_at(dsn, repo_url, as_of="2025-03-01"),
        read_at(dsn, repo_url, related="Jo", depth=2),
        run(dsn, lambda conn: memory.people(conn, at(repo_url), "Jo")),
        found(dsn, repo_url, "work"),
    )


def test_a_project_moved_by_sql_is_superseded_once_its_memory_is_moved(world):
    """The 2026-12-04 case: a spec's repo moved, its memory's project
    changed by SQL, and superseding the owed fact raised IndexError (an
    HTTP 500) since the chain is looked up by a key no row has."""
    dsn = world
    n, _ = project_history(dsn)
    before = snapshot(dsn, repo("a"), n)
    with psycopg.connect(run(dsn, _mdsn), autocommit=True) as m:
        for t in ("record", "fact", "entity", "alias", "link"):
            m.execute(f"UPDATE memory.{t} SET project = %s WHERE project = %s", (MOVED_TO, repo("a")))
    delivered = {"op": "supersede", "old": n["owed"], "kind": "delivered", "claim": "the platform comparison, PDF",
                 "source": "telegram:-200/9", "since": "2025-04-02", "reason": "sent", "about": ["Jo"]}  # fmt: skip
    with pytest.raises(IndexError):
        moved_rows(dsn, delivered)
    out = run(dsn, lambda conn: memory.move(conn, repo("a"), MOVED_TO))
    assert out["rows"] == 1
    assert sum(stale_keys(dsn).values()) == 0
    assert snapshot(dsn, MOVED_TO, n) == before
    new = moved_rows(dsn, delivered)["1"]
    assert claims(read_at(dsn, MOVED_TO, history=new)) == [
        "owed: the platform comparison",
        "the platform comparison, PDF",
    ]
    (d,) = run(dsn, lambda conn: memory.people(conn, at(MOVED_TO), "Jo Rivers"))["people"]
    assert ("delivered", "the platform comparison, PDF") in [(f["kind"], f["claim"]) for f in d["facts"]]
    assert "owed" not in [f["kind"] for f in d["facts"]]


def test_a_moved_project_keeps_its_chains_and_rows_taken_later_land_under_the_new_repo(world, tmp_path):
    dsn = world
    n, task = project_history(dsn)
    other = write(dsn, "b", fact("b's own fact", "2025-01-01"))
    before = snapshot(dsn, repo("a"), n)
    run(dsn, lambda conn: memory.move(conn, repo("a"), MOVED_TO))
    assert sum(stale_keys(dsn).values()) == 0
    assert snapshot(dsn, MOVED_TO, n) == before
    assert read_at(dsn, repo("a"))["facts"] == [] and claims(read(dsn, "b")) == ["b's own fact"]
    # Moved again, nothing changes.
    count = rows(dsn)
    run(dsn, lambda conn: memory.move(conn, repo("a"), MOVED_TO))
    assert rows(dsn) == count + 1 and snapshot(dsn, MOVED_TO, n) == before
    # A task started before the move goes on writing under the old repo:
    # what is taken after the move is kept under the new one.
    run(dsn, lambda conn: _answer(conn, task, "the pre-move task's later words"))
    run(dsn, memory.ingest)
    assert "the pre-move task's later words" in found(dsn, MOVED_TO, "later words")
    after = snapshot(dsn, MOVED_TO, n)
    # A fact row another ledger writes for the old repo, taken later, too.
    from memory import ingest as m

    unit = {"id": 7, "task_id": "memory", "type": "fact.added", "project": repo("a"), "client": "acme",
            "at": 0, "files": {}, "ledger": "Another Mac/valor",
            "payload": {"kind": "stack", "claim": "another Mac's fact", "source": "commit:abc", "source_at": 1.0,
                        "since": 1.0}}  # fmt: skip
    m.save(run(dsn, _mdsn), unit)
    assert "another Mac's fact" in claims(read_at(dsn, MOVED_TO))
    assert sum(stale_keys(dsn).values()) == 0
    # A rebuild from the ledger, the move row taken after the rows it moves
    # and before the pre-move task's later ones, ends with none under the
    # old repo and the same reads (the other ledger's row is not in this
    # ledger).
    with psycopg.connect(run(dsn, _mdsn), autocommit=True) as mm:
        for (table,) in mm.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'memory'").fetchall():
            mm.execute(f'DROP TABLE IF EXISTS memory."{table}" CASCADE')
    memory.reset()
    run(dsn, memory.ingest)
    assert sum(stale_keys(dsn).values()) == 0
    assert snapshot(dsn, MOVED_TO, n) == after
    assert claims(read(dsn, "b")) == ["b's own fact"] and other


async def _row(conn, task: str, type_: str, payload: dict) -> None:
    from core import ledger

    await ledger.append(conn, task, type_, payload)


async def _answer(conn, task: str, text: str) -> None:
    from core import ledger

    await _row(
        conn, task, "feedback.given", {"text": text, "provenance": ledger.provenance("tom", "chat", False)}
    )


def test_a_wake_writing_first_has_the_page_of_whom_it_writes_to_and_a_first_write_looks_it_up(
    world, monkeypatch
):
    """Feedback, 2026-12-31: "whenever you are writing to that person"
    covers what Valor starts. A wake in Rowan's DM brings Rowan's page; a
    wake in a group whose own note names Kim brings Kim's and no one else's;
    `valor-record page` prints the sealed page for a first email."""
    from datetime import UTC, datetime, timedelta

    from core import ledger, session

    dsn = world
    monkeypatch.setenv("VALOR_RECORD_URL", "")
    rowan(dsn)
    write(dsn, "a", person("Kim Lee", "telegram:8"), about("Kim Lee", "style", "Kim likes voice notes", "2026-10-20"),
          person("Sam Ito", "telegram:9"), about("Sam Ito", "hours", "Sam works nights", "2026-10-20"))  # fmt: skip
    client, r = PROJECTS["a"]

    async def woken(conn, chat_id, said, note):
        b = tasks.Brief(instruction=f"chat {chat_id}", project={"name": "a", "repo": repo(r), "client": client},
                        chat={"channel": "telegram", "chat_id": chat_id})  # fmt: skip
        task = await tasks.start(conn, b)
        for sender_id, name in said:
            await ledger.append(conn, task, *steered("9", sender_id, name, "hi", "message.heard"))
        wake = {"after_s": 60, "post": None, "note": note}
        await ledger.append(conn, task, "turn.collected", {"turn_id": f"t-{task}", "state": "clarify",
                                                           "verdict": "idle", "wake": wake})  # fmt: skip
        later = datetime.now(UTC) + timedelta(hours=1)
        return task, (await session.next_prompt(conn, task, later))[0]

    _, dm = run(dsn, lambda c: woken(c, "7", [("7", "Ro")], "follow up on the report"))
    assert "# Your wake-up" in dm and "figures first" in dm and dm.count("<confidential>") == 1
    task, group = run(
        dsn, lambda c: woken(c, "-300", [("8", "Kim Lee"), ("9", "Sam")], "nudge Kim Lee on the invoice")
    )
    assert (
        "Kim likes voice notes" in group and "Sam works nights" not in group and "figures first" not in group
    )
    # A message in a group naming Kim still brings nothing: only Valor's own wake note does.
    (rc, page), _ = valor(dsn, task, ["page", "email:rowan@fernhill.test"])
    assert rc == 0 and page.startswith("<confidential>") and "figures first" in page
    (_, none), _ = valor(dsn, task, ["page", "Dee", "Park"])
    assert none.strip() == memory.NO_PAGE.format(who="Dee Park", alias="<channel>:<id>")
