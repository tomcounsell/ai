"""One voice (docs/plans/one-voice.md): only a chat session speaks as Valor.

The incident, 2026-10-31: the nightly Sentry routine's report reached Tom's
Slack DM as kernel text; his two questions in its thread were bound as
feedback, and the routine re-sent its report twice, shorter, unanswered.
Now a routine's result is a quiet report held in the record, and every
message of Tom's in his DM is his session's, with the post it is under.
"""

import asyncio
import email
import email.policy
import hashlib
import json
import pathlib
import socket
import ssl
import subprocess
import threading
import uuid

import pytest

from core import broker, db, intake, ledger, machine, notices, record, router, session, tasks
from core.bridge import declared_performers
from core.machine import State
from core.settings import settings
from tests import bridges
from tests.test_kernel import at, legacy_notice, tom_says

run = asyncio.run

REPORT = (
    'On "Review the unresolved issues of the `valor` Sentry project...": This is done; nothing needed '
    'merging.\n\nDone: filed tomcounsell/ai#3678, "[VALOR-JV] CancelledError".'
)


@pytest.fixture
def dm(tmp_path):
    """Tom's Slack DM as the operator chat, listed by the `valor` spec, as
    on the Mac that serves it."""
    tom = f"T0ABC/U{uuid.uuid4().hex[:8].upper()}"
    with (
        bridges.operator(tmp_path, operator_slack_ids=(tom,)),
        bridges.configure(operator_channel="slack", operator_chat=tom),
    ):
        (pathlib.Path(settings.projects_dir) / "valor.toml").write_text(
            bridges.VALOR_SPEC + f'chats = ["slack:{tom}"]\n'
        )
        yield tom


async def new_task(dsn, instruction="test", **kw) -> str:
    async with await db.connect(dsn) as conn:
        return await tasks.start(conn, tasks.Brief(instruction=instruction, **kw))


async def routine_run(dsn, name="sentry", **kw) -> str:
    """A routine's run: a child of its objective, as `task_runner` starts it."""
    objective = await new_task(dsn, routine=name, instruction=f"routine {name}")
    return await new_task(
        dsn, parent_id=objective, routine=name, project={"name": "valor"}, max_effect_class="act", **kw
    )


async def end(dsn, task, text) -> None:
    async with await db.connect(dsn) as conn:
        await ledger.append(conn, task, "task.ended", {"by": "valor", "kind": "decided", "text": text})
        await notices.owe(conn, task)


async def operator(dsn) -> str | None:
    async with await db.connect(dsn) as conn:
        return await intake.chat_session(conn, settings.operator_channel, settings.operator_chat)


async def _nowhere(*args):
    pass


async def _no_tab(macs, placed=None):
    return {}, {}


async def _no_needs():
    return {}


def test_the_incident_a_routine_report_is_quiet_and_toms_thread_questions_reach_his_session(dsn, dm):
    async def go():
        sentry = await routine_run(
            dsn, instruction="Review the unresolved issues of the `valor` Sentry project"
        )
        await end(dsn, sentry, "Done: filed tomcounsell/ai#3678.")
        hearer = await operator(dsn)
        heard = await bridges.rows(dsn, hearer)

        # Before the change the kernel posted the report itself (23:07); Tom asked twice in its thread.
        old = await routine_run(dsn, instruction="Review the unresolved issues of the `valor` Sentry project")
        await end(dsn, old, "Done: filed tomcounsell/ai#3678.")  # reported now: quiet, on the session
        root = at(1)
        entries = [{"channel": "slack", "chat_id": dm, "message_id": root, "thread_ts": None}]
        async with await db.connect(dsn) as conn:
            await legacy_notice(conn, old, "ended", "ended:legacy", REPORT, entries)
        first = await tom_says(dsn, dm, "Why did you send me this big mess? Your persona doesn't allow it",
                               at(2), reply_to=root, topic_id=root)  # fmt: skip
        second = await tom_says(dsn, dm, "Why are you telling me this? I didn't ask for this.",
                                at(3), reply_to=root, topic_id=root)  # fmt: skip
        async with await db.connect(dsn) as conn:
            b = await tasks.brief(conn, hearer)
            rows_ = await ledger.read(conn, hearer)
        return sentry, hearer, heard, old, first, second, b, rows_, await bridges.rows(dsn, old)

    sentry, hearer, heard, old, first, second, b, rows_, old_rows = run(go())
    # The run's result: a quiet report on the operator session, nothing for a bridge.
    (result,) = [p for p in bridges.typed(heard, "child.reported") if p["from"] == sentry]
    assert (result["kind"], result["quiet"]) == ("ended", True)
    assert not bridges.typed(heard, "notice.requested")
    assert [n["about_key"] for n in bridges.typed(old_rows, "notice.requested")] == ["ended:legacy"]
    assert not session.chat_waiting(heard)
    assert not router.has_step(heard, machine.fold(heard), b.chat)
    assert "A routine result, held in the record (task " + sentry in session.chat_prompt(heard)
    # Tom's two questions: his session's, each with the report quoted; the run is untouched.
    assert [(x["task_id"], x["as"]) for x in (first, second)] == [(hearer, "steer")] * 2
    steered = bridges.typed(rows_, "message.steered")
    assert [p["replying_to"]["task_id"] for p in steered] == [old, old]
    assert steered[0]["replying_to"]["text"].startswith('On "Review the unresolved issues')
    prompt = session.chat_prompt(rows_)
    assert "Why are you telling me this?" in prompt and "  > Done: filed tomcounsell/ai#3678" in prompt
    assert session.chat_waiting(rows_)
    assert machine.fold(old_rows).state is State.ENDED
    assert not bridges.typed(old_rows, "feedback.given") and not bridges.typed(old_rows, "message.steered")


def test_a_quiet_routine_report_opens_a_session_and_runs_no_turn(dsn, dm):
    async def go():
        assert await operator(dsn) is None
        run_ = await routine_run(dsn, instruction="nightly review")
        await end(dsn, run_, "Done: nothing new.")
        hearer = await operator(dsn)
        async with await db.connect(dsn) as conn:
            rows_ = await ledger.read(conn, hearer)
            b = await tasks.brief(conn, hearer)
        return hearer, rows_, b

    hearer, rows_, b = run(go())
    assert hearer is not None and b.chat["chat_id"] == settings.operator_chat
    f = machine.fold(rows_)
    assert not router.has_step(rows_, f, b.chat)
    # The report is quiet, so the scheduler's latest row (`serve._ready`) does not move for it.
    assert ledger.quiet(rows_[-1]) and rows_[-1]["type"] == "child.reported"


def test_a_later_session_finds_a_routine_result_in_the_record(dsn, dm):
    async def go():
        run_ = await routine_run(dsn, instruction="Review the unresolved issues of the valor Sentry project")
        await end(dsn, run_, "Done: filed tomcounsell/ai#3678.")
        first = await operator(dsn)
        async with await db.connect(dsn) as conn:
            await tasks.stop(conn, first, reason="the session ended")
        later = (await tom_says(dsn, dm, "what did the sentry review find?", at(5)))["task_id"]
        found = await record.answer(dsn, later, "tasks", {"q": "sentry project"})
        return first, later, run_, found

    first, later, run_, found = run(go())
    assert later != first
    (hit,) = [t for t in found if t["task_id"] == run_]
    assert hit["delivered"] == "Done: filed tomcounsell/ai#3678."


def test_what_wakes_the_session_and_what_does_not(dsn, dm):
    """A routine's question wakes; so does every report of Tom's own work
    and every kernel fault. A routine's result is quiet."""

    async def go():
        made = {}
        asking = await routine_run(dsn)
        foreground = await new_task(dsn, max_effect_class="act")
        quiet = await routine_run(dsn, name="verify")
        async with await db.connect(dsn) as conn:
            for name, reporter, kind in (
                ("routine question", asking, "question"),
                ("foreground ended", foreground, "ended"),
                ("merge report", foreground, "report"),
                ("credential", quiet, "credential"),
                ("rollout", intake.UPDATES, "rollout"),
                ("send in doubt", foreground, "send_in_doubt"),
                ("routine result", quiet, "ended"),
            ):
                # The `updates` stream is shared by every test on this database: a key of its own.
                await notices.request(
                    conn, reporter, kind=kind, about_key=f"{name}:{uuid.uuid4().hex}", text=name
                )
            hearer = await operator(dsn)
            for p in bridges.typed(await ledger.read(conn, hearer), "child.reported"):
                made[p["text"]] = p
        return made

    made = run(go())
    assert {t for t, p in made.items() if p.get("quiet")} == {"routine result"}
    rendered = session.chat_prompt([{"id": 1, "type": "child.reported", "payload": made["rollout"]}])
    assert "The kernel reports (updates, rollout)" in rendered and "None" not in rendered


def test_a_report_is_made_once_and_never_again_after_a_legacy_notice(dsn, dm):
    """Cutover: a task whose notice the kernel sent itself before
    2026-11-01 reports nothing again; two kernels asking at once write one row."""

    async def go():
        legacy, fresh_ = await new_task(dsn), await new_task(dsn)
        entries = [{"channel": "slack", "chat_id": dm, "message_id": at(1), "thread_ts": None}]
        async with await db.connect(dsn) as conn:
            await legacy_notice(conn, legacy, "ended", "ended:1", "Stopped.", entries)
            again = await notices.request(conn, legacy, kind="ended", about_key="ended:1", text="Stopped.")
        await operator_ready(dsn)

        async def one():
            async with await db.connect(dsn) as conn:
                return await notices.request(conn, fresh_, kind="ended", about_key="ended:2", text="Stopped.")

        made = await asyncio.gather(*(one() for _ in range(4)))
        async with await db.connect(dsn) as conn:
            (n,) = await (
                await conn.execute(
                    "SELECT count(*) FROM events WHERE type = 'child.reported' AND payload->>'from' = ANY(%s)",
                    ([legacy, fresh_],),
                )
            ).fetchone()
        return again, made, n

    again, made, n = run(go())
    assert again is None and n == 1 and made.count("ended:2") == 1


async def operator_ready(dsn) -> None:
    async with await db.connect(dsn) as conn:
        await intake.operator_session(conn)


class Gmail:
    """smtp.gmail.com as the email performer meets it: EHLO, STARTTLS with
    a certificate the client is told to trust, AUTH, MAIL, RCPT, DATA. It
    keeps each message it accepted, as bytes."""

    def __init__(self, cert, key):
        self.ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        self.ctx.load_cert_chain(cert, key)
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port, self.got = self.sock.getsockname()[1], []
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        conn, _ = self.sock.accept()
        f = conn.makefile("rb")

        def say(line):
            conn.sendall(line.encode() + b"\r\n")

        say("220 smtp.test")
        while line := f.readline():
            verb = line.split()[0].upper() if line.strip() else b""
            if verb == b"EHLO":
                say("250-smtp.test\r\n250-SIZE 35882577\r\n250-STARTTLS\r\n250 AUTH PLAIN LOGIN")
            elif verb == b"STARTTLS":
                say("220 go ahead")
                conn = self.ctx.wrap_socket(conn, server_side=True)
                f = conn.makefile("rb")
            elif verb == b"AUTH":
                say("235 accepted")
            elif verb in (b"MAIL", b"RCPT"):
                say("250 ok")
            elif verb == b"DATA":
                say("354 go")
                data = b""
                while (chunk := f.readline()) != b".\r\n":
                    data += chunk[1:] if chunk.startswith(b"..") else chunk
                self.got.append(data)
                say("250 queued")
            elif verb == b"QUIT":
                break


def test_a_task_drafts_an_email_with_its_pdf_and_the_session_sends_it(dsn, dm, tmp_path):
    """An email with an attachment end to end: a task drafts it with a PDF in
    its own workspace and sends nothing; its report wakes the operator
    session; the session's `email.send` may attach that PDF, and the email
    performer delivers it to the mail server with the PDF's bytes. A file in
    a task that does not report to the session is refused."""
    from datetime import date

    from bridges.email import smtp
    from bridges.email.config import Config

    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert, "-days", "1",
         "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1"],
        check=True, capture_output=True,
    )  # fmt: skip
    server = Gmail(cert, key)
    workspace = tmp_path / "run"
    pdf_file = workspace / "report.pdf"
    pdf_file.parent.mkdir()
    pdf_file.write_bytes(b"%PDF-1.4 the report")
    effect = {
        "action_type": "email.send",
        "target": "someone@client.example",
        "payload": {
            "to": ["someone@client.example"], "cc": [], "subject": "The report", "body": "Attached.\n",
            "in_reply_to": None, "references": [],
            "files": [{"path": str(pdf_file), "sha256": hashlib.sha256(pdf_file.read_bytes()).hexdigest()}],
        },
    }  # fmt: skip
    stray = tmp_path / "stray" / "report_1.pdf"
    stray.parent.mkdir()
    stray.write_bytes(b"%PDF-1.4")

    async def go():
        run_ = await new_task(dsn, max_effect_class="act", workspace=str(workspace))
        await new_task(dsn, workspace=str(stray.parent))
        await end(dsn, run_, f"Done: one email drafted.\n\n```json\n{json.dumps(effect)}\n```")
        hearer = await operator(dsn)
        send = next(
            d for d in declared_performers(str(tmp_path / "session"), hearer) if d.action_type == "email.send"
        )
        action = broker.Action(effect["action_type"], effect["target"], effect["payload"])
        foreign = {"path": str(stray), "sha256": hashlib.sha256(b"%PDF-1.4").hexdigest()}
        async with await db.connect(dsn) as conn:
            ok = await send.refuse(conn, action)
            no = await send.refuse(
                conn, broker.Action("email.send", "a@b.test", {"to": ["a@b.test"], "files": [foreign]})
            )
            rows_ = await ledger.read(conn, hearer)
        return action, ok, no, rows_

    action, ok, no, rows_ = run(go())
    assert session.chat_waiting(rows_) and ok is None
    assert no == "files[0] is not a regular file in your workspace or a reporting task's"
    cfg = Config(address="valor@yuda.me", since=date(2026, 11, 20), imap_host="", imap_port=0, smtp_host="127.0.0.1",
                 smtp_port=server.port, imap_user="", smtp_user="valor@yuda.me", imap_password="",
                 smtp_password="app-password", cafile=str(cert))  # fmt: skip
    out = smtp.perform(cfg, action, "report")
    assert out["accepted"] == ["someone@client.example"]
    (raw,) = server.got
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    assert (msg["From"], msg["To"], msg["Subject"]) == (
        "valor@yuda.me",
        "someone@client.example",
        "The report",
    )
    (pdf,) = list(msg.iter_attachments())
    pdf_path = pathlib.Path(effect["payload"]["files"][0]["path"])
    assert pdf.get_filename() == "report.pdf" and pdf.get_content() == pdf_path.read_bytes()
    assert pdf_path.is_relative_to(workspace)


def test_a_watch_repair_ends_quietly_and_only_its_question_for_tom_reaches_the_operator_chat(
    dsn, dm, tmp_path
):
    """Tom, 2026-11-24: "don't report to me. self-heal". The watch's repair
    of a failing update is the routine's own work: its end, however it ends,
    is a quiet result on the operator session; a repair that cannot finish
    without Tom asks, and only that question wakes the session."""
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from routines.watch import runner as watch
    from tests.test_board import ask

    failing = {"since": "2026-11-21T16:37:18+00:00", "step": "fast-forward", "reason": "diverged"}

    async def health(host, command):
        state = {"healthy": True, "probe": None, "services": {}, "free_gb": 80, "update": failing}
        return 0, json.dumps(
            {**state, "update": {**failing, "since": host}}
        ) if "core health" in command else ""

    async def start_project(conn, *, parent, instruction, routine, ceiling, model, project, branch, marker):
        brief = tasks.Brief(instruction=instruction, parent_id=parent, routine=routine,
                            project={"name": project}, max_effect_class=ceiling)  # fmt: skip
        return await tasks.start(conn, brief, marker=marker, by="routine")

    async def go():
        objective = await new_task(dsn, routine="watch", instruction="routine watch")
        async with await db.connect(dsn) as conn:
            ctx = SimpleNamespace(conn=conn, objective=objective, now=datetime(2026, 11, 22, tzinfo=UTC),
                                  start_project=start_project,
                                  routine=SimpleNamespace(name="watch", ceiling="act", model="frontier"))  # fmt: skip
            # The Sheet is a stand-in: the real one is Tom's.
            await watch.runner(remote=health, holds=tmp_path, targets=("charlie", "bravo"), own=_no_needs,
                               sheet=_nowhere, laptop=_no_tab, asks=tmp_path / "asks")(ctx)  # fmt: skip
            found = await (
                await conn.execute(
                    "SELECT task_id, payload->>'repair' FROM events WHERE type = 'task.started' "
                    "AND payload ? 'repair' ORDER BY id"
                )
            ).fetchall()
        mended = {key.split(":", 1)[0]: task for task, key in found}
        await end(dsn, mended["charlie"], "Done: the Charlie takes updates again.")
        await ask(dsn, mended["bravo"], "The Bravo's GitHub key is revoked; can you issue a new one?")
        async with await db.connect(dsn) as conn:
            await notices.owe(conn, mended["bravo"])
        return mended, await bridges.rows(dsn, await operator(dsn))

    mended, heard = run(go())
    by = {p["from"]: p for p in bridges.typed(heard, "child.reported")}
    assert (by[mended["charlie"]]["kind"], by[mended["charlie"]].get("quiet")) == ("ended", True)
    assert by[mended["bravo"]]["kind"] == "question" and not by[mended["bravo"]].get("quiet")
    assert not [p for p in by.values() if p["about_key"].startswith("update:")]


def test_a_routine_task_started_under_a_chat_session_reports_to_it_aloud(dsn, dm):
    """A weekly review's fix task is a child of its project's dev room session
    (`routines/audit`); its end wakes that session, which tells the room. A
    run under its objective stays quiet."""

    async def go():
        room = (await tom_says(dsn, dm, "hello", at(1)))["task_id"]
        fix = await new_task(dsn, parent_id=room, routine="security", project={"name": "valor"},
                             max_effect_class="act", instruction="fix the cookie flags")  # fmt: skip
        await end(dsn, fix, "Done: set the Secure flag on both cookies.")
        nightly = await routine_run(dsn, instruction="nightly review")
        await end(dsn, nightly, "Done: nothing new.")
        return fix, nightly, await bridges.rows(dsn, room)

    fix, nightly, rows_ = run(go())
    heard = {p["from"]: p for p in bridges.typed(rows_, "child.reported")}
    assert not heard[fix].get("quiet") and heard[nightly]["quiet"]
    (row,) = [r for r in rows_ if r["type"] == "child.reported" and r["payload"]["from"] == fix]
    assert not ledger.quiet(row)  # it wakes the room's session
    assert f"Your task {fix} reports (ended)" in session.chat_prompt(rows_)
