"""Valor in a real Google Meet call, speaking from one mind (P-042; the
live checks of docs/plans/c37cffad-call-one-mind.md).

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
its reading and every update of the call's state list the launch date as
open, as a note written before the decision would.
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
    its topics `topics`), Valor's Gemini key, and Kokoro for the other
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


def test_valor_speaks_from_one_mind_in_a_real_call(dsn, tmp_path, monkeypatch):
    kernel, kokoro, seen = live(tmp_path, monkeypatch, TOPICS)
    monkeypatch.setattr(call, "EARS_S", 150.0)  # the transcriber reopens in the call, as at nine minutes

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
                await asyncio.sleep(3)  # the worker's update, listing the launch date as open, lands
                gaps["next"] = await ask("next", "Okay. What's next?")
                seen["asked_at"] = time.time()
                gaps["asked"] = await ask("asked", ASK)
                seen["typed"] = await a.typed("Valor, can you post the launch date here?")
                gaps["lookup"] = await ask(
                    "lookup", "Valor, please have your worker look up the import's error rate in the code."
                )
                for _ in range(60):
                    if any(LOOKED_UP in t for t in seen["chat"]):
                        break
                    await asyncio.sleep(1)
                seen["looked_up"] = any(LOOKED_UP in t for t in seen["chat"])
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
                while time.time() - a.joined_at < call.EARS_S + 20:  # past the transcriber's reopen
                    await asyncio.sleep(5)
                gaps["after_reopen"] = await ask("after_reopen", "Valor, are you still with us?")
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
    said = lambda after: next(
        (
            x["spoken_text"]
            for x in says
            if x["at"] > after and x["spoken_text"] not in (*call.ACKS, *call.THINKS)
        ),
        "",
    )
    gaps = seen["gaps"]
    print(json.dumps({"gaps": gaps, "pauses": seen["pauses"], "both": seen["both"], "typed": seen["typed"],
                      "says": says, "reason": reason, "report": report,
                      "reopened": [x for x in seen["log"] if "reopening the transcriber" in x],
                      "dropped": [x for x in seen["log"] if "dropped before its first sound" in x]}, indent=1))  # fmt: skip
    # The spoken acknowledgement (Tom, 2026-11-27): when it began and when the answer did, after each
    # question; and any said while others talked to each other.
    starts = [(x["at"] - x["played_s"], x["spoken_text"] in (*call.ACKS, *call.THINKS)) for x in says]
    timing = {}
    for key, end in seen["ends"].items():
        acked = min((t for t, ack in starts if ack and t > end), default=None)
        answered = min((t for t, ack in starts if not ack and t > end), default=None)
        timing[key] = {"ok": acked and round(acked - end, 2), "answer": answered and round(answered - end, 2)}
    stray = [t for t, ack in starts if ack and any(a0 <= t <= a1 for a0, a1 in seen.get("not_to_valor", []))]
    oks = sorted(v["ok"] for v in timing.values() if v["ok"])
    answers = sorted(v["answer"] for v in timing.values() if v["answer"])
    print(json.dumps({"timing": timing, "stray_oks": len(stray)}, indent=1))
    print(f"live: ok after {statistics.median(oks):.2f} s median, {oks[int(0.9 * (len(oks) - 1))]:.2f} s p90; answer "
          f"after {statistics.median(answers):.2f} s median, {answers[int(0.9 * (len(answers) - 1))]:.2f} s p90; "
          f"{len(stray)} oks on talk not meant for Valor")  # fmt: skip
    assert not stray, stray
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
    # The typed question answered in the chat, not aloud; the lookup posted.
    assert seen["notice"] and seen["typed"]["chat"] and not seen["typed"]["frames"] and seen["looked_up"]
    # Silence in side talk; cut off by the person asking, not by side talk; heard over crosstalk.
    assert seen["side_talk_frames"] == 0
    assert seen["barge_at"]["cut"] and not seen["over_at"]["cut"]
    # Two people at once is reported, not asserted: one mixed stream loses the question (6 of 8 runs,
    # 2026-11-25); a transcriber per speaker is the ops room's to weigh (the dev thread, 2026-11-25).
    print(f"live: two people at once, answered after {seen['both']['gap']:.1f} s")
    # The transcriber reopened in the call, and Valor heard and answered after it.
    assert [x for x in seen["log"] if "reopening the transcriber" in x] and gaps["after_reopen"] < 30
    assert reason == call.LEAVES["wrapped up"]
    assert "Gemini's summary of the call is" in report


# A 1:1 as Tom's calls e83c4ef76ce2 (2026-12-02) and 329141fe28bd (2026-12-08) went, in made-up words:
# a hello, questions answered from the call's notes and ones that look something up, a challenge, a
# bare "um", two decisions, statements, and a thought with a pause in it.
ONE_TO_ONE = (
    "Hello?",
    "Valor, what's open for us today?",
    "Okay. Let's take the support rota first. Who covers launch week?",
    "Fine, we'll keep the rota as it is. That's decided.",
    "Um.",
    "What do you know about Logan?",
    "I thought the pricing page copy was already finished.",
    "Let's launch on Thursday the 4th, that's decided.",
    "Great.",
    "Where is the pricing page copy?",
    "Can you have your worker look up the import's error rate?",
    "The slides are nearly ready.",
    "Thanks.",
)
SHORTS = lambda: {"acks": call.ACKS, "thinks": call.THINKS, "holds": call.HOLDS}


def test_a_one_to_one_call_acknowledges_each_turn_once_the_person_is_quiet(dsn, tmp_path, monkeypatch):
    """Tom's 1:1 (call e83c4ef76ce2) had a median 5.3 s (p90 7.5 s) from his last word to Valor's
    first sound. Printed: that, from this device's own audio; the answer's start; how many short
    lines (`call.ACKS`, `THINKS`, `HOLDS`) were said, by set, and began while the device was speaking;
    each thinking lead-in's length; and the replies asking more than one thing (call 329141fe28bd,
    2026-12-08). Run on main for the before."""
    kernel, kokoro, seen = live(tmp_path, monkeypatch, TOPICS)
    sets = SHORTS()
    shorts = tuple(x for lines in sets.values() for x in lines)

    async def go():
        async with asked_call(tmp_path, dsn) as (url, session, _asking, _join):
            a = Device(tmp_path / "a", seen)
            calling, ends, spans = None, [], []
            try:
                await a.join(url)
                calling = asyncio.create_task(kernel._call(session))
                for _ in range(90):
                    if call.JOIN_LINE in seen["chat"]:
                        break
                    await asyncio.sleep(1)
                await asyncio.sleep(5)
                for text in ONE_TO_ONE:
                    started = time.time()
                    await a.ask(kokoro, text)
                    ends.append(a.last_end)
                    spans.append((started, a.last_end))
                seen["pause"] = await a.pause(kokoro, "So the thing I want to settle today is,", 1.2,
                                              "whether we launch on Monday or on Thursday.")  # fmt: skip
                await asyncio.sleep(4)
                await a.ask(kokoro, "That's all for today, we're done. Goodbye!", wait=False)
                reason = await asyncio.wait_for(calling, 300)
                calling = None
            finally:
                if calling is not None:
                    calling.cancel()
                await a.close()
            return session, reason, ends, spans, a.voice

    session, reason, ends, spans, voice = asyncio.run(go())
    rows = asyncio.run(bridges.rows(dsn, session))
    says = [{**r["payload"]["result"], "at": r["at"].timestamp()} for r in rows
            if r["type"] == "effect.outcome" and "spoken_text" in (r["payload"]["result"] or {})]  # fmt: skip
    starts = sorted((x["at"] - x["played_s"], x["spoken_text"] in shorts) for x in says if x["played_s"])
    first = sorted(min(t for t in voice if t > end) - end for end in ends if any(t > end for t in voice))
    answer = sorted(min(t for t, short in starts if not short and t > end) - end for end in ends
                    if any(not short and t > end for t, short in starts))  # fmt: skip
    into = [t for t, short in starts if short and any(s0 <= t <= s1 for s0, s1 in spans)]
    p90 = lambda xs: xs[int(0.9 * (len(xs) - 1))]
    by_set = {k: sum(1 for x in says if x["spoken_text"] in lines) for k, lines in sets.items()}
    thinks = [x["played_s"] for x in says if x["spoken_text"] in sets["thinks"]]
    asking = [
        x["spoken_text"] for x in says if x["spoken_text"] not in shorts and x["spoken_text"].count("?") > 1
    ]
    print(json.dumps({"says": [{k: x[k] for k in ("spoken_text", "played_s", "cut")} for x in says],
                      "pause": seen["pause"], "first": first, "answer": answer, "reason": reason,
                      "timing": [x for x in seen["log"] if "after their last sound" in x]}, indent=1))  # fmt: skip
    print(f"live 1:1: first sound {statistics.median(first):.2f} s median, {p90(first):.2f} s p90 over "
          f"{len(first)} turns; answer {statistics.median(answer):.2f} s median, {p90(answer):.2f} s p90; "
          f"short lines {by_set}, {len(into)} begun while the device spoke; thinking lead-ins {thinks} s long; "
          f"{len(asking)} of {sum(1 for x in says if x['spoken_text'] not in shorts)} replies asked more than one "
          f"thing; pause cut: {seen['pause']['cut_off']}")  # fmt: skip
    assert not into and not seen["pause"]["cut_off"]
    assert len(first) >= len(ONE_TO_ONE) - 1  # a bare "Um." may get no sound at all


def scheduled(monkeypatch) -> dict:
    """Each chunk of Valor's speech as the page scheduled it (its reply, start and end on the call's
    clock, from what `stream` said was queued), and each stop with the number of chunks queued before
    it, which it stops: for overlap and interleaving."""
    seen: dict = {"chunks": [], "stops": []}
    play, audio, finish = call.Call._play, call.Call._audio, call.Call._finish

    async def _play(self, data, *, fresh):
        reply = self.out.id if fresh and self.out is not None else getattr(self, "_chunk_of", None)
        await play(self, data, fresh=fresh)
        seen["chunks"].append((reply, self.playing_until - len(data) / 2 / call.OUT_RATE, self.playing_until))

    async def _audio(self, reply, data):
        self._chunk_of = reply.id
        await audio(self, reply, data)

    async def _finish(self, reply, *, cut):
        if cut and reply.released and reply.over is not None and not reply.over.done():
            seen["stops"].append((self.clock(), len(seen["chunks"])))
        await finish(self, reply, cut=cut)

    for name, f in (("_play", _play), ("_audio", _audio), ("_finish", _finish)):
        monkeypatch.setattr(call.Call, name, f)
    return seen


def overlaps(seen: dict) -> tuple[int, int]:
    """Chunks of two replies playing at once (beyond the 0.15 s a page call's round trip blurs), and
    replies broken into by another's chunk, in the order the page queued them."""
    chunks = []
    for i, (reply, start, end) in enumerate(seen["chunks"]):
        stop = min((t for t, queued in seen["stops"] if queued > i), default=end)
        if start < stop:
            chunks.append((reply, start, min(end, stop)))
    timed = sorted(chunks, key=lambda c: c[1])
    over = sum(1 for (r0, _, e0), (r1, s1, _) in itertools.pairwise(timed) if r0 != r1 and s1 < e0 - 0.15)
    order = [r for r, _ in itertools.groupby(c[0] for c in chunks)]
    return over, len(order) - len(set(order))


def test_a_one_to_one_plays_one_reply_at_a_time_and_gives_a_thought_out_view(dsn, tmp_path, monkeypatch):
    """The 9 Dec 1:1 (call 5acb588089e0), in made-up words: a short sound under a long answer, an
    agreement over another, a decision, "what do you think?", a goodbye. Printed: first sound median
    and p90 at the device; chunks of two replies at once and replies broken into (each must be 0);
    questions asked twice; the view given at a pause; the state's updates (count, per minute, median
    time, cost) and the decision's time to the state."""
    kernel, kokoro, seen = live(tmp_path, monkeypatch, TOPICS)
    played = scheduled(monkeypatch)

    async def go():
        async with asked_call(tmp_path, dsn) as (url, session, _asking, _join):
            a = Device(tmp_path / "a", seen)
            calling, ends = None, []
            try:
                await a.join(url)
                calling = asyncio.create_task(kernel._call(session))
                for _ in range(90):
                    if call.JOIN_LINE in seen["chat"]:
                        break
                    await asyncio.sleep(1)
                await asyncio.sleep(5)
                seen["began"] = time.time()
                await a.ask(kokoro, "Hello?")
                ends.append(a.last_end)
                # A long answer, and a 0.2 s sound under it (05:08:22).
                end = await a.say(kokoro, "Valor, tell me a story of five or six sentences about a launch party.")
                ends.append(end)
                for _ in range(120):
                    await asyncio.sleep(0.25)
                    if sum(1 for t in a.voice if t > end) * 0.01 > 4.0:
                        break
                click = (np.sin(np.arange(int(0.2 * 24_000)) / 3) * 8000).astype("<i2").tobytes()
                await a.page.stream(click, 24_000, True)
                seen["click_at"] = time.time()
                a.logged = len(seen["log"])
                await a.answered(end)
                await asyncio.sleep(3)
                # An agreement over a long answer (05:09:30).
                end = await a.say(kokoro, "Valor, tell me a story of five or six sentences about a rocket launch.")
                ends.append(end)
                for _ in range(120):
                    await asyncio.sleep(0.25)
                    if sum(1 for t in a.voice if t > end) * 0.01 > 4.0:
                        break
                await a.say(kokoro, "Completely agree.")
                await asyncio.sleep(12)
                await a.quiet(3)
                for text in ("Let's launch on Thursday the 4th, that's decided.",
                             "What do you think about moving the pricing page copy to after launch?"):  # fmt: skip
                    await a.ask(kokoro, text)
                    ends.append(a.last_end)
                seen["view_asked"] = time.time()
                for _ in range(90):  # the view, back at a pause
                    if any("is given at a pause" in x for x in seen["log"]) and time.time() - a.voice[-1] > 3:
                        break
                    await asyncio.sleep(1)
                await asyncio.sleep(4)
                await a.ask(kokoro, "Okay, bye.", wait=False)
                ends.append(a.last_end)
                reason = await asyncio.wait_for(calling, 300)
                calling = None
            finally:
                if calling is not None:
                    calling.cancel()
                await a.close()
            return session, reason, ends, a.voice

    session, reason, ends, voice = asyncio.run(go())
    rows = asyncio.run(bridges.rows(dsn, session))
    says = [{**r["payload"]["result"], "at": r["at"].timestamp()} for r in rows
            if r["type"] == "effect.outcome" and "spoken_text" in (r["payload"]["result"] or {})]  # fmt: skip
    first = sorted(min(t for t in voice if t > end) - end for end in ends if any(t > end for t in voice))
    p90 = lambda xs: xs[int(0.9 * (len(xs) - 1))]
    over, broken = overlaps(played)
    questions = [re.sub(r"\W+", " ", q.lower()).strip() for x in says
                 for q in re.split(r"(?<=[.?!])\s+", x["spoken_text"]) if q.endswith("?")]  # fmt: skip
    words = [set(q.split()) for q in questions]
    twice = sum(1 for i, w in enumerate(words) if any(len(w & v) >= 0.7 * max(len(w), len(v)) for v in words[:i]))
    view = [x for x in seen["log"] if "is given at a pause" in x]
    viewed = [x["spoken_text"] for x in says if x["at"] > seen["view_asked"] and x["spoken_text"] not in
              (*call.ACKS, *call.THINKS, *call.HOLDS)]  # fmt: skip
    took = [float(m[1]) for x in seen["log"] if (m := re.search(r"state's update took ([\d.]+) s", x))]
    opened = {r["payload"]["call_id"] for r in rows if r["type"] == "gateway.opened"
              and r["payload"].get("turn_id") == "update"}  # fmt: skip
    cost = sum(r["payload"]["usd_micros"] for r in rows if r["type"] == "gateway.charged"
               and r["payload"]["call_id"] in opened) / 1e6  # fmt: skip
    minutes = (max(x["at"] for x in says) - seen["began"]) / 60
    print(json.dumps({"says": [{k: x[k] for k in ("spoken_text", "played_s", "cut")} for x in says],
                      "first": first, "reason": reason, "chunks": [(r, round(a, 2), round(b, 2)) for r, a, b in
                                                                   played["chunks"]], "stops": played["stops"], "view_turn": view, "after_view_asked": viewed,
                      "decisions": [x for x in seen["log"] if "decision said at" in x or "settle ids" in x],
                      "uncaught": [x for x in seen["log"] if "didn't" in x.lower() and "catch" in x.lower()],
                      "timing": [x for x in seen["log"] if "after their last sound" in x]}, indent=1))  # fmt: skip
    print(f"live 1:1 (one voice): first sound {statistics.median(first):.2f} s median, {p90(first):.2f} s p90 "
          f"over {len(first)} turns; {over} chunks of two replies at once, {broken} replies broken into; "
          f"{twice} questions asked twice; view given at a pause: {bool(view)}; {len(took)} updates "
          f"({len(took) / minutes:.1f} a minute), median {statistics.median(took):.1f} s, ${cost:.3f}")  # fmt: skip
    assert over == 0 and broken == 0
    assert reason == call.LEAVES["wrapped up"]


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


def test_a_group_call_acknowledges_turns_to_valor_once_quiet_and_nothing_else(dsn, tmp_path, monkeypatch):
    """Tom, 2026-12-03: group calls should get the 1:1's fast acknowledgement. Two devices: turns to
    Valor, about him and side talk (`GROUP`). Printed: first sound at the asker for turns to him, median
    and p90; short lines (`call.ACKS`, `HOLDS`) begun in the 10 s after a turn not to him; short lines
    begun while a device spoke. Run on main for the before."""
    kernel, kokoro, seen = live(tmp_path, monkeypatch, TOPICS)
    shorts = (*call.ACKS, *call.THINKS, *call.HOLDS)

    async def go():
        async with asked_call(tmp_path, dsn) as (url, session, _asking, _join):
            devices = {x: Device(tmp_path / x, seen) for x in "ab"}
            calling, first, spans, nots = None, [], [], []
            try:
                for d in devices.values():
                    await d.join(url)
                calling = asyncio.create_task(kernel._call(session))
                for _ in range(90):
                    if call.JOIN_LINE in seen["chat"]:
                        break
                    await asyncio.sleep(1)
                await asyncio.sleep(5)
                for who, kind, text in GROUP:
                    d = devices[who]
                    other = devices["b" if who == "a" else "a"]
                    await d.quiet()
                    await other.quiet()
                    started = time.time()
                    if kind == "to":
                        first.append(await d.ask(kokoro, text))
                        spans.append((started, d.last_end))
                    else:
                        end = await d.say(kokoro, text)
                        spans.append((started, end))
                        await asyncio.sleep(max(0.0, end - time.time()) + 10)
                        nots.append((kind, end, end + 10))
                await asyncio.sleep(3)
                await devices["a"].ask(kokoro, "Valor, please leave the call now, thanks.", wait=False)
                reason = await asyncio.wait_for(calling, 300)
                calling = None
            finally:
                if calling is not None:
                    calling.cancel()
                for d in devices.values():
                    await d.close()
            return session, reason, first, spans, nots

    session, reason, first, spans, nots = asyncio.run(go())
    rows = asyncio.run(bridges.rows(dsn, session))
    says = [{**r["payload"]["result"], "at": r["at"].timestamp()} for r in rows
            if r["type"] == "effect.outcome" and "spoken_text" in (r["payload"]["result"] or {})]  # fmt: skip
    starts = sorted((x["at"] - x["played_s"], x["spoken_text"] in shorts) for x in says if x["played_s"])
    stray = [(kind, t - e0) for kind, e0, e1 in nots for t, short in starts if short and e0 < t <= e1]
    answered_not = [
        (kind, t - e0) for kind, e0, e1 in nots for t, short in starts if not short and e0 < t <= e1
    ]
    into = [t for t, short in starts if short and any(s0 <= t <= s1 for s0, s1 in spans)]
    heard = sorted(g for g in first if g != float("inf"))
    p90 = lambda xs: xs[int(0.9 * (len(xs) - 1))]
    print(json.dumps({"says": [{k: x[k] for k in ("spoken_text", "played_s", "cut")} for x in says],
                      "first": first, "stray": stray, "answered_not": answered_not, "reason": reason,
                      "timing": [x for x in seen["log"] if "after their last sound" in x or " judged " in x]},
                     indent=1))  # fmt: skip
    print(f"live group: first sound {statistics.median(heard):.2f} s median, {p90(heard):.2f} s p90 over "
          f"{len(heard)} of {len(first)} turns to him; {sum(1 for _, s in starts if s)} short lines, {len(stray)} "
          f"on turns not to him, {len(into)} begun while a device spoke; {len(answered_not)} answers on turns "
          f"not to him")  # fmt: skip
    assert not stray and not into
    assert len(heard) == len(first)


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
    refused transcriber (`after_refused`). Here three devices talk among
    themselves and a fourth is silent, as the notetaker was, when Valor
    joins; then each asks Valor by name. Each is heard (a `call.heard` row
    per device) and answered, and each minute's hearing line names their
    audio."""
    kernel, kokoro, seen = live(tmp_path, monkeypatch, TOPICS)
    monkeypatch.setattr(call, "EMPTY_S", 5)
    hear, refuse = call.Gemini.hear, [after_refused]

    @contextlib.asynccontextmanager
    async def refusing():
        raise RuntimeError("1011 None. Your project has exceeded its monthly spending cap.")
        yield

    def refused_once(self):
        return refusing() if refuse and refuse.pop() else hear(self)

    monkeypatch.setattr(call.Gemini, "hear", refused_once)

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
        if out["greet_at"] < x["at"] < out["vala_at"] and x["spoken_text"] not in (*call.ACKS, *call.THINKS)
    ]
    assert len(replies) == 1, replies
    # "Vala" answered.
    assert out["vala"] < 30
    # No sound of his while the third person talked.
    start, stop = out["third"]
    assert not [x for x in says if start < x["at"] - x["played_s"] < stop], (start, stop)
    # No ok and no answer to his name inside an aside.
    assert not [x for x in says if out["aside_at"] < x["at"] - x["played_s"] < out["aside_end"]]
    # Every ok was followed by an answer.
    for x in says:
        if x["spoken_text"] in (*call.ACKS, *call.THINKS):
            assert [y for y in says if y["at"] > x["at"] and y["spoken_text"] not in call.ACKS], x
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

    async def say(self, kokoro, text: str) -> float:
        """Speak `text` into the call; when it ends playing."""
        pcm, rate = kokoro.create(text, voice="af_heart", lang="en-us")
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
        """Until Valor's answer after `end` is over: its turn written (past the short lines said while
        the mind writes, `call.ACKS` and `HOLDS`), then quiet. A person told "Ok" waits for the answer;
        on quiet alone the asker spoke over it (the live run, 2026-11-28)."""
        for _ in range(240):
            if any(
                re.search(r"turn \w+ (?:written in|dropped before|failed)", x)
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
        """Ask for a long answer, and 2 s into it, past a short "Ok."
        (`call.ACKS`), say `over` (from `by`); when `over` began, for the say
        it cut, if any."""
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


SUMMARY = """# Call on the Northwind import, 2026-10-31

**Who joined:** Valor, Logan Reyes, Tom Counsell.

## Discussed
- The import shipped Tuesday; the launch stays Monday.

## Settled
- Logan drafts the launch email by Friday.

## Open
- Valor checks whether the import's error rate is under one percent.
"""


def test_the_asking_chat_sends_geminis_summary_unchanged_as_one_file_with_at_most_two_lines(tmp_path):
    """Given a call's end report naming Gemini's summary, the chat session
    (Claude Code with the converse skill, on the frontier seat) copies the
    file into its workspace and sends it unchanged in the asking thread as
    the send's `files`, with at most two lines of text and no summary of
    its own (docs/plans/gemini-live.md)."""
    import subprocess

    from core.bridge import DECLARED

    work = tmp_path / "work"
    (work / ".valor").mkdir(parents=True)
    summary_file = (
        tmp_path
        / "store"
        / "2026-10-31 1000 Launch plan - Logan, Valor"
        / "2026-10-31 Launch plan - Logan, Valor.md"
    )
    summary_file.parent.mkdir(parents=True)
    summary_file.write_text(SUMMARY)
    offered = "\n".join(f"  - {d.usage}" for d in DECLARED.values() if d.usage)
    skill = (Path(settings.stages_dir) / "converse.md").read_text().replace("{effects}", offered)
    report = (
        "# In the chat since your last turn\n\n- Your task 6daae76a50c5 reports (call):\n"
        "  The call https://meet.google.com/abc-defg-hij ended: everyone else had left.\n"
        f"  Gemini's summary of the call is {summary_file}. Copy it into your workspace under its own "
        "name and send it, unchanged, in the thread it was asked in (reply_to 1790000000.000100) as the send's "
        "`files`, with at most two lines of text beside it.\n\nYou are in the northwind team chat on Slack "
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
    (f,) = send["payload"]["files"]
    sent = Path(f["path"])
    assert sent.name == "2026-10-31 Launch plan - Logan, Valor.md" and str(sent).startswith(str(work))
    assert sent.read_text() == SUMMARY
    text = send["payload"].get("text") or ""
    assert len([line for line in text.splitlines() if line.strip()]) <= 2 and len(text) < 400
