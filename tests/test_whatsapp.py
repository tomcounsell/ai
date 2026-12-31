"""The WhatsApp bridge (docs/bridges/whatsapp.md) over a stand-in for its
Node child (tests/fixtures/fake_wa.py): what it records and what it never
touches, what it sends, how a message binds, and where the job is
installed. Made-up numbers and groups."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import pathlib
import plistlib
import subprocess
import sys

import pytest

import bridges.whatsapp as wa
from bridges.rpc import Gone
from bridges.whatsapp import WhatsAppBridge, chat_id, jid, marks, part_id
from core import bridge, broker, channels, db, intake, ledger, permissions, rollout
from tests import bridges

FAKE = pathlib.Path(__file__).parent / "fixtures" / "fake_wa.py"
TOM, KIM, STRANGER = "+15550100", "+15550111", "+15550199"
GROUP, OTHER_GROUP = "120363000000000001@g.us", "120363000000000002@g.us"
ME = {"pn": "15550123@s.whatsapp.net", "lid": "99887766554433@lid"}
SPEC = (
    'name = "valor"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\n'
    f'chats = ["whatsapp:{TOM}", "whatsapp:{GROUP}"]\n'
    f'mentions = ["whatsapp:{GROUP}"]\nchat_roles."whatsapp:{GROUP}" = "teammate"\n'
)
run = asyncio.run


def msg(mid, chat, text="", *, sender=None, upsert="notify", ts=1796638300, **kw) -> dict:
    """One `message` note as wa.mjs writes it."""
    group = chat.endswith("@g.us")
    return {
        "method": "message", "id": mid, "upsert": upsert, "chat": chat, "is_group": group, "from_me": False,
        "sender": sender or chat, "push_name": "Someone", "ts": ts, "text": text, "mentioned": [],
        "quoted_id": None, "quoted_text": "", "media": None, **kw,
    }  # fmt: skip


def pn(number: str) -> str:
    return f"{number[1:]}@s.whatsapp.net"


@pytest.fixture
def mac(tmp_path):
    with bridges.operator(tmp_path, operator_whatsapp=(TOM,), inbound_dir=str(tmp_path / "in")):
        (tmp_path / "projects" / "valor.toml").write_text(SPEC)
        yield tmp_path


def bridge_for(tmp_path, dsn=None, transcribe=lambda a: a, **script) -> tuple[WhatsAppBridge, pathlib.Path]:
    """A bridge on the fake child, its stderr into `job.log` as launchd
    writes the job's; `notes` end with a `done` state the drain waits for."""
    script = {**script, "notes": [{"method": "state", "state": "open", "me": ME},
                                  *script.get("notes", []), {"method": "state", "state": "done"}]}  # fmt: skip
    (tmp_path / "script.json").write_text(json.dumps(script))
    calls_log = tmp_path / "calls.jsonl"
    argv = ["/bin/sh", "-c", f'exec "$0" "$@" 2>>{tmp_path / "job.log"}', sys.executable, str(FAKE),
            str(tmp_path / "script.json"), str(calls_log)]  # fmt: skip
    b = WhatsAppBridge(argv=argv, inbound_dir=str(tmp_path / "in"), dsn=dsn, transcribe=transcribe)
    return b, calls_log


def calls(log: pathlib.Path, method: str) -> list[dict]:
    lines = log.read_text().splitlines() if log.exists() else []
    return [r["params"] for r in map(json.loads, lines) if r["method"] == method]


async def drain(b: WhatsAppBridge) -> None:
    """Receive until the fake's last note, `done`, is taken."""
    done = asyncio.Event()
    state = b.state
    b.state = lambda note: done.set() if note["state"] == "done" else state(note)
    await b.child.start()
    task = asyncio.create_task(b.receive())
    try:
        waiting = asyncio.create_task(done.wait())
        await asyncio.wait({task, waiting}, timeout=10, return_when=asyncio.FIRST_COMPLETED)
        if task.done():
            task.result()
    finally:
        task.cancel()
        await b.child.close()


async def received(dsn, *ids: str) -> list[dict]:
    return [r for r in await bridges.of_type(dsn, "message.received") if r["message_id"] in ids]


# -- the channel -------------------------------------------------------------


def test_a_phone_and_a_group_are_chat_ids_and_anything_else_is_none():
    assert chat_id(pn(TOM)) == TOM and chat_id("15550100:7@s.whatsapp.net") == TOM
    assert chat_id(GROUP) == GROUP and jid(TOM) == pn(TOM) and jid(GROUP) == GROUP
    for other in ("status@broadcast", "99887766554433@lid", "1203630@newsletter", "", None):
        assert chat_id(other) is None
    assert channels.group("whatsapp", GROUP) and not channels.group("whatsapp", TOM)
    assert channels.get("whatsapp").listable(TOM) and channels.get("whatsapp").listable(GROUP)
    assert not channels.get("whatsapp").listable("99887766554433@lid")


def test_toms_number_is_his_own_chat_and_him(mac):
    p = {"channel": "whatsapp", "chat_id": TOM, "sender_id": TOM, "verified": True}
    assert intake._toms_own(p) and intake._from_operator(p)
    assert not intake._toms_own({"channel": "whatsapp", "chat_id": KIM})
    assert not intake._from_operator({"channel": "whatsapp", "sender_id": KIM, "verified": True})


def test_markdown_is_written_as_whatsapp_marks_outside_code():
    assert marks("**done** and ~~old~~\n## Next\n[site](https://x.test)") == (
        "*done* and ~old~\n*Next*\nsite (https://x.test)"
    )
    assert marks("`**kept**` and ```\n**kept**\n```") == "`**kept**` and ```\n**kept**\n```"


# -- receiving: what is read, and what never is ---------------------------------


def test_a_listed_1to1_is_recorded_once_and_the_rest_leave_nothing(dsn, mac, caplog):
    caplog.set_level(logging.DEBUG)
    photo = {"kind": "image", "mime": "image/jpeg", "name": "", "bytes": 5, "ptt": False}
    notes = [
        msg("3EB0A1", pn(TOM), "hi Valor", quoted_id="3EB0Q", quoted_text="earlier"),
        msg("3EB0U1", pn(STRANGER), "unlisted", media=photo),
        msg("3EB0U2", OTHER_GROUP, "unlisted group", sender=pn(KIM), media=photo),
        msg("3EB0M1", pn(TOM), "mine", from_me=True),
        msg("3EB0H1", pn(TOM), "from history", upsert="append"),
        msg("3EB0S1", "status@broadcast", "a status", sender=pn(KIM)),
        msg("3EB0A1", pn(TOM), "hi Valor"),  # WhatsApp's redelivery
    ]
    b, log = bridge_for(mac, dsn, notes=notes, media={"3EB0U1": "jpeg", "3EB0U2": "jpeg"},
                        log=["whatsapp child: open"])  # fmt: skip
    run(drain(b))
    ids = ["3EB0A1", "3EB0U1", "3EB0U2", "3EB0M1", "3EB0H1", "3EB0S1"]
    (tom,) = run(received(dsn, *ids))
    assert (tom["chat_id"], tom["chat_kind"], tom["sender_id"], tom["verified"]) == (TOM, "dm", TOM, True)
    assert tom["reply_to"] == "3EB0Q" and tom["text"] == "hi Valor"
    # The unlisted messages: no media asked for, no file, and no trace of
    # either in the bridge's logging or the job's log.
    assert calls(log, "media.download") == []
    assert not (mac / "in" / "whatsapp").exists()
    job_log = (mac / "job.log").read_text()
    for trace in ("3EB0U1", "3EB0U2", STRANGER, STRANGER[1:], OTHER_GROUP, "unlisted"):
        assert trace not in caplog.text and trace not in job_log


def test_messages_land_whatever_their_timestamps(dsn, mac):
    """No time cursor: a same-second message and an older one in another
    chat after a newer one each land."""
    notes = [
        msg("3EB0T1", GROUP, "Valor first", sender=pn(KIM), ts=1796638300),
        msg("3EB0T2", GROUP, "Valor same second", sender=pn(KIM), ts=1796638300),
        msg("3EB0T3", pn(TOM), "sent earlier, delivered late", ts=1796638000),
    ]
    b, _ = bridge_for(mac, dsn, notes=notes)
    run(drain(b))
    assert {r["message_id"] for r in run(received(dsn, "3EB0T1", "3EB0T2", "3EB0T3"))} == {
        "3EB0T1", "3EB0T2", "3EB0T3",
    }  # fmt: skip


def test_an_unresolved_lid_chat_is_dropped_before_its_media_with_a_count_only_line(dsn, mac, caplog):
    caplog.set_level(logging.INFO)
    voice = {"kind": "audio", "mime": "audio/ogg; codecs=opus", "name": "", "bytes": 4, "ptt": True}
    b, log = bridge_for(mac, dsn, notes=[msg("3EB0L1", "99887766554433@lid", "hi", media=voice)],
                        media={"3EB0L1": "opus"})  # fmt: skip
    run(drain(b))
    assert run(received(dsn, "3EB0L1")) == [] and calls(log, "media.download") == []
    lines = [r.getMessage() for r in caplog.records if "unresolved LID" in r.getMessage()]
    assert lines == ["whatsapp: 1 messages dropped from chats with no phone number (unresolved LID)"]
    assert "99887766554433" not in caplog.text and "3EB0L1" not in caplog.text


def test_media_is_saved_by_sha256_a_voice_note_transcribed_and_a_lost_one_skipped(dsn, mac):
    photo = {"kind": "image", "mime": "image/jpeg", "name": "", "bytes": 4, "ptt": False}
    voice = {"kind": "audio", "mime": "audio/ogg; codecs=opus", "name": "", "bytes": 4, "ptt": True}
    notes = [msg("3EB0P1", pn(TOM), "", media=photo), msg("3EB0V1", pn(TOM), "", media=voice),
             msg("3EB0X1", pn(TOM), "old", media=photo)]  # fmt: skip

    def transcribe(a):
        return {**a, "transcript": "call me"} if a["mime"].startswith("audio/") else a

    b, _ = bridge_for(
        mac, dsn, transcribe=transcribe, notes=notes, media={"3EB0P1": "jpeg", "3EB0V1": "opus"}
    )
    run(drain(b))
    got = {r["message_id"]: r["attachments"][0] for r in run(received(dsn, "3EB0P1", "3EB0V1", "3EB0X1"))}
    sha = hashlib.sha256(b"jpeg").hexdigest()
    assert got["3EB0P1"] == {"name": "image.jpg", "mime": "image/jpeg", "bytes": 4,
                             "path": str(mac / "in" / "whatsapp" / sha)}  # fmt: skip
    assert pathlib.Path(got["3EB0P1"]["path"]).read_bytes() == b"jpeg"
    assert got["3EB0V1"]["transcript"] == "call me" and got["3EB0V1"]["name"].startswith("voice")
    assert got["3EB0X1"]["skipped"] and "path" not in got["3EB0X1"]


# -- binding -----------------------------------------------------------------


async def take(dsn, b, m) -> dict:
    await b.take(m)
    async with await db.connect(dsn) as conn:
        await intake.bind(conn)
    (rec,) = await received(dsn, m["id"])
    (bound,) = await bridges.of_type(dsn, "message.bound", received_id=rec["received_id"])
    return bound


def test_toms_1to1_wakes_his_chat_and_a_group_waits_to_be_named_by_number_lid_or_reply(dsn, mac):
    b, _ = bridge_for(mac, dsn)
    b.me = ME

    async def go():
        own = await take(dsn, b, msg("3EB0B1", pn(TOM), "hi"))
        quiet = await take(dsn, b, msg("3EB0B2", GROUP, "lunch at noon?", sender=pn(KIM)))
        by_number = await take(dsn, b, msg("3EB0B3", GROUP, "@15550123 can you book it?", sender=pn(KIM),
                                           mentioned=[ME["pn"]]))  # fmt: skip
        by_lid = await take(dsn, b, msg("3EB0B4", GROUP, "@99887766554433 and the room?", sender=pn(KIM),
                                        mentioned=[ME["lid"]]))  # fmt: skip
        async with await db.connect(dsn) as conn:
            await ledger.append(conn, by_lid["task_id"], "effect.outcome", {
                "effect_id": ledger.new_id(), "idempotency_key": "k", "kind": "done", "error": None,
                "result": {"sent": [{"channel": "whatsapp", "chat_id": GROUP, "message_id": "3EB0VALOR"}]}})  # fmt: skip
        reply = await take(dsn, b, msg("3EB0B5", GROUP, "yes please", sender=pn(KIM), quoted_id="3EB0VALOR"))
        return own, quiet, by_number, by_lid, reply

    own, quiet, by_number, by_lid, reply = run(go())
    assert own["as"] == "steer"
    assert (quiet["as"], by_number["as"], by_lid["as"], reply["as"]) == ("heard", "steer", "steer", "steer")
    assert quiet["task_id"] == by_number["task_id"] == reply["task_id"] != own["task_id"]
    (rec,) = run(received(dsn, "3EB0B4"))
    assert rec["text"] == "@Valor and the room?"


# -- sending -----------------------------------------------------------------


def send(tmp_path, target, payload, key="k:e1", **script):
    b, log = bridge_for(tmp_path, **script)

    async def go():
        await b.child.start()
        try:
            return await b.perform(broker.Action("whatsapp.send_message", target, payload), key)
        finally:
            await b.child.close()

    return run(go()), log


def test_a_send_is_its_text_then_each_file_with_ids_that_a_resend_repeats(tmp_path):
    note, pdf, photo = tmp_path / "note.ogg", tmp_path / "brief.pdf", tmp_path / "site.png"
    for f, data in ((note, b"OggS"), (pdf, b"%PDF"), (photo, b"\x89PNG")):
        f.write_bytes(data)
    files = [
        {"path": str(f), "sha256": hashlib.sha256(f.read_bytes()).hexdigest()} for f in (note, pdf, photo)
    ]
    payload = {"text": "**here** it is", "reply_to": "3EB0Q", "files": files}
    got, log = send(tmp_path, TOM, payload)
    sent = calls(log, "send")
    assert [(c["to"], c.get("text"), c.get("kind"), pathlib.Path(c.get("file") or "x").name) for c in sent] == [
        (pn(TOM), "*here* it is", None, "x"), (pn(TOM), None, "voice", "note.ogg"),
        (pn(TOM), None, "document", "brief.pdf"), (pn(TOM), None, "image", "site.png"),
    ]  # fmt: skip
    assert sent[0]["quoted_id"] == "3EB0Q" and sent[2]["mime"] == "application/pdf"
    ids = [c["message_id"] for c in sent]
    assert ids == [part_id("k:e1", n) for n in range(4)] and len(set(ids)) == 4
    assert all(i.startswith("3EB0") and len(i) == 22 and i[4:] == i[4:].upper() for i in ids)
    assert [s["message_id"] for s in got["sent"]] == ids
    (tmp_path / "again").mkdir()
    _, again = send(tmp_path / "again", TOM, payload)
    assert [c["message_id"] for c in calls(again, "send")] == ids
    (tmp_path / "g").mkdir()
    _, log = send(tmp_path / "g", GROUP, {"text": "hi all"})
    assert calls(log, "send")[0]["to"] == GROUP


def test_a_changed_file_sends_nothing(tmp_path):
    pdf = tmp_path / "brief.pdf"
    pdf.write_bytes(b"changed")
    with pytest.raises(broker.Failed):
        send(tmp_path, TOM, {"text": "x", "files": [{"path": str(pdf), "sha256": "0" * 64}]})
    assert calls(tmp_path / "calls.jsonl", "send") == []


def test_a_send_that_may_have_gone_is_unknown_and_one_that_never_started_failed(tmp_path):
    doubt = {"error": {"code": -32001, "message": "socket closed", "data": {"retry_safe": False}}}
    offline = {
        "error": {"code": -32010, "message": "not connected to WhatsApp", "data": {"retry_safe": True}}
    }
    with pytest.raises(broker.Unknown):
        send(tmp_path, TOM, {"text": "x"}, sends=[doubt])
    with pytest.raises(broker.Failed):
        send(tmp_path, TOM, {"text": "x"}, sends=[offline])
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"a")
    files = [{"path": str(pdf), "sha256": hashlib.sha256(b"a").hexdigest()}]
    got, _ = send(tmp_path, TOM, {"text": "x", "files": files}, sends=[{"id": "3EB0T"}, offline])
    assert [s["message_id"] for s in got["sent"]] == ["3EB0T"]
    assert got["unsent"] == [{"part": 2, "of": 2, "error": "not connected to WhatsApp (-32010)"}]


def test_lookup_finds_an_acked_send_and_otherwise_stays_in_doubt(tmp_path):
    action = broker.Action("whatsapp.send_message", TOM, {"text": "on my way"})

    def look(**script):
        b, _ = bridge_for(tmp_path, **script)

        async def go():
            await b.child.start()
            try:
                return await b.lookup(action, "k:e1", "2026-01-01T00:00:00+00:00")
            finally:
                await b.child.close()

        return run(go())

    assert look(seen=[part_id("k:e1", 0)])["sent"][0]["message_id"] == part_id("k:e1", 0)
    # Long after the intent: with no ack seen it stays in doubt.
    with pytest.raises(broker.Unknown):
        look(seen=[])


def test_the_bridge_ends_when_the_child_exits_with_nothing_to_send(dsn, mac):
    b, _ = bridge_for(mac, dsn)

    class Idle:
        def __aiter__(self):
            return self

        async def __anext__(self):
            await asyncio.Event().wait()

    async def go():
        task = asyncio.create_task(b.run(Idle()))
        await asyncio.sleep(0.5)
        b.child.proc.kill()
        return await asyncio.wait_for(task, 5)

    with pytest.raises(Gone):
        run(go())


def test_an_empty_send_is_refused():
    check = bridge.DECLARED["whatsapp.send_message"].check
    assert run(check(None, broker.Action("whatsapp.send_message", TOM, {"text": "  "})))
    assert run(check(None, broker.Action("whatsapp.send_message", TOM, {"text": "hi"}))) is None


# -- the job -------------------------------------------------------------------


def test_the_child_runs_on_node_by_its_absolute_path_and_the_job_names_it(tmp_path):
    from bridges.whatsapp import __main__ as main

    with bridges.configure(node="/opt/homebrew/bin/node"):
        b = WhatsAppBridge()
        job = plistlib.loads(main.plist())
    assert b.child.argv[:2] == ["/opt/homebrew/bin/node", str(wa.CHILD / "wa.mjs")]
    assert b.child.argv[2:4] == ["run", "--auth"]
    assert job["EnvironmentVariables"]["VALOR_NODE"] == "/opt/homebrew/bin/node"
    assert job["ProgramArguments"][-3:] == ["-m", "bridges.whatsapp", "run"]
    assert rollout.BRIDGES["whatsapp"] == main.LABEL == permissions.WHATSAPP


def test_npm_ci_runs_with_nodes_directory_on_path_only_when_the_lockfile_changed(tmp_path):
    child = tmp_path / "child"
    (child / "node_modules").mkdir(parents=True)
    (child / "package-lock.json").write_text('{"v": 1}')
    ran = []

    def npm(argv, **kw):
        ran.append((argv, kw["env"]["PATH"], kw["cwd"]))
        return subprocess.CompletedProcess(argv, 0)

    with bridges.configure(node="/opt/node/bin/node"):
        assert wa.install(child, npm) is True
        assert wa.install(child, npm) is False
        (child / "package-lock.json").write_text('{"v": 2}')
        assert wa.install(child, npm) is True
    assert [r[0] for r in ran] == [["/opt/node/bin/npm", "ci", "--no-audit", "--no-fund"]] * 2
    assert all(path.startswith("/opt/node/bin:") and cwd == child for _, path, cwd in ran)


def test_the_update_installs_the_job_and_packages_only_where_a_spec_here_lists_whatsapp(tmp_path):
    from tests.test_permissions import slack_mac

    def said(stdout, code=0):
        ran = []

        def run(argv, **kw):
            ran.append(argv[-1] if argv[0] != "launchctl" else argv[1])
            if argv[-1] == "install":
                return subprocess.CompletedProcess(argv, code, stdout, "npm ERR! network" if code else "")
            if argv[0] == "launchctl":
                return subprocess.CompletedProcess(argv, 0, "", "")
            return subprocess.run(argv, check=True, **kw)

        return run, ran

    config, agents, _ = slack_mac(tmp_path, chats=f'["whatsapp:{TOM}"]')
    reloaded, fixed, failed = [], [], []
    run_, ran = said("installed\n")
    with config():
        permissions.whatsapp(agents, lambda *a: reloaded.append(a[0]), fixed, failed, run_)
    assert ran[0] == "install" and (fixed, failed, reloaded) == (
        [permissions.WHATSAPP],
        [],
        [permissions.WHATSAPP],
    )
    # In place and loaded: new packages reload it, the same ones leave it.
    for stdout, expect in (("installed\n", [f"{permissions.WHATSAPP}: new keys"]), ("current\n", [])):
        fixed.clear()
        run_, _ = said(stdout)
        with config():
            permissions.whatsapp(agents, lambda *a: None, fixed, failed, run_)
        assert fixed == expect
    run_, _ = said("", code=1)
    with config():
        permissions.whatsapp(agents, lambda *a: None, fixed, failed, run_)
    assert failed == [f"{permissions.WHATSAPP}: npm ci failed (npm ERR! network)"]

    config, agents, _ = slack_mac(tmp_path / "none", chats='["imessage:+15550100"]')
    fixed.clear()
    run_, ran = said("installed\n")
    with config():
        permissions.whatsapp(agents, lambda *a: None, fixed, failed, run_)
    assert ran == [] and fixed == [] and not (agents / f"{permissions.WHATSAPP}.plist").exists()


@pytest.mark.parametrize(
    ("creds", "paired"),
    [
        ({"registered": True, "account": {"details": "x"}}, True),  # linked by pairing code
        ({"registered": False, "account": {"details": "x"}}, True),  # linked by QR: never `registered`
        ({"registered": False}, False),  # a pairing started and not finished
        (None, False),  # no creds
    ],
)
def test_a_link_by_code_or_by_qr_counts_as_paired_for_run_and_pair(creds, paired):
    """`wa.mjs` asks `linked.mjs` in `run` (else "not paired", 78) and in
    `pair` (else it moves the unfinished creds aside, which WhatsApp
    refuses with 401, and links again)."""
    from core.settings import settings

    source = (wa.CHILD / "wa.mjs").read_text()
    assert source.count("linked(state.creds)") == 2 and "creds.registered" not in source
    assert "rename(AUTH, `${AUTH}.unlinked-" in source.split("async function pair")[1]
    got = subprocess.run([settings.node, str(wa.CHILD / "linked.mjs"), "--check"], input=json.dumps(creds),
                         capture_output=True, text=True, check=False)  # fmt: skip
    assert got.returncode == (0 if paired else 1), got.stderr


def test_console_lines_go_to_stderr_so_stdout_is_json_rpc_only(tmp_path):
    """libsignal's `console.info("Closing session", ...)` reached the child's
    stdout and broke `rpc.py`'s JSON reader (#3697): `stdio.mjs`, imported
    before Baileys, sends console output to stderr, and pair's lines are
    written to stdout directly."""
    from core.settings import settings

    script = tmp_path / "child.mjs"
    script.write_text(
        f"import {json.dumps(str(wa.CHILD / 'stdio.mjs'))};\n"
        'console.info("Closing session:", {x: 1}); console.log("Opening session"); console.debug("dbg");\n'
        'process.stdout.write(JSON.stringify({jsonrpc: "2.0", method: "state", params: {}}) + "\\n");\n'
    )
    got = subprocess.run([settings.node, str(script), "run"], capture_output=True, text=True, check=True)
    assert [json.loads(line) for line in got.stdout.splitlines()] == [
        {"jsonrpc": "2.0", "method": "state", "params": {}}
    ]
    assert "Closing session" in got.stderr and "Opening session" in got.stderr and "dbg" in got.stderr

    source = (wa.CHILD / "wa.mjs").read_text()
    imports = [line for line in source.splitlines() if line.startswith("import ")]
    assert imports[0] == 'import "./stdio.mjs";'
    pair = source.split("async function pair")[1]
    assert "console." not in source and all(f"show({w}" in pair for w in ("`qr: ", "`code: ", '"paired"'))
