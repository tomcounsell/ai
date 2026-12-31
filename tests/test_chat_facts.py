"""Chats saved as facts in recall (`memory/chats.py`, `core/memory.py`
`chats`): each chat thread quiet for fifteen minutes is consolidated by
popoto's `consolidate_thread` into `chat_fact` Records of the project and
client of the tasks its messages were bound to, which the Brief's recall
and a turn's memory search then find, on real Postgres, with the model a
stub that turns each numbered line into one fact."""

import asyncio
import json
import re
import threading
from types import SimpleNamespace

import psycopg
import pytest

from core import db, ledger, memory, tasks
from memory import chats
from tests import bridges

pytestmark = pytest.mark.spend(usd=0)

PROJECTS = {"a": "acme", "b": "bolt", "d": "acme"}


def repo(name: str) -> str:
    return f"https://example.test/{name}.git"


def spec(name: str) -> SimpleNamespace:
    return SimpleNamespace(repo=repo(name), client=PROJECTS.get(name, "acme"))


class Model:
    """The stub model: one fact per numbered line, `noted: <its text>`;
    `reply` replaces that answer, and `gate` holds each call until set."""

    def __init__(self):
        self.calls = 0
        self.reply: str | None = None
        self.gate: threading.Event | None = None
        self.entered = threading.Event()

    def __call__(self, prompt: str) -> str:
        self.calls += 1
        self.entered.set()
        if self.gate is not None:
            self.gate.wait(10)
        if self.reply is not None:
            if self.reply == "raise":
                raise RuntimeError("the model is down")
            return self.reply
        lines = re.findall(
            r"^\[(\d+)\] (?:\[[^\]]*\] )?(.*)$", prompt.rsplit("Conversation:", 1)[1], re.MULTILINE
        )
        return json.dumps(
            [{"text": f"noted: {t}", "kind": "fact", "date": None, "sources": [int(n)]} for n, t in lines]
        )


async def started(conn, name: str, instruction: str) -> str:
    brief = tasks.Brief(
        instruction=instruction,
        project={"name": name, "repo": repo(name), "client": PROJECTS.get(name, "acme")},
    )
    task = await tasks.start(conn, brief)
    await ledger.append(conn, task, "turn.started", {"turn_id": ledger.new_id(), "state": "plan"})
    return task


async def received(
    conn, chat: str, mid: str, text: str, task: str | None, reply_to: str | None = None
) -> None:
    """A person's message, bound to `task` (None: bound to no task)."""
    channel, chat_id = chat.split(":", 1)
    rid = ledger.new_id()
    await ledger.append(conn, channel, "message.received", {
        "received_id": rid, "channel": channel, "chat_id": chat_id, "message_id": mid,
        "sender_name": "Pat", "text": text, "reply_to": reply_to})  # fmt: skip
    await ledger.append(conn, channel, "message.bound", {"received_id": rid, "task_id": task, "as": "reply"})


async def sent(conn, task: str, chat: str, mid: str, text: str, *, action: str = "telegram.send_message",
               kind: str | None = "done", reply_to: str | None = None, intent: bool = True) -> str:  # fmt: skip
    """A send of Valor's: its intent (or only its held row), and its outcome
    of `kind` (None: none yet). Returns its effect id."""
    channel, chat_id = chat.split(":", 1)
    effect = ledger.new_id()
    body = {"text": text, "body": text, "reply_to": reply_to}
    described = {"effect_id": effect, "action_type": action, "target": chat_id, "payload": body}
    await ledger.append(conn, task, "effect.intent" if intent else "effect.held", described)
    if kind:
        await ledger.append(conn, task, "effect.outcome", {"effect_id": effect, "kind": kind, "result": {
            "sent": [{"channel": channel, "chat_id": chat_id, "message_id": mid}]}})  # fmt: skip
    return effect


async def notice(conn, task: str, chat: str, mid: str, text: str) -> None:
    """One of the kernel's notices before 2026-11-01, which a bridge sent."""
    channel, chat_id = chat.split(":", 1)
    nid = ledger.new_id()
    await ledger.append(conn, task, "notice.requested", {"notice_id": nid, "text": text, "about_key": nid})
    await ledger.append(conn, channel, "notice.sent", {
        "notice_id": nid, "sent": [{"channel": channel, "chat_id": chat_id, "message_id": mid}]})  # fmt: skip


@pytest.fixture
def world(fresh, tmp_path, monkeypatch):
    """A fresh database, the projects, and a thread quiet at once."""
    memory.reset()
    monkeypatch.setattr(chats, "QUIET", 0)
    with bridges.operator(tmp_path):
        yield fresh
    memory.reset()


def go(dsn: str, fn):
    async def run():
        async with await db.connect(dsn) as conn:
            return await fn(conn)

    return asyncio.run(run())


def facts(dsn: str, name: str) -> list[str]:
    """The chat facts a task of project `name` finds by search."""
    found = go(dsn, lambda c: memory.search(c, spec(name), "noted zebra quokka okapi", 50, 0))
    return sorted(r["text"] for r in found["records"] if r["origin"] == chats.ORIGIN)


def test_a_quiet_thread_becomes_facts_of_its_projects_recall_only(world):
    model = Model()

    async def seed(conn):
        t = {"before": await started(conn, "a", "the zebra plan")}
        session = await started(conn, "a", "the a chat")
        await received(conn, "telegram:-1", "1", "the zebra ships on Friday", session)
        await sent(conn, session, "telegram:-1", "2", "zebra Friday it is", reply_to="1")
        await notice(conn, session, "telegram:-1", "3", "zebra notice from Valor")
        await sent(conn, session, "telegram:-1", "4", "zebra refused send", kind=None)
        await sent(conn, session, "telegram:-1", "5", "zebra held send", kind=None, intent=False)
        await sent(conn, session, "telegram:-1", "6", "zebra failed send", kind="failed")
        await sent(conn, session, "meet:abc", "7", "zebra said on a call", action="meet.send_message")
        await received(conn, "telegram:-1", "8", "zebra to nobody", None)
        await memory.ingest(conn)
        done = await memory.chats(conn, model)
        t["after"] = await started(conn, "a", "the zebra plan again")
        await memory.ingest(conn)
        t["brief_after"] = await memory.recall(conn, t["after"], None)
        t["brief_before"] = await memory.recall(conn, t["before"], None)
        return t, done

    t, done = go(world, seed)
    assert done == {"threads": 1, "records": 3, "failed": 0}
    assert model.calls == 1
    # Pat's message, Valor's sent reply and its notice; never a refused,
    # held, failed or call send, nor a message bound to no task.
    assert facts(world, "a") == [
        "noted: Pat: the zebra ships on Friday",
        "noted: Valor: zebra Friday it is",
        "noted: Valor: zebra notice from Valor",
    ]
    # Another client's project, and the same client's other project, never.
    assert facts(world, "b") == [] and facts(world, "d") == []
    # The Brief of a task begun after the thread has them, labelled as a
    # chat's; one begun before it does not.
    assert "a fact drawn from the chat telegram:-1" in t["brief_after"]
    assert "  > noted: Pat: the zebra ships on Friday" in t["brief_after"]
    assert "noted:" not in t["brief_before"]
    # The verbatim turns are never candidates: every hit is a fact or a task's words.
    found = go(world, lambda c: memory.search(c, spec("a"), "zebra Friday", 50, 0))
    assert {r["origin"] for r in found["records"]} <= {chats.ORIGIN, "instruction"}
    assert not any(r["text"] == "the zebra ships on Friday" for r in found["records"])


def test_a_message_that_started_a_task_waits_for_its_first_turn(world):
    """A task started by message has no repo until it is provisioned: its
    message is taken once the task has run a turn, never dropped."""

    async def seed(conn):
        task = await tasks.start(conn, tasks.Brief(instruction="zebra request", project={"name": "a"}))
        await received(conn, "telegram:-1", "1", "zebra request from Tom", task)
        before = (await memory.ingest(conn))["turns"]
        provisioned = {"project": {"name": "a", "repo": repo("a"), "client": "acme"}}
        await ledger.append(conn, task, "workspace.provisioned", {"fields": provisioned})
        await ledger.append(conn, task, "turn.started", {"turn_id": ledger.new_id(), "state": "plan"})
        after = (await memory.ingest(conn))["turns"]
        await memory.chats(conn, Model())
        return before, after

    assert go(world, seed) == (0, 1)
    assert facts(world, "a") == ["noted: Pat: zebra request from Tom"]


def test_one_chat_with_two_projects_makes_a_thread_of_each(world):
    """A Tom DM carrying a reply bound to an a task, then a message bound to
    a b task: each project's facts come only from its own turns."""

    async def seed(conn):
        ta, tb = await started(conn, "a", "a work"), await started(conn, "b", "b work")
        await received(conn, "telegram:42", "1", "quokka for a", ta)
        await received(conn, "telegram:42", "2", "okapi for b", tb)
        await memory.ingest(conn)
        return await memory.chats(conn, Model())

    assert go(world, seed)["threads"] == 2
    assert facts(world, "a") == ["noted: Pat: quokka for a"]
    assert facts(world, "b") == ["noted: Pat: okapi for b"]


def test_an_email_thread_holds_valors_reply(world):
    async def seed(conn):
        task = await started(conn, "a", "mail")
        await received(conn, "email:<root@x>", "<root@x>", "zebra invoice question", task)
        await sent(conn, task, "email:<root@x>", "<r1@x>", "zebra invoice answer", action="email.send",
                   reply_to="<root@x>")  # fmt: skip
        await memory.ingest(conn)
        return await memory.chats(conn, Model())

    assert go(world, seed) == {"threads": 1, "records": 2, "failed": 0}
    assert facts(world, "a") == ["noted: Pat: zebra invoice question", "noted: Valor: zebra invoice answer"]


def test_a_send_taken_before_its_outcome_is_a_turn_once_the_outcome_lands(world):
    """A chat reply's effect runs after the turn whose ingest saw only its
    intent: the next ingest takes it."""

    async def seed(conn):
        task = await started(conn, "a", "work")
        await received(conn, "telegram:-1", "1", "zebra question", task)
        effect = await sent(conn, task, "telegram:-1", "2", "zebra answer", kind=None, reply_to="1")
        first = await memory.ingest(conn)
        await ledger.append(conn, task, "effect.outcome", {"effect_id": effect, "kind": "done", "result": {
            "sent": [{"channel": "telegram", "chat_id": "-1", "message_id": "2"}]}})  # fmt: skip
        second = await memory.ingest(conn)
        await memory.chats(conn, Model())
        return first["turns"], second["turns"]

    assert go(world, seed) == (1, 1)
    assert facts(world, "a") == ["noted: Pat: zebra question", "noted: Valor: zebra answer"]


def test_quiet_unchanged_regrown_empty_and_failing_threads(world, monkeypatch):
    model = Model()
    state = {}

    async def first(conn):
        state["task"] = await started(conn, "a", "work")
        await received(conn, "telegram:-1", "1", "zebra one", state["task"])
        await memory.ingest(conn)
        monkeypatch.setattr(chats, "QUIET", 900)
        active = await memory.chats(conn, model)
        monkeypatch.setattr(chats, "QUIET", 0)
        return active, await memory.chats(conn, model), await memory.chats(conn, model)

    active, once, again = go(world, first)
    # Active within fifteen minutes: not consolidated; then once, and an
    # unchanged thread is not asked again.
    assert active == {"threads": 0, "records": 0, "failed": 0}
    assert once["records"] == 1 and again["threads"] == 0 and model.calls == 1

    def grow(mid: str, text: str):
        async def go_on(conn):
            await received(conn, "telegram:-1", mid, text, state["task"], reply_to="1")
            await memory.ingest(conn)
            return await memory.chats(conn, model)

        return go(world, go_on)

    # A regrown thread replaces its facts: the new count, never old plus new.
    assert grow("2", "zebra two")["records"] == 2
    assert facts(world, "a") == ["noted: Pat: zebra one", "noted: Pat: zebra two"]

    model.reply = "raise"
    failed = grow("3", "zebra three")
    assert failed == {"threads": 0, "records": 0, "failed": 1}
    assert len(facts(world, "a")) == 2  # nothing written; tried again next run
    model.reply = "[]"
    assert go(world, lambda c: memory.chats(c, model)) == {"threads": 1, "records": 0, "failed": 0}
    assert facts(world, "a") == []


def test_a_project_move_leaves_one_set_under_the_new_project(world):
    async def seed(conn):
        task = await started(conn, "a", "work")
        await received(conn, "telegram:-1", "1", "zebra before the move", task)
        await memory.ingest(conn)
        await memory.chats(conn, Model())
        await memory.move(conn, repo("a"), repo("a2"))
        await memory.ingest(conn)
        # A late turn bound to the task from before the move.
        await received(conn, "telegram:-1", "2", "zebra after the move", task, reply_to="1")
        await memory.ingest(conn)
        await memory.chats(conn, Model())

    go(world, seed)

    async def stored(conn):
        with psycopg.connect(memory.dsn_for(conn)) as m:
            return m.execute(
                "SELECT project FROM memory.record WHERE origin = %s", (chats.ORIGIN,)
            ).fetchall()

    assert go(world, stored) == [(repo("a2"),), (repo("a2"),)]
    moved = SimpleNamespace(repo=repo("a2"), client="acme")
    found = go(world, lambda c: memory.search(c, moved, "zebra noted", 50, 0))
    texts = [r["text"] for r in found["records"] if r["origin"] == chats.ORIGIN]
    assert sorted(texts) == ["noted: Pat: zebra after the move", "noted: Pat: zebra before the move"]


def test_extraction_holds_no_lock_and_a_turn_does_not_wait_for_it(world, monkeypatch):
    model = Model()
    model.gate = threading.Event()

    async def seed(conn):
        task = await started(conn, "a", "work")
        await received(conn, "telegram:-1", "1", "zebra waits", task)
        await memory.ingest(conn)

    go(world, seed)
    out = {}
    runner = threading.Thread(target=lambda: out.update(first=go(world, lambda c: memory.chats(c, model))))
    runner.start()
    try:
        assert model.entered.wait(10)

        # While the model is asked: an ingest takes rows, and a second run
        # returns at once.
        async def meanwhile(conn):
            await started(conn, "a", "more work")
            return await memory.ingest(conn), await memory.chats(conn, Model())

        took, second = go(world, meanwhile)
        assert took["rows"] >= 1
        assert second == {"skipped": "another run is consolidating"}
    finally:
        model.gate.set()
        runner.join(10)
    assert out["first"]["records"] == 1

    # A turn's finish starts the run on its own when a thread is due, and
    # returns without it.
    started_with = []
    monkeypatch.setattr(memory.subprocess, "Popen", lambda argv, **kw: started_with.append(argv))
    go(world, lambda c: received(c, "telegram:-1", "2", "zebra again", None))
    asyncio.run(memory.after_turn(world))
    assert started_with == []  # nothing due: the new message was bound to no task
    go(world, lambda c: received(c, "telegram:-1", "3", "zebra once more", None))

    async def due(conn):
        task = await started(conn, "a", "w")
        await received(conn, "telegram:-1", "4", "zebra due", task)

    go(world, due)
    asyncio.run(memory.after_turn(world))
    assert started_with and started_with[0][1:5] == ["-m", "core", "memory", "chats"]


def test_off_unreachable_and_quoted(world, monkeypatch):
    with bridges.configure(memory="off"):
        assert go(world, lambda c: memory.chats(c, Model())) == {"memory": "off"}
    monkeypatch.setattr(memory, "unreachable", lambda dsn, timeout=2.0: "refused")
    assert go(world, lambda c: memory.chats(c, Model()))["skipped"].startswith(
        "the store could not be reached"
    )
    monkeypatch.undo()
    monkeypatch.setattr(chats, "QUIET", 0)

    async def seed(conn):
        task = await started(conn, "a", "work")
        await received(conn, "telegram:-1", "1", "zebra", task)
        await memory.ingest(conn)
        model = Model()
        model.reply = json.dumps([{"text": "# zebra heading\n> zebra quote", "sources": [1]}])
        await memory.chats(conn, model)
        later = await started(conn, "a", "zebra heading quote")
        await memory.ingest(conn)
        return await memory.recall(conn, later, None)

    brief = go(world, seed)
    assert "  > \\# zebra heading\n  > \\> zebra quote" in brief


def test_the_model_key_is_read_from_1password_into_the_kernels_key_file(world, tmp_path, monkeypatch, capsys):
    """`judgement-keys` stores the OpenRouter key from `openrouter_key_ref`
    beside Jev's; `chats` asks the model with it, and without it is skipped
    naming it."""
    import core.__main__ as cli
    from core import credentials

    vault = tmp_path / "vault.env"
    vault.write_text("TYPESAFE_API_KEY=jev\n")
    asked = []
    monkeypatch.setattr(credentials, "op_read", lambda ref, env: asked.append(ref) or "or-key")
    monkeypatch.setattr(memory, "_openrouter", lambda key, prompt: asked.append(key) or "[]")

    async def due(conn):
        task = await started(conn, "a", "work")
        await received(conn, "telegram:-1", "1", "zebra", task)
        await memory.ingest(conn)

    go(world, due)
    with bridges.configure(pg_passfile=str(tmp_path / "keys" / "pgpass"), vault_env=str(vault),
                           openrouter_key_ref="op://v/item/credential"):  # fmt: skip
        assert go(world, lambda c: memory.chats(c))["skipped"].count("OPENROUTER_API_KEY") == 1
        monkeypatch.setattr("sys.argv", ["core", "judgement-keys"])
        cli.main()
        assert "OPENROUTER_API_KEY: written" in capsys.readouterr().out
        assert go(world, lambda c: memory.chats(c)) == {"threads": 1, "records": 0, "failed": 0}
    assert asked == ["op://v/item/credential", "or-key"]
