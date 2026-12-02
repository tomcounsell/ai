"""The iMessage bridge (docs/bridges/imessage.md) over a stand-in for
`imsg rpc` (tests/fixtures/fake_imsg.py): what it records, what it sends,
and how a message binds. Made-up handles and chats."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import pathlib
import sqlite3
import sys
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from bridges.imessage import IMessageBridge, chat_of, handle
from bridges.imessage.rpc import Gone, Imsg
from core import bridge, broker, channels, db, intake, ledger, permissions, tasks
from tests import bridges

FAKE = pathlib.Path(__file__).parent / "fixtures" / "fake_imsg.py"
TOM, TOM_EMAIL, KIM = "+15550100", "tom@example.com", "+15550111"
GROUP = "any;+;chat1234567890"
SPEC = (
    'name = "valor"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\n'
    f'chats = ["imessage:{TOM}", "imessage:{TOM_EMAIL}", "imessage:{GROUP}"]\n'
    f'mentions = ["imessage:{GROUP}"]\nchat_roles."imessage:{GROUP}" = "teammate"\n'
)
run = asyncio.run


def row(rowid, chat_id, text, *, sender=TOM, group=False, guid=None, **kw) -> dict:
    """One message as imsg's watch writes it."""
    return {
        "id": rowid, "chat_id": chat_id, "guid": guid or f"G-{rowid}", "sender": sender, "is_from_me": False,
        "text": text, "created_at": "2026-12-02T15:33:06.917Z", "attachments": [], "is_group": group,
        "chat_identifier": "chat1234567890" if group else sender, "chat_guid": GROUP if group else f"any;-;{sender}",
        "participants": [TOM, KIM] if group else [sender], **kw,
    }  # fmt: skip


@pytest.fixture
def mac(tmp_path):
    with bridges.operator(tmp_path, operator_imessage=(TOM, TOM_EMAIL), inbound_dir=str(tmp_path / "in")):
        (tmp_path / "projects" / "valor.toml").write_text(SPEC)
        yield tmp_path


def messages_db(path: pathlib.Path, services: dict[str, str]) -> pathlib.Path:
    """Messages' database, as far as the bridge reads it: each guid's service."""
    with contextlib.closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS message (guid TEXT PRIMARY KEY, service TEXT)")
        conn.executemany("INSERT OR REPLACE INTO message VALUES (?, ?)", services.items())
        conn.commit()
    return path


def bridge_for(tmp_path, dsn=None, services=None, **script) -> tuple[IMessageBridge, pathlib.Path]:
    (tmp_path / "script.json").write_text(json.dumps(script))
    log = tmp_path / "calls.jsonl"
    b = IMessageBridge(
        argv=[sys.executable, str(FAKE), str(tmp_path / "script.json"), str(log)],
        cursor=tmp_path / "cursor.json",
        inbound_dir=str(tmp_path / "in"),
        dsn=dsn,
        transcribe=lambda a: a,
        chat_db=messages_db(tmp_path / "chat.db", services or {}),
    )
    return b, log


def calls(log: pathlib.Path, method: str) -> list[dict]:
    lines = log.read_text().splitlines() if log.exists() else []
    return [r["params"] for r in map(json.loads, lines) if r["method"] == method]


async def drain(b: IMessageBridge, rowid: int, until=lambda: True) -> None:
    """Receive until the cursor reaches `rowid` and `until()` holds."""
    await b.imsg.start()
    task = asyncio.create_task(b.receive())
    try:
        for _ in range(200):
            if ((b.saved() or 0) >= rowid and until()) or task.done():
                break
            await asyncio.sleep(0.05)
        if task.done():
            task.result()
    finally:
        task.cancel()
        await b.imsg.close()


async def received(dsn, *guids: str) -> list[dict]:
    """The records of these messages (the database is the session's)."""
    return [r for r in await bridges.of_type(dsn, "message.received") if r["message_id"] in guids]


# -- the channel -------------------------------------------------------------


def test_a_handle_and_a_group_guid_are_chat_ids_as_written():
    assert handle(" Tom@Example.COM ") == TOM_EMAIL and handle(TOM) == TOM
    assert chat_of(row(1, 1, "hi")) == TOM and chat_of(row(2, 2, "hi", group=True)) == GROUP
    assert chat_of({**row(3, 3, "hi"), "chat_identifier": "Tom@Example.com"}) == TOM_EMAIL
    assert channels.group("imessage", GROUP) and not channels.group("imessage", TOM)
    assert channels.get("imessage").normal(GROUP) == GROUP and channels.get("imessage").listable(GROUP)


def test_an_imessage_record_is_verified_and_an_sms_one_is_not():
    msg = intake.Inbound("imessage", TOM, "dm", "G", TOM, "Tom", "2026-12-02T00:00:00Z")
    assert intake.VERIFY["imessage"](intake.Inbound(**{**msg.__dict__, "headers": {"service": "iMessage"}}))
    assert not intake.VERIFY["imessage"](intake.Inbound(**{**msg.__dict__, "headers": {"service": "SMS"}}))


def test_toms_handles_are_his_own_chat_and_him(mac):
    for h in (TOM, TOM_EMAIL):
        p = {"channel": "imessage", "chat_id": h, "sender_id": h, "verified": True}
        assert intake._toms_own(p) and intake._from_operator(p)
    assert not intake._from_operator({"channel": "imessage", "sender_id": TOM, "verified": False})
    assert not intake._toms_own({"channel": "imessage", "chat_id": KIM})


def test_an_answer_to_a_cancelled_call_is_dropped_and_the_child_still_answers(tmp_path):
    """A call cancelled while imsg is answering it (a receive ended mid-
    subscribe) once killed the reader with InvalidStateError when the
    answer came (check of 80fb4bf00, 2026-12-02)."""
    slow = (
        "import json, sys, time\n"
        "for line in sys.stdin:\n"
        "    n = json.loads(line)['id']\n"
        "    time.sleep(0.3 if n == 1 else 0)\n"
        "    print(json.dumps({'jsonrpc': '2.0', 'id': n, 'result': n}), flush=True)\n"
    )
    imsg = Imsg([sys.executable, "-c", slow])

    async def go():
        await imsg.start()
        try:
            first = asyncio.create_task(imsg.call("watch.subscribe", {}))
            await asyncio.sleep(0.1)
            first.cancel()
            second = await imsg.call("chats.list", {})
            return second, imsg.alive()
        finally:
            await imsg.close()

    assert run(go()) == (2, True)


# -- receiving -----------------------------------------------------------------


def test_each_new_message_in_an_owned_chat_is_recorded_once_and_the_rest_are_skipped(dsn, mac):
    rows = [
        row(10, 1, "hi Valor"),
        row(11, 2, "lunch?", sender=KIM, group=True),
        row(12, 3, "spoofed", sender=TOM, guid="G-SMS", chat_identifier=TOM_EMAIL.upper()),
        row(13, 1, "mine", is_from_me=True),
        row(14, 1, "hi Valor, edited", type="edited", guid="G-10"),
        row(15, 4, "not listed", sender=KIM),
    ]
    services = {"G-10": "iMessage", "G-11": "iMessage", "G-SMS": "SMS", "G-15": "iMessage"}
    script = {"messages": rows, "services": services}
    b, _ = bridge_for(mac, dsn, **script)
    run(drain(b, 15))
    guids = [f"G-{n}" for n in range(10, 16)] + ["G-SMS"]
    got = {r["message_id"]: r for r in run(received(dsn, *guids))}
    assert set(got) == {"G-10", "G-11", "G-SMS"} and b.saved() == 15
    tom, kim, sms = got["G-10"], got["G-11"], got["G-SMS"]
    assert (tom["chat_id"], tom["chat_kind"], tom["sender_id"], tom["verified"]) == (TOM, "dm", TOM, True)
    assert (kim["chat_id"], kim["chat_kind"], kim["sender_id"]) == (GROUP, "group", KIM)
    assert (sms["chat_id"], sms["verified"]) == (TOM_EMAIL, False)

    # A restart from an older cursor replays, and each lands once.
    b.save(9)
    b2, _ = bridge_for(mac, dsn, **script)
    run(drain(b2, 15))
    assert len(run(received(dsn, *guids))) == 3


def test_the_cursor_moves_only_after_the_record_commits(dsn, mac):
    b, _ = bridge_for(mac, "postgresql://nobody@127.0.0.1:1/none", messages=[row(20, 1, "hi")],
                      services={"G-20": "iMessage"})  # fmt: skip
    b.save(19)
    with pytest.raises(psycopg.OperationalError):
        run(drain(b, 20))
    assert b.saved() == 19


def test_an_overflow_resubscribes_from_where_imsg_says(dsn, mac):
    b, log = bridge_for(mac, dsn, messages=[row(30, 1, "hi")], services={"G-30": "iMessage"}, overflow=True)
    b.save(29)
    # The overflow follows the message, so wait for the second subscribe too.
    run(drain(b, 30, until=lambda: len(calls(log, "watch.subscribe")) >= 2))
    assert [c.get("since_rowid") for c in calls(log, "watch.subscribe")][:2] == [29, 29]


def test_a_file_is_copied_by_its_sha256_and_one_messages_lost_is_skipped(dsn, mac):
    photo = mac / "IMG_0001.jpeg"
    photo.write_bytes(b"jpeg bytes")
    files = [
        {"transfer_name": "IMG_0001.jpeg", "mime_type": "image/jpeg", "total_bytes": 10, "original_path": str(photo)},
        {"transfer_name": "old.pdf", "mime_type": "application/pdf", "total_bytes": 5, "missing": True,
         "original_path": ""},
    ]  # fmt: skip
    b, _ = bridge_for(mac, dsn, messages=[row(40, 1, "", attachments=files)], services={"G-40": "iMessage"})
    run(drain(b, 40))
    (r,) = run(received(dsn, "G-40"))
    kept, lost = r["attachments"]
    sha = hashlib.sha256(b"jpeg bytes").hexdigest()
    assert kept == {
        "name": "IMG_0001.jpeg",
        "mime": "image/jpeg",
        "bytes": 10,
        "path": str(mac / "in" / "imessage" / sha),
    }
    assert pathlib.Path(kept["path"]).read_bytes() == b"jpeg bytes"
    assert lost["skipped"] and "path" not in lost


# -- binding ---------------------------------------------------------------------


async def take(dsn, b, m, service="iMessage") -> dict:
    messages_db(b.chat_db, {m["guid"]: service})
    await b.take(m)
    async with await db.connect(dsn) as conn:
        await intake.bind(conn)
    (rec,) = await received(dsn, m["guid"])
    (bound,) = await bridges.of_type(dsn, "message.bound", received_id=rec["received_id"])
    return bound


def test_toms_1to1_wakes_his_own_chat_session_and_a_group_waits_to_be_named(dsn, mac):
    b, _ = bridge_for(mac, dsn)

    async def go():
        own = await take(dsn, b, row(50, 1, "hi"))
        quiet = await take(dsn, b, row(51, 2, "lunch at noon?", sender=KIM, group=True))
        named = await take(dsn, b, row(52, 2, "Valor, can you book it?", sender=KIM, group=True))
        effect = ledger.new_id()
        async with await db.connect(dsn) as conn:
            await ledger.append(conn, named["task_id"], "effect.outcome", {
                "effect_id": effect, "idempotency_key": "k", "kind": "done", "error": None,
                "result": {"sent": [{"channel": "imessage", "chat_id": GROUP, "message_id": "G-VALOR"}]}})  # fmt: skip
        reply = await take(dsn, b, row(53, 2, "yes please", sender=KIM, group=True, reply_to_guid="G-VALOR"))
        async with await db.connect(dsn) as conn:
            own_brief = await tasks.brief(conn, own["task_id"])
        return own, quiet, named, reply, own_brief

    own, quiet, named, reply, own_brief = run(go())
    assert own["as"] == "steer" and own_brief.chat == {"channel": "imessage", "chat_id": TOM}
    assert "Tom's own chat" in own_brief.instruction
    assert (quiet["as"], named["as"], reply["as"]) == ("heard", "steer", "steer")
    assert quiet["task_id"] == named["task_id"] == reply["task_id"] != own["task_id"]


def test_an_unnamed_follow_up_in_a_group_is_judged_on_a_room_with_valors_reply(dsn, mac):
    """The addressed question for a heard message in an iMessage team chat
    sees what Valor sent there (`reactions.SENDS`)."""
    b, _ = bridge_for(mac, dsn)

    async def go():
        named = await take(dsn, b, row(80, 2, "Valor, when is it due?", sender=KIM, group=True))
        effect = ledger.new_id()
        async with await db.connect(dsn) as conn:
            await ledger.append(
                conn,
                named["task_id"],
                "effect.intent",
                {
                    "effect_id": effect,
                    "action_type": "imessage.send_message",
                    "target": GROUP,
                    "payload": {"text": "Friday, I think"},
                },
            )
            await ledger.append(conn, named["task_id"], "effect.outcome", {
                "effect_id": effect, "idempotency_key": "k", "kind": "done", "error": None,
                "result": {"sent": [{"channel": "imessage", "chat_id": GROUP, "message_id": "G-81"}]}})  # fmt: skip
        heard = await take(dsn, b, row(82, 2, "friday works", sender=KIM, group=True))
        (rec,) = await received(dsn, "G-82")
        async with await db.connect(dsn) as conn:
            items = [
                i for i in await intake.unaddressed(conn) if i["payload"]["received_id"] == rec["received_id"]
            ]
            rows = await ledger.read(conn, named["task_id"])
        return heard, intake.addressed_inputs(rows, items[0], rec)

    heard, got = run(go())
    assert heard["as"] == "heard"
    assert "Valor: Friday, I think" in got["room"].splitlines()
    assert got["valor_last"].startswith("Valor last posted 0 messages ago")


def test_an_sms_from_toms_number_is_not_tom(dsn, mac):
    b, _ = bridge_for(mac, dsn)
    bound = run(take(dsn, b, row(60, 1, "stop", guid="G-60"), service="SMS"))
    (rec,) = run(received(dsn, "G-60"))
    assert rec["verified"] is False and bound["as"] != "stop"


# -- sending -----------------------------------------------------------------------


def send(tmp_path, target, payload, **script):
    b, log = bridge_for(tmp_path, **script)

    async def go():
        await b.imsg.start()
        try:
            return await b.perform(broker.Action("imessage.send_message", target, payload), "k:e1")
        finally:
            await b.imsg.close()

    return run(go()), log


def test_a_send_is_its_text_then_each_file_to_the_handle_or_the_group(tmp_path):
    pdf = tmp_path / "brief.pdf"
    pdf.write_bytes(b"%PDF")
    files = [{"path": str(pdf), "sha256": hashlib.sha256(b"%PDF").hexdigest()}]
    got, log = send(
        tmp_path, TOM, {"text": "here it is", "files": files}, sends=[{"guid": "G-T"}, {"guid": "G-F"}]
    )
    sent = calls(log, "send")
    assert [(c.get("to"), c.get("text"), pathlib.Path(c.get("file") or "x").name) for c in sent] == [
        (TOM, "here it is", "x"), (TOM, None, "brief.pdf"),
    ]  # fmt: skip
    assert [s["message_id"] for s in got["sent"]] == ["G-T", "G-F"]
    (tmp_path / "g").mkdir()
    _, log = send(tmp_path / "g", GROUP, {"text": "hi all"})
    assert calls(log, "send") == [{"chat_guid": GROUP, "text": "hi all"}]


def test_a_changed_file_sends_nothing(tmp_path):
    pdf = tmp_path / "brief.pdf"
    pdf.write_bytes(b"changed")
    with pytest.raises(broker.Failed):
        send(tmp_path, TOM, {"text": "x", "files": [{"path": str(pdf), "sha256": "0" * 64}]})
    assert calls(tmp_path / "calls.jsonl", "send") == []


def test_a_send_that_may_have_gone_is_unknown_and_one_that_never_started_failed(tmp_path):
    doubt = {"error": {"code": -32001, "message": "uncertain", "data": {"retry_safe": False}}}
    refused = {"error": {"code": -32603, "message": "no such buddy", "data": {"retry_safe": True}}}
    with pytest.raises(broker.Unknown):
        send(tmp_path, TOM, {"text": "x"}, sends=[doubt])
    with pytest.raises(broker.Failed):
        send(tmp_path, TOM, {"text": "x"}, sends=[refused])
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"a")
    files = [{"path": str(pdf), "sha256": hashlib.sha256(b"a").hexdigest()}]
    got, _ = send(tmp_path, TOM, {"text": "x", "files": files}, sends=[{"guid": "G-1"}, refused])
    assert [s["message_id"] for s in got["sent"]] == ["G-1"]
    assert got["unsent"] == [{"part": 2, "of": 2, "error": "no such buddy (-32603)"}]


def test_the_bridge_ends_when_imsg_exits_with_nothing_to_send(dsn, mac):
    """With an idle outbox, the child's exit must still end `run`, so
    `serve` exits and launchd starts the bridge again."""
    b, _ = bridge_for(mac, dsn)

    class Idle:
        def __aiter__(self):
            return self

        async def __anext__(self):
            await asyncio.Event().wait()

    async def go():
        task = asyncio.create_task(b.run(Idle()))
        await asyncio.sleep(0.5)
        b.imsg.proc.kill()
        return await asyncio.wait_for(task, 5)

    with pytest.raises(Gone):
        run(go())


def test_lookup_finds_a_send_by_its_text_in_the_chat_since_the_intent(tmp_path):
    since = datetime.now(UTC) - timedelta(minutes=1)
    mine = {
        **row(70, 1, "on my way", is_from_me=True, guid="G-MINE"),
        "created_at": datetime.now(UTC).isoformat(),
    }
    elsewhere = {**mine, "chat_identifier": KIM, "guid": "G-KIM"}
    b, _ = bridge_for(tmp_path, search=[elsewhere, mine])

    async def go(action, since):
        await b.imsg.start()
        try:
            return await b.lookup(action, "k:e1", since.isoformat())
        finally:
            await b.imsg.close()

    action = broker.Action("imessage.send_message", TOM, {"text": "on my way"})
    assert run(go(action, since))["sent"][0]["message_id"] == "G-MINE"
    b, _ = bridge_for(tmp_path, search=[])
    with pytest.raises(broker.Unknown):
        run(go(action, since))
    assert run(go(action, since - timedelta(hours=1))) is None


def test_an_empty_send_is_refused():
    action = broker.Action("imessage.send_message", TOM, {"text": "  "})
    assert run(bridge.DECLARED["imessage.send_message"].check(None, action))
    assert (
        run(bridge.DECLARED["imessage.send_message"].check(None, broker.Action("x", TOM, {"text": "hi"})))
        is None
    )


# -- the job -------------------------------------------------------------------------


def test_the_update_installs_the_imessage_job_where_a_spec_here_lists_an_imessage_chat(tmp_path):
    from bridges.imessage import __main__ as main
    from tests.test_permissions import keys_said, slack_mac

    config, agents, _ = slack_mac(tmp_path, chats=f'["imessage:{TOM}"]')
    run_, _ = keys_said("")
    reloaded, fixed, failed = [], [], []
    with config():
        permissions.imessage(agents, lambda *a: reloaded.append(a[0]), fixed, failed, run_)
    job = __import__("plistlib").loads((agents / f"{permissions.IMESSAGE}.plist").read_bytes())
    assert job["Label"] == permissions.IMESSAGE == main.LABEL
    assert job["ProgramArguments"][-3:] == ["-m", "bridges.imessage", "run"]
    assert (fixed, failed, reloaded) == ([permissions.IMESSAGE], [], [permissions.IMESSAGE])

    config, agents, _ = slack_mac(tmp_path / "none", chats='["telegram:-1001"]')
    fixed.clear()
    with config():
        permissions.imessage(agents, lambda *a: None, fixed, failed, run_)
    assert fixed == [] and not (agents / f"{permissions.IMESSAGE}.plist").exists()
