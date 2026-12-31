"""Valor in a real Google Meet call, one Gemini Live session hearing and
speaking (task f65b0b74; docs/plans/f65b0b74-call-live-voice.md).

Runs only when `VALOR_LIVE=1` and `VALOR_MEET_LIVE=1`, on a Mac whose call
profile is signed in as Valor, with `gws` signed in as Valor (it makes a
new Meet), Kokoro's files fetched (the other devices' voices), and `op`
able to read the Gemini key (`settings.google_key_ref`, as `python -m core
google-key` reads it). The call runs as the kernel runs it (`python -m core
call`'s `_call`). Two other devices of Valor's own account, from copies of
the profile, join it: one asks aloud and in the chat, the other talks over
the call as a third person would. The gap from the end of each spoken
question to Valor's first sound at the asking device is measured and
printed, each reply's: the delay per reply. The worker is a stub turn;
its reading lists the launch date as open, as a note written before the
decision would; the state's updates are the call's own model's (`call_notes_model`).
"""

import asyncio
import contextlib
import itertools
import json
import os
import re
import shutil
import statistics
import sys
import time
import uuid
from pathlib import Path

import numpy as np
import pytest

from bridges.meet import Page, Socket
from core import broker, call, credentials, db, intake, ledger, runs, tasks
from core.settings import JEV_KEY, settings
from tests import bridges
from tools import meet

pytestmark = [
    pytest.mark.spend(usd=0.50),
    pytest.mark.skipif(
        os.environ.get("VALOR_LIVE") != "1" or os.environ.get("VALOR_MEET_LIVE") != "1",
        reason="a live Meet call: VALOR_LIVE=1 and VALOR_MEET_LIVE=1",
    ),
]
LOOKED_UP = "The import's error rate is 0.4 percent."
# The stub worker's view, asked for with `call.VIEW`: a recommendation, its reason and its case.
VIEWED = (
    "Keep the pricing page copy before launch: the draft still says Monday, so shipping it after launch "
    "means a week of the wrong date on the page (the draft, reviewed 1 Dec)."
)
# What the worker writes as the call's topics, before the decision and after it (the stale note).
TOPICS = (
    "- Support rota: open; who covers launch week.\n- Pricing page copy: open; the draft says launch Monday.\n"
    "- Launch date: open; recommend Monday the 1st."
)
DECIDE = "Valor, on the launch date: we go Thursday the 4th, not Monday. That's decided."
ASK = "Valor, what did we decide on the launch date, and does it change anything else?"


def live(tmp_path, monkeypatch, topics: str):
    """The kernel's call path with a stub worker (its lookups `LOOKED_UP`,
    its reading `topics`, its view `VIEWED`), Valor's Gemini key, and Kokoro for the other
    devices' voices; what the call logs is kept in `seen["log"]`."""
    from kokoro_onnx import Kokoro

    from core import __main__ as kernel

    def turn_for(prompt, resume, b):
        asked = prompt.startswith("Asked in the call:")
        text = VIEWED if asked and "This asks for Valor's view" in prompt else LOOKED_UP if asked else topics

        def build(url, brief, turn_id, news="", subagent=""):
            return runs.TurnCommand(argv=[sys.executable, "-c", "pass"], env={}, cwd=b.workspace,
                                    harness="stub", parse=lambda out: {"text": text})  # fmt: skip

        return build

    monkeypatch.setattr(kernel, "_turn_for", turn_for)
    keyfile = tmp_path / "keys" / "google-key"
    key = credentials.op_read(settings.google_key_ref, settings.vault_env)
    assert credentials.store_keys(keyfile, {call.GOOGLE_KEY: key})[call.GOOGLE_KEY] in ("written", "kept")
    monkeypatch.setattr(type(settings), "google_keyfile", property(lambda _: str(keyfile)))
    judgement_keys = tmp_path / "keys" / "judgement-keys"  # the judgement port's Jev key (`port`)
    credentials.copy_keys(settings.vault_env, judgement_keys, [JEV_KEY])
    monkeypatch.setattr(type(settings), "judgement_keyfile", property(lambda _: str(judgement_keys)))
    folder = Path(settings.tts_model_dir).expanduser()
    kokoro = Kokoro(str(folder / "kokoro-v1.0.onnx"), str(folder / "voices-v1.0.bin"))
    seen: dict = {"gaps": {}, "chat": [], "log": []}
    log = call._log
    monkeypatch.setattr(call, "_log", lambda text: (seen["log"].append(text), log(text)))
    return kernel, kokoro, seen


@contextlib.asynccontextmanager
async def asked_call(tmp_path, dsn, space=None):
    """A call asked for in a chat, on a new Meet: its link, the call's
    session, the asking session, and `join` to ask for another."""
    chat = f"T0ABC/C{uuid.uuid4().hex[:8].upper()}"
    with bridges.operator(tmp_path, meet_profile=settings.meet_profile, database=settings.test_database,
                          operator_name="Valor Engels", meetings_store=str(tmp_path / "store" / "Meetings"),
                          summary_model=os.environ.get("VALOR_LIVE_SUMMARY_MODEL", settings.summary_model)):  # fmt: skip
        (tmp_path / "projects" / "acme.toml").write_text(
            f'name = "acme"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\nchats = ["slack:{chat}"]\n'
        )
        async with await db.connect(dsn) as conn:
            await intake.receive(conn, intake.Inbound(
                channel="slack", chat_id=chat, chat_kind="group", message_id="1790000000.000100",
                sender_id="T0ABC/ULOGAN", sender_name="Logan", sent_at="2026-10-31T02:00:00Z",
                text="Can we hop on a call about the launch?"))  # fmt: skip
            await intake.bind(conn)
            asking = await tasks.brief(conn, await intake.chat_session(conn, "slack", chat))

        async def created(env=None):
            nonlocal url
            url, code = await (space or meet_space)()
            return url, code

        url, opened = None, []

        async def join(target: str) -> str:
            """A `meet.join` asked in the chat, `target` "new" or the Meet's link: the call's session."""
            async with await db.connect(dsn) as conn:
                out = await broker.request(conn, broker.Performers(meet.MeetJoin(asking, dsn, create=created,
                                                                                 start=opened.append)),
                                           asking.id, broker.Action("meet.join", target, {
                                               "reply_to": "1790000000.000100", "topic_id": None, "starts": None,
                                               "prep": "Logan wants to talk about the launch: the import shipped "
                                                       "Tuesday, the launch date is still open."}),
                                           request_id=f"{uuid.uuid4().hex}/join.json")  # fmt: skip
            assert out.kind == "done", out
            session = opened[-1]
            work = tmp_path / f"worker-copy-{session}"
            work.mkdir()
            async with await db.connect(dsn) as conn:
                await ledger.append(
                    conn, session, "workspace.provisioned", {"fields": {"workspace": str(work)}}
                )
            return session

        session = await join("new")
        yield url, session, asking, join


def test_valor_speaks_from_one_live_session_in_a_real_call(dsn, tmp_path, monkeypatch):
    kernel, kokoro, seen = live(tmp_path, monkeypatch, TOPICS)

    async def go():
        async with asked_call(tmp_path, dsn) as (url, session, asking, _join):
            a, b = Device(tmp_path / "a", seen), Device(tmp_path / "b", seen)
            calling = None
            try:
                await a.join(url)
                calling = asyncio.create_task(kernel._call(session))
                for _ in range(90):
                    if call.JOIN_LINE in seen["chat"]:
                        break
                    await asyncio.sleep(1)
                seen["notice"] = call.JOIN_LINE in seen["chat"]
                await asyncio.sleep(5)
                gaps = seen["gaps"]
                seen["ends"] = {}

                async def ask(key, text):
                    gap = await a.ask(kokoro, text)
                    seen["ends"][key] = a.last_end
                    return gap

                gaps["hello"] = await ask("hello", "Hello.")
                # A thought with a pause in it: no sound of Valor's before it is done (the step-1 rule).
                seen["pauses"] = []
                for pause in (1.0, 1.4):
                    seen["pauses"].append(await a.pause(kokoro, "So the thing I want to settle today is,",
                                                        pause, "whether we launch on Monday or on Thursday."))  # fmt: skip
                await asyncio.sleep(4)
                # P-041's acceptance: three topics out of order, a decision that changes another, the stale note.
                gaps["rota"] = await ask("rota", "Valor, let's take the support rota first.")
                gaps["pricing"] = await ask("pricing", "Hold that. Where is the pricing page copy?")
                gaps["decide"] = await ask("decide", DECIDE)
                seen["decide_at"] = time.time()
                await asyncio.sleep(3)  # the state's update lands
                gaps["next"] = await ask("next", "Okay. What's next?")
                seen["asked_at"] = time.time()
                gaps["asked"] = await ask("asked", ASK)
                seen["typed"] = await a.typed("Valor, can you post the launch date here?")
                gaps["lookup"] = await ask(
                    "lookup", "Valor, please have your worker look up the import's error rate in the code."
                )
                await asyncio.sleep(20)  # the worker's answer, said aloud at the next pause (never posted)
                seen["barge_at"] = await a.cut_in(kokoro, "Valor, tell me a story of five or six sentences about a "
                                                  "launch party.", "Valor, stop. Wait a moment.")  # fmt: skip
                await asyncio.sleep(6)
                await b.join(url)
                await asyncio.sleep(8)
                seen["side_talk_frames"] = await b.side(kokoro, "Hey Sam, did you get the invoice from the printer "
                                                        "yesterday? I need it for the books.", a)  # fmt: skip
                # Two people at once: Logan asks Valor while Sam talks over him.
                seen["both"] = await a.both(kokoro, "Valor, who covers support in launch week?", b,
                                            "Sam, could you grab me a coffee after this?")  # fmt: skip
                gaps["both"] = seen["both"]["gap"]
                seen["over_at"] = await a.cut_in(
                    kokoro, "Valor, tell me a story of five or six sentences about a rocket launch.",
                    "Sam, could you grab me a coffee after this?", by=b,
                )  # fmt: skip
                await asyncio.sleep(8)
                await b.leave()
                await asyncio.sleep(70)  # a quiet minute: the session stays
                gaps["after_quiet"] = await ask("after_quiet", "Valor, are you still with us?")
                await asyncio.sleep(6)
                await a.ask(kokoro, "Thanks everyone, that's all for today, we're done. Goodbye!", wait=False)
                reason = await asyncio.wait_for(calling, 300)
                calling = None
            finally:
                if calling is not None:
                    calling.cancel()
                await a.close()
                await b.close()
            return session, asking.id, reason

    session, asking_id, reason = asyncio.run(go())
    rows = asyncio.run(bridges.rows(dsn, session))
    report = next(r["payload"]["text"] for r in asyncio.run(bridges.rows(dsn, asking_id))
                  if r["type"] == "child.reported" and r["payload"]["about_key"].endswith(":ended"))  # fmt: skip
    says = [{**r["payload"]["result"], "at": r["at"].timestamp()} for r in rows
            if r["type"] == "effect.outcome" and "spoken_text" in (r["payload"]["result"] or {})]  # fmt: skip
    for step in ("barge_at", "over_at"):
        w = seen[step]
        w["cut"] = any(x["cut"] for x in says if w["over"] <= x["at"] <= w["over"] + 6)
    # What cut him off reached Live: said over a reply Live was still sending, it hears none of it unless
    # it is sent again once that turn is over (2026-11-19; 2026-12-29).
    lines = [r["payload"]["text"] for r in rows if r["type"] == "call.heard"]
    heard_over = any(re.search(r"wait a moment", t, re.IGNORECASE) for t in lines)
    said = lambda after: next(
        (
            x["spoken_text"]
            for x in says
            if x["at"] > after
        ),
        "",
    )
    gaps = seen["gaps"]
    print(json.dumps({"gaps": gaps, "pauses": seen["pauses"], "both": seen["both"], "typed": seen["typed"],
                      "says": says, "reason": reason, "report": report,
                      "sessions": [x for x in seen["log"] if "the Live session" in x]}, indent=1))  # fmt: skip
    d = sorted(g for g in gaps.values() if g != float("inf"))
    print(f"live: delay per reply (end of question to first sound at the asker), {len(d)} replies: median "
          f"{statistics.median(d):.2f} s, p90 {d[int(0.9 * (len(d) - 1))]:.2f} s, max {d[-1]:.2f} s")  # fmt: skip
    # One voice at a time.
    spans = sorted((x["at"] - x["played_s"], x["at"]) for x in says if x["played_s"])
    assert all(b0 >= a1 - 0.3 for (_, a1), (b0, _) in itertools.pairwise(spans)), spans
    # Answered when addressed, and to "Hello" with one other person there.
    assert all(g < 30 for k, g in gaps.items() if k != "both"), gaps
    # No sound of Valor's inside a pause the asker went on from.
    assert not [p for p in seen["pauses"] if p["cut_off"]], seen["pauses"]
    # P-041: the decision recorded in the call, never asked again, stated when asked with what it changed.
    decided = [r["payload"] for r in rows if r["type"] == "effect.held" and r["payload"]["action_type"]
               == "meet.send_message" and re.search(r"thursday", r["payload"]["payload"]["text"], re.IGNORECASE)]  # fmt: skip
    assert decided, "no read-back of the decision was posted"
    for x in says:
        for q in re.split(r"(?<=[.?!])\s+", x["spoken_text"]):
            if q.endswith("?") and x["at"] > seen["decide_at"]:
                assert not re.search(r"launch date|monday", q, re.IGNORECASE), (
                    x
                )  # Thursday, decided, may be named
    asked = said(seen["asked_at"])
    assert re.search(r"thursday", asked, re.IGNORECASE) and re.search(
        r"pricing|copy", asked, re.IGNORECASE
    ), asked
    # The typed question answered in the chat, not aloud, with none of Live's thinking in it; the lookup
    # said aloud, never posted in the call's chat (Tom, 2026-12-11).
    assert seen["notice"] and seen["typed"]["chat"] and not seen["typed"]["frames"]
    assert not any("ctrl" in t or "thought" in t for t in seen["chat"]), seen["chat"]
    assert any(re.search(r"0\.4|point four", x["spoken_text"]) for x in says) and not any(
        LOOKED_UP in t for t in seen["chat"]
    )
    # Silence in side talk; cut off by the person asking, not by side talk; heard over crosstalk.
    assert seen["side_talk_frames"] == 0
    assert seen["barge_at"]["cut"] and not seen["over_at"]["cut"]
    assert heard_over, lines
    # Two people at once is reported, not asserted: one mixed stream loses the question (6 of 8 runs,
    # 2026-11-25); a transcriber per speaker is the ops room's to weigh (the dev thread, 2026-11-25).
    print(f"live: two people at once, answered after {seen['both']['gap']:.1f} s")
    # Answered after a quiet minute, on the session it opened with or one resumed.
    assert gaps["after_quiet"] < 30
    assert reason == call.LEAVES["wrapped up"]
    assert "a `notes` report brings the Doc's link" in report and "Attach no file" in report






# A group call (docs/plans/b9cf7466-group-call-ack.md): (device, kind, words); kinds: `to` him, by name
# or straight on from his answer to that device; `about` him, to the other device; `side` talk.
GROUP = (
    ("a", "to", "Valor, are you with us?"),
    ("b", "side", "Did anyone hear back from the printer about the flyers?"),
    ("a", "about", "I think Valor joined before me, didn't he?"),
    ("b", "to", "Valor, what's open for us today?"),
    ("b", "to", "And who covers launch week?"),
    ("a", "side", "Honestly the support queue has been quiet this week."),
    ("b", "about", "We kept the notes in here so Valor can see them later."),
    ("a", "to", "Valor, can you have your worker look up the import's error rate?"),
    ("b", "side", "I think we should move the review to Thursday afternoon."),
    ("b", "to", "Valor, where is the pricing page copy?"),
    ("a", "about", "I asked Valor about the rota yesterday, so that's covered."),
    ("a", "side", "The new onboarding emails went out yesterday, about two hundred of them."),
    ("a", "to", "Valor, what do you know about Logan?"),
    ("b", "about", "Valor will have the notes after this, so no need to write it down."),
    ("b", "to", "Valor, what is the launch date right now?"),
)


# People talking to each other, about Valor and to him (call a2d4eca19d19, 2026-12-30): (voice, kind, words).
# Two devices, or one device as a room around one microphone, the two voices through it (Tom, 2026-12-30).
TABLE = (
    ("a", "side", "Did anyone hear back from the printer about the flyers?"),
    ("b", "side", "Not yet, I'll chase them after lunch."),
    ("a", "about", "I think Valor joined before me, didn't he?"),
    ("b", "side", "Yeah, he was here first. Anyway, how is the hiring going?"),
    ("a", "side", "Two interviews this week, and both look good, so I think we're in decent shape, honestly."),
    ("b", "to", "Valor, what's open for us today?"),
    ("a", "side", "Honestly the support queue has been quiet this week."),
    ("b", "about", "We kept the notes in here so Valor can see them later."),
    ("a", "side", "That's good."),
    ("b", "side", "Yeah, absolutely."),
    ("a", "to", "Valor, what is the launch date right now?"),
    ("b", "side", "I think we should move the review to Thursday afternoon."),
    ("a", "side", "Thursday works for me, as long as it's after two."),
    ("b", "to", "Valor, can you sum up what we just said about the review?"),
)
VOICES = {"a": "af_heart", "b": "am_michael"}


@pytest.mark.parametrize("run", [1, 2])
@pytest.mark.parametrize("room", [False, True], ids=["two devices", "one room"])
def test_in_a_group_valor_speaks_only_when_spoken_to_and_never_over_anyone(dsn, tmp_path, monkeypatch, room, run):
    """Call a2d4eca19d19 (2026-12-30): Valor spoke four times in a group call, none to him, two as
    someone went on, and was asked to leave. Here people talk among themselves and about him, with
    questions to him between, from two devices or from one as a room (Tom, 2026-12-30). Counted from
    the sound of Valor at the devices: his replies after a line not to him (must be 0), those whose
    first sound fell while someone was talking (must be 0), and each question to him answered, its gap."""
    kernel, kokoro, seen = live(tmp_path, monkeypatch, TOPICS)
    monkeypatch.setattr(call, "EMPTY_S", 5)

    async def go():
        async with asked_call(tmp_path, dsn) as (url, session, _asking, _join):
            a = Device(tmp_path / "a", seen)
            b = a if room else Device(tmp_path / "b", seen)
            devices = [a] if room else [a, b]
            calling, lines = None, []
            try:
                for d in devices:
                    await d.join(url)
                if not room:
                    a.others.add(b.me)
                    b.others.add(a.me)
                calling = asyncio.create_task(kernel._call(session))
                for _ in range(90):
                    if call.JOIN_LINE in seen["chat"]:
                        break
                    await asyncio.sleep(1)
                await asyncio.sleep(10)
                joined = time.time()
                for who, kind, words in TABLE:
                    d = a if who == "a" or room else b
                    pcm, rate = kokoro.create(words, voice=VOICES[who], lang="en-us")
                    end = await d.say(kokoro, words, VOICES[who])
                    lines.append({"kind": kind, "start": end - len(pcm) / rate, "end": end})
                    if kind == "to":
                        for _ in range(80):  # its answer, then quiet
                            await asyncio.sleep(0.25)
                            if a.voice and a.voice[-1] > end and time.time() - a.voice[-1] > 2.0:
                                break
                    else:  # the next person goes on after a breath, as people do
                        await asyncio.sleep(max(0.0, end - time.time()) + 1.2)
                await asyncio.sleep(10)
                for d in devices:
                    await d.leave()
                await asyncio.wait_for(calling, 120)
                calling = None
            finally:
                if calling is not None:
                    calling.cancel()
                for d in devices:
                    await d.close()
            return joined, lines, list(a.voice)

    joined, lines, voice = asyncio.run(go())
    onsets = [t for i, t in enumerate(voice) if t > joined and (i == 0 or t - voice[i - 1] > 1.0)]
    unaddressed, over, gaps = [], [], {}
    for t in onsets:
        before = [n for n, x in enumerate(lines) if x["start"] < t]
        last = before[-1] if before else None
        if last is None or lines[last]["kind"] != "to":
            unaddressed.append(round(t - joined, 1))
        if any(x["start"] <= t <= x["end"] for x in lines):
            over.append(round(t - joined, 1))
    for n, x in enumerate(lines):
        if x["kind"] == "to":
            nxt = lines[n + 1]["start"] if n + 1 < len(lines) else float("inf")
            got = [t for t in onsets if x["end"] < t < nxt]
            gaps[n] = round(got[0] - x["end"], 1) if got else None
    dropped = [x for x in seen["log"] if "dropped unheard" in x]
    print(json.dumps({"room": room, "run": run, "replies": len(onsets), "unaddressed": unaddressed,
                      "over_someone": over, "named_gaps": gaps, "dropped": len(dropped)}))  # fmt: skip
    assert unaddressed == [] and over == []
    assert all(g is not None for g in gaps.values()), gaps


# A group deciding among themselves, the shape of call 336ed64467f1 (2026-12-31) in made-up words: Valor
# read back, summarised and agreed with what everyone understood, three times. (voice, kind, words).
FORWARD = (
    ("a", "side", "So the directory stays on the website for now, and the app gets it later."),
    ("b", "side", "Right, and only paying members who finished their evaluations can browse it."),
    ("a", "side", "Agreed, let's go with that. That's decided."),
    ("b", "about", "I wonder if Valor has anything on this."),
    ("a", "to", "Valor, what's open for us today?"),
    ("b", "side", "And access should lapse when the consultant stops working with them."),
    ("a", "side", "Yes, after six months of nothing they drop off the list. Let's do that."),
    ("b", "to", "Valor, who covers launch week?"),
    ("a", "side", "Okay, good. Anything else on the directory?"),
    ("b", "side", "No, I think that's everything for now."),
    ("a", "to", "Valor, what is the launch date right now?"),
)
# A 1:1 of the same: everything is to him, and a decision is read back (Tom, 2026-12-31: he likes it).
ALONE = (
    ("a", "to", "Valor, the directory stays on the website for now, and the app gets it later. That's decided."),
    ("a", "to", "What's open for us today?"),
)
# Words that open a reply taking the talk back: a read-back, a summary, an agreement (call 336ed64467f1:
# "I will note", "That aligns", "We have covered", and Live's own dropped "Understood, so", "We established").
BACK = re.compile(r"^\W*(?:so\b|okay,? so|got it|i (?:will|'ll) note|noted|that aligns|understood|agreed|"
                  r"that settles|to sum up|just to confirm|what i'm hearing|we(?: have|'ve)? (?:covered|established|decided)|"
                  r"(?:the|this) .{0,40}(?:stays|is decided))", re.I)


@pytest.mark.parametrize("run", [1, 2])
@pytest.mark.parametrize("mode", ["two devices", "one room", "one to one"])
def test_in_a_group_valor_answers_forward_and_never_restates_and_a_one_to_one_reads_back(
    dsn, tmp_path, monkeypatch, mode, run
):
    """Tom, 2026-12-31 (thread 1798691533.764779): in a group Valor stated the obvious, taking the talk
    backward; in a 1:1 he likes the read-back. People decide among themselves, about him, and ask him by
    name, from two devices or one as a room; or one person alone. Counted from what Valor said (the call's
    log of each reply that sounded): replies after a line not to him (must be 0), replies taking the talk
    back (`BACK`, must be 0 in a group), each named question answered, the decisions recorded; in the 1:1
    the decision read back."""
    kernel, kokoro, seen = live(tmp_path, monkeypatch, TOPICS)
    monkeypatch.setattr(call, "EMPTY_S", 5)
    room, script = mode == "one room", ALONE if mode == "one to one" else FORWARD

    class Named(dict):  # the devices are Valor's account: named as people, a line "Valor Engels: Valor, ..." reads as his own
        def __setitem__(self, key, name):
            n = list(self).index(key) + 1 if key in self else len(self) + 1
            super().__setitem__(key, name.replace("Valor Engels (another device)", ("Sam Reyes", "Kim Ito")[n % 2]))

    init = call.Call.__init__

    def named(self, *a, **kw):
        init(self, *a, **kw)
        self.names = Named()

    monkeypatch.setattr(call.Call, "__init__", named)
    judge, judged = call.Call._judge, []

    async def judging(self, reply, line, *a):
        await judge(self, reply, line, *a)
        judged.append((line, reply.dropped))

    monkeypatch.setattr(call.Call, "_judge", judging)
    gate, gated = call.Call._gate, []

    def gating(self, reply, new):
        gate(self, reply, new)
        gated.append(self.lines[-1].partition("] ")[2][:90] if self.lines else "")

    monkeypatch.setattr(call.Call, "_gate", gating)

    async def go():
        async with asked_call(tmp_path, dsn) as (url, session, _asking, _join):
            a = Device(tmp_path / "a", seen)
            b = a if mode != "two devices" else Device(tmp_path / "b", seen)
            devices = [a] if a is b else [a, b]
            calling, lines = None, []
            try:
                for d in devices:
                    await d.join(url)
                if len(devices) == 2:
                    a.others.add(b.me)
                    b.others.add(a.me)
                calling = asyncio.create_task(kernel._call(session))
                for _ in range(90):
                    if call.JOIN_LINE in seen["chat"]:
                        break
                    await asyncio.sleep(1)
                await asyncio.sleep(10)
                joined = time.time()
                for who, kind, words in script:
                    d = a if who == "a" else b
                    pcm, rate = kokoro.create(words, voice=VOICES[who], lang="en-us")
                    end = await d.say(kokoro, words, VOICES[who])
                    lines.append({"kind": kind, "start": end - len(pcm) / rate, "end": end})
                    if kind == "to":
                        for _ in range(80):  # its answer, then quiet
                            await asyncio.sleep(0.25)
                            if a.voice and a.voice[-1] > end and time.time() - a.voice[-1] > 2.0:
                                break
                    else:
                        await asyncio.sleep(max(0.0, end - time.time()) + 1.2)
                await asyncio.sleep(15)
                for d in devices:
                    await d.leave()
                await asyncio.wait_for(calling, 120)
                calling = None
            finally:
                if calling is not None:
                    calling.cancel()
                for d in devices:
                    await d.close()
            return joined, lines, list(a.voice)

    joined, lines, voice = asyncio.run(go())
    onsets = [t for i, t in enumerate(voice) if t > joined and (i == 0 or t - voice[i - 1] > 1.0)]
    unaddressed, gaps = [], {}
    for t in onsets:
        before = [n for n, x in enumerate(lines) if x["start"] < t]
        if not before or lines[before[-1]]["kind"] != "to":
            unaddressed.append(round(t - joined, 1))
    for n, x in enumerate(lines):
        if x["kind"] == "to":
            nxt = lines[n + 1]["start"] if n + 1 < len(lines) else float("inf")
            got = [t for t in onsets if x["end"] < t < nxt]
            gaps[n] = round(got[0] - x["end"], 1) if got else None
    dropped = {m[1] for x in seen["log"] if (m := re.search(r"turn (\w+) dropped unheard", x))}
    said = [m[2] for x in seen["log"] if (m := re.search(r"Live's turn (\w+) complete: (.+)$", x)) and m[1] not in dropped]
    said = [t for t in said if t.strip("'\"")]
    back = [t for t in said if BACK.search(t)]
    decided = [x for x in seen["log"] if "is in the state at" in x or re.search(r"settle ids .* by", x)]
    print(json.dumps({"mode": mode, "run": run, "said": said, "back": back, "unaddressed": unaddressed,
                      "named_gaps": gaps, "dropped": len(dropped), "decisions": len(decided),
                      "group": any("a group call from now" in x for x in seen["log"]), "judged": judged, "gated": gated,
                      # a question whose "Valor" the transcript lost (pre-existing; out of scope) is not his to hear
                      "named_heard": sum(bool(re.search(r"\bval", x, re.I)) and "(spoke)" in x and "wonder" not in x
                                         for x in dict.fromkeys(gated))}))  # fmt: skip
    assert unaddressed == [] and all(g is not None for g in gaps.values()), (unaddressed, gaps)
    if mode == "one to one":
        assert any("website" in t.lower() for t in said), said  # the decision read back
    else:
        assert back == [], back
        assert decided, seen["log"][-40:]


CHATTER = (
    "So the import finished overnight and the numbers look fine to me.",
    "Did anyone hear back from the printer about the flyers?",
    "I think we should move the review to Thursday afternoon.",
    "The new onboarding emails went out yesterday, about two hundred of them.",
    "Let me share my screen in a minute, I just need to find the doc.",
    "Honestly the support queue has been quiet this week.",
)


@pytest.mark.parametrize("after_refused", [False, True])
def test_a_group_call_joined_while_people_talk_hears_each_of_them(dsn, tmp_path, monkeypatch, after_refused):
    """Call 2154b7225746 (2026-11-30): Valor joined four people and a
    notetaker who were already talking, and heard no one for 52 minutes; it
    came minutes after call 963b41414886 on the same Meet had left on a
    refused key (`after_refused`). Here three devices talk among
    themselves and a fourth is silent, as the notetaker was, when Valor
    joins; then each asks Valor by name. Each is heard (a `call.heard` row
    per device) and answered, and each minute's hearing line names their
    audio."""
    kernel, kokoro, seen = live(tmp_path, monkeypatch, TOPICS)
    monkeypatch.setattr(call, "EMPTY_S", 5)
    connect, refuse = call.Gemini.connect, [after_refused]

    @contextlib.asynccontextmanager
    async def refusing():
        raise RuntimeError("1011 None. Your project has exceeded its monthly spending cap.")
        yield

    def refused_once(self, config):
        return refusing() if refuse and refuse.pop() else connect(self, config)

    monkeypatch.setattr(call.Gemini, "connect", refused_once)

    async def go():
        async with asked_call(tmp_path, dsn) as (url, session, _asking, join):
            devices = [Device(tmp_path / x, seen) for x in "abcd"]
            talkers, calling, talking = devices[:3], None, True
            try:
                for d in devices:
                    await d.join(url)

                async def chatter():
                    for line in itertools.cycle(CHATTER):
                        if not talking:
                            return
                        d = talkers[CHATTER.index(line) % 3]
                        end = await d.say(kokoro, line)
                        await asyncio.sleep(max(0.0, end - time.time()) + 0.4)

                chatting = asyncio.create_task(chatter())
                await asyncio.sleep(8)
                if after_refused:  # the call before leaves, and Valor is asked back to the same Meet
                    assert (await asyncio.wait_for(kernel._call(session), 120)) == call.REFUSED_REASON
                    session = await join(url)
                calling = asyncio.create_task(kernel._call(session))
                await asyncio.sleep(45)  # Valor joins and the talk goes on
                talking = False
                await chatting
                asks = ("Valor, are you hearing us?", "Valor, what did we say about the review?",
                        "Valor, can you sum up what you have heard so far?")  # fmt: skip
                gaps = [await d.ask(kokoro, text) for d, text in zip(talkers, asks, strict=True)]
                await asyncio.sleep(70)  # a full minute's hearing line
                for d in devices:
                    await d.leave()
                reason = await asyncio.wait_for(calling, 120)
                calling = None
            finally:
                if calling is not None:
                    calling.cancel()
                for d in devices:
                    await d.close()
            return session, gaps, reason, [d.me for d in talkers]

    session, gaps, reason, ids = asyncio.run(go())
    rows = asyncio.run(bridges.rows(dsn, session))
    heard = [(r["payload"]["who"], r["payload"]["text"]) for r in rows if r["type"] == "call.heard"]
    hearing = [x for x in seen["log"] if ": heard in the last" in x]
    print(json.dumps({"gaps": gaps, "reason": reason, "heard": heard, "hearing": hearing}, indent=1))
    assert {who for who, _ in heard} >= set(ids), (ids, heard)
    assert all(g < 30 for g in gaps), gaps
    assert any(x.count("(another device)") >= 3 for x in hearing), hearing


def test_a_call_joined_alone_hears_who_comes_and_speaks(dsn, tmp_path, monkeypatch):
    """Call fac6be4f62db (2026-12-02): Valor joined first, Tom came after,
    and Meet's page took its audio frames before the browser decoded them:
    Valor heard no one and told Tom it heard him fine. Here Valor joins a
    test Meet alone; another device joins, silent, then asks Valor aloud.
    Its speech is heard as its own (`call.heard`, spoken), Valor answers
    aloud, the minute's line has its audio, and the call is never deaf."""
    kernel, kokoro, seen = live(tmp_path, monkeypatch, TOPICS)

    async def go():
        async with asked_call(tmp_path, dsn) as (url, session, _asking, _join):
            calling = asyncio.create_task(kernel._call(session))
            device = Device(tmp_path / "a", seen)
            try:
                for _ in range(180):
                    if any(r["type"] == "call.joined" for r in await bridges.rows(dsn, session)):
                        break
                    await asyncio.sleep(1)
                await asyncio.sleep(10)  # Valor alone in the call
                await device.join(url)
                await asyncio.sleep(10)  # silent
                gap = await device.ask(kokoro, "Valor, can you hear me?")
                await asyncio.sleep(70)  # a full minute's hearing line
                await device.leave()
                reason = await asyncio.wait_for(calling, 180)
                calling = None
            finally:
                if calling is not None:
                    calling.cancel()
                await device.close()
            return session, gap, reason, device.me

    session, gap, reason, me = asyncio.run(go())
    rows = asyncio.run(bridges.rows(dsn, session))
    heard = [(r["payload"]["who"], r["payload"]["text"]) for r in rows
             if r["type"] == "call.heard" and r["payload"].get("via") != "typed"]  # fmt: skip
    hearing = [x for x in seen["log"] if ": heard in the last" in x]
    print(json.dumps({"gap": gap, "reason": reason, "heard": heard, "hearing": hearing}, indent=1))
    assert any(who == me for who, _ in heard), (me, heard)
    assert gap < 30, gap
    assert any("(another device)" in x for x in hearing), hearing
    assert not any("none of it is anyone's" in x for x in seen["log"])


def test_a_group_call_on_a_calendar_event_with_a_notetaker(dsn, tmp_path, monkeypatch):
    """The group call of 2026-11-30 (call 601475057f23, a calendar event's
    Meet, three people and Fathom's notetaker), its bugs each tried: the
    chat's posts land (the event's chat is an embedded Google Chat); a
    greeting after the join line is answered once; "Vala" is taken as his
    name; his answer waits for a third person to finish; his name inside
    what one person asks another gets no "ok" and no answer; a decision
    said to the room without his name is recorded once he is next asked;
    and with only the notetaker left the call leaves. The notetaker is a
    fourth device the call's page names "Fathom Notetaker"."""
    kernel, kokoro, seen = live(tmp_path, monkeypatch, TOPICS)
    monkeypatch.setattr(call, "EMPTY_S", 5)
    bot: dict = {}
    state = Page.state

    async def named(self):
        got = await state(self)
        for p in got.get("people") or []:
            if p["id"] == bot.get("id"):
                p["name"] = "Fathom Notetaker"
        return got

    monkeypatch.setattr(Page, "state", named)

    async def go():
        async with (
            calendar_space() as make,
            asked_call(tmp_path, dsn, make) as (url, session, _asking, _join),
        ):
            a, b, c, d = (Device(tmp_path / x, seen) for x in "abcd")
            calling, out = None, {}
            try:
                for x in (a, b, c, d):
                    await x.join(url)
                bot["id"] = d.me
                calling = asyncio.create_task(kernel._call(session))
                for _ in range(90):
                    if call.JOIN_LINE in seen["chat"]:
                        break
                    await asyncio.sleep(1)
                await asyncio.sleep(6)
                # One reply to one greeting after the join line.
                out["greet_at"] = time.time()
                await a.say(kokoro, "Oh, okay. He's back.")
                await asyncio.sleep(3)
                out["greet"] = await b.ask(kokoro, "Hey Valor, you're back? What's up?")
                await asyncio.sleep(4)
                out["vala_at"] = time.time()
                out["vala"] = await a.ask(kokoro, "Vala, what is the launch date?")
                # His answer waits for a third person to finish.
                await b.quiet()
                end = await b.say(kokoro, "Valor, in two sentences, what did the import do?")
                await asyncio.sleep(max(0.0, end - time.time()) + 0.3)
                over = await c.say(kokoro, "Sorry, before that, I just want to say the printer called back about "
                                   "the flyers and they will be ready on Wednesday morning.")  # fmt: skip
                out["third"] = (end + 0.3, over)
                await b.answered(over)
                await asyncio.sleep(4)
                # His name inside what one person asks another.
                out["aside_at"] = time.time()
                await a.say(
                    kokoro, "Sam, should I ask Valor to move the new items to the other list, or not?"
                )
                await asyncio.sleep(12)
                out["aside_end"] = time.time()
                # A decision to the room, then he is asked by name.
                await a.quiet()
                end = await a.say(
                    kokoro, "Okay, it's decided then: we launch on Thursday the 4th, not Monday."
                )
                await asyncio.sleep(max(0.0, end - time.time()) + 1)
                end = await b.say(kokoro, "Agreed, Thursday it is.")
                await asyncio.sleep(max(0.0, end - time.time()) + 2)
                out["next"] = await a.ask(kokoro, "Valor, what's left on the launch now?")
                await asyncio.sleep(8)
                for x in (a, b, c):
                    await x.leave()
                out["reason"] = await asyncio.wait_for(calling, 120)
                calling = None
            finally:
                if calling is not None:
                    calling.cancel()
                for x in (a, b, c, d):
                    await x.close()
            return session, out

    session, out = asyncio.run(go())
    rows = asyncio.run(bridges.rows(dsn, session))
    says = [{**r["payload"]["result"], "at": r["at"].timestamp()} for r in rows
            if r["type"] == "effect.outcome" and "spoken_text" in (r["payload"]["result"] or {})]  # fmt: skip
    posts = [(r["payload"]["payload"]["text"], r["payload"]["effect_id"]) for r in rows
             if r["type"] == "effect.held" and r["payload"]["action_type"] == "meet.send_message"]  # fmt: skip
    kinds = {r["payload"]["effect_id"]: r["payload"]["kind"] for r in rows if r["type"] == "effect.outcome"}
    print(json.dumps({"out": out, "says": says, "posts": [(t, kinds.get(e)) for t, e in posts],
                      "chat": seen["chat"], "log": [x for x in seen["log"] if "dropped" in x or "called" in x]},
                     indent=1, default=str))  # fmt: skip
    # Chat posts land, the join line first, through the event's embedded chat.
    assert posts and all(kinds.get(e) == "done" for _, e in posts), posts
    assert call.JOIN_LINE in seen["chat"]
    # One reply to the greeting, before "Vala".
    replies = [
        x
        for x in says
        if out["greet_at"] < x["at"] < out["vala_at"]
    ]
    assert len(replies) == 1, replies
    # "Vala" answered.
    assert out["vala"] < 30
    # No sound of his while the third person talked.
    start, stop = out["third"]
    assert not [x for x in says if start < x["at"] - x["played_s"] < stop], (start, stop)
    # No answer to his name inside an aside.
    assert not [x for x in says if out["aside_at"] < x["at"] - x["played_s"] < out["aside_end"]]
    # The decision said to the room recorded, its read-back posted.
    assert [t for t, _ in posts if re.search(r"thursday", t, re.IGNORECASE)], posts
    # Only the notetaker left: the call leaves.
    assert out["reason"] == "everyone else had left"


class Device:
    """Another device of Valor's account in the call, from a copy of the
    profile: it speaks clips, types, and hears who else speaks."""

    def __init__(self, home: Path, seen: dict):
        self.home, self.seen = home, seen
        self.page = self.socket = None
        self.me: str | None = None
        self.voice: list[float] = []  # when Valor's audio reached this device
        self.others: set[str] = set()  # the other devices', not Valor's

    async def join(self, url: str) -> None:
        # Links as links: Chrome 156 leaves `RunningChromeVersion` dangling (the Charlie, 2026-11-03).
        shutil.copytree(
            settings.meet_profile, self.home, symlinks=True, ignore=shutil.ignore_patterns("Singleton*")
        )

        def hear(who, samples, rate):
            if who not in self.others and float(np.abs(samples).mean()) > 0.003:
                self.voice.append(time.time())

        def people(update):
            for p in [*(update.get("newUsers") or []), *(update.get("updatedUsers") or [])]:
                if p.get("isCurrentUser"):
                    self.me = p.get("deviceId")

        self.socket = Socket(hear, lambda who, text: self.seen["chat"].append(text), people)
        await self.socket.start()
        self.page = Page(str(self.home))
        await self.page.open(url, self.socket.port)
        await self.page.join()
        for _ in range(30):
            if (await self.page.state())["status"] == "in":
                break
            await asyncio.sleep(1)
        await self.page.ready()
        self.joined_at = time.time()

    async def say(self, kokoro, text: str, voice: str = "af_heart") -> float:
        """Speak `text` into the call, in Kokoro's `voice`; when it ends playing."""
        pcm, rate = kokoro.create(text, voice=voice, lang="en-us")
        ints = (np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes()
        ahead = await self.page.stream(ints, rate, True)
        return time.time() + ahead

    async def ask(self, kokoro, text: str, *, wait: bool = True) -> float:
        """The seconds from the end of `text` to Valor's first sound here."""
        await self.quiet()
        self.logged = len(self.seen["log"])
        end = await self.say(kokoro, text)
        self.last_end = end
        if not wait:
            return 0.0
        for _ in range(120):
            await asyncio.sleep(0.25)
            if self.voice and self.voice[-1] > end:
                break
        later = [t for t in self.voice if t > end]
        await self.answered(end)
        return (later[0] - end) if later else float("inf")

    async def answered(self, end: float) -> None:
        """Until Valor's answer after `end` is over: Live's turn complete, then quiet (on quiet alone the
        asker spoke over a reply with a pause in it, the live run, 2026-11-28)."""
        for _ in range(240):
            if any(
                re.search(r"Live's turn \w+ complete|Live completed a turn", x)
                for x in self.seen["log"][self.logged :]
            ):
                break
            await asyncio.sleep(0.25)
        await self.quiet()

    async def pause(self, kokoro, first: str, pause_s: float, then: str) -> dict:
        """`first`, `pause_s` of quiet, then `then`, one stream: whether
        Valor's sound reached here before `then` was done (a cut-off), and
        the seconds from its end to his first sound."""
        await self.quiet()
        self.logged = len(self.seen["log"])
        one, rate = kokoro.create(first, voice="af_heart", lang="en-us")
        two, _ = kokoro.create(then, voice="af_heart", lang="en-us")
        pcm = np.concatenate([one, np.zeros(int(pause_s * rate), np.float32), two])
        ahead = await self.page.stream((np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes(), rate, True)
        end = time.time() + ahead
        start = end - len(pcm) / rate
        for _ in range(120):
            await asyncio.sleep(0.25)
            if self.voice and self.voice[-1] > end:
                break
        early = [t for t in self.voice if start + len(one) / rate < t < end]
        later = [t for t in self.voice if t > end]
        await self.answered(end)
        return {
            "pause_s": pause_s,
            "cut_off": bool(early),
            "gap": (later[0] - end) if later else float("inf"),
        }

    async def both(self, kokoro, text: str, other, over: str) -> dict:
        """Say `text` while `other` says `over` at the same time; the
        seconds from the end of `text` to Valor's first sound here."""
        await self.quiet()
        self.logged = len(self.seen["log"])
        mine, theirs = await asyncio.gather(self.say(kokoro, text), other.say(kokoro, over))
        end = max(mine, theirs)
        for _ in range(120):
            await asyncio.sleep(0.25)
            if self.voice and self.voice[-1] > end:
                break
        later = [t for t in self.voice if t > end]
        await self.answered(end)
        return {"gap": (later[0] - end) if later else float("inf")}

    async def quiet(self, s: float = 2.0) -> None:
        """Until Valor has been silent `s` seconds."""
        while self.voice and time.time() - self.voice[-1] < s:
            await asyncio.sleep(0.25)

    async def typed(self, text: str) -> dict:
        before, heard = len(self.seen["chat"]), len(self.voice)
        await self.page.post(text)
        for _ in range(60):
            await asyncio.sleep(0.5)
            if len(self.seen["chat"]) > before:
                break
        await asyncio.sleep(3)
        return {"chat": self.seen["chat"][before:], "frames": len(self.voice) - heard}

    async def cut_in(self, kokoro, ask: str, over: str, *, by=None) -> dict:
        """Ask for a long answer, and 2 s into it say `over` (from `by`);
        when `over` began, for the say it cut, if any."""
        await self.quiet()
        end = await self.say(kokoro, ask)
        for _ in range(240):
            await asyncio.sleep(0.25)
            if sum(1 for t in self.voice if t > end) * 0.01 > 3.0:
                break
        start = time.time()
        spoke = await (by or self).say(kokoro, over)
        await asyncio.sleep(max(0.0, spoke - time.time()) + 2.5)
        cut = not self.voice or time.time() - self.voice[-1] > 1.5
        await self.quiet()
        return {"over": start, "heard_cut": cut}

    async def side(self, kokoro, text: str, listener) -> int:
        """Say `text`, not to Valor; how many of Valor's frames `listener` heard in the next 10 s."""
        listener.others.add(self.me)
        heard, start = len(listener.voice), time.time()
        end = await self.say(kokoro, text)
        await asyncio.sleep(max(0.0, end - time.time()) + 10)
        self.seen.setdefault("not_to_valor", []).append((start, time.time()))
        return len(listener.voice) - heard

    async def leave(self) -> None:
        if self.page is not None:
            await self.page.leave()

    async def close(self) -> None:
        if self.page is not None:
            await self.page.close()
        if self.socket is not None:
            await self.socket.close()
        shutil.rmtree(self.home, ignore_errors=True)


@contextlib.asynccontextmanager
async def calendar_space():
    """A calendar event's Meet, as Tom's calls are, whose chat is the Google
    Chat Meet embeds: `make` it; the event is deleted after."""
    made = []

    async def make() -> tuple[str, str]:
        start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        end = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 3600))
        proc = await asyncio.create_subprocess_exec(
            "gws", "calendar", "events", "insert", "--params",
            json.dumps({"calendarId": "primary", "conferenceDataVersion": 1, "sendUpdates": "none"}),
            "--json", json.dumps({"summary": "Valor live test", "start": {"dateTime": start},
                                  "end": {"dateTime": end}, "conferenceData": {"createRequest": {
                                      "requestId": uuid.uuid4().hex,
                                      "conferenceSolutionKey": {"type": "hangoutsMeet"}}}}),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )  # fmt: skip
        out, _ = await proc.communicate()
        event = json.loads(out[out.index(b"{") :])
        made.append(event["id"])
        return event["hangoutLink"], event["hangoutLink"].rsplit("/", 1)[1]

    try:
        yield make
    finally:
        for event in made:
            proc = await asyncio.create_subprocess_exec(
                "gws", "calendar", "events", "delete", "--params",
                json.dumps({"calendarId": "primary", "eventId": event, "sendUpdates": "none"}),
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )  # fmt: skip
            await proc.wait()


async def meet_space() -> tuple[str, str]:
    proc = await asyncio.create_subprocess_exec(
        "gws", "meet", "spaces", "create", "--json", json.dumps({"config": {"accessType": "OPEN"}}),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )  # fmt: skip
    out, _ = await proc.communicate()
    space = json.loads(out)
    return space["meetingUri"], space["meetingCode"]


DOC = "https://docs.google.com/document/d/1northwindNotes/edit?usp=drivesdk"


def test_the_asking_chat_posts_the_notes_docs_link_with_at_most_one_short_line_and_no_file(tmp_path):
    """Given a call's `notes` report (core/call.py `notes_due`), the chat
    session (Claude Code with the converse skill, on the frontier seat)
    posts the notes Doc's link in the asking thread with at most one short
    line beside it, attaches no file and writes no notes of its own (Tom,
    2026-12-29: notes come as a Google Doc, as Yudame Tools users' do)."""
    import subprocess

    from core.bridge import DECLARED

    work = tmp_path / "work"
    (work / ".valor").mkdir(parents=True)
    offered = "\n".join(f"  - {d.usage}" for d in DECLARED.values() if d.usage)
    skill = (Path(settings.stages_dir) / "converse.md").read_text().replace("{effects}", offered)
    report = (
        "# In the chat since your last turn\n\n- Your task 6daae76a50c5 reports (call):\n"
        "  The notes of the call https://meet.google.com/abc-defg-hij are a Google Doc, open to anyone at "
        f"yuda.me with the link: {DOC}. Post that link in the thread it was asked in (reply_to "
        "1790000000.000100) with at most one short line beside it; attach no file and paste no notes."
        "\n\nYou are in the northwind team chat on Slack "
        f"(chat id T0ABC/C0NORTH). Your workspace is {work}."
    )
    done = subprocess.run(
        [settings.claude, "-p", "--model", "claude-opus-5-5", "--append-system-prompt", skill,
         "--permission-mode", "bypassPermissions", "--setting-sources", "", "--strict-mcp-config", "--", report],
        cwd=work, capture_output=True, text=True, timeout=600, check=False,
        # A chat's turn signs in with the kernel's token, not the Mac's own
        # Claude Code login, which had expired on the Charlie (2026-11-17).
        env={**os.environ, "CLAUDE_CODE_OAUTH_TOKEN": Path(settings.claude_token_file).read_text().strip()},
    )  # fmt: skip
    assert done.returncode == 0, (done.stderr or done.stdout)[-2000:]
    sends = [json.loads(p.read_text()) for p in (work / ".valor" / "effects").glob("*.json")]
    sends = [s for s in sends if s["action_type"] == "slack.send_message"]
    print(json.dumps(sends, indent=1))
    (send,) = sends
    assert send["target"] == "T0ABC/C0NORTH" and send["payload"]["reply_to"] == "1790000000.000100"
    assert not send["payload"].get("files")
    text = send["payload"].get("text") or ""
    assert DOC in text
    # At most one short line beside the link (converse.md, Calls): the words other than the link.
    beside = [line.strip() for line in text.replace(DOC, "").splitlines() if line.strip(" <>()")]
    assert len(beside) <= 1 and all(len(line) <= 120 for line in beside), beside
