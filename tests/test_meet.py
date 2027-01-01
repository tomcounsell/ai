"""Valor in Google Meet, the kernel's side (docs/plans/meet.md): `meet.join`
from a project's chat, group or DM, opens one call session, reports that Valor is joining
and, once it is in, the link, once; the
call session runs no turn and owes no notice; its end is written once,
answers the questions Tom's read-backs settle, refuses what it never
delivered, and reports to the chat that asked; a call whose process died
is ended by the kernel's sweep; the call's transcript reads through
`valor-record call` from the asking chat's project only."""

import asyncio
import json
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from bridges.meet import google
from core import broker, call, db, intake, ledger, machine, notices, record, router, session, tasks
from core.machine import State
from core.settings import settings
from tests import bridges
from tests.test_board import ask
from tests.test_kernel import at
from tests.test_meet_sign_in import signed_in
from tools import chat_tasks, meet

pytestmark = pytest.mark.spend(usd=0)
run = asyncio.run
URL, CODE = "https://meet.google.com/abc-defg-hij", "abc-defg-hij"
TOM = "Tom Counsell"


@pytest.fixture
def team(tmp_path):
    """A project, `acme`, with one Slack channel, and this Mac's call
    profile signed in."""
    chat = f"T0ABC/C{uuid.uuid4().hex[:8].upper()}"
    profile = tmp_path / "meet-chrome"
    signed_in(profile)
    here = f"m-{uuid.uuid4().hex[:6]}"  # one call at a time per Mac: each test a Mac of its own
    with (
        bridges.operator(tmp_path, meet_profile=str(profile), operator_name=TOM),
        bridges.configure(machine=here, default_machine=here),
    ):
        name = f"acme{uuid.uuid4().hex[:6]}"
        (tmp_path / "projects" / f"{name}.toml").write_text(
            f'name = "{name}"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\nchats = ["slack:{chat}"]\n'
        )
        yield SimpleNamespace(chat=chat, project=name, profile=profile)


async def said(dsn, chat, text, ts, **kw) -> dict:
    inbound = intake.Inbound(channel="slack", chat_id=chat, chat_kind="group", message_id=ts,
                             sender_id="T0ABC/ULOGAN", sender_name="Logan", sent_at="2026-10-31T02:00:00Z",
                             text=text, **kw)  # fmt: skip
    async with await db.connect(dsn) as conn:
        got = await intake.receive(conn, inbound)
        await intake.bind(conn)
    (bound,) = await bridges.of_type(dsn, "message.bound", received_id=got.received_id)
    return bound


async def asking_session(dsn, team) -> tasks.Brief:
    bound = await said(dsn, team.chat, "Can we jump on a call about the launch?", at(1))
    async with await db.connect(dsn) as conn:
        return await tasks.brief(conn, bound["task_id"])


def joiner(brief, dsn, started):
    async def create(env=None):
        return URL, CODE

    return meet.MeetJoin(brief, dsn, create=create, start=started.append)


async def join(dsn, brief, started, *, target="new", request_id="t1/join.json", **payload):
    payload = {"reply_to": at(1), "topic_id": None, "prep": "The launch: two decisions open.", **payload}
    async with await db.connect(dsn) as conn:
        return await broker.request(conn, broker.Performers(joiner(brief, dsn, started)), brief.id,
                                    broker.Action("meet.join", target, payload), request_id=request_id)  # fmt: skip


async def reports(dsn, session_id) -> list[dict]:
    return [r["payload"] for r in await bridges.rows(dsn, session_id) if r["type"] == "child.reported"]


async def a_call(dsn, team) -> tuple[tasks.Brief, str]:
    """The asking session and the call session it opened."""
    brief = await asking_session(dsn, team)
    out = await join(dsn, brief, [])
    assert out.kind == "done", out
    return brief, out.result["session_id"]


async def append(dsn, task_id, *rows) -> None:
    async with await db.connect(dsn) as conn:
        for kind, payload in rows:
            await ledger.append(conn, task_id, kind, payload)


async def held(dsn, session_id, action_type, payload, *, done: bool | None, target=CODE) -> str:
    """An effect of the call session, held for its performer, then
    performed (`done`), failed (`False`), or never released (None)."""
    effect = ledger.new_id()
    described = {"action_type": action_type, "effect_class": "act", "target": target, "payload": payload,
                 "idempotency_key": f"k:{effect}", "payload_sha256": ledger.digest(payload)}  # fmt: skip
    rows = [("effect.held", {"effect_id": effect, **described}),
            ("release.requested", {"effect_id": effect, "owner": action_type.split(".")[0]})]  # fmt: skip
    if done is not None:
        rows += [("effect.intent", {"effect_id": effect, **described}),
                 ("effect.outcome", {"effect_id": effect, "idempotency_key": f"k:{effect}",
                                     "kind": "done" if done else "failed",
                                     "result": {"posted": payload["text"]} if done else {}, "error": None})]  # fmt: skip
    await append(dsn, session_id, *rows)
    return effect


async def end(dsn, session_id, reason="the call ended", **kw) -> bool:
    async with await db.connect(dsn) as conn:
        return await call.end(conn, session_id, reason, **kw)


# -- joining -----------------------------------------------------------------------


def test_meet_join_is_offered_to_a_group_chat_or_a_dm_a_project_takes_and_never_another(team, tmp_path):
    """Tom, 2026-12-31: "To the extent a DM chat is tied to a project, users
    should be able to have a call same as if it was requested in the
    respective projects Ops group channel." A group chat, or a DM a spec
    lists by id (his own Slack DM, the case refused that day) or by a
    Slack `/*` catch (a person's id, no kind on the Brief), on any channel;
    never a DM no spec takes, an email thread, a session with no
    workspace, or a task that is no chat."""
    (tmp_path / "projects" / "beta.toml").write_text(
        'name = "beta"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\nchats = ['
        '"slack:T0ABC/U0TOM", "slack:T0DEF/*", "telegram:179144806", "imessage:+15550001111", '
        '"whatsapp:+15550002222"]\n'
    )

    def brief(channel, chat_id, workspace="/w"):
        return tasks.Brief(
            instruction="x", workspace=workspace, chat={"channel": channel, "chat_id": chat_id}
        )

    from core.__main__ import _performers

    def offered(b):
        return any(u.startswith("`meet.join`") for u in _performers(b).offered("act"))

    for channel, chat_id in [("telegram", "-1001234"), ("slack", "T0ABC/C0123"), ("slack", "T0ABC/G0123"),
                             ("slack", "T0ABC/U0TOM"), ("slack", "T0DEF/U0ANYONE"), ("telegram", "179144806"),
                             ("imessage", "+15550001111"), ("whatsapp", "+15550002222")]:  # fmt: skip
        assert meet.calls_from({"channel": channel, "chat_id": chat_id}), chat_id
        assert offered(brief(channel, chat_id)), chat_id
    for chat in [{"channel": "slack", "chat_id": "T0ABC/U0OTHER"}, {"channel": "telegram", "chat_id": "42"},
                 {"channel": "imessage", "chat_id": "+15559999999"}, {"channel": "email", "chat_id": "<a@b>"},
                 None]:  # fmt: skip
        assert not meet.calls_from(chat), chat
    for b in (brief("slack", "T0ABC/U0OTHER"), brief("telegram", "42"), brief("slack", "T0ABC/U0TOM", None),
              tasks.Brief(instruction="x", workspace="/w")):  # fmt: skip
        assert not offered(b)
    # A call's own say and post are no turn's to request.
    assert not any(u.startswith("`meet.") and "join" not in u
                   for u in _performers(brief("slack", "T0ABC/C0123")).offered("act"))  # fmt: skip


def test_a_call_asked_in_a_projects_dm_opens_under_that_project_and_answers_in_the_dm(dsn, team, tmp_path):
    """The call from a listed DM is the group chat's call: under the DM's
    project, its link and reports to the DM's session and thread."""
    dm = "T0ABC/U0LOGAN"
    spec = tmp_path / "projects" / f"{team.project}.toml"
    spec.write_text(spec.read_text().replace(f'chats = ["slack:{team.chat}"]',
                                             f'chats = ["slack:{team.chat}", "slack:{dm}"]'))  # fmt: skip

    async def go():
        inbound = intake.Inbound(channel="slack", chat_id=dm, chat_kind="dm", message_id=at(1),
                                 sender_id="T0ABC/ULOGAN", sender_name="Logan", sent_at="2026-10-31T02:00:00Z",
                                 text="Can you call me about the launch?")  # fmt: skip
        async with await db.connect(dsn) as conn:
            got = await intake.receive(conn, inbound)
            await intake.bind(conn)
        (bound,) = await bridges.of_type(dsn, "message.bound", received_id=got.received_id)
        async with await db.connect(dsn) as conn:
            brief = await tasks.brief(conn, bound["task_id"])
        out = await join(dsn, brief, [])
        async with await db.connect(dsn) as conn:
            b = await tasks.brief(conn, out.result["session_id"])
            info = await call.marker(conn, out.result["session_id"])
            await call.entered(conn, out.result["session_id"])
        return brief, out, b, info, await reports(dsn, brief.id)

    brief, out, b, info, got = run(go())
    assert brief.chat["chat_id"] == dm and meet.calls_from(brief.chat)
    assert out.kind == "done" and b.project == {"name": team.project}
    assert info["asked_by"] == {"channel": "slack", "chat_id": dm, "reply_to": at(1), "topic_id": None,
                                "session": brief.id}  # fmt: skip
    (link,) = [r for r in got if r["about_key"].endswith(":link")]
    assert URL in link["text"]


def test_a_join_opens_one_call_session_reports_joining_with_no_link_and_starts_its_process(dsn, team):
    """The call session is a root chat session on `meet` under the asking
    chat's project and ceiling, carrying the thread and the prep; the
    asking session gets one `joining` report naming the call session, so
    it can stop or steer it, with no link: neither it nor the request's
    result carries one before Valor is in (Tom, 2026-11-13); a retry of
    the request, and a re-performed effect, make no second session."""

    async def go():
        brief = await asking_session(dsn, team)
        started: list[str] = []
        first = await join(dsn, brief, started)
        again = await join(dsn, brief, started)
        (intent,) = await bridges.of_type(dsn, "effect.intent", effect_id=first.effect_id)
        found = await joiner(brief, dsn, started).lookup(
            broker.Action("meet.join", "new", {}), intent["idempotency_key"]
        )
        session_id = first.result["session_id"]
        async with await db.connect(dsn) as conn:
            b = await tasks.brief(conn, session_id)
            info = await call.marker(conn, session_id)
            reporting = await tasks.reporting(conn, brief.id)
        return brief, first, again, found, started, b, info, await reports(dsn, brief.id), reporting

    brief, first, again, found, started, b, info, got, reporting = run(go())
    assert first.kind == "done" and first.result == {"session_id": first.result["session_id"]}
    assert again.effect_id == first.effect_id and found == first.result
    session_id = first.result["session_id"]
    assert started == [session_id]
    assert b.chat == {"channel": "meet", "chat_id": CODE} and b.project == {"name": team.project}
    assert b.max_effect_class == brief.max_effect_class == "act" and b.parent_id is None
    assert info["asked_by"] == {"channel": "slack", "chat_id": team.chat, "reply_to": at(1), "topic_id": None,
                                "session": brief.id}  # fmt: skip
    assert (
        info["url"] == URL and info["prep"].startswith("The launch") and info["machine"] == settings.machine
    )
    (joining,) = [r for r in got if r["kind"] == "call"]
    assert joining["about_key"].endswith(":joining") and joining["child_id"] == session_id
    assert URL not in joining["text"] and CODE not in joining["text"]
    assert "Post nothing more yet" in joining["text"]
    assert session_id in reporting


def test_meet_joins_usage_says_join_in_the_ack_turn_and_the_call_posts_its_link():
    usage = " ".join(meet.MeetJoin.usage.split())
    assert 'in the same turn as the thread\'s "Starting a call" line' in usage
    assert "the call posts the link in the thread itself, so post no link yourself" in usage
    assert "none when the call reports it could not join" in usage


def test_the_link_is_reported_once_valor_is_in_and_only_once(dsn, team):
    async def go():
        brief, session_id = await a_call(dsn, team)
        for _ in range(2):  # a second write, as a re-entered run would make, is none
            async with await db.connect(dsn) as conn, conn.transaction():
                await call.entered(conn, session_id)
        return brief, session_id, await reports(dsn, brief.id), await bridges.rows(dsn, session_id)

    _brief, session_id, got, rows = run(go())
    assert [r["type"] for r in rows].count("call.joined") == 1
    (link,) = [r for r in got if r["about_key"].endswith(":link")]
    assert link["child_id"] == session_id and URL in link["text"] and at(1) in link["text"]
    assert [r["about_key"].rsplit(":", 1)[1] for r in got if r["kind"] == "call"] == ["joining", "link"]


def test_a_call_still_joining_can_be_stopped_from_the_asking_session(dsn, team):
    """Before Valor is in, the `joining` report is what puts the call in
    the asking session's `tasks.reporting`, which `task.stop` reads."""

    async def go():
        brief, session_id = await a_call(dsn, team)
        stop = next(p for p in chat_tasks.performers(brief, dsn) if p.action_type == "task.stop")
        action = broker.Action("task.stop", session_id, {"why": "never mind", "by": "tom", "via": "chat"})
        async with await db.connect(dsn) as conn:
            refused = await stop.refuse(conn, action)
        await stop.perform(action, ledger.new_id())
        async with await db.connect(dsn) as conn:
            return refused, await tasks.is_stopped(conn, session_id)

    assert run(go()) == (None, True)


def test_a_second_call_on_this_mac_fails_naming_the_first_and_the_chat_hears_why(dsn, team):
    async def go():
        brief, first = await a_call(dsn, team)
        started: list[str] = []
        second = await join(
            dsn, brief, started, target="https://meet.google.com/xyz-abcd-efg", request_id="t2/join.json"
        )
        return brief, first, second, started, await reports(dsn, brief.id)

    _brief, _first, second, started, got = run(go())
    assert second.kind == "failed" and URL in second.error and started == []
    assert any(r["about_key"].endswith(":failed") and URL in r["text"] and r["child_id"] is None for r in got)


def test_a_join_with_the_profile_signed_out_names_the_sign_in(dsn, team):
    (team.profile / "Default" / "Preferences").write_text(json.dumps({"account_info": []}))

    async def go():
        brief = await asking_session(dsn, team)
        return await join(dsn, brief, [])

    out = run(go())
    assert out.kind == "failed" and "not signed in" in out.error and google.SIGN_IN in out.error


def test_a_join_with_the_profile_signed_out_goes_ahead_when_valors_login_is_held(dsn, team, monkeypatch):
    """The Alpha and the Bravo, never signed in: the call signs in itself
    (`Call.joined`) with the login in 1Password."""

    (team.profile / "Default" / "Preferences").write_text(json.dumps({"account_info": []}))
    monkeypatch.setattr(google, "secret", lambda field, account=None: "x")
    started: list[str] = []

    async def go():
        return await join(dsn, await asking_session(dsn, team), started)

    out = run(go())
    assert out.kind == "done" and started == [out.result["session_id"]]


def test_meet_join_refuses_a_target_that_is_no_meet(dsn, team):
    async def go():
        brief = await asking_session(dsn, team)
        return await join(dsn, brief, [], target="https://zoom.us/j/1")

    bad = run(go())
    assert bad.kind == "refused" and "Meet link" in bad.error


def test_meet_join_keeps_an_invited_calls_start_and_refuses_one_without_a_zone(dsn, team):
    async def go():
        brief = await asking_session(dsn, team)
        naive = await join(dsn, brief, [], target=URL, request_id="t1/a.json", starts="2026-11-12T14:00:00")
        out = await join(dsn, brief, [], target=URL, request_id="t1/b.json", starts="2026-11-12T14:00:00Z")
        async with await db.connect(dsn) as conn:
            return naive, await call.marker(conn, out.result["session_id"])

    naive, info = run(go())
    assert naive.kind == "refused" and "zone" in naive.error
    assert info["starts"] == "2026-11-12T14:00:00Z" and info["url"] == URL


# -- which Google account joins (docs/plans/9f4967d9-google-per-project.md) --------

CLIENT = "valor@client.test"


def client_account(tmp_path, team):
    """The team's project names its own Google account, whose call profile
    is signed in as it, beside own's."""
    spec = tmp_path / "projects" / f"{team.project}.toml"
    spec.write_text(spec.read_text() + f'google = "{CLIENT}"\n')
    signed_in(Path(f"{team.profile}-{CLIENT}"), email=CLIENT)


async def join_as(dsn, team, **payload):
    """A join's outcome, its call's marker and the gws env its new Meet was made with."""
    made = []

    async def create(env=None):
        made.append(env)
        return URL, CODE

    brief = await asking_session(dsn, team)
    p = {"reply_to": at(1), "topic_id": None, "prep": "", **payload}
    async with await db.connect(dsn) as conn:
        out = await broker.request(conn, broker.Performers(meet.MeetJoin(brief, dsn, create=create, start=lambda s: None)),
                                   brief.id, broker.Action("meet.join", "new", p), request_id="t1/join.json")  # fmt: skip
        info = await call.marker(conn, out.result["session_id"]) if out.kind == "done" else None
    return out, info, made


def test_a_join_is_the_projects_account_unless_it_names_another(dsn, team, tmp_path):
    client_account(tmp_path, team)
    out, info, made = run(join_as(dsn, team))
    assert out.kind == "done" and info["account"] == CLIENT
    assert made == [{"GOOGLE_WORKSPACE_CLI_CONFIG_DIR": str(Path.home() / ".config" / f"gws-{CLIENT}")}]
    assert call.call_account(info).profile == f"{team.profile}-{CLIENT}"

    async def stop():  # one call at a time on a Mac
        async with await db.connect(dsn) as conn:
            await tasks.stop(conn, out.result["session_id"], reason="ended", by="tom", via="chat")

    run(stop())
    # An invite to Valor's own address, in the client's call chat: own's profile.
    out, info, made = run(join_as(dsn, team, account="valor@yuda.me"))
    assert out.kind == "done", out.error
    assert "account" not in info and made == [{}]
    assert call.call_account(info).profile == str(team.profile)


def test_a_join_refuses_an_account_that_is_not_a_string(dsn, team):
    out, _, made = run(join_as(dsn, team, account=["valor@yuda.me"]))
    assert out.kind == "refused" and "account" in out.error and made == []


def test_a_profile_signed_in_as_the_other_address_fails_naming_the_accounts_sign_in(dsn, team, tmp_path):
    client_account(tmp_path, team)
    signed_in(Path(f"{team.profile}-{CLIENT}"), email="valor@yuda.me")  # the wrong address
    out, _, made = run(join_as(dsn, team))
    assert out.kind == "failed" and f"meet-sign-in --account {CLIENT}" in out.error and made == []


# -- the call session -------------------------------------------------------------


def test_the_call_session_runs_no_turn_and_owes_no_notice(dsn, team):
    """A steer of it wakes no step; its end owes no notice to the meet chat."""

    async def go():
        _brief, session_id = await a_call(dsn, team)
        await append(dsn, session_id, ("message.steered", {"text": "tell them we're running late"}))
        rows = await bridges.rows(dsn, session_id)
        async with await db.connect(dsn) as conn:
            b = await tasks.brief(conn, session_id)
            stepping = router.has_step(rows, machine.fold(rows), b.chat)
        await end(dsn, session_id)
        async with await db.connect(dsn) as conn:
            owed = await notices.owe(conn, session_id)
        return stepping, owed, machine.fold(await bridges.rows(dsn, session_id)).state

    stepping, owed, state = run(go())
    assert stepping is False and owed == [] and state is State.ENDED


def test_a_steer_of_an_ended_call_fails_and_reopens_nothing(dsn, team):
    async def go():
        brief, session_id = await a_call(dsn, team)
        steer = chat_tasks.TaskSteer(brief, dsn)
        action = broker.Action("task.steer", session_id, {"text": "say hi", "by": "Logan"})
        async with await db.connect(dsn) as conn:
            before = await steer.refuse(conn, action)
        await end(dsn, session_id)
        async with await db.connect(dsn) as conn:
            after = await steer.refuse(conn, action)
        return before, after, machine.fold(await bridges.rows(dsn, session_id)).state

    before, after, state = run(go())
    assert before is None and after == "the call has ended" and state is State.ENDED


def test_a_call_worker_turn_reads_its_stage_and_the_asking_chats_room_and_no_verdict(dsn, team):
    (team.profile.parent / "projects" / f"{team.project}.toml").write_text(
        (team.profile.parent / "projects" / f"{team.project}.toml").read_text()
        + f'[rooms]\n"slack:{team.chat}" = "The launch team."\n'
        + f'[chat_roles]\n"slack:{team.chat}" = "ops"\n'
    )

    async def go():
        _brief, session_id = await a_call(dsn, team)
        async with await db.connect(dsn) as conn:
            return await tasks.dispatch(conn, session_id, fresh="call")

    text = run(go())["text"]
    assert "# Stage: call" in text and "Room: The launch team." in text
    assert tasks.role_text("ops") in text  # the asking chat's role, not the call chat's
    assert tasks.verdict_text() not in text


# -- the end -----------------------------------------------------------------------


def test_the_end_is_written_once_refuses_what_never_left_and_leaves_copies_to_their_bridge(dsn, team):
    """A say never released is refused; a post caught mid-perform is
    failed; a thread copy still goes; the asking session's report names
    the transcript, the thread, the late answer and the dropped question."""

    async def go():
        brief, session_id = await a_call(dsn, team)
        async with await db.connect(dsn) as conn, conn.transaction():
            await call.entered(conn, session_id)
        never = await held(dsn, session_id, "meet.say", {"text": "Hello.", "turn": "t"}, done=None)
        caught = ledger.new_id()
        payload = {"text": "Posting."}
        described = {"action_type": "meet.send_message", "effect_class": "act", "target": CODE, "payload": payload,
                     "idempotency_key": f"k:{caught}", "payload_sha256": ledger.digest(payload)}  # fmt: skip
        await append(dsn, session_id, ("effect.held", {"effect_id": caught, **described}),
                     ("effect.intent", {"effect_id": caught, **described}))  # fmt: skip
        copy = await held(dsn, session_id, "slack.send_message", {"text": "The answer.", "reply_to": at(1)},
                          done=None, target=team.chat)  # fmt: skip
        late = [{"question": "What did we ship?", "answer": "The import."}]
        first = await end(dsn, session_id, "everyone else had left", late=late, unanswered=["Who owns it?"])
        second = await end(dsn, session_id, "again")
        return brief, session_id, never, caught, copy, first, second

    brief, session_id, never, caught, copy, first, second = run(go())
    assert first is True and second is False
    rows = run(bridges.rows(dsn, session_id))
    kinds = [r["type"] for r in rows]
    assert kinds.count("call.ended") == 1 and kinds.count("task.ended") == 1
    refused = {r["payload"]["effect_id"] for r in rows if r["type"] == "effect.refused"}
    failed = {r["payload"]["effect_id"] for r in rows if r["type"] == "effect.outcome"
              and r["payload"]["kind"] == "failed"}  # fmt: skip
    assert refused == {never} and failed == {caught} and copy not in refused | failed
    (ended,) = [r for r in run(reports(dsn, brief.id)) if r["about_key"].endswith(":ended")]
    assert f"valor-record call {CODE}" in ended["text"] and at(1) in ended["text"]
    assert "The import." in ended["text"] and "Who owns it?" in ended["text"]


def test_a_stopped_call_ends_without_task_ended_and_names_the_copies_it_dropped(dsn, team):
    async def go():
        brief, session_id = await a_call(dsn, team)
        await held(
            dsn, session_id, "slack.send_message", {"text": "Half an answer."}, done=None, target=team.chat
        )
        async with await db.connect(dsn) as conn:
            await tasks.stop(conn, session_id, reason="stop the call", by="tom", via="chat")
        await end(dsn, session_id, "the call was stopped", unanswered=["What broke?"])
        return brief, session_id

    brief, session_id = run(go())
    kinds = [r["type"] for r in run(bridges.rows(dsn, session_id))]
    assert "call.ended" in kinds and "task.ended" not in kinds
    (ended,) = [r for r in run(reports(dsn, brief.id)) if r["about_key"].endswith(":ended")]
    assert "Half an answer." in ended["text"] and "What broke?" in ended["text"]


def test_the_end_reaches_the_asking_chat_after_its_session_closed(dsn, team):
    async def go():
        brief, session_id = await a_call(dsn, team)
        async with await db.connect(dsn) as conn:
            await tasks.stop(conn, brief.id, reason="closed", by="tom", via="chat")
        await end(dsn, session_id)
        async with await db.connect(dsn) as conn:
            now = await intake.chat_session(conn, "slack", team.chat)
        return brief, session_id, now

    brief, session_id, now = run(go())
    assert now is not None and now != brief.id
    assert any(r["about_key"] == f"call:{session_id}:ended" for r in run(reports(dsn, now)))


def test_the_sweep_ends_a_call_whose_process_is_gone_and_leaves_one_still_starting(dsn, team, monkeypatch):
    """Started with its lock free: ended. Started with its lock held: left.
    Never started and young: left; never started past the limit: ended."""

    async def go():
        _, gone = await a_call(dsn, team)
        await append(dsn, gone, ("call.started", {}))
        alive = await opened(dsn, team, "https://meet.google.com/aaa-bbbb-ccc")
        await append(dsn, alive, ("call.started", {}))
        young = await opened(dsn, team, "https://meet.google.com/ddd-eeee-fff")
        holder = await db.connect(dsn)
        await holder.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (f"meet:call:{alive}",))
        async with await db.connect(dsn) as conn:
            swept = await call.sweep(conn)
        monkeypatch.setattr(call, "NEVER_STARTED_S", 0)
        async with await db.connect(dsn) as conn:
            later = await call.sweep(conn)
        await holder.close()
        return gone, alive, young, swept, later

    gone, alive, young, swept, later = run(go())
    # Other tests' calls share the database: only these three are looked at.
    assert gone in swept and young not in swept and young in later and alive not in swept + later
    reasons = [r["payload"]["reason"] for r in run(bridges.rows(dsn, young)) if r["type"] == "call.ended"]
    assert reasons == ["Valor's call process never started"]
    assert not any(r["type"] == "call.ended" for r in run(bridges.rows(dsn, alive)))


async def opened(dsn, team, url) -> str:
    """Another call session, written as `meet.join` writes one."""
    async with await db.connect(dsn) as conn:
        brief = await tasks.brief(conn, await intake.chat_session(conn, "slack", team.chat))
        async with conn.transaction():
            return await call.begin(conn, brief, url=url, code=url.rsplit("/", 1)[1], reply_to=None,
                                    topic_id=None, prep="", effect_key=ledger.new_id())  # fmt: skip


# -- decisions ----------------------------------------------------------------------


async def waiting(dsn, team, text) -> tuple[str, str]:
    """A task of the project waiting on its question: (task, question)."""
    async with await db.connect(dsn) as conn:
        task = await tasks.start(conn, tasks.Brief(instruction=text, project={"name": team.project}))
    return task, await ask(dsn, task, text)


def transcribed(text) -> dict:
    """A read-back's pair (`Call._pair`): Valor's line and Tom's, as the call transcribed them."""
    return ledger.said("[10:01] Valor (spoke): Ship Friday?", f"[10:02] Tom (spoke): {text}", chose=False, spoken=True,
                       by="Tom", via="meet call, as transcribed", at="10:02")  # fmt: skip


async def readback(dsn, session_id, text, settles, *, done=True, said=True) -> str:
    """A read-back posted in the call with what Tom said under it (`said`); its effect's id."""
    payload = {"text": text, "settles": settles, **({"said": transcribed(text)} if said else {})}
    return await held(dsn, session_id, "meet.send_message", payload, done=done)


async def ask_again(dsn, task, text) -> str:
    """A task that was answered asks its next question."""
    tid, qid = f"{task}-t9", f"{task}-q9"
    async with await db.connect(dsn) as conn:
        state = machine.fold(await ledger.read(conn, task)).state.value
        for kind, payload in (("turn.started", {"turn_id": tid, "state": state}),
                              ("turn.ended", {"turn_id": tid, "outcome": "done", "result": {"session_id": "s"}}),
                              ("turn.collected", {"turn_id": tid, "state": state, "verdict": "asked"}),
                              ("question.asked", {"question_id": qid, "turn_id": tid, "text": text, "state": state})):  # fmt: skip
            await ledger.append(conn, task, kind, payload)
        assert machine.fold(await ledger.read(conn, task)).open_question == qid
    return qid


def answers(dsn, task) -> list[dict]:
    return [r["payload"] for r in run(bridges.rows(dsn, task)) if r["type"] == "question.answered"]


def toms_dm(tmp_path):
    """Tom's Slack DM, fresh per test, as the operator chat, with a session
    to open there."""
    tom = f"T0ABC/U{uuid.uuid4().hex[:8].upper()}"
    (tmp_path / "projects" / "valor.toml").write_text(bridges.VALOR_SPEC + f'chats = ["slack:{tom}"]\n')
    return bridges.configure(operator_channel="slack", operator_chat=tom, operator_slack_ids=(tom,))


async def ended(dsn, brief) -> dict:
    """The asking session's `ended` call report."""
    (got,) = [r for r in await reports(dsn, brief.id) if r["about_key"].endswith(":ended")]
    return got


async def no_confirm_sent(dsn) -> bool:
    """Nothing went to Tom's DM to confirm: it has no session, or one with no call report."""
    async with await db.connect(dsn) as conn:
        dm = await intake.chat_session(conn, "slack", settings.operator_chat)
    return dm is None or not [r for r in await reports(dsn, dm) if r.get("kind") == "call"]


def by_meet_call(brief, dsn, task, q, frm):
    action = broker.Action(
        "task.answer", task, {"from": frm, "by": "tom", "via": "meet call", "question_id": q}
    )
    return chat_tasks.TaskAnswer(brief, dsn).perform(action, ledger.new_id())


@pytest.mark.parametrize("others", [["Tom Counsell"], ["Tom Counsell", "Logan"]], ids=["1:1", "group"])
def test_what_tom_settles_in_a_call_counts_with_no_thumbs_up_and_the_asking_session_answers_it(
    dsn, team, tmp_path, others
):
    """Tom, 2026-11-25: a Meet display name is trusted, 1:1 or group. The
    asking session's report lists the latest `done` read-back per question
    (a failed post settles none), tells it to answer each by tom via meet
    call and post a notice, asks no 👍 and sends nothing to Tom's DM; its
    answers are accepted."""

    async def go():
        with toms_dm(tmp_path):
            brief, session_id = await a_call(dsn, team)
            await append(dsn, session_id, *[("call.participant", {"id": f"d{n}", "name": who})
                                            for n, who in enumerate(others)])  # fmt: skip
            qs = [
                await waiting(dsn, team, t)
                for t in ("Ship Friday?", "Freeze the API?", "Drop IE?", "Use Redis?")
            ]
            settles = [{"task_id": t, "question_id": q} for t, q in qs]
            await readback(dsn, session_id, "Ship Friday, freeze the API, drop IE.", settles[:3])
            await readback(dsn, session_id, "Correction: ship Monday.", settles[:1])
            await readback(dsn, session_id, "Never left.", settles[3:], done=False)
            await end(dsn, session_id)
            got = await ended(dsn, brief)
            unconfirmed = await no_confirm_sent(dsn)
            for c in got["settles"]:
                await by_meet_call(brief, dsn, c["task_id"], c["question_id"], c["from"])
            return qs, got, unconfirmed

    qs, got, unconfirmed = run(go())
    said = {(c["task_id"], c["question_id"]): c["text"] for c in got["settles"]}
    assert all(c["from"].startswith(f"call:{c['from'].split(':')[1].split('/')[0]}/") for c in got["settles"])
    assert said == {qs[0]: "Correction: ship Monday.", qs[1]: "Ship Friday, freeze the API, drop IE.",
                    qs[2]: "Ship Friday, freeze the API, drop IE."}  # fmt: skip
    text = got["text"]
    assert "act answer" in text and "--by tom" in text and '"meet call"' in text and "notice" in text
    assert "--from <its call record>" in text and "--text" not in text  # never the read-back as his words
    assert "with no 👍 asked" in text and "confirm" not in text.lower() and unconfirmed
    for t, _ in qs[:3]:
        (a,) = answers(dsn, t)
        assert (a["provenance"]["by"], a["provenance"]["via"]) == ("tom", "meet call")
        # What he said, as transcribed, under what Valor said; the read-back is not his words.
        assert a["text"] == ledger.heard(a["said"]) and "[10:02] Tom (spoke): " in a["text"]
        assert a["text"].startswith("Shown to Tom (meet call, as transcribed, 10:02):\n[10:01] Valor (spoke): Ship Friday?")
    assert answers(dsn, qs[3][0]) == []


def test_another_sessions_answer_a_stale_id_and_a_question_replaced_since_the_call_are_refused(
    dsn, team, tmp_path
):
    async def go():
        with toms_dm(tmp_path):
            brief, session_id = await a_call(dsn, team)
            await append(dsn, session_id, ("call.participant", {"id": "d1", "name": TOM}))
            task, q1 = await waiting(dsn, team, "Ship Friday?")
            effect = await readback(dsn, session_id, "Ship Friday.", [{"task_id": task, "question_id": q1}])
            frm = f"call:{session_id}/{effect}"
            await end(dsn, session_id)
            async with await db.connect(dsn) as conn:
                stranger = await tasks.brief(conn, session_id)  # a session the report did not go to
            good = broker.Action("task.answer", task, {"from": frm, "by": "tom", "via": "meet call",
                                                       "question_id": q1})  # fmt: skip
            async with await db.connect(dsn) as conn:
                refused_elsewhere = await chat_tasks.TaskAnswer(stranger, dsn).refuse(conn, good)
                refused_here = await chat_tasks.TaskAnswer(brief, dsn).refuse(conn, good)
            with pytest.raises(LookupError):
                await by_meet_call(brief, dsn, task, "not-it", frm)
            async with await db.connect(dsn) as conn:
                await session.answer(conn, task, "yes", by="tom", via="chat")
            q2 = await ask_again(dsn, task, "Which region?")
            with pytest.raises(LookupError):
                await by_meet_call(brief, dsn, task, q1, frm)
            return task, q2, refused_elsewhere, refused_here

    task, q2, refused_elsewhere, refused_here = run(go())
    assert refused_elsewhere and refused_here is None
    assert [a["text"] for a in answers(dsn, task)] == ["yes"]
    assert machine.fold(run(bridges.rows(dsn, task))).open_question == q2


def test_an_answer_naming_a_task_that_does_not_exist_is_refused_for_it(dsn, team, tmp_path):
    """ai#3694: a call's read-back settling a task id with no task made
    `task.answer` raise KeyError (a 500 from /record/act); it is refused."""

    async def go():
        with toms_dm(tmp_path):
            brief, session_id = await a_call(dsn, team)
            gone = ledger.new_id()
            await append(dsn, brief.id, ("child.reported", {"kind": "call", "settles": [{"task_id": gone}]}))
            async with await db.connect(dsn) as conn:
                assert await call.settles(conn, brief.id, gone)
                said = await chat_tasks.TaskAnswer(brief, dsn).refuse(
                    conn, broker.Action("task.answer", gone, {"text": "Ship Friday.", "by": "tom"})
                )
            return gone, said

    gone, said = run(go())
    assert said == f"no task {gone}"


def test_no_call_text_still_asks_a_thumbs_up_for_what_a_call_settled():
    """Tom, 2026-11-25: no second confirmation in chat after a call."""
    from pathlib import Path

    root = Path(call.__file__).parent.parent
    for path in ("core/call.py", "skills/sdlc/converse.md", "docs/bridges/meet.md", "docs/data.md",
                 "tools/chat_tasks.py"):  # fmt: skip
        text = " ".join((root / path).read_text().split())
        for phrase in (
            "only on Tom's 👍",
            "confirm by 👍",
            "only once he confirms it",
            "on his 👍 on its post",
        ):
            assert phrase not in text, (path, phrase)


# -- what the call writes ----------------------------------------------------------------


def test_a_calls_posts_says_and_sends_owe_no_report_since_it_wrote_them(dsn, team):
    async def go():
        _brief, session_id = await a_call(dsn, team)
        out = {}
        async with await db.connect(dsn) as conn:
            for name, kind, target in (("post", "meet.send_message", CODE), ("say", "meet.say", CODE),
                                       ("copy", "slack.send_message", team.chat),
                                       ("elsewhere", "slack.send_message", "T0ABC/C0OTHER")):  # fmt: skip
                effect = {"action_type": kind, "effect_class": "act", "target": target,
                          "payload": {"text": "hi"}, "effect_id": ledger.new_id()}  # fmt: skip
                out[name] = await notices.report(conn, session_id, effect)
        return out

    assert set(run(go()).values()) == {None}


def test_a_calls_post_is_refused_empty_or_over_500_characters(dsn, team):
    from core import bridge

    check = bridge.DECLARED["meet.send_message"].check

    async def go():
        async with await db.connect(dsn) as conn:
            return [
                await check(conn, broker.Action("meet.send_message", CODE, p))
                for p in ({"text": "ok"}, {"text": " "}, {"text": "x" * 501},
                          {"text": "ok", "settles": [{"task_id": "t", "question_id": "q"}]})
            ]  # fmt: skip

    ok, empty, long, settles = run(go())
    assert ok is None and settles is None and "empty" in empty and "501" in long


def test_a_word_said_in_one_call_finds_its_line_and_call_and_no_other_projects_call_finds_it(
    dsn, team, tmp_path
):
    """Tom, 2026-11-19: "as long as you can look them up, I will just ask
    you". `call` with `q` finds the lines of the project's calls holding
    every word of it, in any order and case (heard, typed, spoken, posted,
    and a call's kept summary), newest first, each with its call's code,
    start and title; a code given narrows it to that code's calls. A Meet
    code recurs, so `before` reads the call holding the records below it.
    Another project's session finds none of it."""

    async def go():
        brief, first = await a_call(dsn, team)
        await append(dsn, first, ("call.started", {}),
                     ("call.heard", {"turn_id": "a", "who": "d2", "name": "Logan", "via": "spoke",
                                     "text": "The Pricing page goes live on Friday"}),
                     ("call.heard", {"turn_id": "b", "who": "d2", "name": "Logan", "via": "typed",
                                     "text": "pricing only"}),
                     ("effect.outcome", {"effect_id": ledger.new_id(), "kind": "done",
                                         "result": {"spoken_text": "Friday it is, the page goes live"}}))  # fmt: skip
        async with await db.connect(dsn) as conn:
            await call.end(conn, first, "done", summary={"path": "/x.md", "actions": [], "title": "Launch - Logan, Valor",
                            "notes": "The launch.\nThe pricing page goes live Friday"})  # fmt: skip
        again = await join(dsn, brief, [], request_id="t1/join2.json")
        assert again.kind == "done", again
        second = again.result["session_id"]
        assert second != first
        await append(dsn, second, ("call.started", {}),
                     ("call.heard", {"turn_id": "c", "who": "d2", "name": "Logan", "via": "spoke",
                                     "text": "Budget review next"}),
                     ("effect.outcome", {"effect_id": ledger.new_id(), "kind": "done",
                                         "result": {"posted": "Budget notes are in the thread"}}))  # fmt: skip
        ask = lambda q: record.answer(dsn, brief.id, "call", q)
        live = await ask({"q": "live PRICING"})
        budget = await ask({"q": "budget", "code": CODE})
        none = await ask({"q": "pricing tuesday"})
        latest = await ask({"code": CODE})
        older = await ask({"code": CODE, "before": str(live[-1]["record"] + 1)})
        other = f"other{uuid.uuid4().hex[:6]}"
        (tmp_path / "projects" / f"{other}.toml").write_text(
            f'name = "{other}"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\nchats = ["slack:T0ABC/C0ELSE"]\n'
        )
        async with await db.connect(dsn) as conn:
            outsider = await tasks.start(conn, tasks.Brief(instruction="x", project={"name": other}))
        elsewhere = await record.answer(dsn, outsider, "call", {"q": "pricing"})
        with pytest.raises(record.NotFound, match="meeting code"):
            await ask({})
        return live, budget, none, latest, older, elsewhere

    live, budget, none, latest, older, elsewhere = run(go())
    assert [(h["who"], h["how"], h["text"]) for h in live] == [
        ("Gemini", "summary", "The launch.\nThe pricing page goes live Friday"),
        ("Logan", "spoke", "The Pricing page goes live on Friday"),
    ]
    assert all(h["code"] == CODE and h["title"] == "Launch - Logan, Valor" and h["started"] for h in live)
    assert [(h["who"], h["how"], h["title"]) for h in budget] == [
        ("Valor", "typed", None), ("Logan", "spoke", None)]  # fmt: skip
    assert none == [] and elsewhere == []
    assert [line["text"] for line in reversed(latest)] == [
        "",
        "Budget review next",
        "Budget notes are in the thread",
    ]
    assert "The Pricing page goes live on Friday" in [line["text"] for line in older]
    assert "Budget review next" not in [line["text"] for line in older]


def test_the_call_transcript_reads_in_order_from_the_asking_chats_project_only_a_page_at_a_time(
    dsn, team, tmp_path
):
    """Heard turns, a spoken answer cut short and a post, newest first,
    paged by `before`; a call longer than a page is read whole by paging;
    another project's turn finds no call."""

    async def go():
        brief, session_id = await a_call(dsn, team)
        rows = [("call.started", {})]
        for i in range(record.MOST + 5):
            rows.append(("call.heard", {"turn_id": f"t{i}", "who": "d2", "name": "Logan", "via": "spoke",
                                        "text": f"line {i}"}))  # fmt: skip
        rows.append(("effect.outcome", {"effect_id": ledger.new_id(), "kind": "done",
                                        "result": {"spoken_text": "We ship", "cut": True}}))  # fmt: skip
        rows.append(("effect.outcome", {"effect_id": ledger.new_id(), "kind": "done",
                                        "result": {"posted": "Ship Monday."}}))  # fmt: skip
        await append(dsn, session_id, *rows)
        pages, before = [], None
        while True:
            q = {"code": CODE, **({"before": str(before)} if before else {})}
            page = await record.answer(dsn, brief.id, "call", q)
            pages += page
            if len(page) < record.LIMIT:
                break
            before = page[-1]["record"]
        other = f"other{uuid.uuid4().hex[:6]}"
        (tmp_path / "projects" / f"{other}.toml").write_text(
            f'name = "{other}"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\nchats = ["slack:T0ABC/C0ELSE"]\n'
        )
        async with await db.connect(dsn) as conn:
            outsider = await tasks.start(conn, tasks.Brief(instruction="x", project={"name": other}))
        with pytest.raises(record.NotFound):
            await record.answer(dsn, outsider, "call", {"code": CODE})
        return pages

    pages = run(go())
    lines = list(reversed(pages))
    assert len(lines) == record.MOST + 8
    assert lines[0]["how"] == "joined" and lines[1]["text"] == "line 0"
    assert lines[-2] == {**lines[-2], "who": "Valor", "how": "spoke (cut off)", "text": "We ship"}
    assert lines[-1]["how"] == "typed" and lines[-1]["text"] == "Ship Monday."
    assert lines[-3]["text"] == f"line {record.MOST + 4}"


def test_tom_settles_whatever_name_he_joined_under(dsn, team, tmp_path):
    """Tom joined as "Tom C": his read-back still reaches the asking session to answer."""

    async def go():
        with toms_dm(tmp_path):
            brief, session_id = await a_call(dsn, team)
            await append(dsn, session_id, ("call.participant", {"id": "d1", "name": "Tom C"}))
            task, q = await waiting(dsn, team, "Ship Friday?")
            effect = await readback(dsn, session_id, "Ship Friday.", [{"task_id": task, "question_id": q}])
            await end(dsn, session_id)
            return task, q, effect, session_id, await ended(dsn, brief)

    task, q, effect, session_id, got = run(go())
    assert got["settles"] == [
        {"task_id": task, "question_id": q, "text": "Ship Friday.", "from": f"call:{session_id}/{effect}"}
    ]


# -- the profile's lock (the Charlie, 2026-11-03) ------------------------------


def _holder(profile):
    """A stand-in for the Chrome Tom signed in from: a live process whose
    command line names `profile`, and the lock Chrome leaves (`host-pid`)."""
    import os
    import subprocess
    import sys

    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)", f"--user-data-dir={profile}"]
    )
    profile.mkdir(parents=True, exist_ok=True)
    os.symlink(f"a-mac.local-{proc.pid}", profile / "SingletonLock")
    return proc


def test_the_chrome_holding_the_call_profile_is_named_on_a_spaced_path_and_left_running(tmp_path):
    from bridges.meet import holder

    profile = tmp_path / "Application Support" / "meet-chrome"
    proc = _holder(profile)
    try:
        assert holder(f"{profile}/") == proc.pid and proc.poll() is None
    finally:
        proc.kill()


def test_a_lock_on_another_profile_a_dead_pid_or_none_names_no_holder(tmp_path):
    import os

    from bridges.meet import holder

    other = _holder(tmp_path / "other profile")
    profile = tmp_path / "Application Support" / "meet-chrome"
    profile.mkdir(parents=True)
    try:
        assert holder(str(profile)) is None  # no lock
        os.symlink(f"a-mac.local-{other.pid}", profile / "SingletonLock")
        assert holder(str(profile)) is None and other.poll() is None
        os.remove(profile / "SingletonLock")
        os.symlink("a-mac.local-999999", profile / "SingletonLock")
        assert holder(str(profile)) is None
    finally:
        other.kill()


def test_valor_record_call_search_prints_each_hit_with_its_call_and_how_to_read_around_it(
    monkeypatch, capsys
):
    import io

    from tools import valor_record

    hits = [{"record": 41, "at": "2026-11-16T14:41:00+00:00", "who": "Logan", "how": "spoke", "text": "Ship it",
             "code": CODE, "started": "2026-11-16 14:39:02+00:00", "title": "Launch - Logan, Valor"},
            {"record": 7, "at": "2026-11-10T09:05:00+00:00", "who": "Valor", "how": "typed", "text": "Shipped",
             "code": CODE, "started": "2026-11-10 09:00:00+00:00", "title": None}]  # fmt: skip
    asked = []

    def urlopen(request, timeout):
        asked.append(request.full_url)
        return io.BytesIO(json.dumps(hits).encode())

    monkeypatch.setenv("VALOR_RECORD_URL", "http://kernel.test/record")
    monkeypatch.setattr(valor_record.urllib.request, "urlopen", urlopen)
    assert valor_record.main(["call", "--search", "ship it"]) == 0
    assert asked == ["http://kernel.test/record/call?q=ship+it&limit=200"]
    assert capsys.readouterr().out.splitlines() == [
        f"2026-11-16 Launch - Logan, Valor (meet {CODE}) #41 [2026-11-16 14:41 UTC] Logan (spoke): Ship it",
        f"  the call around it: valor-record call {CODE} --before 42",
        f"2026-11-10 (meet {CODE}) #7 [2026-11-10 09:05 UTC] Valor (typed): Shipped",
        f"  the call around it: valor-record call {CODE} --before 8",
    ]


def test_a_call_the_invites_routine_woke_carries_its_inviter_found_by_code(dsn, team):
    """Guard invite.inviter_present: `begin` takes the inviter from the asking session's
    `calendar.woke` whose code is the call's, however the join link is written (a Zoom link
    joined without the calendar's passcode); another link, or a wake with none, gives none."""
    jo = {"email": "jo@acme.com", "name": "Jo Park"}

    async def go():
        brief = await asking_session(dsn, team)
        async with await db.connect(dsn) as conn:
            objective = await tasks.start(conn, tasks.Brief(instruction="the invites routine"))
        await append(dsn, objective,
                     ("calendar.woke", {"key": "invite:a", "session": brief.id, "code": "81234567890", "inviter": jo}),
                     ("calendar.woke", {"key": "invite:b", "session": brief.id, "code": CODE, "inviter": None}))  # fmt: skip
        found = []
        for i, target in enumerate(("https://us05web.zoom.us/j/81234567890", URL, "https://zoom.us/j/99999999999")):
            out = await join(dsn, brief, [], target=target, request_id=f"t1/join{i}.json")
            assert out.kind == "done", out
            async with await db.connect(dsn) as conn:
                found.append((await call.marker(conn, out.result["session_id"])).get("inviter"))
                await tasks.stop(conn, out.result["session_id"], reason="test")  # one call at a time
        return found

    assert run(go()) == [jo, None, None]
