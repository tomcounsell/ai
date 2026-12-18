"""A chat session wakes itself (docs/plans/chat-wake.md): a turn's `wake.md`
asks to be woken after a delay, watching a post; only a reply to that post or
a message in its thread drops it, a finished turn whose prompt gave it spends
it, and the prompt says how long it waited in Tom's time."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from core import db, ledger, machine, router, session, signals, tasks
from core.machine import State
from tests import bridges, scripted
from tests.test_compaction import say, turns, wake

pytestmark = pytest.mark.spend(usd=0)

T0 = datetime(2026, 10, 29, 6, 40, tzinfo=UTC)
CHAT = tasks.Brief(instruction="x", chat={"channel": "slack", "chat_id": "T1/C1"})


def rows_of(*specs) -> list[dict]:
    return [{"id": i + 1, "type": t, "payload": p, "at": at} for i, (t, p, at) in enumerate(specs)]


def collected(tid, wake=None, effects=(), woke=(), verdict="idle", at=T0):
    return "turn.collected", {"turn_id": tid, "verdict": verdict, "wake": wake, "effects": list(effects),
                              "woke": list(woke)}, at  # fmt: skip


def asked(post=None, after_s=300, note=None) -> dict:
    return {"after_s": after_s, "post": post, "note": note}


def sent(eid, *parts, kind="done", error=None):
    return (
        "effect.outcome",
        {"effect_id": eid, "kind": kind, "result": {"sent": list(parts)}, "error": error},
        T0,
    )


def msg(kind, reply_to=None, text="hi", at=T0):
    return kind, {"message_id": "9", "reply_to": reply_to, "text": text, "sender_name": "Tom",
                  "sent_at": at.isoformat()}, at  # fmt: skip


ASK = {"file": "ask.json", "effect_id": "e1", "kind": "released", "error": None}


def test_a_delay_is_seconds_minutes_or_hours_and_names_its_post():
    assert session._wake("90s") == ({"after_s": 90, "post": None, "note": None}, None)
    assert session._wake("20m")[0]["after_s"] == 1200 and session._wake("25")[0]["after_s"] == 1500
    assert session._wake("2h post: ask.json\nThe logo question.\n") == (
        {"after_s": 7200, "post": "ask.json", "note": "The logo question."}, None)  # fmt: skip
    for bad in ("soon", "(empty wake.md)", "20 minutes", "5m ask.json"):
        assert session._wake(bad)[0] is None


def test_wake_md_counts_only_from_a_chat_turn_that_finished():
    found = signals.Signals(wake="5m")
    _, extra, errors = session._stage_verdict(State.CLARIFY, found, None, "t", False, CHAT)
    assert "wake" not in extra and errors == ["wake.md from a turn that did not finish; not set"]
    _, extra, errors = session._stage_verdict(
        State.CLARIFY, signals.Signals(wake="later"), None, "t", True, CHAT
    )
    assert "wake" not in extra and "not a delay" in errors[0]
    verdict, extra, errors = session._stage_verdict(State.CLARIFY, found, None, "t", True, CHAT)
    assert verdict == "idle" and extra["wake"] == asked() and errors == []


def test_a_wake_falls_due_at_its_delay_and_a_finished_turn_it_woke_spends_it():
    base = [collected("t1", asked(after_s=300))]
    rows = rows_of(*base)
    assert not session.wake_due(rows, T0 + timedelta(seconds=299)) and not session.owed(
        rows, T0 + timedelta(seconds=299)
    )
    assert session.wake_due(rows, T0 + timedelta(seconds=300))
    # A turn started at the due time: no longer due (a failure retries on backoff) but still owed.
    later = T0 + timedelta(seconds=301)
    started = ("turn.started", {"turn_id": "t2"}, later)
    rows = rows_of(*base, started)
    assert not session.wake_due(rows, later) and session.owed(rows, later)
    assert session.owed(rows_of(*base, started, collected("t2", woke=["t1"], verdict="failed")), later)
    assert session.wakes(rows_of(*base, started, collected("t2", woke=["t1"]))) == []
    # A compaction turn is not a turn that took it.
    assert session.wake_due(
        rows_of(*base, ("turn.started", {"turn_id": "c", "compaction": True}, later)), later
    )


def test_only_a_reply_to_its_post_or_its_thread_drops_a_wake():
    on_post = [collected("t1", asked("ask.json"), [ASK]), sent("e1", {"message_id": "100.1"})]
    elsewhere = rows_of(*on_post, msg("message.steered", "555.5"), msg("message.heard"),
                        ("child.reported", {"child_id": "c", "text": "done"}, T0))  # fmt: skip
    (w,) = session.wakes(elsewhere)
    assert w["status"] == "sent" and w["ids"] == {"100.1"}
    # Tom's reaction on the post arrives as a reply to it.
    reaction = ("message.steered", {"kind": "reaction", "text": ":+1:", "reply_to": "100.1"}, T0)
    assert session.wakes(rows_of(*on_post, reaction)) == []
    assert session.wakes(rows_of(*on_post, msg("message.heard", "100.1"))) == []
    # A post inside a thread: a message in that thread drops it.
    threaded = [
        collected("t1", asked("ask.json"), [ASK]),
        sent("e1", {"message_id": "100.1", "thread_ts": "50.0"}),
    ]
    assert session.wakes(rows_of(*threaded, msg("message.steered", "50.0"))) == []
    # A wake with no post: nothing drops it.
    assert len(session.wakes(rows_of(collected("t1", asked()), msg("message.steered", "100.1")))) == 1


def test_a_wake_on_the_same_post_replaces_it_and_others_are_kept():
    first = [
        collected("t1", asked("ask.json"), [ASK]),
        sent("e1", {"message_id": "100.1", "thread_ts": "50.0"}),
    ]
    other = {"file": "other.json", "effect_id": "e2", "kind": "released", "error": None}
    second = [collected("t2", asked("other.json", note="b"), [other]), sent("e2", {"message_id": "200.2"})]
    assert [w["key"] for w in session.wakes(rows_of(*first, *second))] == ["100.1", "200.2"]
    # A re-judge names the earlier post by id: it replaces that wake, keeps its thread,
    # and stays pending after the turn that set it spends the first.
    rejudge = collected("t3", asked("100.1", after_s=3600, note="still waiting"), woke=["t1"])
    got = session.wakes(rows_of(*first, *second, rejudge))
    assert [(w["key"], w["turn_id"]) for w in got] == [("200.2", "t2"), ("100.1", "t3")]
    assert got[1]["ids"] == {"100.1", "50.0"}
    assert (
        session.wakes(rows_of(*first, *second, rejudge, msg("message.steered", "50.0")))[-1]["key"] == "200.2"
    )
    # A wake with no post replaces the one with no post.
    plain = session.wakes(
        rows_of(collected("a", asked(note="task x")), collected("b", asked(note="tasks x, y")))
    )
    assert [w["note"] for w in plain] == ["tasks x, y"]


def test_a_post_that_did_not_go_out_still_wakes_and_says_so():
    refused = {"file": "ask.json", "effect_id": "e1", "kind": "refused", "error": "not allowed here"}
    (w,) = session.wakes(rows_of(collected("t1", asked("ask.json"), [refused])))
    assert (w["status"], w["why"]) == ("gone", "not allowed here")
    (w,) = session.wakes(rows_of(collected("t1", asked("ask.json"), [ASK])))
    assert w["status"] == "held"
    (w,) = session.wakes(
        rows_of(collected("t1", asked("ask.json"), [ASK]), sent("e1", kind="failed", error="429"))
    )
    assert (w["status"], w["why"]) == ("gone", "429")
    (w,) = session.wakes(rows_of(collected("t1", asked("nope.json"), [ASK])))
    assert w["status"] == "gone" and "no nope.json" in w["why"]
    report = session._wake_report([w])
    assert "it never went out (the turn requested no nope.json)" in report


def test_the_wake_prompt_gives_the_delay_toms_time_and_the_note():
    rows = rows_of(collected("t1", asked("ask.json", note="The logo question; default: blue."), [ASK]),
                   sent("e1", {"message_id": "100.1"}))  # fmt: skip
    report = session._wake_report(session.owed(rows, T0 + timedelta(minutes=5)))
    assert report.startswith("# Your wake-up\n\n- You asked to be woken 5 minutes after your turn that ended at "
                             "13:40 Tom's time (06:40 UTC), watching your post 100.1: nothing has replied")  # fmt: skip
    assert (
        "Your note: The logo question; default: blue.\n\nBefore you choose, run `valor-record waits`"
        in report
    )
    assert report.endswith('"Nothing stalls on one person" says, and say in the chat what you did.')
    assert session._delay(90) == "90 seconds" and session._delay(3600) == "1 hour"
    assert session._wake_report([]) == ""


def test_a_chat_session_sets_a_wake_is_woken_by_it_and_spends_it(dsn, tmp_path):
    """Through `session.run`: the post's ids come from the collected effect's
    `effect_id`, as the bridge's `effect.outcome` names it."""
    ws, _ = scripted.workspace(tmp_path)
    send = {"action_type": "telegram.send_message", "target": "1", "payload": {"text": "Blue or green?"}}
    scripted.steer(ws, chat=[{"wake.md": "1s post: ask.json\nThe logo colour.", "ask": send}, {}])

    async def go():
        chat = {"channel": "telegram", "chat_id": str(uuid.uuid4().int % 10**9)}
        task = await scripted.start(dsn, ws, chat=chat)
        await say(dsn, task, "valor, make us a logo", 1)
        first = await wake(dsn, task)
        rows = await bridges.rows(dsn, task)
        (entry,) = [e for r in rows if r["type"] == "turn.collected" for e in r["payload"]["effects"]]
        async with await db.connect(dsn) as conn:
            await ledger.append(conn, task, "effect.outcome", {"effect_id": entry["effect_id"], "kind": "done",
                                "result": {"sent": [{"message_id": "77"}]}, "error": None})  # fmt: skip
            await ledger.append(conn, task, "message.heard", {"message_id": "78", "sender_name": "Ann",
                                "sent_at": "2026-10-29T06:40:30+00:00", "text": "lunch?"})  # fmt: skip
        await asyncio.sleep(1.1)
        due = session.wake_due(await bridges.rows(dsn, task))
        second = await wake(dsn, task)
        return first, due, second, await bridges.rows(dsn, task)

    first, due, second, rows = asyncio.run(go())
    assert first["status"] == second["status"] == "listening" and due
    woken = turns(ws)[1]["prompt"]
    assert (
        "# Your wake-up" in woken
        and "watching your post 77" in woken
        and "Your note: The logo colour." in woken
    )
    assert "lunch?" in woken
    (one, two) = [r["payload"] for r in rows if r["type"] == "turn.collected"]
    assert (
        two["woke"] == [f"{one['turn_id']}/ask.json"]
        and session.wakes(rows) == []
        and not session.wake_due(rows)
    )


# A wake on a send's outcome (`outcome post: <file>`): due when the send lands.

MAIL = {"file": "mail.json", "effect_id": "e1", "kind": "released", "error": None}


def outcome(post="mail.json", note=None) -> dict:
    return {"after_s": None, "post": post, "note": note}


def test_outcome_post_is_a_wake_on_this_turns_effect_file_only():
    assert session._wake("outcome post: mail.json\nNote back to #valor-dev.") == (
        {"after_s": None, "post": "mail.json", "note": "Note back to #valor-dev."}, None)  # fmt: skip
    for bad in ("outcome", "outcome post: 100.1"):
        wake, why = session._wake(bad)
        assert wake is None and "`outcome post: <this turn's effect file>`; not set" in why


def test_an_outcome_wake_is_due_when_its_send_lands_and_not_before():
    base = [collected("t1", outcome(), [MAIL])]
    (w,) = session.wakes(rows_of(*base))
    assert w["status"] == "held" and w["due"] is None
    far = T0 + timedelta(days=30)
    assert not session.owed(rows_of(*base), far) and not session.wake_due(rows_of(*base), far)
    landed = T0 + timedelta(minutes=1)
    rows = rows_of(*base, (*sent("e1", {"message_id": "<m1@x>"})[:2], landed))
    (w,) = session.wakes(rows)
    assert (w["status"], w["due"]) == ("sent", landed)
    assert not session.wake_due(rows, T0) and session.wake_due(rows, landed)
    # A finished turn whose prompt gave it spends it.
    assert session.wakes([*rows, {"id": 9, "type": "turn.collected", "at": landed,
                                  "payload": {"turn_id": "t2", "verdict": "idle", "woke": ["t1"]}}]) == []  # fmt: skip


def test_an_outcome_before_the_turn_was_collected_makes_it_due_at_once():
    """An inline performer writes the outcome while the turn is collected."""
    rows = rows_of(sent("e1", {"message_id": "<m1@x>"}), collected("t1", outcome(), [MAIL]))
    (w,) = session.wakes(rows)
    assert (w["status"], w["due"]) == ("sent", T0) and session.wake_due(rows, T0)


def test_a_send_that_fails_is_refused_or_never_went_wakes_at_once_and_says_so():
    failed = rows_of(collected("t1", outcome(), [MAIL]), sent("e1", kind="failed", error="535 auth"))
    refused = rows_of(collected("t1", outcome(), [MAIL]), ("effect.refused", {"effect_id": "e1",
                      "reason": "over the ceiling"}, T0))  # fmt: skip
    declined = rows_of(
        collected("t1", outcome(), [{"file": "mail.json", "error": "no such email to reply to"}])
    )
    missing = rows_of(collected("t1", outcome("nope.json"), [MAIL]))
    for rows, why in ((failed, "535 auth"), (refused, "over the ceiling"),
                      (declined, "no such email to reply to"), (missing, "the turn requested no nope.json")):  # fmt: skip
        (w,) = session.wakes(rows)
        assert (w["status"], w["why"], w["due"]) == ("gone", why, T0) and session.wake_due(rows, T0)
        assert f"it never went out ({why})" in session._wake_report(session.owed(rows, T0))


def test_a_done_outcome_that_sent_no_message_is_reported_done():
    rows = rows_of(collected("t1", outcome("make.json"), [{**MAIL, "file": "make.json"}]),
                   ("effect.outcome", {"effect_id": "e1", "kind": "done", "result": {}}, T0))  # fmt: skip
    (w,) = session.wakes(rows)
    assert w["status"] == "done" and "watching your post (make.json): it is done." in session._wake_report(
        [w]
    )


def test_a_reply_to_the_send_before_its_outcome_drops_the_wake():
    rows = rows_of(collected("t1", outcome(), [MAIL]), sent("e1", {"message_id": "<m1@x>"}),
                   msg("message.heard", "<m1@x>"))  # fmt: skip
    assert session.wakes(rows) == []


def test_a_send_with_no_wake_adds_no_turn_when_it_lands():
    rows = rows_of(collected("t1", None, [MAIL]), sent("e1", {"message_id": "<m1@x>"}))
    assert session.wakes(rows) == [] and not session.wake_due(rows, T0 + timedelta(days=1))


def test_the_24_nov_client_room_case_the_note_back_follows_the_test_mail(dsn, tmp_path):
    """2026-11-24, the Charlie's client dev-room session: handed a message from
    the #valor-dev session asking for a test mail and a note back, its turn
    requested the mail and ended owing the note. Its outcome now steps it,
    with nothing else arriving, and the prompt says the mail went out."""
    ws, _ = scripted.workspace(tmp_path)
    mail = {"action_type": "email.send", "target": "valor@example.com",
            "payload": {"to": ["valor@example.com"], "subject": "Test: mailbox send", "body": "test"}}  # fmt: skip
    note = "Note back to #valor-dev (hand-on 5d9f14be6623): did the test mail go?"
    scripted.steer(ws, chat=[{"wake.md": f"outcome post: mail.json\n{note}", "mail": mail}, {}])

    async def go():
        chat = {"channel": "slack", "chat_id": f"T1/C{uuid.uuid4().int % 10**9}"}
        task = await scripted.start(dsn, ws, chat=chat)
        await say(dsn, task, "From #valor-dev: send a test mail and tell me when it has gone.", 1)
        first = await wake(dsn, task)
        rows = await bridges.rows(dsn, task)
        (entry,) = [e for r in rows if r["type"] == "turn.collected" for e in r["payload"]["effects"]]
        before = session.wake_due(rows, datetime.now(UTC) + timedelta(days=1))
        async with await db.connect(dsn) as conn:
            await ledger.append(conn, task, "effect.outcome", {"effect_id": entry["effect_id"], "kind": "done",
                                "result": {"sent": [{"channel": "email", "message_id": "<m1@x>"}]},
                                "error": None})  # fmt: skip
        due = session.wake_due(await bridges.rows(dsn, task))
        second = await wake(dsn, task)
        return entry, first, before, due, second, await bridges.rows(dsn, task)

    entry, first, before, due, second, rows = asyncio.run(go())
    assert entry["error"] is None and first["status"] == second["status"] == "listening"
    assert not before and due
    woken = turns(ws)[1]["prompt"]
    assert (
        "# Your wake-up" in woken and "once mail.json, from your turn" in woken and "had its outcome" in woken
    )
    assert "watching your post <m1@x>" in woken and f"Your note: {note}" in woken
    assert not session.wakes(rows) and not session.wake_due(rows)


# A named wake, and several wakes in one wake.md (P-055): a room's rhythm is
# never lost to another wake.


def named(name="rhythm", after_s=300, note="morning brief") -> dict:
    return {"after_s": after_s, "post": None, "note": note, "name": name}


def test_a_named_wake_and_several_wakes_in_one_file_are_read():
    assert session._wake("13h name: rhythm\nMorning brief.") == (
        named(after_s=13 * 3600, note="Morning brief."),
        None,
    )
    two, why = session._wake("13h name: rhythm\nbrief\n---\n1d\n")
    assert two is None and why.startswith("section 2: ") and "none of its wakes set" in why
    two, why = session._wake("13h name: rhythm\nbrief\n---\n20m post: ask.json\nthe logo")
    assert why is None and two == [named(after_s=13 * 3600, note="brief"),
                                   {"after_s": 1200, "post": "ask.json", "note": "the logo"}]  # fmt: skip
    for bad in ("outcome name: rhythm", "5m name:", "5m name: a b"):
        assert session._wake(bad)[0] is None
    # A one-wake file is still a dict, as every row before it was.
    _, extra, _ = session._stage_verdict(State.CLARIFY, signals.Signals(wake="5m"), None, "t", True, CHAT)
    assert extra["wake"] == asked()


def test_a_named_wake_outlives_a_no_post_wake_and_replies_and_its_name_replaces_it():
    rows = [collected("t1", named()), collected("t2", asked(note="task x")), msg("message.steered", "100.1")]
    got = session.wakes(rows_of(*rows))
    assert {(w["key"], w["note"]) for w in got} == {("name:rhythm", "morning brief"), (None, "task x")}
    assert (
        len(session._wake_report(session.owed(rows_of(*rows), T0 + timedelta(minutes=5))).split("\n- ")) == 3
    )
    # A newer wake of the same name replaces it; another name is kept beside it.
    later = [collected("t3", named(note="sweep")), collected("t4", named("other", note="o"))]
    got = session.wakes(rows_of(*rows, *later))
    assert [(w["key"], w["note"]) for w in got if w.get("name")] == [
        ("name:rhythm", "sweep"),
        ("name:other", "o"),
    ]
    # In one file, a later section of the same name replaces the earlier.
    (w,) = session.wakes(rows_of(collected("t1", [named(note="a"), named(note="b")])))
    assert w["note"] == "b"


def test_a_message_turn_after_a_named_wake_is_due_spends_it_and_is_told_to_do_the_beat():
    set_ = collected("t1", [named(after_s=300), asked(after_s=7200, note="ask Kim again")])
    rows = rows_of(set_)
    due = T0 + timedelta(minutes=5)
    owed = session.owed(rows, due)
    assert [w["key"] for w in owed] == ["name:rhythm"]
    report = session._wake_report(owed)
    assert (
        "your `rhythm` wake: do its beat as your note says, then set the next one. Your note: morning brief"
        in report
    )
    # The turn that took it (a message woke it) spends only that wake: t1's later one stays.
    took = collected("t2", woke=[session.spent_as(w) for w in owed], at=due)
    left = session.wakes(rows_of(set_, msg("message.steered", text="morning?"), took))
    assert [w["note"] for w in left] == ["ask Kim again"]
    # A held post's key moves once it is sent; the spend still finds it by its file.
    held = [collected("t1", [asked("ask.json", after_s=60), named(after_s=7200)], [ASK])]
    (w,) = session.owed(rows_of(*held), T0 + timedelta(minutes=1))
    assert w["key"] == "t1/ask.json"
    spent = rows_of(*held, sent("e1", {"message_id": "100.1"}), collected("t2", woke=[session.spent_as(w)]))
    assert [x["key"] for x in session.wakes(spent)] == ["name:rhythm"]
    # A bare turn id (rows before named wakes) still spends all of that turn's.
    assert session.wakes(rows_of(set_, collected("t2", woke=["t1"]))) == []
    # The beat sets the next rhythm wake in the same turn: it is kept.
    beat = collected("t2", named(after_s=86400, note="next brief"), woke=[session.spent_as(owed[0])])
    assert [w["note"] for w in session.wakes(rows_of(set_, beat)) if w.get("name")] == ["next brief"]


# A task's turn (docs/plans/205ea673-task-wake.md): on the Bald, 2026-12-17, a
# cuttlefish build turn polled a render quota in-turn for eight hours and
# held the Mac's update behind it, since a task could not sleep outside a turn.

QUOTA = "30m\nWaiting on the render quota."


def test_a_task_turn_that_ends_no_stage_sets_its_wake_and_one_beside_a_signal_does_not():
    found = signals.Signals(wake=QUOTA)
    verdict, extra, errors = session._stage_verdict(State.BUILD, found, None, "t", True)
    assert verdict == "idle" and extra["wake"] == asked(after_s=1800, note="Waiting on the render quota.")
    assert errors == []
    verdict, extra, errors = session._stage_verdict(State.PATCH, found, None, "t", False)
    assert verdict == "failed" and "wake" not in extra and "not set" in errors[0]
    for beside in ("question", "stop"):
        verdict, extra, errors = session._stage_verdict(
            State.BUILD, signals.Signals(wake=QUOTA, **{beside: "x"}), None, "t", True
        )
        assert "wake" not in extra and any("wake.md" in e and "not set" in e for e in errors), beside
    _, extra, errors = session._stage_verdict(State.BUILD, signals.Signals(wake="soon"), None, "t", True)
    assert "wake" not in extra and "not a delay" in errors[0]


def asleep_build(*after: tuple, read_upto: int | None = None) -> list[dict]:
    """A build task whose turn ended with a 30-minute wake at T0, then `after`;
    `read_upto` the row its prompt read, else its start."""
    from tests.test_machine import Ledger

    led = Ledger().plan().critique("sound")
    assert led.state is State.BUILD
    led.add("turn.started", {"turn_id": "b1", "state": "build",
                             **({"read_upto": read_upto} if read_upto is not None else {})})  # fmt: skip
    for kind, payload in after[:1] if read_upto is not None else ():
        led.add(kind, payload)  # written while the turn ran, after its last step
    led.add("turn.ended", {"turn_id": "b1", "outcome": "done", "result": {"session_id": "s"}})
    led.add("turn.collected", {"turn_id": "b1", "state": "build", "verdict": "idle",
                               "wake": asked(after_s=1800, note="quota"), "effects": [], "woke": []})  # fmt: skip
    for kind, payload in after[1:] if read_upto is not None else after:
        led.add(kind, payload)
    return [{**r, "at": T0} for r in led.rows]


def test_a_task_asleep_on_its_wake_has_no_step_until_it_is_due():
    rows = asleep_build()
    f = machine.fold(rows)
    assert not router.has_step(rows, f, None, T0 + timedelta(minutes=29))
    assert router.has_step(rows, f, None, T0 + timedelta(minutes=30))
    assert session.asleep(rows, T0 + timedelta(minutes=29)) and not session.asleep(
        rows, T0 + timedelta(minutes=30)
    )
    # A chat session's step is unchanged: a wake it is owed, not its absence.
    assert not router.has_step(rows, f, CHAT.chat, T0 + timedelta(minutes=29))
    assert router.has_step(rows, f, CHAT.chat, T0 + timedelta(minutes=30))


STEER = ("message.steered", {"text": "the quota is back", "provenance": {"by": "tom"}})


@pytest.mark.parametrize(
    "row",
    [
        STEER,
        ("feedback.given", {"text": "shorter", "provenance": {"by": "tom"}}),
        ("child.reported", {"child_id": "c", "text": "rendered"}),
    ],
)
def test_a_steer_feedback_or_a_childs_report_wakes_a_sleeping_task_at_once(row):
    rows = asleep_build(row)
    assert router.has_step(rows, machine.fold(rows), None, T0 + timedelta(minutes=1))


@pytest.mark.parametrize(
    "row",
    [
        ("effect.outcome", {"effect_id": "e9", "kind": "done", "result": {}}),
        ("message.heard", {"message_id": "5", "text": "lunch?", "sender_name": "Ann"}),
    ],
)
def test_an_effects_outcome_or_a_heard_message_leaves_it_asleep(row):
    rows = asleep_build(row)
    assert not router.has_step(rows, machine.fold(rows), None, T0 + timedelta(minutes=1))


def test_a_steer_written_as_the_turn_finished_and_never_taken_wakes_it_at_once():
    """The steer is before the wake was set, after the prompt the turn read."""
    from tests.test_machine import Ledger

    upto = len(Ledger().plan().critique("sound").rows) + 1  # the turn's own start row
    rows = asleep_build(STEER, read_upto=upto)
    f = machine.fold(rows)
    assert [p["text"] for p in f.steering] == ["the quota is back"]
    assert router.has_step(rows, f, None, T0 + timedelta(minutes=1))
    # Its next prompt carries it (`next_prompt` renders `f.steering`).
    assert "the quota is back" in session._steering(f.steering, {})


def test_a_task_turn_spends_every_pending_wake_due_or_not():
    rows = asleep_build(STEER)
    woke = [session.spent_as(w) for w in session.wakes(rows)]
    after = [*rows, {"id": len(rows) + 1, "type": "turn.collected", "at": T0 + timedelta(minutes=2),
             "payload": {"turn_id": "b2", "verdict": "idle", "wake": None, "effects": [], "woke": woke}}]  # fmt: skip
    assert session.wakes(after) == [] and not session.asleep(after, T0 + timedelta(minutes=3))


def test_a_task_woken_by_its_wake_is_told_why_without_the_chats_waits():
    (w,) = session.owed(asleep_build(), T0 + timedelta(minutes=30))
    text = session._wake_report([w], waits=False)
    assert text.startswith("# Your wake-up") and "30 minutes after" in text and "Your note: quota" in text
    assert session.WAITS not in text


async def built_to_sleep(dsn, ws, wake_text: str) -> str:
    """A scripted task in build whose next turn ends with `wake_text` as its wake.md."""
    task = await scripted.start(dsn, ws)
    scripted.steer(ws)
    gateway = await bridges.gateway(dsn)
    try:
        await scripted.route(gateway, task, dsn=dsn)
        await scripted.critique(dsn, task)
        scripted.steer(ws, build="wake", wake=wake_text, turns=1)
        out = await router.step(gateway, task, scripted.RUNNERS, dsn, scripted.performers)
    finally:
        await gateway.close()
    assert out["status"] == "idle", out
    return task


async def step(dsn, task) -> dict:
    gateway = await bridges.gateway(dsn)
    try:
        return await router.step(gateway, task, scripted.RUNNERS, dsn, scripted.performers)
    finally:
        await gateway.close()


def test_a_sleeping_build_task_starts_no_job_holds_no_update_and_wakes_with_its_note(dsn, tmp_path):
    """Through the kernel's own scheduling: asleep, `_ready` gives it no step,
    so `schedule` starts nothing and a held merge sees no job (`_holding`);
    once due, it is stepped, its prompt opens with the wake, and it spends it."""
    from core import serve

    ws, _ = scripted.workspace(tmp_path)

    async def go():
        task = await built_to_sleep(dsn, ws, "2s\nWaiting on the render quota.")
        k = serve.Kernel(None, {}, None, dsn)
        k.restart_due = object()  # a merge waiting on the running jobs
        k.active = lambda conn: asyncio.sleep(0, [task])
        async with await db.connect(dsn) as conn:
            asleep = await k._ready(conn, task)
            await k.schedule(conn)
            holding = k._holding()
            await asyncio.sleep(2.1)
            due = await k._ready(conn, task)
        woken = await step(dsn, task)
        return task, asleep, holding, k.jobs, due, woken, await bridges.rows(dsn, task)

    task, asleep, holding, jobs, due, woken, rows = asyncio.run(go())
    assert asleep is None and jobs == {} and not holding
    assert due is not None and due[2] == task  # a harness step, for `schedule` to rank
    assert woken["status"] == "moved"
    prompt = turns(ws)[-1]["prompt"]
    assert "# Your wake-up" in prompt and "Your note: Waiting on the render quota." in prompt
    last = [r["payload"] for r in rows if r["type"] == "turn.collected"][-1]
    assert last["woke"] and session.wakes(rows) == []


def test_a_steer_reaches_a_sleeping_task_at_once_and_its_turn_spends_the_wake(dsn, tmp_path):
    ws, _ = scripted.workspace(tmp_path)

    async def go():
        task = await built_to_sleep(dsn, ws, "30m\nWaiting on the render quota.")
        rows = await bridges.rows(dsn, task)
        before = router.has_step(rows, machine.fold(rows), None)
        async with await db.connect(dsn) as conn:
            await ledger.append(conn, task, "message.steered",
                                {"text": "the quota is back", "provenance": ledger.provenance("tom", "chat", False)})  # fmt: skip
        rows = await bridges.rows(dsn, task)
        after = router.has_step(rows, machine.fold(rows), None)
        woken = await step(dsn, task)
        return before, after, woken, await bridges.rows(dsn, task)

    before, after, woken, rows = asyncio.run(go())
    assert not before and after and woken["status"] == "moved"
    prompt = turns(ws)[-1]["prompt"]
    assert "the quota is back" in prompt and "# Your wake-up" not in prompt
    assert session.wakes(rows) == [] and not session.asleep(rows)


def test_core_run_stops_at_a_turn_that_set_a_wake(dsn, tmp_path):
    ws, _ = scripted.workspace(tmp_path)

    async def go():
        task = await built_to_sleep(dsn, ws, "2s\nWaiting on CI.")
        scripted.steer(ws, build="wake", wake="30m\nStill waiting on CI.", turns=1)
        await asyncio.sleep(2.1)
        gateway = await bridges.gateway(dsn)
        try:
            return await scripted.route(gateway, task, dsn=dsn)
        finally:
            await gateway.close()

    out = asyncio.run(go())
    assert out["status"] == "idle" and [t["stage"] for t in turns(ws)] == ["plan", "build", "build"]
    assert "Still waiting" not in turns(ws)[-1]["prompt"] and "Waiting on CI." in turns(ws)[-1]["prompt"]


def test_a_post_named_under_the_delay_or_sent_by_an_earlier_turn_is_watched_and_spent_as_written():
    """The #valor-dev session's long-page and history wakes and Tom's DM session's key-roll ones
    (2026-12-15 to 17) were written `18h` then `post: longpage.json` on the next line: read as a note,
    they watched no post, the next wake replaced them, and Tom's laptop list never showed them."""
    nudge = asked(None, 72000, "post: longpage-nudge.json\nWaiting on Tom: long pages, yes or no")
    rows = rows_of(
        collected("t1", effects=[{"file": "longpage-nudge.json", "effect_id": "e1"}]),
        sent("e1", {"message_id": "1797402893.502689", "thread_ts": "1796964003.921579"}),
        # A later turn sets the wake on the post the first one sent, beside a wake with no post.
        collected("t2", wake=[nudge, asked(None, 600, "check the build")]),
    )
    got = {w["key"]: w for w in session.wakes(rows)}
    w = got["1797402893.502689"]
    assert w["post"] == "longpage-nudge.json" and w["status"] == "sent"
    assert w["note"] == "Waiting on Tom: long pages, yes or no"
    assert w["ids"] == {"1797402893.502689", "1796964003.921579"}
    # A reply in its thread drops it, as any watched post.
    reply = {"id": 9, "type": "message.heard", "payload": {"reply_to": "1796964003.921579"}, "at": T0}
    assert "1797402893.502689" not in {w["key"] for w in session.wakes([*rows, reply])}
    # A turn that took it as its prompt named it then (`t2/`, no post) spends it.
    spent = rows + [{"id": 9, **dict(zip(("type", "payload", "at"), collected("t3", woke=["t2/"])))}]
    assert [w["key"] for w in session.wakes(spent)] == []
    # A wake written the right way, on the first line, is read as before.
    assert session._wake("18h post: x.json\nwaits on Tom")[0] == {"after_s": 64800, "post": "x.json",
                                                                  "note": "waits on Tom"}  # fmt: skip
    assert session._wake("18h\npost: x.json\nwaits on Tom")[0] == {"after_s": 64800, "post": "x.json",
                                                                   "note": "waits on Tom"}  # fmt: skip


def test_a_drop_closes_only_the_wake_it_names():
    """The nightly review's close of a settled wait (docs/plans/f5683c8d-nightly-review.md):
    `drop post: <id>` / `drop name: <word>` removes that pending wake and no other."""
    assert session._wake("drop post: 100.1") == ({"drop": True, "post": "100.1"}, None)
    assert session._wake("drop name: rhythm") == ({"drop": True, "name": "rhythm"}, None)
    assert session._wake("drop post:")[0] is None and session._wake("drop rhythm")[0] is None
    both, why = session._wake("drop post: 100.1\n---\n1h post: 100.3\nstill on Tom")
    assert why is None and both == [{"drop": True, "post": "100.1"},
                                    {"after_s": 3600, "post": "100.3", "note": "still on Tom"}]  # fmt: skip
    rows = [
        sent("e1", {"message_id": "100.1", "thread_ts": None}),
        collected("t1", [asked("100.1", note="a"), asked("100.2", note="b"), named(note="beat")]),
    ]
    assert len(session.wakes(rows_of(*rows))) == 3
    for drop, left in (
        ({"drop": True, "post": "100.1"}, {"100.2", "name:rhythm"}),
        ({"drop": True, "name": "rhythm"}, {"100.1", "100.2"}),
        ({"drop": True, "post": "100.9"}, {"100.1", "100.2", "name:rhythm"}),
    ):
        got = session.wakes(rows_of(*rows, collected("t2", drop)))
        assert {w["key"] for w in got} == left, drop
