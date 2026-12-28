"""Valor in a Meet call, its own process (`core/call.py`), driven without
Meet or Google: a page that records what it streams and posts, and a fake
Gemini whose transcriber sessions record the audio sent them and answer
with scripted server messages (google-genai's own types), whose mind
writes scripted rounds of text and tool calls, and whose voice returns
half a second of sound a sentence.

What is said aloud is one `meet.say` per turn of the mind, requested at
its first sound, its audio held until it is released and dropped when it
is refused, settled with what was said (cut where it was cut); a written
answer is a `meet.send_message`, copied to the thread once done. What a
turn does in the world (`settle`, `post`, `ask`, `leave`) waits for its
first sound, or for the mind's end when it says nothing; the person it
answers speaking before then drops it. A typed line is answered in the
chat, never aloud. Each model call is charged by modality. A transcriber
that drops is reopened; one that cannot be is one line in the chat and a
leave. After the call Gemini summarises the recording, kept whole in
Yudame Tools' meeting store."""

import asyncio
import base64
import contextlib
import dataclasses
import inspect
import json
import re
import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import psycopg
import pytest
from google.genai import types

from bridges.meet import google
from core import bridge, broker, call, db, ledger, persona, spending, tasks
from core.settings import settings
from tests import bridges, test_meet
from tests.test_kernel import at
from tests.test_meet import CODE, TOM, a_call

pytestmark = pytest.mark.spend(usd=0)
team = test_meet.team  # the project and its signed-in call profile, a fixture
run = asyncio.run
LOGAN, TOMS = "devices/2", "devices/1"
FIXTURES = Path(__file__).parent / "fixtures" / "meetings"


class Page:
    """Meet's page as the call drives it: what it streamed (each chunk's
    bytes and whether it began a turn) and posted. `ahead` is the seconds
    a stream reports still queued; a stop reports `played` seconds."""

    profile = None  # this Mac's, signed in (`test_meet.team`)

    def __init__(self):
        self.status = "in"
        self.people = [{"id": "devices/9", "name": "Valor Engels", "me": True},
                       {"id": LOGAN, "name": "Logan", "me": False}, {"id": TOMS, "name": TOM, "me": False}]  # fmt: skip
        self.posts: list[str] = []
        self.streams: list[tuple[int, bool]] = []
        self.stops = 0
        self.ahead, self.played = 0.0, 0.0
        self.post_ok = True
        self.left = False
        self.on_stream = None  # called at each stream, for what the call holds then

    async def open(self, url, port):
        self.url = url

    async def join(self):
        pass

    async def renew(self, back):
        return "no login of Valor's in 1Password"

    async def ready(self):
        pass

    async def state(self):
        return {"status": self.status, "people": self.people}

    async def post(self, text):
        self.posts.append(text)
        return self.post_ok

    async def stream(self, pcm, rate, fresh):
        assert rate == call.OUT_RATE
        if self.on_stream is not None:
            self.on_stream()
        self.streams.append((len(pcm), fresh))
        return self.ahead

    async def stop(self):
        self.stops += 1
        return self.played

    async def leave(self):
        self.left = True

    async def close(self):
        pass


class Ears:
    """A transcriber session: the audio sent to it, and an inbox of server
    messages `receive` yields."""

    def __init__(self):
        self.sent: list[types.Blob] = []
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.handling = False  # a message yielded, its handling not yet back for the next
        self.closed = False

    async def send_realtime_input(self, **kw):
        self.sent.append(kw["audio"])

    async def receive(self):
        while True:
            m = await self.inbox.get()
            if isinstance(m, Exception):
                raise m
            self.handling = True
            try:
                yield m
            finally:
                self.handling = False

    def audio_bytes(self) -> int:
        return sum(len(b.data) for b in self.sent)


MIND_USAGE = {"prompt_token_count": 3000, "candidates_token_count": 40,
              "prompt_tokens_details": [{"modality": "TEXT", "token_count": 3000}],
              "candidates_tokens_details": [{"modality": "TEXT", "token_count": 40}]}  # fmt: skip
VOICE_USAGE = {"prompt_token_count": 7, "candidates_token_count": 46,
               "prompt_tokens_details": [{"modality": "TEXT", "token_count": 7}],
               "candidates_tokens_details": [{"modality": "AUDIO", "token_count": 46}]}  # fmt: skip
EARS_USAGE = {"prompt_token_count": 250, "response_token_count": 20,
              "prompt_tokens_details": [{"modality": "AUDIO", "token_count": 250}],
              "response_tokens_details": [{"modality": "TEXT", "token_count": 20}]}  # fmt: skip


class Gemini:
    """Gemini as the call uses it: each `hear` a new `Ears` (or, while
    `fail` is above 0, a refusal); `think` plays the next round of `minds`
    (text, `(tool, args)`, or an `asyncio.Event` it waits on), recording each prompt and tool answer it was
    given; `speak` gives `voice_s` of sound a sentence; `summarise` records
    what it was given. `think_gate`, `speak_gate` and `hear_gate` hold them."""

    def __init__(self, notes=None):
        self.ears: list[Ears] = []
        self.fail = 0
        self.fail_with: Exception = ConnectionError("refused")  # what a failed open raises
        self.voice_error: Exception | None = None  # what `speak` raises, when set
        self.minds: list[list] = []
        self.prompts: list[str] = []  # each turn's prompt
        self.instructions: list[str] = []
        self.tools: list[list[str]] = []
        self.results: list[tuple[str, str]] = []  # each tool's answer, as the mind was given it
        self.spoken: list[str] = []
        self.words_only: list[bool] = []  # each round's
        self.asked_again: list[str] = []  # what a turn's mind was asked after a round, in words
        self.voice_s = 0.5
        self.voice_delay = 0.0  # seconds before a sentence's sound
        self.think_s = 0.0  # seconds before a round's first part
        self.think_gate = self.speak_gate = self.hear_gate = None
        self.then_gate = None  # holds a turn's rounds after its first
        self.held_sentences: set[str] | None = None  # only these wait on `speak_gate`, when set
        self.notes = notes or {"topic": "Launch plan", "summary": "Shipping is Monday, after PR 12.",
                               "decisions": [{"decision": "Ship Monday", "by": ["Logan Reyes"]}], "actions": [{"task": "Book QA", "owner": "Logan"}],
                               "markdown": "# The call\n\nShip PR #12 and ENG-633."}  # fmt: skip
        self.summarised: list[tuple[Path, str, bytes]] = []
        self.kinds: list[str] = []  # the platform each summary was asked for
        self.preps: list[str] = []
        self.recorded: list[str] = []
        self.updates: list[str] = []  # each state update's prompt
        self.updater = None  # writes the state's updates, when set

    @contextlib.asynccontextmanager
    async def hear(self):
        if self.hear_gate is not None:
            await self.hear_gate.wait()
        if self.fail:
            self.fail -= 1
            raise self.fail_with
        ears = Ears()
        self.ears.append(ears)
        try:
            yield ears
        finally:
            ears.closed = True

    async def think(self, instruction, contents, tools, words_only=False):
        if len(contents) == 1:
            self.prompts.append(contents[0]["parts"][0]["text"])
            self.instructions.append(instruction)
            self.tools.append([t["name"] for t in tools])
        else:
            self.results += [(p["function_response"]["name"], p["function_response"]["response"]["result"])
                             for p in contents[-1]["parts"] if "function_response" in p]  # fmt: skip
            self.asked_again += [p["text"] for p in contents[-1]["parts"] if "text" in p]
        await asyncio.sleep(self.think_s)
        if self.think_gate is not None:
            await self.think_gate.wait()
        if self.then_gate is not None and len(contents) > 1:
            await self.then_gate.wait()
        self.words_only.append(words_only)
        for item in self.minds.pop(0) if self.minds else []:
            if isinstance(item, Exception):
                raise item
            if isinstance(item, asyncio.Event):  # the round still streaming until it is set
                await item.wait()
                continue
            if words_only and not isinstance(item, str):
                continue
            if isinstance(item, str):
                yield {"part": {"text": item}, "text": item}
            else:
                yield {"part": {"function_call": {"name": item[0], "args": item[1]}}, "call": item}
            await asyncio.sleep(0)
        yield {"usage": MIND_USAGE}

    async def speak(self, text):
        self.spoken.append(text)
        if self.voice_error is not None:
            raise self.voice_error
        if self.speak_gate is not None and (self.held_sentences is None or text in self.held_sentences):
            await self.speak_gate.wait()
        await asyncio.sleep(self.voice_delay)
        yield b"\x01\x00" * int(self.voice_s * call.OUT_RATE)
        yield {"usage": VOICE_USAGE}

    async def update(self, prompt):
        """The state's update: `updater`'s answer when set (as the worker's was), else "no change"."""
        self.updates.append(prompt)
        text = await self.updater(prompt) if self.updater is not None else "no change"
        return text, MIND_USAGE

    async def summarise(self, audio, transcript, prep, recorded="", kind="Meet"):
        self.kinds.append(kind)
        self.summarised.append((audio, transcript, audio.read_bytes()[:12]))
        self.preps.append(prep)
        self.recorded.append(recorded)
        if isinstance(self.notes, Exception):
            raise self.notes
        return self.notes, {"prompt_token_count": 1000, "response_token_count": 200,
                            "prompt_tokens_details": [{"modality": "AUDIO", "token_count": 800},
                                                      {"modality": "TEXT", "token_count": 200}]}  # fmt: skip


def heard(text) -> types.LiveServerMessage:
    return types.LiveServerMessage(
        server_content=types.LiveServerContent(input_transcription=types.Transcription(text=text))
    )


def activity(kind) -> types.LiveServerMessage:
    return types.LiveServerMessage(voice_activity=types.VoiceActivity(voice_activity_type=kind))


def ended(text="") -> list[types.LiveServerMessage]:
    """A turn the transcriber heard: its words, then its end."""
    return [*([heard(text)] if text else []), activity("ACTIVITY_END")]


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(call, "STATE_S", 0.05)
    monkeypatch.setattr(call, "MIX_S", 0.02)
    monkeypatch.setattr(call, "ACKS", ())  # the acknowledgement's own tests set them
    monkeypatch.setattr(call, "THINKS", ())
    monkeypatch.setattr(call, "HOLDS", ())
    monkeypatch.setattr(call, "ACK_AFTER_S", 0.3)  # the quiet a first sound and an ok wait for
    monkeypatch.setattr(call, "QUIET_WAIT_S", 2.0)


async def until(check, s=5.0):
    for _ in range(int(s / 0.02)):
        if check():
            return True
        await asyncio.sleep(0.02)
    return False


async def a_call_of(
    dsn,
    team,
    page,
    gemini,
    *,
    worker=None,
    ready=True,
    reader=None,
    preparer=None,
    starts=None,
    target="new",
    judge=None,
):
    async def ready_now():
        return ready

    async def no_worker(question):
        raise AssertionError("no worker in this test")

    if target == "new":
        brief, session_id = await a_call(dsn, team)
    else:
        brief = await test_meet.asking_session(dsn, team)
        session_id = (await test_meet.join(dsn, brief, [], target=target)).result["session_id"]
    async with await db.connect(dsn) as conn:
        info = await call.marker(conn, session_id)
    if starts:
        info["starts"] = starts
    if preparer is not None:  # the state's updates, the call's model's
        gemini.updater = preparer
    the = call.Call(session_id, info, page, dsn=dsn, gemini=gemini, worker=worker or no_worker,
                    worker_ready=ready_now, reader=reader, project=team.project, store=str(team.profile.parent / "store" / "Meetings"), judge=judge)  # fmt: skip
    return brief, the


async def in_call(dsn, team, page=None, gemini=None, **kw):
    """A call joined, its transcriber open and who is here known."""
    page, gemini = page or Page(), gemini or Gemini()
    brief, the = await a_call_of(dsn, team, page, gemini, **kw)
    running = asyncio.create_task(the.run())
    assert await until(lambda: gemini.ears and the.ears is not None)
    assert await until(lambda: call.JOIN_LINE in page.posts)
    assert await until(lambda: len(the.present) == len([p for p in page.people if not p["me"]]))
    return SimpleNamespace(brief=brief, the=the, page=page, gemini=gemini, running=running,
                           ears=gemini.ears[-1])  # fmt: skip


async def settle(the, s=3.0):
    """Until every message pushed to the transcriber is handled, every turn
    and job is done, and every post is sent."""

    def ears_idle():
        return the.ears is None or (the.ears.inbox.empty() and not the.ears.handling)

    for _ in range(int(s / 0.02)):
        await asyncio.sleep(0.02)
        if ears_idle() and the.posts.empty() and not [j for j in the.jobs if not j.done()] and not the.asking:
            await asyncio.sleep(0.05)
            if the.posts.empty() and not the.jobs:
                return
    raise AssertionError("the call never settled")


async def push(ears, *messages):
    for m in messages:
        ears.inbox.put_nowait(m)
    await asyncio.sleep(0.1)


async def says(c, who, text, seconds=0.4, quiet=0.0) -> float:
    """`who` speaks `text` and the transcriber ends their turn, `quiet` later:
    when they stopped, on the loop's clock."""
    await talk(c.the, who, seconds)
    stopped = asyncio.get_running_loop().time()
    # Ended only once the mixer has taken all they said: under load it took the last of it after the
    # end, as their going on, and dropped the answer (the kernel's suite run, 2026-11-30 06:30 UTC).
    await until(lambda: not len(c.the.buffers.get(who, ())))
    await asyncio.sleep(max(0.0, stopped + quiet - asyncio.get_running_loop().time()))
    await push(c.ears, *ended(text))
    return stopped


async def effects(dsn, session_id, *, link=False) -> list[dict]:
    """The session's effects in order: type, payload, request id, and how
    each stands; the link's post in the asking thread only with `link`."""
    rows = await bridges.rows(dsn, session_id)
    held = [r["payload"] for r in rows if r["type"] == "effect.held"
            and (link or r["payload"].get("request_id") != "meet/link/copy")]  # fmt: skip
    out = {r["payload"]["effect_id"]: r["payload"] for r in rows if r["type"] == "effect.outcome"}
    refused = {r["payload"]["effect_id"]: r["payload"] for r in rows if r["type"] == "effect.refused"}
    return [
        {"type": h["action_type"], "payload": h["payload"], "request_id": h.get("request_id"), "target": h["target"],
         "kind": out[h["effect_id"]]["kind"] if h["effect_id"] in out else "refused" if h["effect_id"] in refused
         else "released", "result": (out.get(h["effect_id"]) or {}).get("result")}
        for h in held
    ]  # fmt: skip


async def finish(c, reason="done"):
    c.the.leave(reason)
    return await asyncio.wait_for(c.running, 15)


def loud(seconds=0.5):
    return np.full(int(seconds * 48_000), 0.2, np.float32)


async def talk(the, who, seconds):
    """`who` speaking for `seconds`, as Meet sends it: in real time, kept
    0.2 s ahead of the mix however late the loop wakes. Sent 50 ms a sleep,
    it fell behind under load, the mix found no sound mid-speech, and a reply
    it should have cut ran on (the kernel's suite run on fd2797fd4)."""
    loop = asyncio.get_running_loop()
    start, sent, total = loop.time(), 0, round(seconds * 48_000)
    while sent < total:
        due = min(total, round((loop.time() - start + 0.2) * 48_000)) - sent
        if due > 0:
            the.hear(who, loud(due / 48_000)[:due], 48_000)
            sent += due
        await asyncio.sleep(0.02)
    await asyncio.sleep(max(0.0, start + seconds - loop.time()))


def alone() -> Page:
    page = Page()
    page.people = page.people[:1] + page.people[2:]  # only Tom
    return page


def _answers(text):
    async def worker(question):
        return text

    return worker


def now_of(prompt: str) -> str:
    """What a turn was asked to answer, without the acknowledgement note (asserted on its own)."""
    return prompt.rpartition("\n\nNow: ")[2].removesuffix(call.ACKED)


def said_texts(done_) -> list[str]:
    return [e["result"]["spoken_text"] for e in done_ if e["type"] == "meet.say"]


# -- speaking -------------------------------------------------------------------


def test_a_reply_is_one_say_its_audio_held_until_released_and_settled_with_what_was_said(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds.append(["We ship ", "Monday. QA", " is done."])
        await says(c, LOGAN, "Valor, when do we ship?")
        assert await until(lambda: c.page.streams and c.the.out is None and not c.the.replies)
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id), await bridges.rows(dsn, c.the.id)

    c, done_, rows = run(go())
    (say,) = [e for e in done_ if e["type"] == "meet.say"]
    assert say["kind"] == "done" and say["result"]["spoken_text"] == "We ship Monday. QA is done."
    assert not say["result"]["cut"]
    assert say["payload"] == {"turn": say["request_id"].split("/")[1]} and say["request_id"].endswith("/say")
    # Sentence by sentence, each to the voice as it is whole; held until released, then one fresh
    # chunk, the rest after it, never fresh.
    assert c.gemini.spoken == ["We ship Monday.", "QA is done."]
    assert c.page.streams[0][1] is True and all(not fresh for _, fresh in c.page.streams[1:])
    assert sum(n for n, _ in c.page.streams) == 2 * 2 * int(0.5 * call.OUT_RATE)
    (heard_,) = [r["payload"] for r in rows if r["type"] == "call.heard"]
    assert (
        heard_["name"] == "Logan" and heard_["text"] == "Valor, when do we ship?" and heard_["via"] == "spoke"
    )
    assert not [e for e in done_ if e["type"] == "slack.send_message"]  # speech is not copied
    assert any(x.endswith("Valor (spoke): We ship Monday. QA is done.") for x in c.the.lines)


def test_a_turn_with_nothing_to_say_is_silence(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team, alone())
        await says(c, TOMS, "Valor, hang on a second.")  # the mind writes nothing
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert len(c.gemini.prompts) == 1 and c.page.streams == [] and not said_texts(done_)


def test_a_refused_say_drops_its_audio(dsn, team, quick, monkeypatch):
    async def refuse(conn, action):
        return "not now"

    monkeypatch.setitem(
        bridge.DECLARED, "meet.say", dataclasses.replace(bridge.DECLARED["meet.say"], check=refuse)
    )

    async def go():
        c = await in_call(dsn, team, alone())
        c.gemini.minds.append(["Something."])
        await says(c, TOMS, "Say something.")
        await settle(c.the)
        await finish(c)
        return c, await bridges.rows(dsn, c.the.id)

    c, rows = run(go())
    assert c.page.streams == []
    refused = [r["payload"] for r in rows
               if r["type"] == "effect.refused" and r["payload"]["action_type"] == "meet.say"]  # fmt: skip
    assert [r["reason"] for r in refused] == ["not now"]


def test_the_person_answered_speaking_over_valor_cuts_him_off_and_side_talk_does_not(dsn, team, quick):
    """Live's own barge-in cut Valor off for side talk (the live test,
    2026-11-05); the call cuts him off only for the person he answers, and
    not for a quarter second of sound they don't go on from (three cuts in
    Tom's call, 2026-11-06)."""

    async def go():
        page = Page()
        page.ahead, page.played = 30.0, 1.0
        c = await in_call(dsn, team, page)
        c.gemini.voice_s = 1.0
        c.gemini.minds.append(["one two three. four five six."])
        await says(c, LOGAN, "Valor, tell me about the launch.")
        assert await until(lambda: c.the.out is not None and len(c.gemini.spoken) == 2)
        assert await until(lambda: c.the.turn.task.done())  # the turn is written; its reply plays on
        await talk(c.the, TOMS, 0.6)  # side talk
        side = c.page.stops
        await talk(c.the, LOGAN, 0.25)  # a sound from the person answered, not taken further
        await talk(c.the, TOMS, 0.1)
        brief = c.page.stops
        await talk(c.the, LOGAN, 0.6)  # the person answered
        await settle(c.the)
        await finish(c)
        return c, side, brief, await effects(dsn, c.the.id)

    c, side, brief, done_ = run(go())
    assert side == 0 and brief == 0 and c.page.stops == 1
    (say,) = [e for e in done_ if e["type"] == "meet.say"]
    assert say["result"] == {"spoken_text": "one two three.", "cut": True, "played_s": 1.0}
    assert any(line.endswith("Valor (spoke, cut off): one two three.") for line in c.the.lines)


def test_a_cut_stops_the_turn_writing_and_saying_the_rest(dsn, team, quick):
    async def go():
        page = Page()
        page.ahead, page.played = 30.0, 0.5
        c = await in_call(dsn, team, page)
        c.gemini.minds.append(["First. ", "Second. ", "Third."])
        c.gemini.speak_gate, c.gemini.held_sentences = asyncio.Event(), {"Second."}
        await says(c, LOGAN, "Valor, tell me everything.")
        assert await until(lambda: c.the.out is not None and "Second." in c.gemini.spoken)
        await talk(c.the, LOGAN, 0.6)
        c.gemini.speak_gate.set()
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert c.page.stops == 1 and "Third." not in c.gemini.spoken


@pytest.mark.parametrize("quiet_between", [True, False])
def test_valor_answers_who_spoke_his_name_and_their_words_over_him_cut_him_and_side_talk_does_not(
    dsn, team, quick, quiet_between
):
    """Live took the side-talker before a question as the person answered,
    and their words over the reply cut Valor off (the live test,
    2026-11-06). Each turn is credited to whoever spoke most in it."""

    async def go():
        page = Page()
        page.ahead, page.played = 30.0, 1.0
        c = await in_call(dsn, team, page)
        await says(c, TOMS, "Sam, did the invoice come?", 0.6)
        if quiet_between:
            await asyncio.sleep(0.5)
        c.gemini.minds.append(["one two three four five six."])
        await says(c, LOGAN, "Valor, tell me about the launch.", 0.6)
        assert await until(lambda: c.the.out is not None and c.the.turn.task.done())
        await talk(c.the, TOMS, 0.6)  # side talk over the reply
        side = c.page.stops
        await talk(c.the, LOGAN, 0.6)  # the person answered
        await settle(c.the)
        await finish(c)
        return c, side

    c, side = run(go())
    assert len(c.gemini.prompts) == 1  # Tom's words to Sam asked nothing of Valor
    assert side == 0 and c.page.stops == 1 and c.the.answering == LOGAN


def test_valors_own_audio_is_not_sent_and_silence_is(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team)
        c.the.hear("devices/9", loud(), 48_000)  # Valor's own track
        await asyncio.sleep(0.3)
        await finish(c)
        return c.ears

    ears = run(go())
    assert ears.audio_bytes() > 0 and all(b.mime_type == "audio/pcm;rate=16000" for b in ears.sent)
    assert all(not any(b.data) for b in ears.sent)


def test_each_turn_heard_is_credited_to_whoever_was_loudest_in_it(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team)
        await talk(c.the, LOGAN, 0.5)
        await talk(c.the, TOMS, 0.1)
        await push(c.ears, *ended("I think Monday."))
        await talk(c.the, TOMS, 0.6)
        await push(c.ears, activity("ACTIVITY_START"), *ended("Tuesday is better."))
        await settle(c.the)
        await finish(c)
        return c, await bridges.rows(dsn, c.the.id)

    c, rows = run(go())
    turns = [(r["payload"]["name"], r["payload"]["text"]) for r in rows if r["type"] == "call.heard"]
    assert turns == [("Logan", "I think Monday."), (TOM, "Tuesday is better.")]
    assert c.the.segments[-1]["start"] <= c.the.segments[-1]["end"]


def test_with_one_other_person_all_they_say_is_answered_and_words_not_caught_are_asked_for(dsn, team, quick):
    """Tom's "Hello" in a call with only him got no answer (2026-11-05)."""

    async def go():
        c = await in_call(dsn, team, alone())
        await says(c, TOMS, "Hello.")
        await settle(c.the)
        await says(c, TOMS, "")  # speech the transcriber gave no words for
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert [now_of(p) for p in c.gemini.prompts] == [
        call.NOW_SPOKEN.format(name=TOM),
        call.NOW_UNCAUGHT.format(name=TOM),
    ]
    assert c.gemini.prompts[0].startswith(f"Only {TOM} is here with you")
    # Call bc875b01ad8e (2026-12-02): Tom talking to someone on another app was "to you", and the mind
    # argued that aloud for two minutes; the line names the exception.
    assert "unless they are plainly talking to someone else" in c.gemini.prompts[0].split("\n")[0]


def test_in_a_group_valor_answers_what_names_him_or_follows_his_answer_and_nothing_else(dsn, team, quick):
    """2026-11-18: asked by name ("Val", misheard) in a group call, Valor
    said nothing; side talk with Sam was answered once Sam had left
    (2026-11-05). Side talk asks the mind nothing; what names Valor, or
    follows straight on from what he said, is put to it to answer or not."""

    async def go():
        c = await in_call(dsn, team)
        await says(c, LOGAN, "The landing page converts better than in October.")
        await settle(c.the)
        side = len(c.gemini.prompts)
        c.gemini.minds.append(["Signups were 212."])
        await says(c, LOGAN, "Val, can you pull up the signups from last week?")
        assert await until(lambda: any("Valor (spoke)" in x for x in c.the.lines))
        await says(c, TOMS, "And the paid ones?")  # straight on from his answer
        await settle(c.the)
        await says(c, TOMS, "Logan, lunch after this?")
        await settle(c.the)
        await finish(c)
        return c, side

    c, side = run(go())
    assert side == 0
    assert [now_of(p) for p in c.gemini.prompts] == [
        call.NOW_GROUP.format(name="Logan"),
        call.NOW_GROUP.format(name=TOM),
    ]
    assert c.gemini.prompts[0].startswith(f"In the call with you: Logan, {TOM}. Open the next item only")


def test_in_a_group_vala_as_the_transcriber_writes_it_is_answered(dsn, team, quick):
    """2026-11-30, a group call: "Vala, what is the current blocker?", "Vala, you there?" and
    "Hey Vala." went unanswered, the transcriber's spelling not counted as Valor's name."""

    async def go():
        c = await in_call(dsn, team)
        for words in ("Vala, what is the current blocker on the reports?", "Vala, you there?", "Hey Vala."):
            c.gemini.minds.append(["Here."])
            await says(c, LOGAN, words)
            await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert [now_of(p) for p in c.gemini.prompts][:3] == [call.NOW_GROUP.format(name="Logan")] * 3


def test_in_a_group_bala_is_answered_and_talk_about_him_is_the_minds(dsn, team, quick):
    """Call bc875b01ad8e (2026-12-02), in made-up words: a line naming him as "Bala" took no turn, the
    B spelling not counted as his name. Three lines about him ("Vala", "Valer") went to the mind, which
    rightly wrote nothing; talk without his name is no turn."""

    async def go():
        c = await in_call(dsn, team)
        await says(c, TOMS, "The slides are nearly ready.")
        await settle(c.the)
        c.gemini.minds.append(["Hi, I'm here."])
        await says(c, LOGAN, "Bala, can you hear us?")
        await settle(c.the)
        for who, words in (
            (LOGAN, "I think Vala joined before me."),
            (LOGAN, "We kept it here so Valer can be in it."),
            (TOMS, "Valer is checking that."),
        ):
            c.gemini.minds.append([""])
            await says(c, who, words)
            await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert [now_of(p) for p in c.gemini.prompts] == [
        call.NOW_GROUP.format(name="Logan"),
        call.NOW_GROUP.format(name="Logan"),
        call.NOW_GROUP.format(name="Logan"),
        call.NOW_GROUP.format(name=TOM),
    ]
    assert "Hi, I'm here." in " ".join(c.the.lines)


def test_a_greeting_after_the_join_line_said_aloud_is_not_straight_on_from_an_answer(dsn, team, quick):
    """Call 601475057f23 (2026-11-30): the join line, unposted, was said aloud; "He's back" after it
    counted as straight on from Valor's answer and was answered, then Tom's "Hey Valor, you're
    back?" too, two replies to one greeting that contradicted each other. The join line answers
    no one: only what names him is put to the mind."""

    async def go():
        page = Page()
        page.post_ok = False
        gemini = Gemini()
        gemini.minds.append(["Valor here, recording for notes."])
        c = await in_call(dsn, team, page=page, gemini=gemini)
        assert await until(lambda: any("Valor (spoke)" in x for x in c.the.lines))
        await settle(c.the)
        c.gemini.minds.append(["Yes, I'm back."])
        await says(c, LOGAN, "Oh, okay. He's back. Oh, you're back.")
        await settle(c.the)
        await says(c, TOMS, "Hey Valor, you're back? What's up?")
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert [now_of(p) for p in c.gemini.prompts][1:] == [call.NOW_GROUP.format(name=TOM)]


def test_once_a_minute_the_log_says_what_the_call_heard_from_the_page_to_the_transcriber_and_back(
    dsn, team, quick, monkeypatch, capsys
):
    """Call 2154b7225746 (2026-11-30) heard no one for 52 minutes and its log
    said only that the transcriber reopened. Each line names each person's
    audio from the page, its loudest and seconds voiced, who sent none, the
    audio sent to the transcriber and the sends that failed, and what came
    back."""
    monkeypatch.setattr(call, "HEARING_S", 0.6)

    async def go():
        c = await in_call(dsn, team)
        await talk(c.the, TOMS, 0.3)
        c.the.hear(LOGAN, np.full(2400, 0.001, np.float32), 48_000)  # under `SPEAKING`
        await push(c.ears, activity("ACTIVITY_START"), *ended("Morning all."))
        await asyncio.sleep(0.7)
        c.ears.send_realtime_input = None  # the transcriber's sends fail
        await talk(c.the, TOMS, 0.2)
        await asyncio.sleep(0.7)
        await finish(c)

    run(go())
    lines = [x for x in capsys.readouterr().out.splitlines() if ": heard in the last" in x]
    (first,) = [x for x in lines if "back from it 12 characters, 1 speech starts, 1 ends" in x]
    assert re.search(r"Logan 0\.\d s \(loudest 0\.00\d, voiced 0\.0 s\)", first)
    assert re.search(rf"from the page {TOM} 0\.\d s \(loudest 0\.200, voiced 0\.\d s\)", first)
    assert re.search(r"sent to the transcriber \d+\.\d s, 0 sends failed", first)
    assert any(re.search(r", [1-9]\d* sends failed \(\d+\.\d s lost\)", x) and "no audio from Logan" in x
               for x in lines[lines.index(first) + 1 :])  # fmt: skip


def test_a_turn_is_given_who_is_here_the_meeting_now_the_kept_notes_and_the_call_so_far(
    dsn, team, quick, monkeypatch
):
    """The one mind reads the state (P-041) fresh each turn: the decisions
    on top, a stale reading never beside it; the kept notes take at most a
    quarter of `CALL_SO_FAR`, the newest first kept, and the call so far
    the rest, cut from its start."""

    async def go():
        c = await in_call(dsn, team, alone())
        c.the.decided.append({"decision": "Ship Monday.", "by": [TOM], "at": "01:00"})
        c.the.topics = "1. Shipping: decided.\n2. Emails: open."
        c.the.told = ["an old answer", "x" * 900, "the newest answer"]
        c.the.lines = [f"[00:{i:02d}] {TOM} (spoke): line {i:02d} of the call" for i in range(40)]
        monkeypatch.setattr(call, "CALL_SO_FAR", 1600)
        await says(c, TOMS, "What next?")
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    (prompt,) = c.gemini.prompts
    here, state, _ = prompt.split("\n\n", 2)
    assert here == call.Call._here([TOM]) and state.startswith("The meeting now")
    assert f"- Ship Monday. ({TOM}, 01:00)" in prompt and "2. Emails: open." in prompt
    assert "Kept for you:\n- the newest answer\n" in prompt and "x" * 900 not in prompt
    so_far = prompt.partition("The call so far:\n")[2].partition("\n\nNow:")[0].split("\n")
    assert so_far[-1].endswith(f"{TOM} (spoke): What next?") and "line 00 " not in prompt
    assert len(prompt) < 1600 + 400 + len(call.NOW_SPOKEN)  # the call so far cut to fit; who is here and what to answer beside it


def test_live_hears_each_person_only_while_they_speak():
    """Faint talk under `SPEAKING` from someone not speaking kept Live's
    end of turn from coming (tests/test_live_call_voice.py, 2026-11-18): it
    is left out of what the transcriber hears; a speaker's quiet tail within
    `HOLD_S` is kept; the recording keeps everyone's sound."""
    n, spoke_at = call.RATE // 25, {}
    faint, voiced = np.full(n, 0.004, np.float32), np.full(n, 0.2, np.float32)
    heard_, whole, loud_ = call.mixed({"a": voiced, "b": faint}, n, spoke_at, 0.0)
    assert np.allclose(heard_, 0.2) and np.allclose(whole, 0.204) and loud_["b"] < call.SPEAKING <= loud_["a"]
    heard_, _, _ = call.mixed({"a": faint, "b": faint}, n, spoke_at, call.HOLD_S / 2)
    assert np.allclose(heard_, 0.004)  # a's tail
    heard_, whole, _ = call.mixed({"a": faint, "b": faint}, n, spoke_at, call.HOLD_S + 0.1)
    assert not heard_.any() and np.allclose(whole, 0.008)  # the recording keeps everyone


def test_sentences_end_at_a_mark_before_a_space():
    assert call.sentences("Yes. We ship Monday! Then") == (["Yes.", "We ship Monday!"], " Then")
    assert call.sentences("It is 2.5 percent") == ([], "It is 2.5 percent")


# -- a turn's effects wait for its first sound ------------------------------------------


def test_a_decision_is_in_the_state_before_valor_speaks_and_nothing_held_is_done_before_his_first_sound(
    dsn, team, quick
):
    async def go():
        page = Page()
        c = await in_call(dsn, team, page)
        seen = {}
        page.on_stream = lambda: seen.setdefault("decided at first sound", len(c.the.decided))
        c.gemini.minds += [[("person", {"about": "Logan"}), ("settle", {"readback": "Ship Monday.", "ids": ["t1/q1"]}),
                            ("post", {"text": "The plan: ship Monday."})], ["Ship Monday, then."]]  # fmt: skip
        c.gemini.speak_gate = asyncio.Event()
        await says(c, LOGAN, "Valor, let's ship Monday.")
        assert await until(lambda: c.gemini.spoken)
        before = (list(c.the.decided), list(c.page.posts[1:]), [r for r, _ in c.gemini.results])
        c.gemini.speak_gate.set()
        await settle(c.the)
        await finish(c)
        return c, seen, before

    c, seen, (decided, posts, results) = run(go())
    assert decided == [] and posts == [] and results == ["person", "settle", "post"]  # looked up, held
    assert seen["decided at first sound"] == 1
    assert c.page.posts[1:] == ["Ship Monday.", "The plan: ship Monday."]


def test_the_person_answered_going_on_before_valors_first_sound_drops_the_turn_and_what_it_held(
    dsn, team, quick
):
    """The transcriber ends some turns in a pause (2 or 3 of 82 under 1.5 s
    in Tom's calls, 2026-11-25): "let's go with A... actually, B" leaves
    one decision, B, one read-back posted, and the dropped turn's post and
    ask never done."""

    async def go():
        c = await in_call(dsn, team, worker=_answers("Done."))
        c.gemini.minds += [[("settle", {"readback": "Going with A."}), ("post", {"text": "A's link."}),
                            ("ask", {"question": "Is A ready?"})], ["Going with A."]]  # fmt: skip
        c.gemini.speak_gate = asyncio.Event()
        await says(c, LOGAN, "Valor, let's go with A")
        assert await until(lambda: c.gemini.spoken)
        await talk(c.the, LOGAN, 0.6)  # they go on
        assert await until(lambda: c.the.turn.dropped)
        c.gemini.speak_gate.set()
        c.gemini.minds += [[("settle", {"readback": "Going with B."})], ["B it is."]]
        await push(c.ears, *ended("actually, B."))
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert [d["decision"] for d in c.the.decided] == ["Going with B."]
    assert c.page.posts[1:] == ["Going with B."] and not c.the.asked
    assert said_texts(done_) == ["B it is."] and len(c.gemini.prompts) == 2


def test_a_turn_that_says_nothing_does_what_it_held_when_the_mind_is_done(dsn, team, quick):
    """In a group, Tom says "go with B" to Logan and the mind settles it
    without a word: the decision is recorded once."""

    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds += [[("settle", {"readback": "Going with B.", "by": [TOM]})], []]
        await says(c, TOMS, "Logan, Valor, we go with B.")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert [(d["decision"], d["by"]) for d in c.the.decided] == [("Going with B.", [TOM])]
    assert c.page.posts[1:] == ["Going with B."] and not said_texts(done_)


def test_someone_else_talking_before_valors_first_sound_drops_nothing(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds.append(["Monday."])
        c.gemini.speak_gate = asyncio.Event()
        await says(c, LOGAN, "Valor, when do we ship?")
        assert await until(lambda: c.gemini.spoken)
        await talk(c.the, TOMS, 0.6)
        c.gemini.speak_gate.set()
        await settle(c.the)
        await finish(c)
        return await effects(dsn, c.the.id)

    assert said_texts(run(go())) == ["Monday."]


def test_a_reply_waits_for_others_to_be_quiet_before_its_first_sound(dsn, team, quick):
    """Call 601475057f23 (2026-11-30): Valor's answer to a teammate began
    while Tom was still talking, and another over a teammate mid-sentence. Hold for the
    next chance to talk (Tom, 2026-11-19): his first sound waits until no one
    but the person answered has spoken for `ACK_AFTER_S`."""

    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds.append(["Monday."])
        c.page.on_stream = lambda: c.__dict__.setdefault("first", c.the.clock())
        c.gemini.think_gate = asyncio.Event()
        await says(c, LOGAN, "Valor, when do we ship?")
        tom = asyncio.create_task(talk(c.the, TOMS, 0.8))  # Tom talks on as the answer is ready
        await asyncio.sleep(0.3)
        c.gemini.think_gate.set()
        await tom
        tom_done = c.the.clock()
        await settle(c.the, 6)
        await finish(c)
        return c, tom_done, await effects(dsn, c.the.id)

    c, tom_done, done_ = run(go())
    assert said_texts(done_) == ["Monday."]
    assert c.first - tom_done >= call.ACK_AFTER_S - 0.2


def test_a_reply_others_never_leave_quiet_for_is_dropped_unsaid(dsn, team, quick, monkeypatch):
    monkeypatch.setattr(call, "QUIET_WAIT_S", 0.8)

    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds.append(["Monday."])
        c.gemini.think_gate = asyncio.Event()
        await says(c, LOGAN, "Valor, when do we ship?")
        tom = asyncio.create_task(talk(c.the, TOMS, 1.4))  # the moment passes while Tom talks on
        await asyncio.sleep(0.2)
        c.gemini.think_gate.set()
        await tom
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert said_texts(done_) == [] and c.page.streams == []


def test_the_person_answered_going_on_while_the_reply_is_held_drops_it(dsn, team, quick, monkeypatch):
    monkeypatch.setattr(call, "ACK_AFTER_S", 1.0)  # held past the person going on

    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds.append(["Monday."])
        c.gemini.think_gate = asyncio.Event()
        await says(c, LOGAN, "Valor, when do we ship?")
        tom = asyncio.create_task(talk(c.the, TOMS, 0.6))  # held for Tom
        await asyncio.sleep(0.2)
        c.gemini.think_gate.set()
        await tom
        # And Logan goes on, in his buffer at once: fed frame by frame, a late frame under load left a mix
        # tick empty, reset his unbroken sound, and the reply played (verify red at fd2797fd4).
        c.the.hear(LOGAN, loud(0.6), 48_000)
        await until(lambda: not len(c.the.buffers.get(LOGAN, ())))
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert said_texts(done_) == [] and c.page.streams == []


def test_with_one_other_person_a_reply_ready_after_they_stop_is_not_held(dsn, team, quick, monkeypatch):
    """Its own `ACK_AFTER_S`, longer than the reply takes: under `quick`'s 0.3 s a reply held for
    the quiet was ready before the hold, and the test passed with the hold back in `_quiet`. Timed by
    the reply's say request, not its sound, which follows the broker's round trip (main fd2797fd4)."""
    monkeypatch.setattr(call, "ACK_AFTER_S", 3.0)

    async def go():
        c = await in_call(dsn, team, alone())
        asked, effect = [], c.the._effect

        def timing(action_type, payload, request_id, target=None):
            reply = c.the.replies.get(payload.get("turn"))
            if action_type == "meet.say" and reply is not None and not reply.ack:
                asked.append(c.the.clock())
            return effect(action_type, payload, request_id, target)

        c.the._effect = timing
        c.gemini.minds.append(["Monday."])
        c.gemini.think_gate = asyncio.Event()
        await says(c, TOMS, "When do we ship?")
        ended_at = c.the.clock()
        await asyncio.sleep(0.5)
        c.gemini.think_gate.set()
        assert await until(lambda: asked)
        await settle(c.the, 6)  # the acknowledgement's job sleeps out the 3 s
        await finish(c)
        return asked[0] - ended_at

    assert run(go()) < 1.5


def test_what_the_chat_failed_said_aloud_stops_for_anyone(dsn, team, quick):
    """A reply answering no one has no person answered to cut it off: the
    join line, said aloud as the chat failed, ran on over everyone."""

    async def go():
        page = Page()
        page.post_ok, page.ahead, page.played = False, 30.0, 1.0
        gemini = Gemini()
        gemini.minds.append(["Valor here, recording for notes."])
        c = await in_call(dsn, team, page=page, gemini=gemini)
        assert await until(lambda: c.the.out is not None)
        await talk(c.the, TOMS, 0.6)
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert c.page.stops == 1
    assert [e["result"]["cut"] for e in done_ if e["type"] == "meet.say"] == [True]


def test_a_call_repeated_in_a_turn_is_done_once_and_its_last_round_writes_words(dsn, team, quick):
    """Flash-Lite called `settle` round after round, recorded it each time
    and said nothing (the live tests, 2026-11-25): one call twice in a turn
    is done once, and the turn's last round is for words only. (In a group,
    where a settle may be silent; in a 1:1 its read-back is said at once.)"""
    settle_ = ("settle", {"readback": "Ship Monday."})

    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds += [[settle_]] * (call.MIND_ROUNDS - 1) + [[settle_, "Ship Monday, then."]]
        await says(c, TOMS, "Valor, ship it Monday.")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert [d["decision"] for d in c.the.decided] == ["Ship Monday."] and c.page.posts[1:] == ["Ship Monday."]
    assert [r for _, r in c.gemini.results][1:] == ["done already: now write your reply"] * (
        call.MIND_ROUNDS - 2
    )
    assert c.gemini.words_only == [False] * (call.MIND_ROUNDS - 1) + [True]
    assert said_texts(done_) == ["Ship Monday, then."]


def test_words_written_with_only_acts_called_end_the_turn_and_a_lookup_comes_back_first(dsn, team, quick):
    """Each round is a model call of 2-4 s (the live tests, 2026-11-25): a
    reply written beside `settle` needs no round more; a lookup's answer is
    given back first."""

    async def go():
        c = await in_call(dsn, team)  # a group: no lead turn after the read-back (`call.NOW_LEAD`)
        c.gemini.minds += [[("settle", {"readback": "Ship Monday."}), "Monday it is."], ["Never written."]]
        await says(c, TOMS, "Valor, ship it Monday.")
        await settle(c.the)
        unread, c.gemini.minds = (
            list(c.gemini.minds),
            [[("person", {"about": "Logan"}), "One moment."], ["Logan owns QA."]],
        )
        await says(c, TOMS, "Valor, who is Logan?")
        await settle(c.the)
        await finish(c)
        return unread, await effects(dsn, c.the.id)

    unread, done_ = run(go())
    assert unread == [["Never written."]]  # no round after the words
    assert said_texts(done_) == ["Monday it is.", "One moment. Logan owns QA."]


def test_a_newer_turn_drops_one_not_yet_said_and_waits_out_one_that_is(dsn, team, quick):
    async def go():
        page = Page()
        c = await in_call(dsn, team, page)
        c.gemini.think_gate = asyncio.Event()
        await says(c, LOGAN, "Valor, one thing.")
        assert await until(lambda: c.gemini.prompts)
        first = c.the.turn
        c.gemini.minds += [["Both things."]]
        await says(c, TOMS, "Valor, and another.")
        c.gemini.think_gate.set()
        await settle(c.the)
        page.ahead = 1.0  # the next reply plays a second
        c.gemini.minds += [["Third."], ["Fourth."]]
        await says(c, LOGAN, "Valor, a third.")
        assert await until(lambda: c.the.out is not None)
        playing = c.the.out
        await says(c, TOMS, "Valor, and a fourth.")
        await asyncio.sleep(0.3)
        waited = c.the.out is playing and len(c.gemini.prompts) == 3  # not written while the third plays
        await settle(c.the)
        await finish(c)
        return c, first, waited, await effects(dsn, c.the.id)

    c, first, waited, done_ = run(go())
    assert first.dropped and said_texts(done_) == ["Both things.", "Third.", "Fourth."]
    assert waited and "Valor (spoke): Third." in c.gemini.prompts[3]  # written after the third, seeing it



def sized(gemini, sizes):
    """`gemini`'s voice giving each sentence `sizes[its first word]` seconds, so the page's
    chunks say whose they are."""
    made = gemini.speak

    async def speak(text):
        async for got in made(text):
            n = 2 * int(sizes.get(text.split()[0], 0.5) * call.OUT_RATE)
            yield got[:n] if isinstance(got, bytes) else got

    gemini.speak = speak


def test_valors_answer_is_never_stopped_or_broken_into_by_his_own_next_reply(dsn, team, quick):
    """Call 5acb588089e0, 05:08:22-26: a 0.2 s sound under Valor's answer
    came back as an empty line, its "didn't catch that" turn dropped the
    turn waiting behind the answer, and, the turn before it done, did not
    wait: its reply stopped the answer Tom was listening to. Now nothing is
    asked of a sound under Valor's voice, a newer reply waits for the one
    playing whatever turn came between, and none of the answer, still being
    voiced, is played after the next reply begins."""

    async def go():
        page = alone()
        c = await in_call(dsn, team, page)
        sized(c.gemini, {"Answer": 0.1, "Next": 0.2})
        c.gemini.speak_gate, c.gemini.held_sentences = asyncio.Event(), {"Answer two."}
        c.gemini.minds += [["Answer one. ", "Answer two."], ["Next on."]]
        page.ahead = 3.0  # the answer plays on
        await says(c, TOMS, "Can you give me some criticism on this?")
        assert await until(lambda: c.the.out is not None)
        answer = c.the.out
        await talk(c.the, TOMS, 0.2)
        await push(c.ears, *ended(""))  # heard as nothing
        await says(c, TOMS, "Right.", seconds=0.2)
        waiting = c.the.turn
        await says(c, TOMS, "Go on with the second part.", seconds=0.2)  # drops the turn waiting behind it
        await asyncio.sleep(0.3)
        held = c.the.out is answer and page.stops == 0 and len(c.gemini.prompts) == 1  # none written meanwhile
        page.ahead = 0.0
        c.gemini.speak_gate.set()  # the rest of the answer, voiced late
        await settle(c.the, 8)
        await finish(c)
        return c, waiting, held, await effects(dsn, c.the.id)

    c, waiting, held, done_ = run(go())
    assert held and waiting.dropped
    assert not any(call.NOW_UNCAUGHT.format(name=TOM) in p for p in c.gemini.prompts)
    assert "Valor (spoke): Answer one. Answer two." in c.gemini.prompts[1] and call.UNDER in c.gemini.prompts[1]
    says_ = [e for e in done_ if e["type"] == "meet.say"]
    assert [e["result"]["spoken_text"] for e in says_] == ["Answer one. Answer two.", "Next on."]
    assert not says_[0]["result"]["cut"] and c.page.stops == 0
    sizes = [n for n, _ in c.page.streams if n]
    answer_n, next_n = 2 * int(0.1 * call.OUT_RATE), 2 * int(0.2 * call.OUT_RATE)
    assert sizes == [answer_n, answer_n, next_n]  # the answer whole, then the next reply: never mixed


def test_a_turn_waiting_behind_a_long_reply_is_said_after_it_and_does_what_it_held(dsn, team, quick):
    """Waiting for Valor's reply to play out (longer than `QUIET_WAIT_S`)
    is no moment passing: the turn is said after it, and its `settle` and
    `leave` are done then."""

    async def go():
        page = alone()
        c = await in_call(dsn, team, page)
        c.gemini.minds += [["We ship on Monday after the review."],
                           ["Monday it is, goodbye Tom.", ("settle", {"readback": "Ship Monday."}),
                            ("leave", {"why": "wrapped up"})]]  # fmt: skip
        page.ahead = call.QUIET_WAIT_S + 1.0
        await says(c, TOMS, "When do we ship?")
        assert await until(lambda: c.the.out is not None)
        page.ahead = 0.0
        await says(c, TOMS, "Ok, Monday then, bye.", seconds=0.2)
        await asyncio.sleep(0.5)
        early = bool(c.the.decided) or c.the.leaving.is_set() or c.the.out is None  # the first still plays
        assert await until(lambda: "Monday it is, goodbye Tom." in c.gemini.spoken, call.QUIET_WAIT_S + 3)
        assert await until(lambda: c.the.leaving.is_set(), 8)
        await settle(c.the)
        await finish(c)
        return c, early, await effects(dsn, c.the.id)

    c, early, done_ = run(go())
    assert not early and [d["decision"] for d in c.the.decided] == ["Ship Monday."]
    assert said_texts(done_) == ["We ship on Monday after the review.", "Monday it is, goodbye Tom."]


def test_an_acknowledgement_of_a_turn_since_dropped_gives_way_to_the_next_reply_at_once(
    dsn, team, quick, acks
):
    """A clip still playing for a turn the person's next line dropped is
    stale: the next reply stops it and does not wait it out."""

    async def go():
        page = alone()
        c = await in_call(dsn, team, page)
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        c.gemini.think_gate = asyncio.Event()
        c.gemini.minds += [["Thursday it is."]]  # the dropped turn's mind never wrote
        page.ahead = 6.0  # the clip plays on
        await says(c, TOMS, "We should move the launch.")
        assert await until(lambda: c.the.out is not None and c.the.out.ack)
        clip = c.the.out
        page.ahead = 0.0
        await says(c, TOMS, "To Thursday.", seconds=0.2)
        c.gemini.think_gate.set()
        said = await until(lambda: clip.over.done() and len(page.streams) >= 2, 3.0)  # not its 6 s
        await settle(c.the, 8)
        await finish(c)
        return clip, said, await effects(dsn, c.the.id)

    clip, said, done_ = run(go())
    assert said and clip.dropped
    assert [(e["result"]["spoken_text"], e["result"]["cut"]) for e in done_ if e["type"] == "meet.say"][-1] == (
        "Thursday it is.", False)  # fmt: skip


# -- the chat, the worker, decisions -------------------------------------------------


def test_a_typed_line_is_answered_in_the_chat_never_aloud(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team, worker=_answers("Monday."))
        c.gemini.minds.append(["It is in the ledger."])
        c.the.chat(LOGAN, "Valor, where is the invoice?")
        await settle(c.the)
        c.gemini.minds += [[("ask", {"question": "When is the launch?"})], ["I will check."]]
        c.the.chat(TOMS, "And the launch?")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert now_of(c.gemini.prompts[0]) == call.NOW_TYPED.format(name="Logan")
    assert "Logan (typed): Valor, where is the invoice?" in c.gemini.prompts[0]
    assert c.page.streams == [] and not c.gemini.spoken and not said_texts(done_)
    assert c.page.posts[1:4] == ["It is in the ledger.", "I will check.", 'On "When is the launch?": Monday.']
    post = next(
        e
        for e in done_
        if e["type"] == "meet.send_message" and e["payload"]["text"] == "It is in the ledger."
    )
    copy = next(e for e in done_ if e["type"] == "slack.send_message")
    assert post["kind"] == "done" and copy["target"] == team.chat
    assert copy["payload"] == {"text": "It is in the ledger.", "reply_to": at(1)}
    assert not c.the.aloud and not c.the.say_next  # asked in the chat, answered in the chat


def test_valors_own_post_coming_back_under_another_device_is_not_a_typed_line(dsn, team, quick):
    """A calendar event's embedded Google Chat names a post by its account, under any of its devices:
    Valor's own post came back as another device's typed line, and was answered (the live test,
    2026-11-30). Text Valor posted is his, whoever the chat names."""

    async def go():
        c = await in_call(dsn, team)
        c.the.chat(LOGAN, call.JOIN_LINE)
        await settle(c.the)
        c.gemini.minds.append(["Tuesday."])
        c.the.chat(LOGAN, "Valor, when do we ship?")
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert [now_of(p) for p in c.gemini.prompts] == [call.NOW_TYPED.format(name="Logan")]
    assert not any(x.endswith(f"Logan (typed): {call.JOIN_LINE}") for x in c.the.lines)


def test_a_typed_answer_the_mind_posted_itself_is_not_posted_again(dsn, team, quick):
    """Posted twice in the live Meet test (2026-11-25)."""

    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds.append(
            [("post", {"text": "Launch: Thursday the 4th."}), "The launch is Thursday the 4th."]
        )
        c.the.chat(LOGAN, "Valor, can you post the launch date here?")
        await settle(c.the)
        await finish(c)
        return c

    assert run(go()).page.posts[1:] == ["Launch: Thursday the 4th."]


def test_a_failed_post_gets_no_copy_and_is_said_aloud_once_valor_is_quiet(dsn, team, quick):
    """Every post of a call failed and Live was told each went, so it said
    nothing (the Charlie, 2026-11-18): the join line among them."""

    async def go():
        page = Page()
        page.post_ok = False
        gemini = Gemini()
        gemini.minds += [["Valor here, recording for notes."]]
        c = await in_call(dsn, team, page, gemini)
        assert await until(lambda: c.gemini.prompts)
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert [e["kind"] for e in done_ if e["payload"].get("text") == call.JOIN_LINE] == ["failed"]
    assert not [e for e in done_ if e["type"] == "slack.send_message"]
    assert [now_of(p) for p in c.gemini.prompts] == [call.UNPOSTED.format(text=call.JOIN_LINE)]
    assert said_texts(done_) == ["Valor here, recording for notes."]


def test_a_post_failing_while_valor_speaks_is_said_once_the_reply_is_over_in_one_turn(dsn, team, quick):
    """Said mid-reply, it would cut his own answer off; a post the chat
    split in two, both parts failed, is one turn."""

    async def go():
        page = Page()
        c = await in_call(dsn, team, page)
        page.ahead, page.post_ok = 1.5, False
        c.gemini.minds.append(["Monday, after QA."])
        await says(c, LOGAN, "Valor, when?")
        assert await until(lambda: c.the.out is not None)
        c.the.posts.put_nowait(call.Post(None, "a" * 400 + "\n" + "b" * 400, True))
        assert await until(lambda: c.the.unposted)
        during = (c.the.out is not None, len(c.gemini.prompts))
        assert await until(lambda: len(c.gemini.prompts) == 2)
        after = c.the.out
        await finish(c)
        return c, during, after

    c, during, after = run(go())
    assert during == (True, 1) and after is None
    assert "a" * 400 in c.gemini.prompts[1] and "b" * 400 in c.gemini.prompts[1]


def test_a_worker_answer_is_kept_for_every_turn_and_never_a_turn_of_its_own(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team, worker=_answers("Tuesday."))
        c.gemini.minds += [[("ask", {"question": "When did the import ship?"})], []]
        c.the.chat(LOGAN, "When did the import ship?")
        assert await until(lambda: 'On "When did the import ship?": Tuesday.' in c.page.posts)
        await settle(c.the)
        await asyncio.sleep(0.5)
        quiet = len(c.gemini.prompts)
        await says(c, LOGAN, "Valor, anything else?")
        await settle(c.the)
        await finish(c)
        return c, quiet

    c, quiet = run(go())
    kept = call.TYPED_ANSWER.format(question="When did the import ship?", answer="Tuesday.")
    assert quiet == 1 and c.the.told == [kept] and f"- {kept}" in c.gemini.prompts[1]


@pytest.mark.parametrize("when", ["valor speaking", "the other speaking", "a pause"])
def test_an_answer_asked_aloud_opens_the_next_reply_and_is_never_a_turn_of_its_own(dsn, team, quick, when):
    """Tom's two calls, 2026-11-19: the answer's turn began 0.45 s after
    Valor's own question and Tom, answering it, cut it off. Arriving while
    Valor's reply plays, while the other person talks, or in a quiet pause,
    it starts no turn; the next reply opens with it, once."""

    async def go():
        gate = asyncio.Event()

        async def worker(question):
            await gate.wait()
            return "The import, on Tuesday."

        page = Page()
        c = await in_call(dsn, team, page, worker=worker)
        c.gemini.minds += [
            [("ask", {"question": "What did we ship?"})],
            ["I'll check. Meanwhile, the next item."],
        ]
        if when == "valor speaking":
            page.ahead = 2.0
        await says(c, LOGAN, "Valor, what did we ship?")
        assert await until(lambda: c.the.asked)
        gate.set()
        if when == "the other speaking":
            await talk(c.the, TOMS, 0.6)
        assert await until(lambda: c.the.say_next)
        await asyncio.sleep(0.5)
        quiet = len(c.gemini.prompts)
        c.gemini.minds += [["It was the import, on Tuesday."], ["Yes."]]
        await settle(c.the)
        await says(c, LOGAN, "Valor, and?")
        await settle(c.the)
        await says(c, LOGAN, "Valor, thanks.")
        await settle(c.the)
        await finish(c)
        return c, quiet, await effects(dsn, c.the.id)

    c, quiet, done_ = run(go())
    say = call.SAY_ANSWER.format(question="What did we ship?", answer="The import, on Tuesday.")
    assert quiet == 1 and say in c.gemini.prompts[1] and say not in c.gemini.prompts[2]
    assert c.the.told == [call.SAID.format(question="What did we ship?", answer="The import, on Tuesday.")]
    assert not c.the.say_next
    # Said, never posted in the call's chat, and the mind is never told it is there (Tom, call session
    # 72084548bbab, 2026-12-11: "I don't want it in the chat. I want you to just tell me"); the thread
    # the call was asked from has it whole.
    assert not any("Tuesday" in p for p in c.page.posts)
    assert [e["payload"]["text"] for e in done_ if e["type"] == "slack.send_message"] == [
        'On "What did we ship?": The import, on Tuesday.'
    ]
    assert not any("in the chat" in p or "in the call's chat" in p for p in c.gemini.prompts)
    # A reply told to say it may have left it out as overtaken: it is kept as given, never as said.
    assert "have said" not in c.the.told[0] and "Say it only when asked" in c.the.told[0]


def test_an_answer_that_comes_in_while_another_question_is_asked_does_not_open_the_reply_to_it(
    dsn, team, quick
):
    """Call session 72084548bbab (2026-12-11, 7:36 into the recording): asked for a view on another
    item, the reply opened with an answer that came in minutes before and was never said, told to open
    every reply with it. The reply to a new question answers that question, and is told to say the
    answer after its own, or not at all once the call has moved past it; it is not pushed again."""

    async def go():
        c = await in_call(dsn, team, worker=_answers("The token has the scope."))
        c.gemini.minds += [[("ask", {"question": "Does the token have the scope?"})], ["I'll check."]]
        await says(c, LOGAN, "Valor, does the token have the scope?")
        assert await until(lambda: c.the.say_next)
        c.gemini.minds += [["I'd switch it now."], ["Sure."]]
        await says(c, LOGAN, "Valor, what about the other switch?")
        await settle(c.the)
        await says(c, LOGAN, "Valor, ok?")
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    say = call.SAY_ANSWER.format(question="Does the token have the scope?", answer="The token has the scope.")
    new = c.gemini.prompts[1]
    assert say in new and now_of(new) == call.NOW_GROUP.format(name="Logan")
    assert "Open this reply with it" not in say and "after the reply's own answer" in say
    assert "not at all when the call has moved past it" in say and "chat" not in say
    assert say not in c.gemini.prompts[2] and not c.the.say_next



@pytest.mark.parametrize("case", ["a pause", "after valor asked", "the person goes on", "a group", "a lookup"])
def test_a_view_asked_for_is_thought_through_by_the_worker_and_given_at_the_next_pause_in_a_one_to_one(
    dsn, team, quick, case
):
    """Call 5acb588089e0 (2026-12-09 05:11:18): "what do you think?" got the
    same question back; Tom: "an opinion should be thought out, not
    improvised". The mind says a holding line and asks its worker for a view
    (`VIEW`); in a 1:1, at the next quiet moment, the view is a turn of its
    own. Not after Valor's own unanswered question, nor once the person
    speaks, nor in a group, nor for a plain lookup (2026-11-19): then the
    next reply opens with it."""
    view = case != "a lookup"
    gate, asked = asyncio.Event(), []

    async def worker(question):
        asked.append(question)
        await gate.wait()
        return "Walk it Monday: the tests miss real users."

    async def go():
        c = await in_call(dsn, team, Page() if case == "a group" else alone(), worker=worker)
        q = "Which walk is best for stage?"
        c.gemini.minds += [["Let me think that through properly.", ("ask", {"question": q, "view": view})]]
        if case == "after valor asked":
            c.gemini.minds += [["Meanwhile, shall we take the link test next?"]]
        await says(c, TOMS, "Valor, what do you think?")
        assert await until(lambda: asked)
        if case == "after valor asked":
            await says(c, TOMS, "Ok.")
            assert await until(lambda: "Meanwhile, shall we take the link test next?" in c.gemini.spoken)
            assert await until(lambda: c.the.out is None and c.the.turn.done())
        c.gemini.minds += [["I'd walk it Monday, since the tests miss real users."], ["Fine."]]
        gate.set()
        if case == "the person goes on":
            await says(c, TOMS, "Valor, and the link test?")
        assert await until(lambda: c.the.say_next or c.the.told[-1:] and "already made" in c.the.told[-1])
        await asyncio.sleep(1.0)
        await settle(c.the)
        own = (call.NOW_VIEW if view else call.NOW_ANSWER).format(name=TOM)
        alone_turns = [p for p in c.gemini.prompts if own in p]
        await finish(c)
        return c, asked, alone_turns

    c, asked, alone_turns = run(go())
    q = "Which walk is best for stage?"
    assert asked == [call.VIEW.format(question=q) if view else q]
    assert "view" in next(t for t in call.TOOLS if t["name"] == "ask")["parameters"]["properties"]
    # Any answer asked aloud in a 1:1, a lookup as well as a view, is said at the next pause (2026-12-10:
    # "just tell me once you get them"), with nothing in the turn saying it is in the chat.
    assert (len(alone_turns) == 1) == (case in ("a pause", "a lookup"))
    assert not any("chat" in now_of(p) or "in the chat" in p for p in alone_turns)
    say = call.SAY_ANSWER.format(question=q, answer="Walk it Monday: the tests miss real users.")
    if case in ("a pause", "the person goes on", "a lookup"):
        assert say in c.gemini.prompts[-1] and not c.the.say_next
    else:
        assert c.the.say_next  # for the next reply

def test_an_answer_whose_post_fails_is_retold_in_valors_words_copied_whole_and_never_kept_as_posted(
    dsn, team, quick
):
    """Call 601475057f23 (2026-11-30): the chat failed and a worker's
    written answer was read out word for word, 37.6 s in a group call. The
    mind is given it to retell in one to three sentences, the thread the
    call was asked from gets it whole, and it is not kept as posted."""
    answer = (
        "The import, on Tuesday. " + "It moved 12,000 rows and the error rate was 0.4 percent. " * 8
    ).strip()

    async def go():
        c = await in_call(dsn, team, worker=_answers(answer))
        await settle(c.the)
        c.page.post_ok = False
        c.gemini.minds += [  # typed: an answer asked aloud is never posted (`ASKED`)
            [("ask", {"question": "What did we ship?"})],
            [],
            ["The import, Tuesday."],
        ]
        c.the.chat(LOGAN, "Valor, what did we ship?")
        assert await until(lambda: len(c.gemini.prompts) == 2)
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert now_of(c.gemini.prompts[1]) == call.RETOLD.format(question="What did we ship?", answer=answer)
    assert call.UNPOSTED.split(":")[0] not in c.gemini.prompts[1]
    copies = [e["payload"]["text"] for e in done_ if e["type"] == "slack.send_message"]
    assert copies == [f'On "What did we ship?": {answer}']
    assert not c.the.told and not c.the.say_next


def test_a_settle_posts_the_readback_with_its_settles_and_copies_it(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds += [[("settle", {"ids": ["t1/q1", "t2/q2"], "readback": "Ship Monday; drop IE."})], []]
        await says(c, TOMS, "Valor, ship Monday and drop IE.")
        await settle(c.the)
        await finish(c)
        return await effects(dsn, c.the.id)

    done_ = run(go())
    (post,) = [e for e in done_ if e["type"] == "meet.send_message" and e["payload"].get("settles")]
    assert post["payload"] == {"text": "Ship Monday; drop IE.", "settles": [
        {"task_id": "t1", "question_id": "q1"}, {"task_id": "t2", "question_id": "q2"}]}  # fmt: skip
    assert any(
        e["type"] == "slack.send_message" and e["payload"]["text"] == "Ship Monday; drop IE." for e in done_
    )


def test_a_settle_resolves_bare_ids_against_the_open_decisions_and_says_what_matched_none(
    dsn, team, quick, monkeypatch
):
    """The 2026-11-25 call's one settle carried no `settles`: its ids were
    not `task/question`. A bare question id, or a task id with exactly one
    open question, is that decision; a task with two open questions, or an
    id that is no open decision, records nothing and the tool's answer says
    so."""
    from core import board

    open_ = [{"task_id": t, "question_id": q} for t, q in
             [("t1", "q1"), ("t2", "q2"), ("t3", "q3"), ("t4", "q4a"), ("t4", "q4b")]]  # fmt: skip

    async def snapshot(conn, spec):
        return {"open": open_}

    monkeypatch.setattr(board, "board_spec", lambda name: object())
    monkeypatch.setattr(board, "snapshot", snapshot)

    async def go():
        c = await in_call(dsn, team, alone())
        ids = ["t1/q1", "q2", "t3", "t4", "zz"]
        c.gemini.minds += [[("settle", {"ids": ids, "readback": "Rename it."})], ["Rename it."]]
        await says(c, TOMS, "Rename it.")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    (post,) = [e for e in done_ if e["type"] == "meet.send_message" and e["payload"].get("settles")]
    assert post["payload"]["settles"] == [{"task_id": "t1", "question_id": "q1"},
        {"task_id": "t2", "question_id": "q2"}, {"task_id": "t3", "question_id": "q3"}]  # fmt: skip
    ((name, result),) = c.gemini.results
    assert name == "settle" and "no open decision is t4, zz" in result and "q4a" not in str(post)
    assert [(d["decision"], d["by"]) for d in c.the.decided] == [("Rename it.", [TOM])]  # a 1:1: Tom decided


def test_a_question_settled_in_the_call_is_never_offered_as_open_again(dsn, team, quick, monkeypatch):
    """Settled questions are answered only once the call ends, and the list
    still had one Tom settled minutes before (the live tests, 2026-11-25)."""

    async def decisions(conn, project):
        return "Open for Tom:\n- t1/q1: Ship Monday?\n- t2/q2: Drop IE?"

    monkeypatch.setattr(call, "decisions", decisions)

    async def go():
        c = await in_call(dsn, team, alone())
        c.gemini.minds += [[("settle", {"ids": ["t1/q1"], "readback": "Ship Monday."})], ["Shipping Monday."],
                           [("open_decisions", {})], ["Only IE is open."]]  # fmt: skip
        await says(c, TOMS, "Ship it Monday.")
        await settle(c.the)
        await says(c, TOMS, "What's open?")
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert c.gemini.results[-1] == ("open_decisions", "Open for Tom:\n- t2/q2: Drop IE?")


def test_a_settle_with_no_ids_or_no_board_still_posts_its_readback_and_records_none(dsn, team, quick):
    """With no ids, or bare ids on a project with no board, the read-back
    is still posted and in the state as decided, with no `settles`, never
    an error."""

    async def go():
        c = await in_call(dsn, team, alone())
        c.gemini.minds += [[("settle", {"readback": "Keep it weekly."})], [],  # said as it is; the lead turn
                           [("settle", {"ids": ["q9"], "readback": "No to IE."})], ["Noted."]]  # fmt: skip
        await says(c, TOMS, "Keep it weekly.")
        await settle(c.the)
        await says(c, TOMS, "And no to IE.")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    posts = [e["payload"] for e in done_ if e["type"] == "meet.send_message"]
    assert {"text": "Keep it weekly."} in posts and {"text": "No to IE."} in posts
    assert [(d["decision"], d["settles"]) for d in c.the.decided] == [
        ("Keep it weekly.", []),
        ("No to IE.", []),
    ]
    ((name, result),) = c.gemini.results  # a read-back matching nothing goes back to the mind
    assert name == "settle" and "no open decision is q9" in result
    assert said_texts(done_) == ["Keep it weekly.", "Noted."]


def test_each_tool_answers_what_the_mind_needs_to_say(dsn, team, quick):
    """An ask the worker is not ready for says so, one already asked gives
    its answer or that it is coming, a call missing its arguments says so,
    and a lookup's result is the answer."""

    async def go():
        c = await in_call(dsn, team, alone(), worker=_answers("Tuesday."), ready=False)
        c.gemini.minds += [[("ask", {"question": "When did we ship?"}), ("post", {}), ("open_decisions", {})],
                           ["I'll check."]]  # fmt: skip
        await says(c, TOMS, "When did we ship?")
        await settle(c.the)
        c.gemini.minds += [
            [("ask", {"question": "when did we ship"}), ("backlog", {"about": "x"})],
            ["Tuesday."],
        ]
        await says(c, TOMS, "So when?")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    results = dict(c.gemini.results[:3])
    assert "needs a moment" in results["ask"] and results["post"] == "not done: post needs its arguments"
    assert results["open_decisions"].startswith("Open for Tom:")
    assert c.gemini.results[3] == ("ask", "already asked; the answer: Tuesday.")
    assert c.gemini.results[4] == ("backlog", "not done: backlog needs its arguments")  # no Sheet
    assert not any("Tuesday" in p for p in c.page.posts)  # asked aloud: said, not posted
    assert [e["payload"]["text"] for e in done_ if e["type"] == "slack.send_message"] == [
        'On "When did we ship?": Tuesday.'
    ]


def test_the_mind_is_told_valors_tools_how_to_answer_and_when_to_leave():
    text = " ".join(call.system("acme").split())
    assert [t["name"] for t in call.TOOLS] == ["ask", "post", "open_decisions", "settle", "person", "leave"]
    assert text.startswith(
        "You are Valor Engels, in a live Google Meet call as yourself, on the acme project."
    )
    assert "write nothing at all: you stay silent" in text and "never lists, markdown, ids or symbols" in text
    # Answer first, settle after: settling first took 6.2 s to the first sentence against 3.4 s (call
    # 329141fe28bd, 2026-12-08).
    assert (
        "read it back in a sentence, then call `settle` once for each, after the words" in text
        and "Nothing follows the read-back in that reply" in text
        and "Asked what was decided, answer from the meeting now, with no tool" in text
    )
    # Tom, 2026-11-12: anyone may ask Valor to leave, goodbyes all round end it, a scheduled end does not.
    assert "Call `leave` only when anyone in the call asks you to leave" in text and "says goodbye" in text
    # Call 6e20beed4f17 (2026-12-09 04:52 UTC): "Hey, Valor" heard as "Hey, bye." ended the call.
    assert "goodbye after talking" in text and "An opening bye may be your name misheard" in text
    assert (
        "before anything was discussed, is no goodbye"
        in next(t for t in call.TOOLS if t["name"] == "leave")["description"]
    )
    assert "Never leave because the meeting's scheduled time has passed" in text
    # Call 329141fe28bd (2026-12-08 03:55 UTC): `leave` called on a challenge.
    assert "A question, a challenge, a pause or your own sense that the call is done is no goodbye" in text
    assert "Tom" not in call.TOOLS[-1]["description"]


def test_the_call_speaks_by_the_personas_in_a_call_section_and_in_english(tmp_path, monkeypatch):
    """Tom's first full Live call (2026-11-06): bare recommendations, a challenged
    question asked again, "offline" with no where, items that were not his, and a
    switch of language. The call's instruction carries the persona's own section,
    byte for byte, so the call and every turn read one text."""
    from core import persona

    real = persona.section(settings.persona_dir, "In a call")
    flat = " ".join(real.split())
    assert "say what is being decided, why now and what it changes, then your recommendation" in flat
    assert "Never open with a bare recommendation" in flat
    assert "Put to the person only what only they can decide" in flat
    assert "Your own work is done before the call and said as done" in flat
    assert "a blocker on someone else is status in a line (who, since when) and asks nothing" in flat
    assert "ask your worker to check it, or drop the question" in flat and "Never ask it again" in flat
    assert "Taking something offline says where it goes" in flat
    # English always: a short phrase is no switch (¿Qué tal?, answered in Spanish, 2026-11-16), nor are whole
    # sentences in another language; only an explicit ask is (Tom, 2026-11-16).
    assert "Answer in English even when someone speaks another language, a phrase or whole sentences" in flat
    assert "Switch only when someone explicitly asks you to speak another language" in flat
    voice = " ".join(persona.render(settings.persona_dir).split())
    assert (
        "Every conversation is in English" in voice and "explicitly asks you to use another language" in voice
    )
    assert real in persona.render(settings.persona_dir, "call")  # a call's worker reads the same text

    # One source: a changed section is what the call is told, braces and all.
    shutil.copytree(settings.persona_dir, tmp_path / "persona")
    conduct = tmp_path / "persona" / "conduct.md"
    conduct.write_text(conduct.read_text().replace("### In a call\n", "### In a call\n\nSay {this} first.\n"))
    monkeypatch.setattr(
        call, "settings", dataclasses.replace(settings, persona_dir=str(tmp_path / "persona"))
    )
    told = call.system("acme")
    assert persona.section(tmp_path / "persona", "In a call") in told and "Say {this} first." in told
    # The mechanics defer to it: no second copy of the conduct in the template.
    for gone in ("with your recommendation, and let them choose", "Speak in short, plain",
                 "do not steer the call", "take it offline with Tom"):  # fmt: skip
        assert gone not in call.INSTRUCTIONS


def test_what_valor_hears_is_transcribed_as_english_told_his_name_at_the_transcribers_quick_end_of_turn(
    monkeypatch,
):
    """The step-1 test (2026-11-25): the transcriber's own end of turn at
    high end-of-speech sensitivity cut no one off in a pause of 1.5 s or
    less, and ended a turn 1.3 s after the last word. It is told Valor's
    name: untold, Tom's "Hey, Valor" came back "Hey, bye." and ended the
    call (call 6e20beed4f17, 2026-12-09). The config is the SDK's own, so a
    renamed field fails here."""
    got = {}

    class Live:
        def connect(self, model, config):
            got.update(model=model, config=config)

    the = call.Gemini.__new__(call.Gemini)
    the.client = SimpleNamespace(aio=SimpleNamespace(live=Live()))
    the.hear()
    config = got["config"]
    assert got["model"] == "gemini-3.5-transcribe-live" and config.response_modalities == ["TEXT"]
    assert config.input_audio_transcription.language_codes == ["en-US"]
    name = persona.identity(settings.persona_dir)["name"].split()[0]
    assert config.input_audio_transcription.custom_vocabulary == [name, "Yudame"]
    detect = config.realtime_input_config.automatic_activity_detection
    assert detect.end_of_speech_sensitivity == types.EndSensitivity.END_SENSITIVITY_HIGH


@pytest.mark.parametrize(
    "said, sent",
    [
        ("This is Valor from Yudame.", "This is Valor from Yoodah May."),
        (
            "Yudame Tools and YUDAME Research are ours.",
            "Yoodah May Tools and Yoodah May Research are ours.",
        ),
        ("Yudame's plan is in yudame/skills.", "Yoodah May's plan is in Yoodah May/skills."),
        ("Valor Engels, at yuda.me.", "Valor Engels, at yuda.me."),
    ],
)
def test_the_voice_is_sent_yudame_respelled_and_nothing_else_is_changed(said, sent):
    """Tom, 2026-11-30: Yudame as Spanish "ayudame" without the a. Only the
    text sent to the voice is respelled; the sentence spoken stays as written."""
    got = []

    class Models:
        async def generate_content_stream(self, model, contents, config):
            got.append(contents)

            async def none():
                return
                yield

            return none()

    the = call.Gemini.__new__(call.Gemini)
    the.client = SimpleNamespace(aio=SimpleNamespace(models=Models()))
    text = said

    async def speak():
        return [x async for x in the.speak(text)]

    assert asyncio.run(speak()) == [{"usage": {}}]
    assert got == [sent] and text == said


def test_a_missing_persona_section_is_unreadable(tmp_path):
    from core import persona

    shutil.copytree(settings.persona_dir, tmp_path / "persona")
    with pytest.raises(persona.PersonaUnreadable, match="In a meeting"):
        persona.section(tmp_path / "persona", "In a meeting")


# -- the backlog ------------------------------------------------------------------


def test_a_call_whose_project_has_a_sheet_is_offered_backlog_and_told_when_to_use_it():
    """Tom, 2026-11-13: a fast lookup of the Sheet's items, answered in the person's terms."""
    text = " ".join(call.system("acme", sheet=True).split())
    assert (
        "call `backlog` at once: with `about` set to how they described the item, in their own words" in text
    )
    assert "never its id or its title as the Sheet words it" in text and "ask which they mean" in text
    assert "`backlog`" not in call.system("acme")


FAKE_SHEET = """import json, sys
with open(sys.argv[0] + ".argv", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[-1] == "fail":
    sys.exit("gws sheets spreadsheets values batchGet failed: 403")
if sys.argv[1] == "read":
    print(json.dumps([{"id": "P-005", "lane": "bet", "rank": "", "item": "Entity memory", "value": "medium",
                       "appetite": "large", "due": "", "status": "shaped", "blocked by": "", "issue": "x",
                       "_rest": []}]))
else:
    print(json.dumps({"matches": [{"id": "P-005", "appetite": "large", "pitch": {"job": "remember people"},
                                   "blocked": [], "score": 2}]}))
"""


def test_backlog_reads_the_sheet_the_projects_spec_names(dsn, team, quick, tmp_path, monkeypatch):
    fake = tmp_path / "sheet.py"
    fake.write_text(FAKE_SHEET)
    monkeypatch.setattr(call, "SHEET_PY", fake)
    spec = Path(settings.projects_dir) / f"{team.project}.toml"
    spec.write_text(spec.read_text() + f'rooms."slack:{team.chat}" = "Product. The backlog Sheet: '
                    'https://docs.google.com/spreadsheets/d/SHEET-1_x/edit, kept here."\n')  # fmt: skip

    async def go():
        c = await in_call(dsn, team, alone())
        c.gemini.minds += [[("backlog", {"about": "what's the appetite on the memory item?"}), ("backlog", {}),
                            ("backlog", {"about": "fail"})], ["Large."]]  # fmt: skip
        await says(c, TOMS, "What's the appetite on the memory item?")
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert "call `backlog`" in c.gemini.instructions[0] and c.gemini.tools[0][-1] == "backlog"
    one, whole, failed = [r for _, r in c.gemini.results]
    assert json.loads(one)["matches"][0]["appetite"] == "large"
    # The whole queue in its order, with only what an overview needs.
    assert json.loads(whole) == [{"id": "P-005", "lane": "bet", "rank": "", "item": "Entity memory",
                                  "value": "medium", "appetite": "large", "due": "", "status": "shaped",
                                  "blocked by": ""}]  # fmt: skip
    assert failed.startswith("the Sheet could not be read: ") and "403" in failed
    argv = [json.loads(line) for line in (tmp_path / "sheet.py.argv").read_text().splitlines()]
    assert argv == [["lookup", "SHEET-1_x", "what's the appetite on the memory item?"], ["read", "SHEET-1_x"],
                    ["lookup", "SHEET-1_x", "fail"]]  # fmt: skip


def test_a_call_as_a_projects_own_account_reads_its_sheet_as_that_account(
    dsn, team, quick, tmp_path, monkeypatch
):
    """docs/plans/9f4967d9-google-per-project.md: the call's Sheet read runs
    with the account's gws folder; own's with none."""
    fake = tmp_path / "sheet.py"
    fake.write_text(
        'import json, os\nprint(json.dumps([{"id": os.environ.get("GOOGLE_WORKSPACE_CLI_CONFIG_DIR")}]))\n'
    )
    monkeypatch.setattr(call, "SHEET_PY", fake)

    async def go(account):
        _, the = await a_call_of(dsn, team, Page(), Gemini())
        if account:
            the.info["account"] = account
        the.sheet = "SHEET-1"
        return json.loads(await the._backlog(""))[0]["id"]

    assert run(go("valor@client.test")) == str(Path.home() / ".config" / "gws-valor@client.test")
    assert run(go(None)) is None


def test_a_call_as_a_projects_own_account_names_that_accounts_sign_in(dsn, team, quick):
    page = AtSignIn()

    async def go():
        _, the = await a_call_of(dsn, team, page, Gemini())
        the.info["account"] = "valor@client.test"
        return await asyncio.wait_for(the.run(), 10)

    reason = run(go())
    assert "as valor@client.test" in reason and "meet-sign-in --account valor@client.test" in reason
    assert settings.machine in reason and AtSignIn().why in reason


# -- metering ---------------------------------------------------------------------


def test_each_turn_ear_and_voice_is_opened_then_charged_by_modality(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team, alone())
        c.gemini.minds.append(["Hi."])
        await says(c, TOMS, "Hello.")
        await push(
            c.ears, types.LiveServerMessage(usage_metadata=types.UsageMetadata.model_validate(EARS_USAGE))
        )
        await says(c, TOMS, "Hm.")  # a turn that says nothing is billed too
        await settle(c.the)
        await finish(c)
        return await bridges.rows(dsn, c.the.id), len(c.gemini.updates)

    rows, updates = run(go())
    opened = {r["payload"]["call_id"]: r["payload"] for r in rows if r["type"] == "gateway.opened"
              and r["payload"]["route"] == "gemini"}  # fmt: skip
    charged = [
        r["payload"] for r in rows if r["type"] == "gateway.charged" and r["payload"]["call_id"] in opened
    ]
    by = {}
    for c in charged:
        by.setdefault(c["model"], []).append(c["usd_micros"])
    mind, voice, ears = (spending.gemini_price(m) for m in ("gemini-3.8-flash", "gemini-3.8-flash-tts",
                                                            "gemini-3.5-transcribe-live"))  # fmt: skip
    # Two turns, and the state's updates on the same model (as the call starts, after "Hi.").
    assert updates == 2 and by["gemini-3.8-flash"] == [spending.gemini_cost(MIND_USAGE, mind)] * 4
    assert by["gemini-3.8-flash-tts"] == [spending.gemini_cost(VOICE_USAGE, voice)]
    assert by["gemini-3.5-transcribe-live"] == [spending.gemini_cost(EARS_USAGE, ears)]
    assert all(not o["unpriced"] for o in opened.values())
    first = next(o for o in opened.values() if o["model"] == "gemini-3.8-flash" and o["turn_id"] != "update")
    assert first["holder"] is None or first["holder"].startswith("run:")
    assert first["estimate_usd_micros"] == spending.gemini_worst_case(
        mind, call.CALL_CONTEXT, call.MIND_OUT_MOST
    )


def test_gemini_prices_each_modality_its_output_by_either_name_and_an_unknown_model_at_the_top():
    price = spending.gemini_price("gemini-3.5-flash-lite")
    assert spending.gemini_cost(MIND_USAGE, price) == -(-(3000 * 300_000 + 40 * 2_500_000) // 1_000_000)
    live = {**EARS_USAGE}  # Live's names for the output
    assert spending.gemini_cost(live, spending.gemini_price("gemini-3.5-transcribe-live")) == -(
        -(250 * 3_500_000 + 20 * 21_000_000) // 1_000_000
    )
    assert spending.gemini_price("gemini-9-unknown")["unpriced"] is True


def test_a_stopped_task_refuses_a_turn_and_the_call_leaves(dsn, team):
    async def go():
        _, the = await a_call_of(dsn, team, Page(), Gemini())
        async with await db.connect(dsn) as conn:
            await tasks.stop(conn, the.id, reason="enough", by="tom", via="chat")
        return the, await the._open("turn")

    the, opened = run(go())
    assert the.leaving.is_set() and the.hard and opened is None


# -- the ears ----------------------------------------------------------------


def test_the_transcriber_is_reopened_before_its_ten_minutes_the_next_open_before_the_last_is_let_go(
    dsn, team, quick, monkeypatch
):
    """An utterance begun as the transcriber was closed for its reopen was
    never heard (the live Meet test, 2026-11-25): the last one hears on
    until the next is open, then hears out what it was hearing."""
    monkeypatch.setattr(call, "EARS_S", 1.0)
    monkeypatch.setattr(call, "EARS_EARLY_S", 0.6)
    monkeypatch.setattr(call, "EARS_QUIET_S", 0.1)
    monkeypatch.setattr(call, "EARS_HANDOVER_S", 0.3)

    async def go():
        c = await in_call(dsn, team)
        c.gemini.hear_gate = asyncio.Event()
        first = c.ears
        assert await until(lambda: c.the.clock() - c.the.ears_at >= 0.5, s=3)
        await asyncio.sleep(0.5)  # due: the next one is opening, held
        await talk(c.the, LOGAN, 0.6)  # said while it opens
        during = (c.the.ears is first, sum(len(b.data) for b in first.sent if any(b.data)))
        c.gemini.hear_gate.set()
        assert await until(lambda: len(c.gemini.ears) == 2 and c.the.ears is c.gemini.ears[1])
        assert await until(lambda: first.closed, s=2)
        await finish(c)
        return during

    still, loud_bytes = run(go())
    assert still and loud_bytes >= int(0.5 * call.RATE) * 2


def test_a_dropped_transcriber_reopens_and_the_call_carries_on(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team, alone())
        await push(c.ears, ConnectionError("dropped"))
        assert await until(lambda: len(c.gemini.ears) == 2 and c.the.ears is c.gemini.ears[1])
        c.ears = c.gemini.ears[1]
        c.gemini.minds.append(["Still here."])
        await says(c, TOMS, "Valor?")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert call.LOST_LINE not in c.page.posts and said_texts(done_) == ["Still here."]


def test_two_failed_opens_of_the_transcriber_post_one_line_and_leave(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team)
        c.gemini.fail = 5
        await push(c.ears, ConnectionError("dropped"))
        return c, await asyncio.wait_for(c.running, 15)

    c, reason = run(go())
    assert reason == "Valor lost its hearing connection"
    assert c.page.posts.count(call.LOST_LINE) == 1 and len(c.gemini.ears) == 1


# Google's own words, as meet.log has them for call 963b41414886 (2026-11-30 02:58 UTC).
CAP_MESSAGE = (
    "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://ai.studio/spend "
    "to manage your project spend cap. Learn more at "
    "https://ai.google.dev/gemini-api/docs/billing#project-spend-caps. "
)
# Gemini's per-minute rate limit: "quota" and "billing" in its words, and a wait to retry after.
PER_MINUTE = {"error": {
    "code": 429, "status": "RESOURCE_EXHAUSTED",
    "message": "You exceeded your current quota, please check your plan and billing details. For more "
               "information on this error, head to: https://ai.google.dev/gemini-api/docs/rate-limits.",
    "details": [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{
            "quotaMetric": "generativelanguage.googleapis.com/generate_content_paid_tier_input_token_count",
            "quotaId": "GenerateContentPaidTierInputTokensPerModelPerMinute", "quotaValue": "4000000"}]},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "36s"}]}}  # fmt: skip


def opened(code, reason):
    """The error the Live API raises when its socket closes, as `live.py` raises it."""
    from google.genai import errors

    try:
        errors.APIError.raise_error(code, reason, None)
    except errors.APIError as exc:
        return exc


def cap_429():
    from google.genai import errors

    body = json.dumps({"error": {"code": 429, "message": CAP_MESSAGE, "status": "RESOURCE_EXHAUSTED"}})
    return errors.ClientError(429, {"message": body, "status": "Too Many Requests"})


def per_minute():
    from google.genai import errors

    return errors.ClientError(429, PER_MINUTE)


def ended_report(rows) -> str:
    (ended,) = [r["payload"]["text"] for r in rows
                if r["type"] == "child.reported" and r["payload"]["about_key"].endswith(":ended")]  # fmt: skip
    return ended


@pytest.mark.parametrize(
    "error,refused",
    [(opened(1011, CAP_MESSAGE[:120]), True), (opened(1011, "Internal error encountered."), False)],
)  # fmt: skip
def test_a_transcriber_google_refuses_the_key_says_so_and_promises_no_summary(
    dsn, team, quick, error, refused
):
    """The case: call 963b41414886 (2026-11-30) could not open its
    transcriber over the project's spend cap, posted LOST_LINE ("the summary
    will follow") and left. A refused key is said as one, with what clears it;
    a 1011 that is not a refusal is still a lost line."""

    async def go():
        c = await in_call(dsn, team, gemini=Gemini(notes=cap_429() if refused else None))
        c.gemini.fail, c.gemini.fail_with = 5, error
        await push(c.ears, ConnectionError("dropped"))
        reason = await asyncio.wait_for(c.running, 15)
        return c, reason, ended_report(await bridges.rows(dsn, c.brief.id))

    c, reason, report = run(go())
    if refused:
        assert reason == call.REFUSED_REASON and c.page.posts.count(call.REFUSED_LINE) == 1
        assert call.LOST_LINE not in c.page.posts and "https://ai.studio/spend" in call.REFUSED_LINE
        assert len(c.gemini.ears) == 1  # tried once more at most: a refusal is not a drop
        assert f"ended: {call.REFUSED_REASON}." in report and "summary will follow" not in report
        assert "Gemini could not summarise it (Google refused Valor's Gemini key (raised at" in report
        assert "say so, and why the call ended, in the thread" in report
    else:
        assert reason == "Valor lost its hearing connection" and c.page.posts.count(call.LOST_LINE) == 1
        assert call.REFUSED_LINE not in c.page.posts


@pytest.mark.parametrize("where", ["mind", "voice"])
def test_a_turn_google_refuses_the_key_says_so_once_and_leaves(dsn, team, quick, where):
    """Over its cap mid-call, the mind (a 429 with the cap message) or the
    voice (a 402) fails: the call says why and leaves, rather than going
    silent until its transcriber is next reopened."""
    from google.genai import errors

    async def go():
        c = await in_call(dsn, team, alone())
        if where == "mind":
            c.gemini.minds.append([cap_429()])
        else:
            c.gemini.minds.append(["Monday."])
            c.gemini.voice_error = errors.ClientError(402, {"error": {"code": 402, "message": "Your prepayment "
                                                        "credits are depleted.", "status": "FAILED_PRECONDITION"}})  # fmt: skip
        await says(c, TOMS, "Valor, when do we ship?")
        return c, await asyncio.wait_for(c.running, 15)

    c, reason = run(go())
    assert reason == call.REFUSED_REASON and c.page.posts.count(call.REFUSED_LINE) == 1


def test_a_turn_rate_limited_per_minute_fails_alone_and_the_call_goes_on(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team, alone())
        c.gemini.minds += [[per_minute()], ["Still here."]]
        await says(c, TOMS, "Valor?")
        await settle(c.the)
        left = c.the.leaving.is_set()
        await says(c, TOMS, "Valor, there?")
        await settle(c.the)
        await finish(c)
        return c, left, await effects(dsn, c.the.id)

    c, left, done_ = run(go())
    assert not left and call.REFUSED_LINE not in c.page.posts and said_texts(done_) == ["Still here."]


def test_a_refused_summary_says_so_in_plain_words(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team, gemini=Gemini(notes=cap_429()))
        await says(c, LOGAN, "Hello?")
        await settle(c.the)
        await finish(c)
        return ended_report(await bridges.rows(dsn, c.brief.id))

    report = run(go())
    assert "Gemini could not summarise it (Google refused Valor's Gemini key (raised at " in report
    assert "https://ai.studio/spend): ClientError: 429" in report and "write no summary of your own" in report


@pytest.mark.parametrize(
    "error,refused",
    [(cap_429, True), (per_minute, False)],
)  # fmt: skip
def test_key_refused_is_the_cap_a_402_or_a_long_quota_and_never_a_per_minute_limit(error, refused):
    from google.genai import errors

    day = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "You exceeded your current quota.",
                     "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                                  "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel"}]},
                                 {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "40s"}]}}  # fmt: skip
    assert call.key_refused(error()) is refused
    assert call.key_refused(errors.ClientError(429, day)) and call.key_refused(opened(1011, CAP_MESSAGE))
    assert not call.key_refused(errors.ServerError(503, {"error": {"message": "high demand"}}))
    assert not call.key_refused(ConnectionError("dropped"))


@pytest.mark.parametrize(
    "why,reason",
    [("wrapped up", "everyone wrapped up and said goodbye"), ("asked", "Valor was asked to leave"),
     (None, "Valor left the call")],
)  # fmt: skip
def test_valor_leaves_once_his_goodbye_is_said_and_the_reason_says_why(dsn, team, quick, why, reason):
    """Tom, 2026-11-12: leave when someone asks, or everyone wraps up. The
    model decides from the conversation; Logan is not Tom. The reason tells
    the two apart (2026-11-18: goodbyes were recorded as "asked to leave");
    a leave with no reason still leaves."""

    async def go():
        page = Page()
        page.ahead = 0.5
        c = await in_call(dsn, team, page)
        c.gemini.minds += [[("leave", {"why": why} if why else {})], ["Never written."]]
        await says(c, LOGAN, "Thanks everyone, that's all for today. Bye, Valor!")
        reason_ = await asyncio.wait_for(c.running, 10)
        return reason_, await effects(dsn, c.the.id)

    got, done_ = run(go())
    assert got == reason and said_texts(done_) == ["Goodbye, everyone."]  # said at once (call 5acb588089e0)



def test_in_a_one_to_one_a_round_that_only_settles_or_leaves_says_the_read_back_or_goodbye_at_once(
    dsn, team, quick
):
    """Call 5acb588089e0 (2026-12-09): the mind called `leave` with no words
    and wrote "Goodbye, Tom!" a model round later, 13 s after Tom's "Okay,
    bye", and three read-backs waited a round the same way (4.8-6.1 s). Now
    the read-back, as written, and a goodbye are said from that round."""

    async def go():
        c = await in_call(dsn, team, alone())
        c.gemini.minds += [[("settle", {"readback": "We ship Monday."})], [],  # then the lead turn, silent
                           [("leave", {"why": "wrapped up"})], ["Never written."]]  # fmt: skip
        await says(c, TOMS, "Ship it Monday.")
        await settle(c.the)
        rounds = len(c.gemini.words_only)
        await says(c, TOMS, "Okay, bye.")
        reason = await asyncio.wait_for(c.running, 10)
        return c, rounds, reason, await effects(dsn, c.the.id)

    c, rounds, reason, done_ = run(go())
    assert said_texts(done_) == ["We ship Monday.", "Goodbye, Tom."]
    assert rounds == 2 and len(c.gemini.words_only) == 3  # one round each, and the lead turn's
    assert [d["decision"] for d in c.the.decided] == ["We ship Monday."] and reason == call.LEAVES["wrapped up"]

def test_a_goodbye_the_person_cuts_off_does_not_leave_and_what_they_said_is_answered(dsn, team, quick):
    """Call 329141fe28bd (2026-12-08 03:55 UTC): the mind called `settle` and
    `leave` on a challenge, and its 6.6 s reply was cut at 6.57 s by "Hold
    on, hold on"; Valor left mid-sentence. Cut off, he stays: the decision
    is still recorded, and what they went on to say is answered."""

    async def go():
        page = alone()
        page.ahead, page.played = 30.0, 0.5
        c = await in_call(dsn, team, page)
        c.gemini.voice_s = 1.0
        c.gemini.minds += [[("settle", {"readback": "It stays on stage.", "by": [TOM]}),
                            ("leave", {"why": "wrapped up"}), "It stayed on stage. Thanks, bye for now."],
                           ["Sure, go ahead."]]  # fmt: skip
        await says(c, TOMS, "I thought we already have this in production.")
        assert await until(lambda: c.the.out is not None and c.the.turn.task.done())
        await talk(c.the, TOMS, 0.6)  # "hold on, hold on"
        page.ahead = 0.0
        await says(c, TOMS, "Hold on, hold on.")
        await settle(c.the)
        left = c.the.leaving.is_set()
        await finish(c)
        return c, left, await effects(dsn, c.the.id)

    c, left, done_ = run(go())
    assert not left
    assert [d["decision"] for d in c.the.decided] == ["It stays on stage."]
    assert said_texts(done_)[-1] == "Sure, go ahead."


def test_a_reply_cut_off_mid_round_is_written_unsaid_its_settle_done_and_the_next_turn_waits_on_none_of_it(
    dsn, team, quick, acks
):
    """The 03:55 moment again, the cut landing while the mind still writes:
    the round goes on unsaid, so the `settle` written after the words is
    done and its `leave` is not, and "Hold on, hold on" gets its answer
    without waiting for that round to end (and, a wait, no clip: call
    5acb588089e0)."""

    async def go():
        page = alone()
        page.ahead, page.played = 30.0, 0.5
        c = await in_call(dsn, team, page)
        assert await until(lambda: len(c.the.shorts["thinks"]) == 2)
        c.gemini.voice_s = 1.0
        still = asyncio.Event()
        c.gemini.minds += [["It stayed on stage. ", "Thanks for the time. ", still,
                            ("settle", {"readback": "It stays on stage.", "by": [TOM]}),
                            ("leave", {"why": "wrapped up"}), "Bye for now."],
                           ["Sure, go ahead."]]  # fmt: skip
        await says(c, TOMS, "I thought we already have this in production.")
        assert await until(lambda: c.the.out is not None and "Thanks for the time." in c.gemini.spoken)
        old = c.the.turn
        await talk(c.the, TOMS, 0.6)  # "hold on, hold on", over the reply
        page.ahead, c.gemini.think_s = 0.0, 1.0
        await says(c, TOMS, "Hold on, hold on.")
        assert await until(lambda: "Sure, go ahead." in c.gemini.spoken)
        answered_while_writing = not old.task.done()
        still.set()
        await settle(c.the, 6)
        left = c.the.leaving.is_set()
        await finish(c)
        return c, answered_while_writing, left, await effects(dsn, c.the.id)

    c, answered_while_writing, left, done_ = run(go())
    assert answered_while_writing and not left
    assert [d["decision"] for d in c.the.decided] == ["It stays on stage."]
    assert "Bye for now." not in c.gemini.spoken
    assert said_texts(done_)[-1] == "Sure, go ahead." and "Hmm…" not in said_texts(done_)


def test_a_decision_is_read_back_first_and_settled_after_the_words(dsn, team, quick):
    """Settling first took a median 6.2 s to the first sentence against 3.4 s
    without (call 329141fe28bd, 2026-12-08): the read-back's sound waits on
    no `settle`, and the `settle` written after it is recorded."""

    async def go():
        page = alone()
        c = await in_call(dsn, team, page)
        at_first = []
        page.on_stream = lambda: at_first.append(len(c.the.decided)) if not at_first else None
        gate = asyncio.Event()
        c.gemini.minds += [
            ["Thursday it is. ", gate, ("settle", {"readback": "We ship Thursday.", "by": [TOM]})]
        ]
        await says(c, TOMS, "We ship Thursday, that's decided.")
        assert await until(lambda: at_first)
        gate.set()
        await settle(c.the)
        await finish(c)
        return c, at_first, await effects(dsn, c.the.id)

    c, at_first, done_ = run(go())
    assert at_first == [0]
    assert [d["decision"] for d in c.the.decided] == ["We ship Thursday."]
    assert "We ship Thursday." in c.page.posts and said_texts(done_)[0] == "Thursday it is."


def test_a_decision_read_back_with_no_settle_is_recorded_from_the_update(dsn, team, quick, monkeypatch):
    """Settled after the words, a `settle` the mind forgets is not lost: the
    state's update names the line it was decided in (`DECIDED`)."""
    monkeypatch.setattr(call, "UPDATE_LINES", 50)
    words = "We ship Thursday, that's decided."

    async def preparer(prompt):
        if words not in prompt:
            return "Topics: the ship date, open."
        return f"Topics: the ship date.\nDecided: #{line_of(prompt, words)}: We ship Thursday."

    async def go():
        c = await an_invited_call(dsn, team, preparer, page=alone())
        c.gemini.minds += [["Thursday it is."]]
        await says(c, TOMS, words)
        await settle(c.the, 6)
        await finish(c)
        return c

    c = run(go())
    assert [(d["decision"], d["by"]) for d in c.the.decided] == [("We ship Thursday.", [TOM])]


def test_in_a_one_to_one_the_next_topic_comes_as_a_turn_of_its_own_after_the_read_back(
    dsn, team, quick, acks
):
    """P-038's lead, kept, without running questions together (call
    329141fe28bd, 2026-12-08): the read-back is said alone; once the person
    is quiet, the next topic is opened in a turn of its own, answering them,
    with no acknowledgement before it, and only once."""

    async def go():
        c = await in_call(dsn, team, alone())
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        c.gemini.think_s = 1.0  # past when an acknowledgement is due
        c.gemini.minds += [["Thursday it is. ", ("settle", {"readback": "We ship Thursday.", "by": [TOM]})],
                           ["Next is QA. Who runs it?"]]  # fmt: skip
        await says(c, TOMS, "We ship Thursday, that's decided.")
        await settle(c.the, 8)
        await asyncio.sleep(1.0)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert [now_of(p) for p in c.gemini.prompts] == [
        call.NOW_SPOKEN.format(name=TOM),
        call.NOW_LEAD.format(name=TOM),
    ]
    assert said_texts(done_) == ["Ok.", "Thursday it is.", "Next is QA. Who runs it?"]
    assert not c.the.lead


@pytest.mark.parametrize("then", ["Great.", "When does QA start?"])
def test_in_a_one_to_one_a_line_after_a_read_back_may_open_the_next_topic_and_quiet_after_any_reply_does(
    dsn, team, quick, then, monkeypatch
):
    """Their "great" ends the lead's wait; the turn answering it is told it
    may open the next topic. A question instead is answered, and the next
    topic still comes once they are quiet after that answer: the "what's
    next?" of P-038 never falls to them."""

    monkeypatch.setattr(call, "ACK_AFTER_S", 1.0)  # the quiet the lead waits for: they speak inside it

    async def go():
        c = await in_call(dsn, team, alone())
        c.gemini.minds += [["Thursday it is. ", ("settle", {"readback": "We ship Thursday.", "by": [TOM]})],
                           ["Next is QA. Who runs it?" if then == "Great." else "QA starts Monday."],
                           ["" if then == "Great." else "Next is QA. Who runs it?"]]  # fmt: skip
        await says(c, TOMS, "We ship Thursday, that's decided.")
        assert await until(lambda: any(x.endswith("Valor (spoke): Thursday it is.") for x in c.the.lines))
        await says(c, TOMS, then, 0.2)
        await settle(c.the, 8)
        await asyncio.sleep(1.0)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    nows = [now_of(p) for p in c.gemini.prompts]
    assert nows[1] == call.NOW_SPOKEN.format(name=TOM) + call.LEAD_NOTE
    assert nows[2:] == [call.NOW_LEAD.format(name=TOM)]
    assert said_texts(done_)[-1] == "Next is QA. Who runs it?" and not c.the.lead


def test_only_the_first_line_after_a_read_back_is_told_it_may_open_the_next_topic(
    dsn, team, quick, monkeypatch
):
    """Told on every turn while the next topic waited, the mind answered "What do you know about Logan?"
    and opened the next topic in one reply (the live Meet test, 2026-12-09)."""
    monkeypatch.setattr(call, "ACK_AFTER_S", 1.0)  # they speak inside the quiet the lead waits for

    async def go():
        c = await in_call(dsn, team, alone())
        c.gemini.minds += [["Thursday it is. ", ("settle", {"readback": "We ship Thursday.", "by": [TOM]})],
                           ["QA starts Monday."], ["Logan runs it."]]  # fmt: skip
        await says(c, TOMS, "We ship Thursday, that's decided.")
        for after, line in (
            ("Thursday it is.", "When does QA start?"),
            ("QA starts Monday.", "Who runs it?"),
        ):
            assert await until(lambda a=after: any(x.endswith(f"Valor (spoke): {a}") for x in c.the.lines))
            await says(c, TOMS, line, 0.2)
        await settle(c.the, 8)
        await finish(c)
        return c

    nows = [now_of(p) for p in run(go()).gemini.prompts]
    assert nows[1:3] == [call.NOW_SPOKEN.format(name=TOM) + call.LEAD_NOTE, call.NOW_SPOKEN.format(name=TOM)]


@pytest.mark.parametrize("case", ["cut off", "a group", "no decision"])
def test_no_lead_turn_after_a_read_back_cut_off_in_a_group_or_with_nothing_decided(dsn, team, quick, case):
    async def go():
        page = Page() if case == "a group" else alone()
        if case == "cut off":
            page.ahead, page.played = 30.0, 0.5
        c = await in_call(dsn, team, page)
        settle_ = (
            [] if case == "no decision" else [("settle", {"readback": "We ship Thursday.", "by": [TOM]})]
        )
        c.gemini.minds += [["Thursday it is. ", *settle_], ["Next is QA."]]
        await says(c, TOMS, "Valor, we ship Thursday, that's decided.")
        if case == "cut off":
            assert await until(lambda: c.the.out is not None)
            await talk(c.the, TOMS, 0.6)
        await asyncio.sleep(1.5)
        prompts = len(c.gemini.prompts)
        await finish(c)
        return prompts

    assert run(go()) == 1


# -- the say and the post, as the bridge checks them ------------------------------------


def test_a_say_names_its_turn_and_a_post_keeps_its_text_limits():
    async def check(action_type, payload):
        return await bridge.DECLARED[action_type].check(None, broker.Action(action_type, CODE, payload))

    assert run(check("meet.say", {"turn": "t1"})) is None
    assert run(check("meet.say", {"text": "Hello."})) is not None
    assert run(check("meet.send_message", {"text": "Hello."})) is None
    assert "empty" in run(check("meet.send_message", {"text": "  "}))
    assert "over a call's" in run(check("meet.send_message", {"text": "x" * 501}))


# -- after the call ------------------------------------------------------------------


def test_the_store_files_are_what_yudame_tools_writes():
    """Fixtures written by Yudame Tools' own encoders (MeetingStore.save,
    the transcript and summary encoders, NoteFormat and TranscriptMerge)."""
    title = "Launch plan - Logan, Valor"
    segments = [
        {"speaker": "Logan", "start": 0.5, "end": 2.0, "text": "Valor, when do we ship?", "channel": "call"},
        {"speaker": "Valor Engels", "start": 3.1, "end": 4.2, "text": "We ship Monday.", "channel": "mic"},
        {"speaker": "Valor Engels", "start": 4.3, "end": 5.0, "text": "After QA.", "channel": "mic"},
        {"speaker": "Logan", "start": 3605.0, "end": 3610.5, "text": "Great *thanks*", "channel": "call"},
    ]
    summary = {"summary": "Shipping is Monday.", "decisions": ["Ship *Monday*"],
               "actions": [{"task": "Send the [notes]", "owner": "Logan"}, {"task": "Book QA"}]}  # fmt: skip
    start, end = datetime(2026, 11, 5, 10, tzinfo=UTC), datetime(2026, 11, 5, 10, 12, 30, tzinfo=UTC)
    meta = json.loads(call.meta_json(title, start, end, "GMT", segments))
    want = json.loads((FIXTURES / "meta.json").read_text())
    pairs = lambda u: {(u[i], json.dumps(u[i + 1])) for i in range(0, len(u), 2)}
    assert pairs(meta.pop("uploads")) == pairs(want.pop("uploads")) and meta == want
    assert json.loads(json.dumps(segments)) == json.loads((FIXTURES / "transcript.json").read_text())
    assert call.transcript_md(title, segments) == (FIXTURES / "transcript.md").read_text()
    assert call.notes_md(title, summary) == (FIXTURES / "notes.md").read_text()
    assert summary == json.loads((FIXTURES / "summary.json").read_text())


def test_after_the_call_gemini_summarises_the_recording_and_the_folder_appears_in_the_store_whole(
    dsn, team, quick
):
    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds.append(["Monday."])
        await says(c, LOGAN, "Valor, when do we ship?")
        await settle(c.the)
        store = c.the.store
        during = list(store.iterdir()) if store.exists() else []
        # Read at the save: the spec's repository and links, edited during the call.
        spec = Path(settings.projects_dir) / f"{team.project}.toml"
        spec.write_text(
            spec.read_text().replace('repo = "unused"', 'repo = "https://github.com/acme/app.git"')
            + 'links = { "ENG-" = "https://linear.app/acme/issue/ENG-" }\n'
        )
        await finish(c)
        rows = await bridges.rows(dsn, c.brief.id)
        return c, during, store, rows, await bridges.rows(dsn, c.the.id)

    c, during, store, rows, call_rows = run(go())
    assert during == []
    (folder,) = store.iterdir()
    title = "Launch plan - Logan, Tom, Valor"
    day = c.the.started_at.astimezone().strftime("%Y-%m-%d")
    assert folder.name == f"{c.the.started_at.astimezone().strftime('%Y-%m-%d %H%M')} {title}"
    doc = folder / f"{day} {title}.md"
    assert sorted(p.name for p in folder.iterdir()) == sorted(
        [
            "audio.m4a",
            "meta.json",
            "transcript.json",
            "transcript.md",
            "summary.json",
            "notes.md",
            doc.name,
        ]
    )
    assert not [p for p in store.parent.iterdir() if p.name.startswith(".valor-call-")]
    meta = json.loads((folder / "meta.json").read_text())
    assert meta["recording"] is False and meta["soundChecked"] and not meta["summaryPending"]
    assert meta["speakers"] == ["Logan", "Valor Engels"] and meta["title"] == title
    assert (folder / "transcript.md").read_text().startswith(f"# {title} - Transcript")
    pr = "[PR 12](https://github.com/acme/app/pull/12)"
    assert json.loads((folder / "summary.json").read_text())["summary"] == f"Shipping is Monday, after {pr}."
    notes = (folder / "notes.md").read_text()
    assert notes.startswith(f"# {title} - Notes") and pr in notes
    assert c.gemini.preps == ["The launch: two decisions open."]
    (got,) = c.gemini.summarised
    _, transcript, head = got
    assert head[4:8] == b"ftyp"  # an m4a
    assert "Logan (spoke): Valor, when do we ship?" in transcript and "Valor (spoke): Monday." in transcript
    assert doc.read_text() == (
        f"# {day} {title}\n\nGoogle Meet {CODE}\n\nShip [PR #12](https://github.com/acme/app/pull/12) and "
        "[ENG-633](https://linear.app/acme/issue/ENG-633).\n"
    )
    (ended,) = [
        r["payload"]
        for r in rows
        if r["type"] == "child.reported" and r["payload"]["about_key"].endswith(":ended")
    ]
    assert str(doc) in ended["text"] and "unchanged" in ended["text"]
    assert any(
        r["type"] == "gateway.charged" and r["payload"].get("model") == "gemini-3.1-pro-preview"
        for r in call_rows
    )


def test_a_call_is_titled_by_its_topic_and_the_first_names_of_those_in_it(dsn, team, quick):
    async def go():
        page = Page()
        page.people += [{"id": "devices/3", "name": "", "me": False},
                        {"id": "devices/4", "name": "Valor Engels", "me": False},
                        {"id": "devices/5", "name": "Logan Reyes", "me": False},
                        {"id": "devices/6", "name": "Mara Ode", "me": False}]  # fmt: skip
        c = await in_call(dsn, team, page=page, gemini=Gemini(notes={
            "topic": "Q4: launch/rollout\nplan", "summary": "s", "decisions": [], "actions": [], "markdown": "m"}))  # fmt: skip
        await until(lambda: "Mara" in c.the.first_names)
        await says(c, LOGAN, "Hello?")
        await settle(c.the)
        await finish(c)
        return c.the.store

    (folder,) = run(go()).iterdir()
    assert folder.name.endswith(" Q4 launch rollout plan - Logan, Tom, Mara, Valor")
    assert call.title(None, ["Valor"]) == "Valor call - Valor"
    assert call.title("x" * 80, ["Valor"]) == "x" * 60 + " - Valor"



def test_the_notes_list_each_decision_once_and_none_a_later_one_replaced(dsn, team, quick):
    """Call 5acb588089e0: the summary copied 9 of the 11 decisions the call
    recorded word for word, with no `restates`, and kept the one Tom
    corrected; the notes listed 20. Now a copy in any case or punctuation
    is left out, as is a restatement with its number and a `superseded`
    recorded one."""
    recorded = [f"We will do thing {n}." for n in range(1, 12)]
    notes = {"topic": "Tests", "summary": "s", "markdown": "m", "actions": [], "superseded": [1],
             "decisions": [*({"decision": d.upper().rstrip("."), "by": [TOM], "restates": 0} for d in recorded[1:10]),
                           {"decision": "Thing three, in other words", "by": [TOM], "restates": 3},
                           {"decision": "Book the room", "by": [TOM], "restates": 0}]}  # fmt: skip

    async def go():
        c = await in_call(dsn, team, alone(), gemini=Gemini(notes=notes))
        await says(c, TOMS, "Hello?")
        await settle(c.the)
        c.the.decided += [{"decision": d, "by": [TOM], "at": "00:01", "settles": [], "source": "s"} for d in recorded]
        await finish(c)
        return c.the.store

    (folder,) = run(go()).iterdir()
    assert json.loads((folder / "summary.json").read_text())["decisions"] == [*recorded[1:], "Book the room"]
    assert "restates" in call.SUMMARY_SCHEMA["properties"]["decisions"]["items"]["required"]
    assert "superseded" in call.SUMMARY_SCHEMA["required"]

def test_references_become_links_and_nothing_else_does():
    repo, links = "https://github.com/acme/app.git", {"ENG-": "https://linear.app/acme/issue/ENG-"}
    pull, issue = "https://github.com/acme/app/pull/", "https://github.com/acme/app/issues/"
    got = call.linked("PR 12, PR #13, pull request 14, issue 7, issue #8 and ENG-633.", repo, links)
    assert got == (f"[PR 12]({pull}12), [PR #13]({pull}13), [pull request 14]({pull}14), [issue 7]({issue}7), "
                   f"[issue #8]({issue}8) and [ENG-633](https://linear.app/acme/issue/ENG-633).")  # fmt: skip
    kept = (
        "#1 priority, [PR 12](https://x.test/12), <https://x.test/PR3>, https://x.test/a#12, `PR 5`, XENG-1"
    )
    assert call.linked(kept, repo, links) == kept
    assert call.linked("PR 12 and ENG-1", "https://gitlab.com/acme/app", {}) == "PR 12 and ENG-1"
    assert call.linked("PR 12", None, {}) == "PR 12"


def test_the_spec_loads_links_and_refuses_a_malformed_one():
    from core import workspace

    base = {"name": "x", "repo": "r", "kind": "plain", "suite": "true"}
    links = {"ENG-": "https://linear.app/acme/issue/ENG-"}
    assert workspace.Spec.from_dict({**base, "links": links}).links == links
    assert workspace.Spec.from_dict(base).links == {}
    for bad in ({"ENG-": 3}, {"ENG-": "linear.app/x"}, ["ENG-"]):
        with pytest.raises(workspace.Refused, match="links"):
            workspace.Spec.from_dict({**base, "links": bad})


def test_a_call_whose_spec_does_not_load_links_nothing(dsn, team):
    async def go():
        _, the = await a_call_of(dsn, team, Page(), Gemini())
        (Path(settings.projects_dir) / f"{team.project}.toml").write_text("not = [toml")
        broken = the._links()
        the.project = None
        return broken, the._links()

    assert run(go()) == ((None, {}), (None, {}))


def test_a_failed_summary_is_named_in_the_report_and_no_other_is_written(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team, gemini=Gemini(notes=RuntimeError("quota")))
        await says(c, LOGAN, "Hello?")
        await settle(c.the)
        await finish(c)
        return await bridges.rows(dsn, c.brief.id)

    rows = run(go())
    (ended,) = [
        r["payload"]
        for r in rows
        if r["type"] == "child.reported" and r["payload"]["about_key"].endswith(":ended")
    ]
    assert "Gemini could not summarise it (RuntimeError: quota; the call's files are kept in" in ended["text"]
    assert "write no summary of your own" in ended["text"]
    assert "Its transcript, where any task given in the call is: `valor-record call" in ended["text"]


def test_what_a_call_decided_becomes_dated_facts_of_its_project_and_the_report_says_to_carry_them(
    dsn, team, quick
):
    """Tom, 2026-11-19: what a call settled lives with the project's other
    PM data. Each decision in Gemini's summary is a `decision` fact of the
    call's project, dated the call and citing it, about the deciders the
    project knows as people; the end report lists them and says to carry
    them; `call.ended` keeps the title and the notes the search reads.
    With memory off, the report lists them as not recorded."""
    from core import memory, workspace

    notes = {"topic": "Launch plan", "summary": "Shipping is Monday.", "markdown": "m", "actions": [],
             "decisions": [{"decision": "Ship Monday", "by": ["Rowan Vale", "Mara Ode"]},
                           {"decision": "Drop the beta", "by": []}, {"decision": " ", "by": []}]}  # fmt: skip

    async def a_call():
        c = await in_call(dsn, team, gemini=Gemini(notes=notes))
        await says(c, LOGAN, "Valor, when do we ship?")
        await settle(c.the)
        await finish(c)
        rows = await bridges.rows(dsn, c.brief.id)
        (ended,) = [r["payload"] for r in rows if r["type"] == "child.reported"
                    and r["payload"]["about_key"].endswith(":ended")]  # fmt: skip
        (kept,) = [r["payload"] for r in await bridges.rows(dsn, c.the.id) if r["type"] == "call.ended"]
        return c, ended["text"], kept

    async def go():
        spec = workspace.Spec.load(team.project)
        async with await db.connect(dsn) as conn:
            await memory.fact_write(conn, spec, [{"op": "entity", "kind": "person", "name": "Rowan Vale"}])
        c, text, kept = await a_call()
        async with await db.connect(dsn) as conn:
            facts = (await memory.facts_read(conn, spec, {"kind": "decision"}))["facts"]
        return c, text, kept, facts

    memory.reset()
    try:
        c, text, kept, facts = run(go())
    finally:
        memory.reset()
    day = c.the.started_at.strftime("%Y-%m-%d")
    by_claim = {f["claim"]: f for f in facts}
    # Every test project's repo is "unused", so other calls' decisions share the store.
    assert {"Ship Monday (decided by Rowan Vale, Mara Ode)", "Drop the beta"} <= set(by_claim)
    assert not [c for c in by_claim if not c.strip()]
    ship = by_claim["Ship Monday (decided by Rowan Vale, Mara Ode)"]
    assert (
        ship["since"].startswith(day)
        and ship["about"] == ["Rowan Vale"]
        and by_claim["Drop the beta"]["about"] == []
    )
    assert (
        ship["source"] == f"Meet call {CODE} {c.the.started_at.astimezone().strftime('%Y-%m-%d')}, "
        "Launch plan - Logan, Tom, Valor"
    )
    assert "now facts of the project (kind decision): carry each that changes a backlog item" in text
    assert f"- Ship Monday (fact {ship['fact']})" in text and "- Drop the beta (fact " in text
    assert kept["title"] == "Launch plan - Logan, Tom, Valor"
    assert kept["notes"] == "Shipping is Monday.\nShip Monday\nDrop the beta"


def test_a_decision_settled_in_the_call_is_a_fact_before_it_ends_and_its_record_lists_it_once(
    dsn, team, quick
):
    """P-041: a decision is recorded the moment it is settled, a fact of the
    project citing the open decisions it settles, about whoever decided (in
    a 1:1, with no `by`, the one other person). The summary is told what was
    recorded; the end lists it in notes.md, summary.json and the report,
    and one the summary restates in other words (`restates`) is not written
    twice (the 2026-11-25 case: one decision under two labels)."""
    from core import memory, workspace

    notes = {"topic": "Shed", "summary": "The shed.", "markdown": "m", "actions": [],
             "decisions": [{"decision": "The shed goes teal, not green", "by": ["Logan"], "restates": 1},
                           {"decision": "Order the teal paint by Friday", "by": []}]}  # fmt: skip

    async def go():
        spec = workspace.Spec.load(team.project)
        async with await db.connect(dsn) as conn:
            await memory.fact_write(conn, spec, [{"op": "entity", "kind": "person", "name": "Logan"}])
        page = Page()
        page.people = page.people[:2]  # a 1:1 with Logan
        c = await in_call(dsn, team, page, gemini=Gemini(notes=notes))
        c.gemini.minds += [
            [("settle", {"ids": ["t1/q1"], "readback": "Paint the shed teal."})],
            ["Teal it is."],
        ]
        await says(c, LOGAN, "Let's paint the shed teal.")
        assert await until(lambda: c.the.decided and c.the.decided[0].get("fact"))
        async with await db.connect(dsn) as conn:
            during = (await memory.facts_read(conn, spec, {"kind": "decision"}))["facts"]
        await settle(c.the)
        store = c.the.store
        await finish(c)
        rows = await bridges.rows(dsn, c.brief.id)
        (ended,) = [r["payload"] for r in rows if r["type"] == "child.reported"
                    and r["payload"]["about_key"].endswith(":ended")]  # fmt: skip
        async with await db.connect(dsn) as conn:
            after = (await memory.facts_read(conn, spec, {"kind": "decision"}))["facts"]
        return c, during, after, ended["text"], store

    memory.reset()
    try:
        c, during, after, text, store = run(go())
    finally:
        memory.reset()
    claim = "Paint the shed teal. (decided by Logan) (settles t1/q1)"
    (fact,) = [f for f in during if f["claim"] == claim]
    assert fact["about"] == ["Logan"]
    assert [f["claim"] for f in after].count(claim) == 1 and not [
        f for f in after if "goes teal" in f["claim"]
    ]
    assert "Order the teal paint by Friday" in {f["claim"] for f in after}
    assert c.gemini.recorded == ["1. Paint the shed teal."]
    (folder,) = store.iterdir()
    assert json.loads((folder / "summary.json").read_text())["decisions"] == [
        "Paint the shed teal.", "Order the teal paint by Friday"]  # fmt: skip
    assert "Paint the shed teal." in (folder / "notes.md").read_text()
    assert (
        f"- Paint the shed teal. (fact {fact['fact']})" in text
        and "- Order the teal paint by Friday (fact " in text
    )
    assert "The shed goes teal" not in text


def test_a_decision_whose_fact_failed_in_the_call_is_written_at_its_end(dsn, team, quick, monkeypatch):
    """A fact write that fails mid-call leaves the decision in the state
    with no fact; the end writes it with the summary's others."""
    from core import memory

    real, calls = memory.fact_write, []

    async def flaky(conn, spec, writes, **kw):
        calls.append([w["claim"] for w in writes])
        if len(calls) == 1:
            raise memory.Unavailable("the memory store could not be reached (down)")
        return await real(conn, spec, writes, **kw)

    monkeypatch.setattr(memory, "fact_write", flaky)
    notes = {"topic": "Gate", "summary": "s", "markdown": "m", "actions": [], "decisions": []}

    async def go():
        c = await in_call(dsn, team, gemini=Gemini(notes=notes))
        c.gemini.minds += [
            [("settle", {"readback": "Fix the gate hinge first.", "by": ["Tom Counsell"]})],
            ["Noted."],
        ]
        await says(c, TOMS, "Valor, fix the gate hinge first.")
        assert await until(lambda: len(calls) == 1)
        await settle(c.the)
        await finish(c)
        rows = await bridges.rows(dsn, c.brief.id)
        (ended,) = [r["payload"] for r in rows if r["type"] == "child.reported"
                    and r["payload"]["about_key"].endswith(":ended")]  # fmt: skip
        return c, ended["text"]

    memory.reset()
    try:
        c, text = run(go())
    finally:
        memory.reset()
    assert calls == [["Fix the gate hinge first. (decided by Tom Counsell)"]] * 2
    assert (
        c.the.decided[0]["fact"] and f"- Fix the gate hinge first. (fact {c.the.decided[0]['fact']})" in text
    )


def test_a_turn_valor_spoke_asks_the_worker_for_an_update_and_one_that_said_nothing_does_not(
    dsn, team, quick
):
    """P-041: the state is updated after every exchange; a silent turn is none."""
    updates = []

    async def preparer(prompt):
        updates.append(prompt)
        return "Topics: the shed, then the gate."

    async def go():
        starts = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
        c = await in_call(dsn, team, alone(), preparer=preparer, starts=starts)
        assert await until(lambda: c.the.topics)
        await settle(c.the)
        first = len(updates)
        await says(c, TOMS, "Hm.")  # the mind writes nothing
        await settle(c.the)
        silent = len(updates)
        c.gemini.minds.append(["The shed is next."])
        await says(c, TOMS, "What's next?")
        await settle(c.the)
        await finish(c)
        return first, silent, len(updates)

    first, silent, spoke = run(go())
    assert first == silent == 1 and spoke == 2


NOT_SENT = "It has not gone to the client yet. No, we're not sending that email."


def line_of(prompt, words):
    """The number an update's prompt gives the line holding `words`."""
    return next(re.match(r"#(\d+) ", x)[1] for x in prompt.splitlines() if words in x and x.startswith("#"))


async def an_invited_call(dsn, team, preparer, **kw):
    starts = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
    c = await in_call(dsn, team, preparer=preparer, starts=starts, **kw)
    await settle(c.the)
    return c


def test_a_settle_written_with_its_readback_in_one_round_is_done(dsn, team, quick):
    """The reply's first sound commits the turn as its words stream; the
    tool calls of that round were held after it, and never done: the
    decision was spoken and not recorded."""

    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds.append([("settle", {"readback": "We ship Thursday.", "by": [TOM]}), "Thursday it is."])
        await says(c, TOMS, "Valor, we ship Thursday, that's decided.")
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert [d["decision"] for d in c.the.decided] == [
        "We ship Thursday."
    ] and "We ship Thursday." in c.page.posts


def test_talk_without_valor_asks_for_an_update_over_every_line_since_the_last(dsn, team, quick, monkeypatch):
    """Call 601475057f23 (2026-11-30): the state was updated only after Valor
    spoke, and read the last 40 lines: 31 minutes of talk went into no
    update, and the one after said "I have no transcript from 3:38 to
    25:31". Every `UPDATE_LINES` lines ask for one, over all of them."""
    monkeypatch.setattr(call, "UPDATE_LINES", 25)
    updates = []

    async def preparer(prompt):
        updates.append(prompt)
        if "Line 0 of the talk" in prompt:
            await asyncio.sleep(0.5)  # lines are heard while it runs
        return "Topics: the reports."

    async def go():
        c = await an_invited_call(dsn, team, preparer)
        first = len(updates)
        await push(c.ears, *[m for n in range(24) for m in ended(f"Line {n} of the talk among themselves.")])
        assert await until(lambda: any("Line 0 of the talk" in u for u in updates))
        await push(c.ears, *[m for n in range(5) for m in ended(f"Then {n}.")])  # heard as it runs: no second
        assert await until(lambda: c.the.upto)  # the update kept
        await settle(c.the, 6)
        await finish(c)
        return c, first

    c, first = run(go())
    assert len(updates) == first + 1 and not c.gemini.prompts  # lines heard while it ran asked for no second
    for n in range(24):
        assert f"Line {n} of the talk among themselves." in updates[-1]
    assert "Line 0 of the talk" not in c.the.topics and c.the.upto == 25


def test_a_decision_said_without_valors_name_is_recorded_from_the_update_citing_its_line(
    dsn, team, quick, monkeypatch
):
    """Call 601475057f23 (2026-11-30): Tom decided, to the room, that the
    email was not going to the client; no turn of Valor's settled it, and
    nothing was recorded all call. The update names it by the line it was
    said in; it is in the state, a fact of the project and posted."""
    monkeypatch.setattr(call, "UPDATE_LINES", 1)

    async def preparer(prompt):
        if NOT_SENT not in prompt:
            return "Topics: the email to the client, open."
        return f"Topics: the email to the client.\nDecided: #{line_of(prompt, NOT_SENT)}: The email to the client is not sent."

    async def go():
        c = await an_invited_call(dsn, team, preparer)
        await says(c, LOGAN, "So did the email go to the client?")
        await says(c, TOMS, NOT_SENT)
        await settle(c.the, 6)
        await finish(c)
        return c

    c = run(go())
    assert [(d["decision"], d["by"]) for d in c.the.decided] == [
        ("The email to the client is not sent.", [TOM])
    ]
    assert c.the.decided[0].get("fact")  # a fact of the project
    assert c.the.decided[0]["source"].startswith(f"Meet call {CODE} ")
    assert "The email to the client is not sent." in c.page.posts
    assert "Decided:" not in c.the.topics and "Decided in this call" in c.the.state()
    assert not c.gemini.prompts


@pytest.mark.parametrize("cite", ["#1", "#99", "Logan"])
def test_an_update_decision_citing_no_persons_line_is_none(dsn, team, quick, monkeypatch, cite):
    """The worker's prose listed as decided a rule nobody had decided (call
    601475057f23, 2026-11-30): a `Decided:` line citing Valor's own line
    (#1, the join line), a line there is not, or none is no decision."""
    monkeypatch.setattr(call, "UPDATE_LINES", 2)

    async def preparer(prompt):
        n = "Logan" if cite == "Logan" else cite[1:]
        return f"Topics: the fallback rule.\nDecided: #{n}: The fallback rule applies."

    async def go():
        c = await an_invited_call(dsn, team, preparer)
        await says(c, LOGAN, "Could a fallback rule work for the few left over?")
        await says(c, TOMS, "I'm skeptical. I think we can avoid needing one.")
        await settle(c.the, 6)
        await finish(c)
        return c

    c = run(go())
    assert c.the.decided == [] and not any("The fallback rule applies." in p for p in c.page.posts)


def test_a_decision_valor_settled_is_not_recorded_again_from_the_update(dsn, team, quick, monkeypatch):
    """Call 601475057f23 (2026-11-30 04:02 UTC): Tom decided to the room,
    then asked Valor by name; the mind settles what was decided since its last
    reply, and the update naming the same line records nothing more."""
    monkeypatch.setattr(call, "UPDATE_LINES", 50)  # updated only after Valor spoke

    async def preparer(prompt):
        if NOT_SENT not in prompt:
            return "Topics: the email to the client, open."
        return f"Topics: the email.\nDecided: #{line_of(prompt, NOT_SENT)}: Nothing goes to the client."

    async def go():
        c = await an_invited_call(dsn, team, preparer)
        await says(c, TOMS, NOT_SENT)
        c.gemini.minds += [[("settle", {"readback": "The email to the client is not sent.", "by": [TOM]}),
                            "Noted: it is not sent. Nothing else blocks the reports."]]  # fmt: skip
        await says(c, TOMS, "So Valar, back to you. What is the blocker?")
        await settle(c.the, 6)
        await finish(c)
        return c

    c = run(go())
    assert [d["decision"] for d in c.the.decided] == ["The email to the client is not sent."]
    assert "since your last reply" in c.gemini.instructions[0]


def test_an_update_overtaken_by_a_settle_is_dropped_and_the_next_records_its_decision(
    dsn, team, quick, monkeypatch
):
    """An update written while a settle lands is dropped whole (it was
    written without that decision); the settle asks for another, over the
    same lines, and the decision said without Valor's name comes in that."""
    monkeypatch.setattr(call, "UPDATE_LINES", 1)
    gate, calls, held = asyncio.Event(), [], []

    async def preparer(prompt):
        calls.append(prompt)
        if NOT_SENT not in prompt:
            return "Topics: open."
        if not held:
            held.append(prompt)
            await gate.wait()
        return (
            f"Topics: the email.\nDecided: #{line_of(prompt, NOT_SENT)}: The email to the client is not sent."
        )

    async def go():
        c = await an_invited_call(dsn, team, preparer)
        await says(c, LOGAN, "So did the email go to the client?")
        await says(c, TOMS, NOT_SENT)
        assert await until(lambda: held)  # the update over Tom's words, held
        c.gemini.minds += [
            [("settle", {"readback": "Logan books QA for Friday.", "by": ["Logan"]}), "Noted."]
        ]
        await says(c, LOGAN, "Valor, I'll book QA for Friday, that's decided.")
        assert await until(lambda: len(c.the.decided) == 1)
        gate.set()
        assert await until(lambda: len(c.the.decided) == 2)
        await settle(c.the, 8)
        await finish(c)
        return c, calls

    c, calls = run(go())
    assert [d["decision"] for d in c.the.decided] == [
        "Logan books QA for Friday.",
        "The email to the client is not sent.",
    ]
    assert NOT_SENT in calls[-1]


def test_a_long_state_reaches_every_turn_whole_and_the_call_so_far_is_cut_instead(dsn, team):
    """A state over a quarter of `CALL_SO_FAR` is in each turn whole, beside
    the newest of the call so far."""
    topics = (
        "\n".join(f"- Topic {i}: open; " + "detail " * 40 for i in range(60)) + "\n- The last topic: open."
    )
    assert len(topics) > call.CALL_SO_FAR // 4

    async def go():
        _, the = await a_call_of(dsn, team, Page(), Gemini())
        the.topics = topics
        the.lines = [f"[00:{i % 60:02d}] Logan (spoke): line {i} " + "word " * 30 for i in range(400)]
        return the.prompt(call.Turn("t", "answer", False, None))

    prompt = run(go())
    assert topics in prompt and the_last(prompt) and len(prompt) <= call.CALL_SO_FAR + 1000


def the_last(prompt):
    return "line 399 " in prompt and "line 0 " not in prompt


def test_with_memory_off_the_report_lists_what_the_call_decided_as_not_recorded(
    dsn, team, quick, monkeypatch
):
    from core import memory

    notes = {"topic": "Launch plan", "summary": "s", "markdown": "m", "actions": [],
             "decisions": [{"decision": "Ship Monday", "by": []}, {"decision": "Drop the beta"}]}  # fmt: skip
    monkeypatch.setattr(memory, "on", lambda: False)

    async def go():
        c = await in_call(dsn, team, gemini=Gemini(notes=notes))
        await says(c, LOGAN, "Valor, when do we ship?")
        await settle(c.the)
        await finish(c)
        rows = await bridges.rows(dsn, c.brief.id)
        (ended,) = [r["payload"] for r in rows if r["type"] == "child.reported"
                    and r["payload"]["about_key"].endswith(":ended")]  # fmt: skip
        return ended["text"]

    off = run(go())
    assert "Decided in the call, not recorded as facts (memory is off on this Mac); record each with" in off
    assert "- Ship Monday\n- Drop the beta" in off


def test_the_summary_uploads_the_recording_and_sends_it_with_the_transcript(tmp_path):
    class Files:
        def __init__(self):
            self.deleted = []

        async def upload(self, file, config):
            self.file = file
            return SimpleNamespace(name="files/1", state=SimpleNamespace(name="ACTIVE"))

        async def get(self, name):
            raise AssertionError("not processing")

        async def delete(self, name):
            self.deleted.append(name)

    class Models:
        async def generate_content(self, model, contents, config):
            self.model, self.contents = model, contents
            return SimpleNamespace(text=json.dumps({"summary": "s", "decisions": [], "actions": [], "markdown": "m"}),
                                   usage_metadata=types.UsageMetadata(prompt_token_count=10))  # fmt: skip

    files, models = Files(), Models()
    gemini = call.Gemini.__new__(call.Gemini)
    gemini.client = SimpleNamespace(aio=SimpleNamespace(files=files, models=models))
    audio_file = tmp_path / "audio.m4a"
    audio_file.write_bytes(b"x")
    notes, usage = run(gemini.summarise(audio_file, "[0:01] Logan (spoke): hi", "The launch."))
    assert files.file == str(audio_file) and files.deleted == ["files/1"]
    assert models.model == "gemini-3.1-pro-preview" and models.contents[0].name == "files/1"
    assert models.contents[1].endswith(
        "before the call:\nThe launch.\n\nDecided and recorded during the call, numbered:\n(none)\n\n"
        "The transcript:\n[0:01] Logan (spoke): hi"
    )
    assert notes["markdown"] == "m" and usage == {"prompt_token_count": 10}


def test_a_missing_google_key_is_named_and_its_value_never_printed(tmp_path):
    from core import credentials

    with pytest.raises(credentials.MissingKey, match="GOOGLE_API_KEY") as got:
        credentials.read_key(tmp_path / "google-key", call.GOOGLE_KEY, "google-key")
    assert "google-key" in str(got.value)


def test_google_key_reads_the_key_from_1password_into_the_key_file(tmp_path, monkeypatch, capsys):
    """`python -m core google-key` reads `settings.google_key_ref` with
    `op`, on the vault `.env`'s service-account token when the environment
    has none, and prints only whether it wrote it."""
    from core import __main__ as kernel
    from tests import bridges as b

    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "op").write_text(
        '#!/bin/sh\n[ "$1 $2" = "read op://Yudame Secrets/k1/credential" ] && [ "$OP_SERVICE_ACCOUNT_TOKEN" = ops_t ] '
        "&& echo AQ.secret-value && exit 0\nexit 1\n"
    )
    (bin_ / "op").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:/usr/bin:/bin")
    monkeypatch.delenv("OP_SERVICE_ACCOUNT_TOKEN", raising=False)
    (tmp_path / ".env").write_text("OP_SERVICE_ACCOUNT_TOKEN=ops_t\n")
    keyfile = tmp_path / "keys" / "google-key"
    monkeypatch.setattr(type(kernel.settings), "google_keyfile", property(lambda _: str(keyfile)))
    with b.configure(vault_env=str(tmp_path / ".env"), google_key_ref="op://Yudame Secrets/k1/credential"):
        for argv in (["google-key"], ["google-key", "--ref", "op://Yudame Secrets/gone/credential"]):
            monkeypatch.setattr(sys, "argv", ["python -m core", *argv])
            kernel.main()
    out = capsys.readouterr().out
    assert out.splitlines() == [
        "GOOGLE_API_KEY (from op://Yudame Secrets/k1/credential): written",
        "GOOGLE_API_KEY (from op://Yudame Secrets/gone/credential): missing",
    ]
    assert "secret" not in out and oct(keyfile.stat().st_mode & 0o777) == "0o600"
    from core import credentials

    assert credentials.read_key(keyfile, call.GOOGLE_KEY, "google-key") == "AQ.secret-value"


# -- the call's life -----------------------------------------------------------


def test_a_call_that_fails_logs_its_traceback_with_the_missing_files_path(dsn, team, capsys):
    class Missing(Page):
        async def open(self, url, port):
            raise FileNotFoundError(2, "No such file or directory", "/gone/front")

    async def go():
        _, the = await a_call_of(dsn, team, Missing(), Gemini())
        return await asyncio.wait_for(the.run(), 10)

    reason = run(go())
    out = capsys.readouterr().out
    assert reason.startswith("Valor's call process failed: FileNotFoundError")
    assert "Traceback" in out and "/gone/front" in out and "in run" in out


def test_a_stop_leaves_within_seconds_drops_the_workers_question_and_ends_the_call_once(dsn, team, quick):
    async def go():
        hold = asyncio.Event()

        async def worker(question):
            await hold.wait()
            raise tasks.TaskStopped(question)

        c = await in_call(dsn, team, worker=worker)
        c.the.questions.put_nowait("What broke?")
        await asyncio.sleep(0.1)
        start = asyncio.get_running_loop().time()
        async with await db.connect(dsn) as conn:
            await tasks.stop(conn, c.the.id, reason="enough", by="tom", via="chat")
        hold.set()
        reason = await asyncio.wait_for(c.running, 10)
        took = asyncio.get_running_loop().time() - start
        return c, reason, took, await bridges.rows(dsn, c.the.id)

    c, reason, took, rows = run(go())
    assert reason == "the call was stopped" and took < 5 and c.page.left
    (ended,) = [r["payload"] for r in rows if r["type"] == "call.ended"]
    assert ended["stopped"] and ended["unanswered"] == ["What broke?"]
    assert not c.gemini.summarised and not c.the.store.exists()  # a stop keeps no recording


def test_valor_leave_from_tom_leaves_and_from_anyone_else_does_not(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team)
        await says(c, LOGAN, "Valor, leave.")
        await settle(c.the)
        before = c.the.leaving.is_set()
        c.the.chat(TOMS, "Thanks Valor, you can leave now.")
        reason = await asyncio.wait_for(c.running, 10)
        return before, reason, await bridges.rows(dsn, c.the.id)

    before, reason, rows = run(go())
    assert before is False and reason == "Tom asked Valor to leave"
    kinds = [r["type"] for r in rows]
    assert kinds.count("call.ended") == 1 and "task.ended" in kinds


def test_valor_leave_spoken_by_tom_leaves(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team)
        await says(c, TOMS, "Okay Valor, please leave the call.")
        return await asyncio.wait_for(c.running, 10)

    assert run(go()) == "Tom asked Valor to leave"


def test_a_late_worker_answer_goes_in_the_report_once(dsn, team, quick):
    async def go():
        gate = asyncio.Event()

        async def worker(question):
            await gate.wait()
            return "The import."

        c = await in_call(dsn, team, worker=worker)
        c.the.questions.put_nowait("What shipped?")
        await asyncio.sleep(0.1)
        c.page.status = "ended"
        await asyncio.sleep(0.3)
        gate.set()
        await asyncio.wait_for(c.running, 10)
        return c.page, await bridges.rows(dsn, c.brief.id)

    page, rows = run(go())
    assert page.posts == [call.JOIN_LINE]
    (ended,) = [
        r["payload"]
        for r in rows
        if r["type"] == "child.reported" and r["payload"]["about_key"].endswith(":ended")
    ]
    assert ended["text"].count("The import.") == 1 and "the call ended" in ended["text"]


async def ended_alone(dsn, team, page) -> tuple[str, list[dict], list[dict]]:
    """A call on `page` run to its end: its reason, the call session's rows
    and the asking session's `call` reports."""
    brief, the = await a_call_of(dsn, team, page, Gemini())
    reason = await asyncio.wait_for(the.run(), 10)
    return reason, await bridges.rows(dsn, the.id), await test_meet.reports(dsn, brief.id)


def never_in(rows, got) -> dict:
    """A call Valor never got into: no `call.joined`, no `link` report; its
    ended report, which says not to post the link and names no summary."""
    assert not any(r["type"] == "call.joined" for r in rows)
    assert [r["about_key"].rsplit(":", 1)[1] for r in got if r["kind"] == "call"] == ["joining", "ended"]
    ended = got[-1]
    assert (
        ended["text"].startswith("Valor could not join the Meet ")
        and "Do not post its link." in ended["text"]
    )
    assert "summary" not in ended["text"] and "valor-record call" not in ended["text"]
    return ended


def test_a_call_not_let_in_ends_saying_so_and_reports_no_link(dsn, team, quick):
    page = Page()
    page.status = "denied"
    reason, rows, got = run(ended_alone(dsn, team, page))
    assert reason == "Valor was not let in" and page.posts == []
    assert "Valor was not let in" in never_in(rows, got)["text"]


def test_the_link_is_reported_only_after_meets_join(dsn, team, quick):
    """Tom, 2026-11-13: "don't share a meet link if it doesn't work!" """
    gate = asyncio.Event()

    class Slow(Page):
        async def join(self):
            await gate.wait()

    async def go():
        c_page = Slow()
        brief, the = await a_call_of(dsn, team, c_page, Gemini())
        running = asyncio.create_task(the.run())
        await asyncio.sleep(0.3)
        before = await test_meet.reports(dsn, brief.id)
        gate.set()
        assert await until(lambda: call.JOIN_LINE in c_page.posts)
        after = await test_meet.reports(dsn, brief.id)
        the.leave("done")
        await asyncio.wait_for(running, 15)
        return before, after, await bridges.rows(dsn, the.id), await test_meet.reports(dsn, brief.id)

    before, after, rows, got = run(go())
    assert [r["about_key"].rsplit(":", 1)[1] for r in before if r["kind"] == "call"] == ["joining"]
    (link,) = [r for r in after if r["about_key"].endswith(":link")]
    assert link["text"].startswith("Valor is in the Meet: https://meet.google.com/") and at(1) in link["text"]
    assert [r["type"] for r in rows].count("call.joined") == 1
    assert [r["about_key"].rsplit(":", 1)[1] for r in got if r["kind"] == "call"] == [
        "joining",
        "link",
        "ended",
    ]
    assert got[-1]["text"].startswith("The call https://meet.google.com/")


class AtSignIn(Page):
    """Meet at Google's sign-in until Valor signs itself in, when `renews`."""

    def __init__(self, renews=False, why="Valor's Google login could not be read from 1Password"):
        super().__init__()
        self.renews, self.signed, self.done, self.why = renews, False, [], why

    async def join(self):
        self.done.append("join")
        if not self.signed:
            from bridges import meet

            raise meet.SignInNeeded("https://accounts.google.com/v3/signin/confirmidentifier")

    async def renew(self, back):
        self.done.append(("renew", back))
        self.signed = self.renews
        return None if self.renews else self.why


def test_a_call_meet_keeps_on_googles_sign_in_ends_naming_the_mac_and_the_command(dsn, team, quick, capsys):
    """The Delta, 2026-11-13: "Verify it's you" where Meet's join screen
    was, and no login of Valor's in 1Password to pass it with."""
    page = AtSignIn()
    reason, rows, got = run(ended_alone(dsn, team, page))
    assert reason == (
        f"Valor could not sign in to Google as valor@yuda.me on {settings.machine}: {page.why}; at that Mac run: "
        f"{google.SIGN_IN}"
    )
    assert page.posts == [] and "confirmidentifier" in capsys.readouterr().out
    assert page.done == ["join", ("renew", page.url)]
    ended = never_in(rows, got)
    assert settings.machine in ended["text"] and google.SIGN_IN in ended["text"]


class Renewing(AtSignIn):
    """`AtSignIn` whose renewal is the real one (`bridges.meet.Page.renew`)."""

    async def renew(self, back):
        from bridges import meet

        self.done.append(("renew", back))
        return await meet.Page.renew(self, back)


def test_a_call_on_a_profile_chrome_signed_out_with_1password_unread_says_so_not_verify(
    dsn, team, quick, tmp_path
):
    """The Charlie, 2026-12-02 (call after fac6be4f62db): a Chrome started
    over plain ssh dropped the profile's cookies, and there the vault's
    token cannot be read; the join said Google wanted the sign-in
    verified again, which it never asked."""
    page = Renewing()  # no login read (conftest's `no_google_login`), as over ssh
    page.profile, page.account, page.page = str(tmp_path / "cookies-dropped"), None, None
    reason, rows, got = run(ended_alone(dsn, team, page))
    why = f"its Google login could not be read from 1Password on {settings.machine}"
    assert reason == (
        f"Valor could not sign in to Google as valor@yuda.me on {settings.machine}: {why}; at that Mac run: "
        f"{google.SIGN_IN}"
    )
    assert "verified again" not in reason and page.done == [("renew", page.url)]
    assert why in never_in(rows, got)["text"]


def test_a_call_whose_second_renewal_leaves_it_on_googles_sign_in_says_so(dsn, team, quick):
    class StillAtSignIn(AtSignIn):
        async def renew(self, back):
            self.done.append(("renew", back))  # passed, but Meet sends it back to Google's sign-in

    page = StillAtSignIn()
    reason, _rows, _got = run(ended_alone(dsn, team, page))
    assert reason.startswith(
        f"Valor could not sign in to Google as valor@yuda.me on {settings.machine}: Meet "
    )
    assert page.done == ["join", ("renew", page.url), "join"]


def test_a_call_valor_signs_itself_in_to_joins_and_reports_its_link(dsn, team, quick, capsys):
    async def go():
        c = await in_call(dsn, team, AtSignIn(renews=True))
        rows = await bridges.rows(dsn, c.the.id)
        await finish(c)
        return c.page, rows, await test_meet.reports(dsn, c.brief.id)

    page, rows, got = run(go())
    assert page.done == ["join", ("renew", page.url), "join"]
    assert any(r["type"] == "call.joined" for r in rows) and any(
        r["about_key"].endswith(":link") for r in got
    )
    assert "signed in to Google again from 1Password" in capsys.readouterr().out


def test_a_profile_google_signed_out_is_signed_in_before_the_join(dsn, team, quick, tmp_path):
    """The Alpha and the Bravo: a profile with no account, which Meet
    shows its guest screen, never Google's sign-in."""
    page = AtSignIn(renews=True)
    page.profile = str(tmp_path / "never-signed-in")

    async def go():
        c = await in_call(dsn, team, page)
        await finish(c)

    run(go())
    assert page.done == [("renew", page.url), "join"]


def test_meet_refusing_a_signed_in_valor_says_so_and_reports_no_link(dsn, team, quick):
    from bridges import meet

    class Refusing(Page):
        async def join(self):
            raise meet.Refused("https://meet.google.com/abc-defg-hij")

    reason, rows, got = run(ended_alone(dsn, team, Refusing()))
    assert reason == "Meet would not let Valor in"
    never_in(rows, got)


def test_a_steer_of_the_call_is_posted_in_its_chat_not_copied_and_kept_for_every_turn(dsn, team, quick):
    """2026-11-18: a corrected answer from the chat session was only posted,
    and never reached the voice. A steer from before the call is neither."""

    async def go():
        page, gemini = Page(), Gemini()
        _, the = await a_call_of(dsn, team, page, gemini)
        async with await db.connect(dsn) as conn:
            await ledger.append(conn, the.id, "message.steered", {"text": "An old steer."})
        running = asyncio.create_task(the.run())
        assert await until(lambda: gemini.ears and the.ears is not None)
        assert await until(lambda: call.JOIN_LINE in page.posts)
        await asyncio.sleep(0.3)
        async with await db.connect(dsn) as conn:
            await ledger.append(
                conn, the.id, "message.steered", {"text": "Logan is running five minutes late."}
            )
        assert await until(lambda: len(page.posts) == 2)
        c = SimpleNamespace(the=the, page=page, gemini=gemini, running=running, ears=gemini.ears[-1])
        await says(c, TOMS, "Valor, where's Logan?")
        await settle(the)
        await finish(c)
        return c, await effects(dsn, the.id)

    c, done_ = run(go())
    assert c.page.posts[1] == "Logan is running five minutes late." and "An old steer." not in c.page.posts
    assert not any(e["type"] == "slack.send_message" for e in done_)
    steer = call.STEERED.format(text="Logan is running five minutes late.")
    assert (
        c.the.told == [steer]
        and c.gemini.prompts[0].count(steer) == 1
        and "An old steer." not in c.gemini.prompts[0]
    )


def test_a_question_the_chat_session_passes_on_goes_to_the_worker_unposted_and_is_noted(dsn, team, quick):
    """2026-11-18: the chat session hands a question asked in
    the call to the call's worker. A `look up:` steer is a worker turn, asked
    once even when Live asks it too; it is not posted, and its answer is
    given as one asked aloud, said and not posted in the call's chat (call session
    72084548bbab, 2026-12-11), copied to the thread alone, never under the steer's
    words, the chat session's note to Valor (call 601475057f23, 2026-11-30: "'Vala' is
    your name misheard" would have been the room's to read)."""
    asked = []

    async def worker(question):
        asked.append(question)
        return "212 signups."

    async def go():
        c = await in_call(dsn, team, worker=worker)
        async with await db.connect(dsn) as conn:
            await ledger.append(
                conn, c.the.id, "message.steered", {"text": "Look up: How many signups last week?"}
            )
        assert await until(lambda: c.the.say_next)
        c.gemini.minds += [[("ask", {"question": "How many signups last week?"})], ["212 last week."]]
        await says(c, LOGAN, "Valor, how many signups last week?")
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert asked == ["How many signups last week?"]
    assert not any("Look up" in p or "look up" in p or "How many" in p for p in c.page.posts)
    assert not any("212" in p for p in c.page.posts)
    # Given as one asked aloud: the next reply opens with it, then it is kept as answered.
    assert (
        call.SAY_ANSWER.format(question="How many signups last week?", answer="212 signups.")
        in c.gemini.prompts[0]
    )
    assert c.the.told == [call.SAID.format(question="How many signups last week?", answer="212 signups.")]


def test_a_stop_before_valor_is_let_in_leaves_within_seconds(dsn, team, quick):
    async def go():
        page = Page()
        page.status = "lobby"
        _, the = await a_call_of(dsn, team, page, Gemini())
        running = asyncio.create_task(the.run())
        await asyncio.sleep(0.5)
        start = asyncio.get_running_loop().time()
        async with await db.connect(dsn) as conn:
            await tasks.stop(conn, the.id, reason="never mind", by="tom", via="chat")
        reason = await asyncio.wait_for(running, 10)
        return reason, asyncio.get_running_loop().time() - start, page

    reason, took, page = run(go())
    assert reason == "the call was stopped" and took < 5 and page.posts == []


@pytest.mark.parametrize(
    ("status", "people", "why"),
    [
        ("removed", None, "Valor was removed from the call"),
        ("in", [{"id": "devices/9", "name": "Valor Engels", "me": True}], "no one else came"),
    ],
)
def test_removal_or_no_one_coming_ends_the_call_once(dsn, team, quick, monkeypatch, status, people, why):
    monkeypatch.setattr(call, "ALONE_S", 0.3)

    async def go():
        page = Page()
        if people is not None:
            page.people = people
        c = await in_call(dsn, team, page)
        page.status = status
        reason = await asyncio.wait_for(c.running, 10)
        return reason, await bridges.rows(dsn, c.the.id)

    reason, rows = run(go())
    assert reason == why and [r["type"] for r in rows].count("call.ended") == 1


ME = {"id": "devices/9", "name": "Valor Engels", "me": True}
BOT = {"id": "devices/7", "name": "Fathom Notetaker", "me": False}


def test_a_notetaker_is_no_person_so_with_tom_it_is_a_one_to_one_and_alone_with_it_the_call_leaves(
    dsn, team, quick, monkeypatch
):
    """Call 601475057f23 (2026-11-30) stayed in the Meet 23 minutes after everyone said goodbye:
    the Fathom notetaker still there counted as a person, so the room was never empty. A bot,
    told by its name, is in no count: with Tom it is his one-to-one, and alone with it Valor
    leaves as when everyone has left."""
    monkeypatch.setattr(call, "EMPTY_S", 0.3)

    async def go():
        c = await in_call(dsn, team)
        c.page.people = [ME, {"id": TOMS, "name": TOM, "me": False}, BOT]
        assert await until(lambda: c.the.present == {TOMS})
        c.gemini.minds.append(["Yes."])
        await says(c, TOMS, "Is the import done?")
        await settle(c.the)
        c.page.people = [ME, BOT]
        reason = await asyncio.wait_for(c.running, 10)
        return c, reason

    c, reason = run(go())
    assert now_of(c.gemini.prompts[0]) == call.NOW_SPOKEN.format(name=TOM)
    assert c.gemini.prompts[0].startswith(f"Only {TOM} is here with you")
    assert reason == "everyone else had left"


def test_a_call_only_a_notetaker_came_to_is_one_no_one_came_to(dsn, team, quick, monkeypatch):
    monkeypatch.setattr(call, "ALONE_S", 0.3)

    async def go():
        page = Page()
        page.people = [ME, BOT, {"id": "devices/8", "name": "Otter.ai", "me": False}]
        _brief, the = await a_call_of(dsn, team, page, Gemini())
        return await asyncio.wait_for(the.run(), 10)

    assert run(go()) == "no one else came"


@pytest.mark.parametrize("name", ["Tom Counsell", "Ottervale Lee", "Logan Reyes", "Fathoms Deep"])
def test_a_person_is_never_taken_for_a_notetaker(name):
    assert not call.NOTETAKER.search(name)


@pytest.mark.parametrize("name", ["Fathom Notetaker", "Otter.ai", "Fireflies.ai Notetaker", "Read.ai meeting notes",
                                  "tl;dv Recorder", "Jamie's Notetaker"])  # fmt: skip
def test_each_notetaker_named_is_one(name):
    assert call.NOTETAKER.search(name)


def test_down_to_16k_keeps_a_tone_across_frames():
    down = call.Down()
    t = np.arange(48000) / 48000
    tone = np.sin(2 * np.pi * 440 * t).astype(np.float32)
    out = np.concatenate([down(tone[i : i + 480], 48000) for i in range(0, 48000, 480)])
    assert abs(len(out) - 16000) <= 1
    want = np.sin(2 * np.pi * 440 * (np.arange(len(out)) * 3 - 24) / 48000)
    assert np.abs(out[100:] - want[100:]).max() < 0.05


def test_a_copy_goes_to_the_telegram_topic_it_was_asked_in():
    info = {
        "code": CODE,
        "asked_by": {"channel": "telegram", "chat_id": "-1009", "reply_to": "77", "topic_id": "5"},
    }
    the = SimpleNamespace(info=info)
    kind, payload, chat = call.Call._copy(the, "The answer.")
    assert (kind, chat) == ("telegram.send_message", "-1009")
    assert payload == {"text": "The answer.", "reply_to": "77", "topic_id": "5"}


def test_a_calls_worker_takes_no_turn_slot(dsn, tmp_path, monkeypatch):
    from core import runs, slot

    def taken(*a, **k):
        raise AssertionError("a call's worker waited on a turn slot")

    monkeypatch.setattr(slot, "held", taken)

    async def go():
        async with await db.connect(dsn) as conn:
            task = await tasks.start(conn, tasks.Brief(instruction="a call", max_effect_class="act"))
        gateway = await bridges.gateway(dsn)
        build = lambda url, brief, turn_id, news="", subagent="": runs.TurnCommand(
            argv=[sys.executable, "-c", "print('{}')"], env={}, cwd=str(tmp_path), harness="answer"
        )
        try:
            return await runs.run_turn(gateway, task, build, dsn=dsn, fresh="call")
        finally:
            await gateway.close()

    assert run(go())["outcome"] == "done"


# -- the page's player ---------------------------------------------------------------

STUB = """
window.ws = { ws: { addEventListener() {} }, sendJson() {}, sendPerParticipantAudio() {} };
const ctx = new AudioContext();
window.botOutputManager = {
    audioContext: ctx, gainNode: ctx.createGain(), _createSourceAudioTrack() {}, ensureMicOn() {},
};
"""


def test_the_page_plays_chunks_back_to_back_and_a_stop_clears_them_saying_what_played():
    """`page.js` in a real Chrome, the payload's output stubbed by a plain
    Web Audio graph."""
    from playwright.async_api import async_playwright

    from bridges.meet import CHROME_ARGS, HERE

    chunk = base64.b64encode(b"\x00\x00" * int(0.2 * call.OUT_RATE)).decode()

    async def go():
        async with async_playwright() as p:
            browser = await p.chromium.launch(channel="chrome", headless=True, args=list(CHROME_ARGS))
            page = await browser.new_page()
            await page.evaluate(STUB + (HERE / "page.js").read_text())
            await page.wait_for_function(
                "window.botOutputManager.audioContext.currentTime > 0.05"
            )  # in a call it runs
            stream = "([b, f]) => window.valorStream(b, 24000, f)"
            # each chunk's end on the audio clock, read in its own evaluate: round trips don't count as gaps
            clock = "window.botOutputManager.audioContext.currentTime"
            end = f"([b, f]) => window.valorStream(b, 24000, f).then((a) => a + {clock})"
            ends = [await page.evaluate(end, [chunk, i == 0]) for i in range(3)]
            await asyncio.sleep(0.3)
            played = await page.evaluate("window.valorStop()")
            fresh = await page.evaluate(stream, [chunk, True])
            await browser.close()
            return ends, played, fresh

    ends, played, fresh = run(go())
    assert ends[1] - ends[0] == pytest.approx(0.2, abs=0.03)  # back to back: each starts where the last ends
    assert ends[2] - ends[1] == pytest.approx(0.2, abs=0.03)
    assert 0.2 <= played <= 0.5  # played up to the stop, not the 0.6 s queued
    assert fresh == pytest.approx(0.2, abs=0.05)  # the stop emptied the queue



def test_a_fresh_turn_keeps_what_is_still_queued_so_a_stop_reaches_it():
    """A fresh turn forgot the chunks still queued before it, so a stop
    could not reach them and they played on under the next reply (call
    5acb588089e0, 2026-12-09): every queued chunk is stopped, and what
    played is the newest turn's."""
    from playwright.async_api import async_playwright

    from bridges.meet import CHROME_ARGS, HERE

    chunk = base64.b64encode(b"\x00\x00" * int(0.5 * call.OUT_RATE)).decode()
    counted = STUB + """
const made = ctx.createBufferSource.bind(ctx);
window.stopped = 0;
ctx.createBufferSource = () => { const s = made(); const stop = s.stop.bind(s);
                                 s.stop = (...a) => { window.stopped++; return stop(...a); }; return s; };
"""

    async def go():
        async with async_playwright() as p:
            browser = await p.chromium.launch(channel="chrome", headless=True, args=list(CHROME_ARGS))
            page = await browser.new_page()
            await page.evaluate(counted + (HERE / "page.js").read_text())
            await page.wait_for_function("window.botOutputManager.audioContext.currentTime > 0.05")
            # Where each chunk ends on the audio clock, so the round trips' wall time drops out.
            stream = """([b, f]) => window.valorStream(b, 24000, f)
                .then((a) => a + window.botOutputManager.audioContext.currentTime)"""
            ends = [await page.evaluate(stream, [chunk, i == 0]) for i in range(3)]  # 1.5 s of the first turn
            ends.append(await page.evaluate(stream, [chunk, True]))  # the next turn, after it
            played = await page.evaluate("window.valorStop()")
            stopped = await page.evaluate("window.stopped")
            await browser.close()
            return ends, played, stopped

    ends, played, stopped = run(go())
    assert ends[3] - (ends[0] - 0.5) == pytest.approx(2.0, abs=0.02)  # queued after the first turn, never over it
    assert stopped == 4  # the first turn's three chunks and the next turn's one
    assert played == 0.0  # the next turn had not begun

MEET_TAKES_FRAMES = """
window.ws = { ws: { addEventListener() {} }, mediaSendingEnabled: true, sent: [], sendJson() {},
              sendPerParticipantAudio(id, data) { this.sent.push([id, data.length]); } };
window.userManager = { streams: {}, getUserByStreamId(s) { const id = this.streams[s]; return id ? { deviceId: id } : null; },
                       deviceOutputMap: new Map(), currentUserIsInWaitingRoom() { return false; },
                       getCurrentUsersInMeeting() { return []; } };
"""
# Two connections on the page carrying a tone, the receiving one as Meet's page now makes it: it
# takes each audio frame before the browser decodes it and never hands it back.
LOOPBACK = """async () => {
    const a = new RTCPeerConnection(), b = new RTCPeerConnection({ encodedInsertableStreams: true });
    b.ontrack = (e) => { const r = e.receiver.createEncodedStreams().readable.getReader();
                         (async () => { while (!(await r.read()).done); })(); };
    const ctx = new AudioContext(), tone = ctx.createOscillator(), out = ctx.createMediaStreamDestination();
    tone.connect(out); tone.start();
    a.addTrack(out.stream.getAudioTracks()[0], out.stream);
    const gathered = (pc) => new Promise((ok) => pc.iceGatheringState === "complete" ? ok()
        : pc.addEventListener("icegatheringstatechange", () => pc.iceGatheringState === "complete" && ok()));
    await a.setLocalDescription(); await gathered(a); await b.setRemoteDescription(a.localDescription);
    await b.setLocalDescription(); await gathered(b); await a.setRemoteDescription(b.localDescription);
    for (;;) {
        const out = [...(await a.getStats()).values()].find((s) => s.type === "outbound-rtp");
        if (out) return out.ssrc;
        await new Promise((ok) => setTimeout(ok, 50));
    }
}"""


def test_the_page_hears_each_person_from_meets_own_audio_frames():
    """Call fac6be4f62db: Meet's page takes its audio frames before the
    browser decodes them, so its tracks stay silent and name no one, and
    the call heard no one. `page.js` decodes a copy of each frame and sends
    it as the audio of the person its stream is Meet's for, read at each
    frame: a stream Meet maps to someone else from then on is theirs."""
    from playwright.async_api import async_playwright

    from bridges.meet import CHROME_ARGS, HERE

    async def go():
        async with async_playwright() as p:
            # Local addresses as they are, so the two connections find each other.
            args = [*CHROME_ARGS, "--disable-features=WebRtcHideLocalIpsWithMdns"]
            browser = await p.chromium.launch(channel="chrome", headless=True, args=args)
            page = await browser.new_page()
            # A secure page, as Meet's is: the decoder is offered to none other.
            await page.route(
                "https://meet.test/", lambda r: r.fulfill(body="<html></html>", content_type="text/html")
            )
            await page.goto("https://meet.test/")
            await page.evaluate(STUB + MEET_TAKES_FRAMES + (HERE / "page.js").read_text())
            ssrc = await page.evaluate(LOOPBACK)
            await page.evaluate("(s) => { window.userManager.streams[s] = 'devices/1'; }", str(ssrc))
            await page.wait_for_function("window.ws.sent.length > 20", timeout=30_000)
            await page.evaluate("(s) => { window.userManager.streams[s] = 'devices/2'; }", str(ssrc))
            await page.wait_for_function(
                "window.ws.sent.slice(-20).every(([id]) => id === 'devices/2')", timeout=30_000
            )
            # Both at once: frames go on arriving between two reads.
            heard, sent = await page.evaluate(
                "async () => { const sent = [...window.ws.sent]; return [(await window.valorState()).heard, sent]; }"
            )
            await browser.close()
            return heard, sent

    heard, sent = run(go())
    assert {who for who, _ in sent} == {"devices/1", "devices/2"}
    assert all(n == 960 for _, n in sent)  # 20 ms at 48 kHz a frame
    assert heard["frames"] >= len(sent) and heard["packets"] > 0
    assert heard["sent"]["devices/1"] > 0 and heard["sent"]["devices/2"] > 0


def test_a_summary_sent_with_its_newlines_escaped_is_written_as_markdown():
    """Gemini Flash sent the document as one line of `\\n`s (the live test, 2026-11-05)."""
    assert call._unescaped("# Notes\\n\\n- Ship Monday.") == "# Notes\n\n- Ship Monday."
    assert call._unescaped("# Notes\n\nA path C:\\new") == "# Notes\n\nA path C:\\new"


def test_a_failed_conversion_keeps_the_calls_recording(dsn, team, quick, monkeypatch):
    real = asyncio.create_subprocess_exec

    async def failing(*argv, **kw):
        if argv[0] == "afconvert":
            return await real(sys.executable, "-c", "raise SystemExit(1)")
        return await real(*argv, **kw)

    async def go():
        c = await in_call(dsn, team)
        await says(c, LOGAN, "Hello?")
        await settle(c.the)
        monkeypatch.setattr(asyncio, "create_subprocess_exec", failing)
        await finish(c)
        return c, await bridges.rows(dsn, c.brief.id)

    c, rows = run(go())
    assert not c.the.store.exists() or not list(
        c.the.store.iterdir()
    )  # the app's store holds only what it reads
    (folder,) = [p for p in c.the.store.parent.iterdir() if p.name.startswith(".valor-call-")]
    assert (folder / "call.wav").stat().st_size > 44
    assert not c.gemini.summarised
    (ended,) = [
        r["payload"]
        for r in rows
        if r["type"] == "child.reported" and r["payload"]["about_key"].endswith(":ended")
    ]
    assert "afconvert exited 1" in ended["text"] and str(folder) in ended["text"]


def test_a_question_asked_in_turns_a_moment_apart_is_one_worker_turn_and_one_post(dsn, team, quick):
    """Live asked "When is the launch?" in two turns a moment apart, and
    the answer was posted twice (the live test, 2026-11-05)."""

    async def go():
        asked = []

        async def worker(question):
            asked.append(question)
            return "Monday."

        c = await in_call(dsn, team, alone(), worker=worker)
        for words in ("When is the launch?", "when is the launch", "When is the launch?"):
            c.gemini.minds += [[("ask", {"question": words})], ["Checking."]]
            await says(c, TOMS, "The launch?")
            await settle(c.the)
        await finish(c)
        return asked, await effects(dsn, c.the.id), [r for _, r in c.gemini.results]

    asked, done_, results = run(go())
    assert asked == ["When is the launch?"]
    copies = [e["payload"]["text"] for e in done_ if e["type"] == "slack.send_message"]
    assert copies.count('On "When is the launch?": Monday.') == 1
    assert results[0] == call.ASKED and results[1:] == ["already asked; the answer: Monday."] * 2


def test_side_talk_said_with_others_there_is_not_answered_once_they_leave(dsn, team, quick):
    """Sam's "could you grab me a coffee?", said with Tom there, was
    answered once Tom left and Sam was alone with Valor (the live test,
    2026-11-05)."""

    async def go():
        page = Page()
        c = await in_call(dsn, team, page)
        await says(c, LOGAN, "Tom, could you grab me a coffee?")
        await settle(c.the)
        page.people = page.people[:2]  # Tom leaves
        await until(lambda: c.the.present == {LOGAN})
        await asyncio.sleep(1.0)
        await finish(c)
        return c.gemini.prompts

    assert run(go()) == []


def test_a_lane_that_fails_ends_the_call_saying_why(dsn, team, quick, monkeypatch, capsys):
    """The mixer stopped mid-call and Valor heard nothing more, with
    nothing in the log (the live test, 2026-11-05)."""

    async def broken(self, due):
        raise ValueError("the mix broke")

    monkeypatch.setattr(call.Call, "_tick", broken)

    async def go():
        c = await in_call(dsn, team)
        return await asyncio.wait_for(c.running, 15)

    reason = run(go())
    assert reason == "Valor's call process failed: ValueError('the mix broke')"
    assert "the mix broke" in capsys.readouterr().out


def test_google_key_over_ssh_without_the_vault_says_missing_rather_than_failing(tmp_path, monkeypatch):
    """Over ssh the Desktop's vault `.env` is not readable, and `google-key`
    failed with PermissionError (the Charlie, Alpha and Bravo, 2026-11-05)."""
    from core import credentials

    monkeypatch.delenv("OP_SERVICE_ACCOUNT_TOKEN", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))  # no op either
    vault = tmp_path / ".env"
    vault.write_text("OP_SERVICE_ACCOUNT_TOKEN=x\n")
    vault.chmod(0)
    try:
        assert credentials.op_read("op://Yudame Secrets/k1/credential", vault) is None
    finally:
        vault.chmod(0o600)


def test_an_invited_call_joined_before_its_start_waits_for_the_others_from_the_start(
    dsn, team, quick, monkeypatch
):
    # docs/plans/invite-calls.md: ALONE_S and LOBBY_S count from `starts`.
    monkeypatch.setattr(call, "ALONE_S", 0.3)

    async def go():
        page = Page()
        page.people = [{"id": "devices/9", "name": "Valor Engels", "me": True}]
        _brief, session_id = await a_call(dsn, team)
        async with await db.connect(dsn) as conn:
            info = await call.marker(conn, session_id)
        info["starts"] = (datetime.now(UTC) + timedelta(seconds=1.5)).isoformat()

        async def ready():
            return True

        the = call.Call(session_id, info, page, dsn=dsn, gemini=Gemini(), worker=None,
                        worker_ready=ready, project=team.project, store=str(team.profile.parent / "store"))  # fmt: skip
        running = asyncio.create_task(the.run())
        await asyncio.sleep(1.0)
        still = not running.done()
        return still, await asyncio.wait_for(running, 10)

    still, reason = run(go())
    assert still and reason == "no one else came"


def test_every_call_is_joined_as_the_projects_manager():
    # Tom, 2026-11-11: the persona's "In a call" carries it into the call's instruction.
    text = call.system("acme")
    flat = " ".join(text.split())
    assert "The project's ops lead.** You join every call, invited or asked for, as its ops lead" in flat
    assert "priority" in text


# -- the database restarting under a call ---------------------------------------


@pytest.fixture
def restart(dsn, monkeypatch):
    """What a restart of the server does to a call: every session dropped
    (`terminate_all`), and connections refused while `down` is set. The
    test's own connections go through `real`. `heard` is set once the call's
    orders lane reads its listener, past the row it starts after: a drop
    before then is no restart under a call but one before it listens."""
    from tests.test_health import terminate_all

    real, down, heard = db.connect, asyncio.Event(), asyncio.Event()
    listen = db.listen

    async def listening(*a, **kw):
        conn = await listen(*a, **kw)
        notifies = conn.notifies

        def told(*a, **kw):
            heard.set()
            return notifies(*a, **kw)

        conn.notifies = told
        return conn

    async def refusing(*a, **kw):
        if down.is_set():
            raise psycopg.OperationalError("connection is bad: No such file or directory")
        return await real(*a, **kw)

    monkeypatch.setattr(db, "connect", refusing)
    monkeypatch.setattr(db, "listen", listening)
    monkeypatch.setattr(db, "RELISTEN_S", 0.05)

    def drop():
        down.set()
        terminate_all(dsn)

    return SimpleNamespace(real=real, down=down, drop=drop, heard=heard)


async def held_call(dsn, team, restart):
    """A call under way as `python -m core call` runs one: started, its locks
    held, its orders lane listening."""
    c = await in_call(dsn, team)
    await asyncio.wait_for(restart.heard.wait(), 5)
    async with await db.connect(dsn) as conn:
        await ledger.append(conn, c.the.id, "call.started", {"machine": settings.machine})
    c.the.held = db.Held(dsn, [f"meet:call:{c.the.id}", f"run:{c.the.id}"])
    assert await c.the.held.take() is None
    return c


def test_a_call_stays_through_its_database_restarting_holds_its_locks_again_and_hears_a_stop_after(
    dsn, team, quick, restart
):
    """2026-11-13, the Delta's restart at 10:38: the call's listener raised
    on the dropped session, its end could not be written, and the sweep,
    finding its lock free, ended it as "Valor's call process stopped"."""

    async def go():
        c = await held_call(dsn, team, restart)
        restart.drop()
        async with await restart.real(dsn) as conn:
            await ledger.append(conn, c.the.id, "message.steered", {"text": "Back in a minute."})
        await asyncio.sleep(1.0)
        restart.down.clear()
        posted = await until(lambda: "Back in a minute." in c.page.posts)
        async with await restart.real(dsn) as conn:
            lock = await (await conn.execute(db.TRY_LOCK, (f"meet:call:{c.the.id}",))).fetchone()
            swept = await call.sweep(conn)
            still = not c.running.done()
            await tasks.stop(conn, c.the.id, reason="enough", by="tom", via="chat")
        reason = await asyncio.wait_for(c.running, 10)
        await c.the.held.close()
        return c.the.id, posted, lock[0], swept, still, reason, await bridges.rows(dsn, c.the.id)

    c_id, posted, free, swept, still, reason, rows = run(go())
    # Other tests' calls share the database: only this one is looked at.
    assert posted and not free and c_id not in swept and still
    assert reason == "the call was stopped"
    (ended,) = [r["payload"] for r in rows if r["type"] == "call.ended"]
    assert ended["reason"] == "the call was stopped"


def test_a_call_the_sweep_ended_while_its_database_was_down_leaves_and_is_ended_once(
    dsn, team, quick, restart
):
    async def go():
        c = await held_call(dsn, team, restart)
        restart.drop()
        async with await restart.real(dsn) as conn:
            # Its lock is free once the session holding it has exited; other
            # tests' calls share the database, so only this one is looked for.
            for _ in range(50):
                if swept := c.the.id in await call.sweep(conn):
                    break
                await asyncio.sleep(0.05)
        restart.down.clear()
        reason = await asyncio.wait_for(c.running, 15)
        await c.the.held.close()
        return swept, reason, await bridges.rows(dsn, c.the.id)

    swept, reason, rows = run(go())
    assert swept and reason == "the call was ended while the database was down"
    assert [r["payload"]["reason"] for r in rows if r["type"] == "call.ended"] == [
        "Valor's call process stopped"
    ]


def test_a_spoken_answer_answers_what_was_asked_with_the_specific_or_says_it_does_not_know():
    """Tom, 2026-11-13: asked for an example and for the ranking's criteria,
    Valor restated the goal and the order."""
    text = " ".join(call.system("acme").split())
    assert "Answer what was asked." in text and "the example, the number, the rule" in text
    assert "say plainly you don't know" in text and "Never answer by restating the goal" in text
    converse = " ".join((Path(__file__).parent.parent / "skills/sdlc/converse.md").read_text().split())
    calls = converse[converse.index("**Calls.**") : converse.index("**An invited call.**")]
    assert "concrete case behind it" in calls and "How product decisions are made" in calls


def test_a_call_ask_is_answered_and_joined_in_one_turn_with_notes_from_what_it_holds():
    """Tom, 2026-11-16 (P-033): the link took 2-3 minutes, a wake and a
    reading turn before the join. The turn that sees the ask sends the line
    and requests `meet.join` together, its notes from its Brief's summary,
    the open decisions and the thread; the call's worker reads the rest and
    the call posts its own link. An invited call keeps its reading ahead
    and its own post."""
    converse = " ".join((Path(__file__).parent.parent / "skills/sdlc/converse.md").read_text().split())
    calls = converse[converse.index("**Calls.**") : converse.index("**An invited call.**")]
    ack = calls.index(
        '"Starting a call, link in a moment", with no link, and in that same turn requests `meet.join`'
    )
    assert calls.index("with no reading first") < ack
    assert "wake.md" not in calls and "Read first" not in calls
    assert "summary page in your Brief" in calls and "with no tool reads for them" in calls
    assert "worker reads the rest" in calls
    assert "the call posts its link in that thread itself" in calls and "post no link yourself" in calls
    invited = converse[converse.index("**An invited call.**") : converse.index("**Voice notes.**")]
    assert "Starting a call" not in invited and "the `link` report needs no second post" in invited
    assert "Prep it ahead" in invited and "its open decisions and its priority queue" in invited


def test_tom_s_rule_on_audio_channels_is_in_the_call_section_once_and_the_bridges_point_to_it():
    """Tom, #valor-product 2026-12-14: live audio is Google Meet; the chat
    channels carry voice notes, not calls; phones would be a real number
    through a telephony provider, its own item. One copy, which the call's
    instruction carries beside "In a call": since the persona renders by
    kind of turn (2026-12-28) it is its own "Live audio" section, so every
    kind of turn reads it too; the bridge docs point to it."""
    flat = " ".join(persona.section(settings.persona_dir, "Live audio").split())
    told = " ".join(call.system("acme").split())
    turns = [" ".join(persona.render(settings.persona_dir, kind).split()) for kind in ("task", "chat", "call")]
    for line in (
        "**Live audio is Google Meet** (Tom, 2026-12-14), or a Zoom link you are invited to.",
        "WhatsApp, iMessage, Telegram and Slack carry voice notes, not calls; an incoming call is not answered.",
        "a real number through a provider such as Twilio, as its own item, never an unofficial WhatsApp call add-on",
    ):
        assert line in flat and line in told and line not in " ".join(call.INSTRUCTIONS.split())
        assert all(line in turn for turn in turns)
    root = Path(call.__file__).parent.parent
    for doc in ("whatsapp", "meet", "zoom"):
        text = " ".join((root / "docs/bridges" / f"{doc}.md").read_text().split())
        assert '`persona/conduct.md` "Live audio" (Tom, 2026-12-14)' in text and "Twilio" not in text, doc


def test_every_managers_call_carries_valors_own_product_decision_process():
    """Tom, 2026-11-13: the process that orders the queue is standing context
    in every call, from the persona's one copy, not from the prep."""
    text = " ".join(call.system("acme").split())
    process = " ".join(persona.section(settings.persona_dir, "How product decisions are made").split())
    assert process in text
    for rule in (
        "a bug that breaks a job, with a real recorded case; security; a dated commitment) before bets",
        "Higher value first, then the smaller appetite",
        "no guard for a theoretical failure",
        "goal, job, appetite, solution, no-gos and acceptance",
        "observed (you saw it",
        "reported (someone told you) or assumed",
    ):
        assert rule in text
    assert "give the rule and the item's case" in text
    assert len(text.split()) < 2000  # an instruction, not a document


def test_a_call_looks_a_person_up_and_says_when_nobody_fits(dsn, team, quick):
    """P-005 (Tom, 2026-11-16): a call looks a person up before saying
    anything about them, from their dated facts; nobody recorded is a result
    the call can speak, not an error."""
    from core import memory, workspace

    async def go():
        async with await db.connect(dsn) as conn:
            await memory.fact_write(conn, workspace.Spec.load(team.project), [
                {"op": "entity", "kind": "person", "name": "Rowan Vale"},
                {"op": "fact", "kind": "role", "claim": "finance lead at the client", "source": "telegram:-1/3",
                 "since": "2026-10-20", "about": ["Rowan Vale"]},
            ])  # fmt: skip
        c = await in_call(dsn, team, alone())
        c.gemini.minds += [
            [("person", {"about": "the finance lead"}), ("person", {"about": "the plumber"})],
            ["Rowan."],
        ]
        await says(c, TOMS, "Who is the finance lead, and the plumber?")
        await settle(c.the)
        await finish(c)
        return c

    memory.reset()
    try:
        c = run(go())
    finally:
        memory.reset()
    told = " ".join(c.gemini.instructions[0].split())
    assert "Call `person` only when someone asks about a person, or before you say what a person" in told
    assert "a person hears only their name, role and organisation" in told
    found, none = [r for _, r in c.gemini.results]
    assert found.startswith("## Rowan Vale (external; person ")
    assert "[role], since 2026-10-20, inferred; source telegram:-1/3" in found
    assert none == "nobody recorded fits that"


# -- join first, read up after (P-033) -------------------------------------------


def _links(done_):
    return [e for e in done_ if e["request_id"] == "meet/link/copy"]


@pytest.mark.parametrize("target", ["new", "https://meet.google.com/xyz-abcd-efg"])
def test_a_call_asked_in_a_chat_posts_its_link_in_the_thread_once_valor_is_in(dsn, team, quick, target):
    """P-033: the call posts "I'm in: <link>" itself, after `call.joined`,
    under one fixed request id, so a re-entered run sends it once; a Meet
    link the chat gave is posted the same way."""
    gate = asyncio.Event()

    class Slow(Page):
        async def join(self):
            await gate.wait()

    async def go():
        page = Slow()
        _brief, the = await a_call_of(dsn, team, page, Gemini(), target=target)
        running = asyncio.create_task(the.run())
        await asyncio.sleep(0.3)
        before = await effects(dsn, the.id, link=True)
        gate.set()
        assert await until(lambda: call.JOIN_LINE in page.posts)
        the.leave("done")
        await asyncio.wait_for(running, 15)
        return the, page, before, await effects(dsn, the.id, link=True), await bridges.rows(dsn, the.id)

    the, page, before, after, rows = run(go())
    assert not _links(before)
    (link,) = _links(after)
    assert link["type"] == "slack.send_message" and link["target"] == team.chat
    assert link["payload"] == {"text": f"I'm in: {the.info['url']}", "reply_to": at(1)}
    joined = next(r["id"] for r in rows if r["type"] == "call.joined")
    held = next(
        r["id"] for r in rows if r["type"] == "effect.held" and r["payload"]["request_id"] == "meet/link/copy"
    )
    assert joined < held
    assert not [p for p in page.posts if the.info["url"] in p]  # the thread's line, not the call's chat


def test_the_link_report_says_the_thread_has_the_link_and_to_post_nothing(dsn, team):
    async def go():
        brief, session_id = await a_call(dsn, team)
        async with await db.connect(dsn) as conn, conn.transaction():
            await call.entered(conn, session_id)
        return await test_meet.reports(dsn, brief.id)

    (link,) = [r for r in run(go()) if r["about_key"].endswith(":link")]
    assert "already has the link" in link["text"] and "post nothing" in link["text"]


def test_a_call_valor_never_got_into_posts_no_link(dsn, team, quick):
    page = Page()
    page.status = "denied"

    async def go():
        _brief, the = await a_call_of(dsn, team, page, Gemini())
        await asyncio.wait_for(the.run(), 10)
        return await effects(dsn, the.id, link=True)

    assert not [e for e in run(go()) if e["type"] == "slack.send_message"]


def test_an_invited_call_posts_no_link_and_reads_nothing(dsn, team, quick):
    """Invited calls prep ahead and their own post has the link: no copy,
    no reading, no "still reading" line."""

    async def reader():
        raise AssertionError("an invited call reads nothing")

    async def go():
        starts = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
        _brief, the = await a_call_of(dsn, team, Page(), Gemini(), reader=reader, starts=starts)
        running = asyncio.create_task(the.run())
        assert await until(lambda: the.gemini.ears and the.ears is not None)
        the.gemini.minds.append(["Hi."])
        await says(SimpleNamespace(the=the, ears=the.gemini.ears[-1]), LOGAN, "Valor, hi.")
        await settle(the)
        the.leave("done")
        await asyncio.wait_for(running, 15)
        return the, await effects(dsn, the.id, link=True)

    the, done_ = run(go())
    assert not _links(done_) and not the.reading
    assert "still reading up" not in the.gemini.prompts[0]


def test_the_reading_is_the_states_first_topics_never_posted_and_a_question_waits_for_it(dsn, team, quick):
    """P-033: while the worker reads up, each turn is told it is still
    reading; the reading is the state's first topics, read by the next turn
    with the line gone, never posted. It is not added to the notes before
    the call, where it would sit stale beside the state (P-041). A question
    asked meanwhile waits for it on the one worker lane."""
    gate, order = asyncio.Event(), []

    async def reader():
        await gate.wait()
        order.append("read")
        return "The launch moved to Friday (Logan, 2026-11-15)."

    async def worker(question):
        order.append(question)
        return "Friday."

    async def go():
        c = await in_call(dsn, team, alone(), worker=worker, reader=reader)
        c.gemini.minds += [[("ask", {"question": "When is the launch?"})], ["Still reading up; I'll check."]]
        await says(c, TOMS, "When is the launch?")
        await settle(c.the)
        waited = list(order)
        gate.set()
        assert await until(lambda: len(order) == 2)
        await settle(c.the)
        await says(c, TOMS, "Where are we?")
        await settle(c.the)
        await finish(c)
        return c, waited

    c, waited = run(go())
    assert waited == [] and order == ["read", "When is the launch?"]
    first, pause, second = c.gemini.prompts  # the answer, said at the pause in a 1:1
    assert now_of(pause) == call.NOW_ANSWER.format(name=TOM)
    assert call.READING_LINE in first and "moved to Friday" not in first
    assert call.READING_LINE not in second and "moved to Friday" in second
    assert (
        second.count("The meeting now") == 1 and "two decisions open" not in second
    )  # the state, not the old notes
    assert not [p for p in c.page.posts if "moved to Friday" in p]
    assert "moved to Friday" not in c.the.info["prep"]


def test_a_reading_that_fails_says_so_and_leaves_no_question_unanswered(dsn, team, quick):
    gate = asyncio.Event()

    async def reader():
        await gate.wait()
        raise RuntimeError("the worker's turn ended failed")

    async def go():
        c = await in_call(dsn, team, reader=reader)
        gate.set()
        assert await until(lambda: not c.the.reading)
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert call.READ_NONE in c.the.state() and c.the.state().startswith("The meeting now")
    assert not c.the.dropped and c.the.info["prep"].startswith("The launch")


# -- the team, and a task given in a call (P-034) ----------------------------------


def test_a_call_asked_who_is_on_the_team_looks_up_everyone_and_gets_the_roster(dsn, team, quick):
    """Tom, call pxz-exmv-icy (2026-11-16), #122073: "Who's on this team?"
    had no answer. The call is told to look up "everyone"; its `person` tool
    on that, or on Tom's own words, returns the project's people, internal
    first, with who they are."""
    from core import memory, workspace

    async def go():
        async with await db.connect(dsn) as conn:
            await memory.fact_write(conn, workspace.Spec.load(team.project), [
                {"op": "entity", "kind": "person", "name": "Rowan Vale"},
                {"op": "fact", "kind": "role", "claim": "finance lead at the client", "source": "telegram:-1/3",
                 "since": "2026-10-20", "about": ["Rowan Vale"]},
                {"op": "entity", "kind": "person", "name": "Tom Counsell"},
            ])  # fmt: skip
        c = await in_call(dsn, team, alone())
        c.gemini.minds += [
            [("person", {"about": "everyone"}), ("person", {"about": "Who's on this team?"})],
            ["Tom."],
        ]
        await says(c, TOMS, "Who's on this team?")
        await settle(c.the)
        await finish(c)
        return c

    memory.reset()
    try:
        c = run(go())
    finally:
        memory.reset()
    told = " ".join(c.gemini.instructions[0].split())
    assert 'Asked who is on the team or who you have records of, call `person` with "everyone"' in told
    (person,) = [t for t in call.TOOLS if t["name"] == "person"]
    assert 'With "everyone", the project\'s people, its own team first' in person["description"]
    roster, again = [r for _, r in c.gemini.results]
    assert roster == again
    assert roster.index("## Tom Counsell (internal;") < roster.index("## Rowan Vale (external;")
    assert "finance lead at the client" in roster


def test_a_task_given_in_a_call_is_ordinary_work_and_only_people_decisions_go_to_tom():
    """Tom, call pxz-exmv-icy (2026-11-16), #122150-#122163: told to fill the
    dossiers, Valor refused three times as "people matters ... go to Tom".
    Recording who people are and a task given are ordinary work, said as
    noted; hiring, pay, performance and disputes still go to Tom."""
    flat = " ".join(persona.section(settings.persona_dir, "In a call").split())
    assert "people matters" not in flat
    assert "A task anyone gives you in a call (note something down" in flat
    assert "is ordinary work, and so is recording who people are: say in a sentence that it is noted" in flat
    assert "decisions about people: hiring, pay, performance and disputes. Say they go to Tom" in flat
    told = " ".join((call.system("acme") + call.READING_LINE).split())
    assert "(pricing, terms, its people)" not in told and "(pricing, terms, hiring or pay)" in told
    assert "is ordinary work, and so is recording who people are: say in a sentence that it is noted" in told
    # P-033's reading line no longer narrows the call to three tools.
    assert "everything else goes on as usual" in told
    worker = " ".join((Path(__file__).parent.parent / "skills/sdlc/call.md").read_text().split())
    assert "people matters" not in worker and "hiring, pay, performance, disputes" in worker


def test_the_tasks_from_a_call_reach_the_chat_session_in_its_report(dsn, team, quick):
    """Tom, #valor-product 2026-11-16 14:44: "Valor surprisingly denied my
    request to note down tasks." Each task the summary lists, given by Tom or
    taken by Valor, is a line of the call's report to the chat session."""
    notes = {"topic": "Dossiers", "summary": "s", "decisions": [], "markdown": "m",
             "actions": [{"task": "Fill the dossiers for each project", "owner": "Valor"},
                         {"task": "Prepare the build of action results before replies", "owner": "Valor"},
                         {"task": "Mark team lookup as something to improve"}]}  # fmt: skip

    async def go():
        c = await in_call(dsn, team, gemini=Gemini(notes=notes))
        c.gemini.minds.append(["Noted."])
        await says(c, LOGAN, "Valor, fill the dossiers.")
        await settle(c.the)
        await finish(c)
        return await bridges.rows(dsn, c.brief.id)

    rows = run(go())
    (ended,) = [
        r["payload"]["text"]
        for r in rows
        if r["type"] == "child.reported" and r["payload"]["about_key"].endswith(":ended")
    ]
    assert "Tasks from the call: take, hand on or decline each in the thread it was asked in:" in ended
    assert "- Fill the dossiers for each project (Valor)" in ended
    assert "- Prepare the build of action results before replies (Valor)" in ended
    assert "- Mark team lookup as something to improve\n" in ended + "\n"
    assert "each task someone gave or asked Valor for, and each thing Valor said it would do" in call.SUMMARY


def test_the_persona_says_when_the_call_asks_its_worker_as_if_then_lines():
    """P-038: asked what an error meant, Valor explained it five times in
    other words before asking (2026-11-16); asked for the criteria behind an
    order, it restated the order (2026-11-13). The persona's own rule, as
    Google's Live API guide shapes one ("if x, do y"), reaches the call's
    instruction, and Google's English sentence with it; the call's template
    keeps no copy."""
    flat = " ".join(persona.section(settings.persona_dir, "In a call").split())
    for line in (
        (
            "If you are asked for a fact your notes and tools don't give (a figure, what an error means, why an "
            "item ranks where it does), say plainly you don't know and ask your worker in that same turn."
        ),
        (
            "If you are asked again, or told they are confused, and your answer would say what you already said, "
            "ask your worker. Never say it again in other words."
        ),
        "RESPOND IN ENGLISH. YOU MUST RESPOND UNMISTAKABLY IN ENGLISH.",
    ):
        assert line in flat
        assert line in " ".join(call.system("acme").split())
        assert line not in " ".join(call.INSTRUCTIONS.split())


def test_in_a_one_to_one_valor_opens_the_next_item_and_more_detail_is_taught_not_repeated():
    """Tom, #valor-product 2026-11-17 04:25 UTC: in a 1:1 he had to ask
    "what's next?" once an item was settled (2026-11-16, #117966, #118033,
    #118640), and Valor handed the pick back ("What priority should we review
    next?", #118046); asked for more, Valor repeated itself. The persona's
    one text says to lead a 1:1 and wait in a group, and to teach a second
    answer in the present skill's words; the call's mechanics point at it."""
    flat = " ".join(persona.section(settings.persona_dir, "In a call").split())
    assert "With one other person in the call you lead it as the project's ops lead (Tom, 2026-11-17)" in flat
    assert "a short question confirming it is settled is always fine" in flat
    # Call 329141fe28bd (2026-12-08): read-backs that opened the next item in the same reply ran
    # questions together; the next item is a short turn of its own (`call.NOW_LEAD`).
    assert "the reply that reads it back or answers their confirmation ends there" in flat
    assert "as a short turn of its own: open it, never ask which to take next" in flat
    assert "Ask one thing per reply: the next question waits for their answer." in flat
    assert (
        "With two or more others, don't steer the call: a settled item's reply ends with its read-back"
        in flat
    )
    assert "the next item waits until someone asks for it" in flat
    assert flat.count("steer the call") == 1 and "Follow what they want to discuss." in flat
    # The present skill's own lines (yudame present, Page form), not a second version.
    for quoted in ('"a taught explanation, not the same prose in a nicer font"',
                   '"a concrete example before the abstraction"', '"one hard concept an analogy and then the mechanism"',
                   "Each answer adds what the last one lacked; when your notes hold nothing new, ask your worker"):  # fmt: skip
        assert quoted in flat
    told = " ".join(call.system("acme").split())
    assert 'When to speak is "In a call" below: with one other person, lead the call' in told
    assert "With one other person, all they say is to you but what they plainly say to someone else." in told
    # When to speak is the persona's, one text (2026-11-18): read into the call, no copy of its own.
    lines = [
        "is talk between the others",
        'no comment and no "Yes?" on it',
        "a question or request is yours only when it names you or follows straight on from your own answer",
        "say you missed it and ask your worker for it in that same turn",
    ]
    for line in lines:
        assert line in flat and line in told and line not in " ".join(call.INSTRUCTIONS.split())
    assert "Speak only when someone addresses you" in flat
    assert "Speak only when someone addresses you" not in " ".join(call.INSTRUCTIONS.split())
    assert "let them decide each one" not in told and "let them choose" not in told
    lead = " ".join(call.NOW_LEAD.split())
    assert "Open the next open topic in the meeting now, never one the call has already discussed, as a short turn" in lead
    assert "with at most one question, a yes only when it needs one" in lead
    assert "with none open there, ask what they want to take next" in lead


def test_a_stakeholder_is_asked_only_what_is_theirs_once_and_after_it_is_explained():
    """P-040 (Tom, 2026-11-25): a call asked for a yes before explaining
    anything, asked about steps that only carried out an approved plan, and
    asked a decided item again; a task's instruction had widened a rule
    about new names to every migration. The test for status or question is
    in "How product decisions are made", which every turn and the call
    read; explain-first and ask-once are in "In a call"."""
    process = " ".join(persona.section(settings.persona_dir, "How product decisions are made").split())
    flat = " ".join(persona.section(settings.persona_dir, "In a call").split())
    told = " ".join(call.system("acme").split())
    test = [
        (
            "Work that only carries out what was already decided (a stated requirement, a name or plan already "
            "approved) is status: say it is following that decision, and ask nothing."
        ),
        "A question is only a departure from it, a real choice, or a risk",
        "A project rule is carried at the reach it was given, never widened",
    ]
    for line in test:
        assert line in process and line in told
    for line in [
        (
            "Never ask for a yes on something you have not yet explained in their terms; when the detail is not in "
            "yet, say what the item is and ask nothing."
        ),
        "What only carries out a decision is said as following it, with no ask",
        ("Ask once for each item that needs their answer, with your recommendation as its default; a no changes "
         "course and is never asked again. Unanswered, go ahead on the default and say so, as status, never a "
         "decision; a step that cannot be undone waits."),  # the 1:1 of 2026-12-09
        "an explanation may run longer when it catches someone up on an item they have not seen",
        "Opening it means explaining it; ask a yes only when that item needs one.",
    ]:
        assert line in flat and line in told
    # `open_decisions` walks the items by these lines, said once, in "In a call".
    assert 'walk through the items as "In a call" below says.' in told
    for prompt in (call.READ_UP, call.UPDATE):
        flat_prompt = " ".join(prompt.split())
        assert (
            "whether it only carries out what was already decided (status, no question) or needs their answer"
            in flat_prompt
        )
        assert "what it is and what it changes, in the person's terms" in flat_prompt
    assert "Name each decision once, under the label the call uses." in call.UPDATE
    assert "Decided in this call (each stays decided, under any name):\n{decided}" in call.UPDATE
    converse = " ".join((Path(__file__).parents[1] / "skills/sdlc/converse.md").read_text().split())
    assert "never as a bare yes or no with the detail still to come" in converse
    assert (
        "listed as status, following that decision, never as a question (**Status or question**)" in converse
    )
    assert "a project rule goes into its instruction at the reach it was given, never widened" in converse
    assert "The meeting now is the call's one record of what is open and decided" in told
    assert call.STATE.startswith("The meeting now")
    from core import __main__ as kernel

    source = " ".join(inspect.getsource(kernel._call).replace('"\n', "").replace('"', "").split())
    assert (
        "When the call so far already answered it, give what that answer lacked (an example, another"
        in source
    )
    assert "never the same answer" in source and "preparer" not in source
    worker = " ".join((Path(__file__).parent.parent / "skills/sdlc/call.md").read_text().split())
    assert (
        "This asks for Valor's view" in call.VIEW and "deeper work" in worker
        and "no turn of yours writes it" in worker
    )


def test_the_worker_prepares_after_the_reading_as_a_note_never_posted(dsn, team, quick):
    """P-038: the depth is ready before the call reaches it: the first
    update follows the reading, reaches the voice as a note asking no
    reply, and is never posted."""
    order = []

    async def reader():
        order.append("read")
        return "Two items: the import error, then the dossiers."

    async def preparer(prompt):
        order.append("prep")
        assert "each line numbered:" in prompt and "An open topic holds one question for the person" in prompt
        assert "Two items: the import error" in prompt  # the reading, given to every update
        return "Dossiers: 14 people recorded, 3 internal (ledger, 2026-11-16)."

    async def go():
        c = await in_call(dsn, team, reader=reader, preparer=preparer)
        assert await until(lambda: "14 people" in c.the.topics)
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert order == ["read", "prep"]
    assert "14 people recorded" in c.the.state() and c.the.state().startswith("The meeting now (replaces")
    assert not [p for p in c.page.posts if "14 people" in p]


def test_the_state_updates_on_the_queue_moving_and_a_settle_overtakes_one_under_way(dsn, team, quick):
    """Updates come on events (an invited call's start, `settle`, `backlog`,
    `open_decisions`, a turn Valor spoke), in a group call too, never
    because others talked on; events during one are one more. "no change"
    changes nothing. A decision is in the state the moment it is settled,
    before any update; an update under way when Tom settles is dropped, and
    the next lists each decision of the call, whatever has scrolled out of
    its window (2026-11-25: notes written before Tom's no relisted the item,
    and it was asked again)."""
    gate, order, prompts = asyncio.Event(), [], []
    replies = iter(["no change", "Item two: 0.4 percent of imports fail.", "Item three: blocked on QA."])

    async def preparer(prompt):
        order.append("prep")
        prompts.append(prompt)
        if len(order) == 2:
            await gate.wait()
        return next(replies)

    async def go():
        starts = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
        c = await in_call(dsn, team, preparer=preparer, starts=starts)
        assert await until(lambda: order == ["prep"])
        await settle(c.the)
        for i in range(5):  # a group call, talking on
            await c.the._heard("d1", "Tom", f"talking on {i}", "spoke")
        await asyncio.sleep(0.3)
        talked = list(order)
        c.gemini.minds += [[("settle", {"ids": ["t1/q1"], "readback": "Ship Monday."})], []]
        await says(c, TOMS, "Valor, we ship Monday.")
        assert await until(lambda: len(order) == 2)  # the second update, held at the gate
        assert "- Ship Monday." in c.the.state()  # in the state the moment it is settled
        c.gemini.minds += [
            [("open_decisions", {}), ("settle", {"ids": ["t2/q2"], "readback": "Drop IE."})],
            [],
        ]
        await says(c, TOMS, "Valor, and we drop IE.")
        assert await until(lambda: len(c.the.decided) == 2)
        gate.set()
        assert await until(lambda: len(order) == 3 and "QA" in c.the.topics)
        await settle(c.the)
        await finish(c)
        return c, talked

    c, talked = run(go())
    assert talked == ["prep"]  # talk alone starts no update, and "no change" was noted as nothing
    assert order == ["prep", "prep", "prep"]
    state = c.the.state()
    assert "0.4 percent" not in state  # the update a settle overtook is never taken
    assert "blocked on QA" in state and "- Ship Monday." in state and "- Drop IE." in state
    assert "Decided in this call (each stays decided, under any name):\n(nothing yet)" in prompts[0]
    assert "- Ship Monday.\n" in prompts[1] and "Drop IE." not in prompts[1]
    assert "- Ship Monday.\n- Drop IE.\n" in prompts[2]
    assert not [p for p in c.page.posts if "0.4 percent" in p or "no change" in p]


def test_a_decision_before_any_topics_keeps_the_notes_before_the_call_in_the_state(dsn, team, quick):
    """Review, 2026-11-25: a settle before the first update rendered a state
    with no topics, which replaces the notes before the call, so the voice
    lost them. Until there are topics, the state carries those notes."""

    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds += [[("settle", {"readback": "Ship Monday."})], ["Monday."]]
        await says(c, TOMS, "Valor, ship Monday.")
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    text = c.the.state()
    assert "- Ship Monday." in text and c.the.info["prep"] in text and "(nothing yet)" not in text


def test_an_update_and_a_lookup_run_at_once_and_neither_stops_or_waits_on_the_other(dsn, team, quick):
    """Call 5acb588089e0 (2026-12-09): updates on the worker's one lane
    took a median 22 s, up to 93 s, and a question stopped one under way;
    the voice followed a stale note for 32 s. The call's own model writes
    them on a lane of their own: a lookup is answered while an update runs,
    the update is kept, and asks while it runs are one more after it."""
    order, first, gate = [], asyncio.Event(), asyncio.Event()

    async def preparer(prompt):
        order.append("prep")
        if len(order) == 1:
            first.set()
            await gate.wait()
        return f"Topics {len(order)}."

    async def worker(question):
        order.append(question)
        return "Tuesday."

    async def go():
        starts = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
        c = await in_call(dsn, team, worker=worker, preparer=preparer, starts=starts)
        assert await until(lambda: first.is_set())
        c.gemini.minds += [[("ask", {"question": "When did the import ship?"})], []]
        await says(c, LOGAN, "Valor, when did the import ship?")
        assert await until(lambda: c.the.say_next)  # the update still running
        answered_during = order[:2] == ["prep", "When did the import ship?"]
        for _ in range(3):
            c.the.prepare()
        gate.set()
        assert await until(lambda: c.the.topics == "Topics 3.")  # the first, kept, then one more
        await settle(c.the)
        await finish(c)
        return c, answered_during

    c, answered_during = run(go())
    assert answered_during and order == ["prep", "When did the import ship?", "prep"]
    assert c.the.say_next == [("When did the import ship?", "Tuesday.")]  # asked aloud: for the next reply
    assert "Topics, as of " in c.the.state() and "what the call said after that is newer, and wins" in c.the.state()


# -- the mind's rounds, hedged and asked again -----------------------------------------


def test_the_first_copy_to_answer_is_taken_a_failed_one_left_and_all_failing_raise():
    async def copy(delay, items, fail=None):
        await asyncio.sleep(delay)
        if fail:
            raise fail
        for item in items:
            yield item

    async def read(*starts):
        return [x async for x in call.first_of(list(starts))]

    stopped = []

    async def slow():
        try:
            await asyncio.sleep(5)
            yield "late"
        finally:
            stopped.append(True)

    assert run(read(lambda: copy(0.05, ["a", "b"]), slow)) == ["a", "b"] and stopped == [True]
    assert run(read(lambda: copy(0, [], RuntimeError("503")), lambda: copy(0.05, ["ok"]))) == ["ok"]
    with pytest.raises(RuntimeError, match="second"):
        run(read(lambda: copy(0, [], RuntimeError("first")), lambda: copy(0.02, [], RuntimeError("second"))))


def _chunk(text):
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(parts=[types.Part(text=text)]))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=100, candidates_token_count=5
        ),
    )


def test_a_round_google_refuses_is_asked_again_and_each_copy_is_charged_its_input(monkeypatch):
    """Four turns of one live run ended in silence on "503 high demand"
    (2026-11-25): the round is asked again and answered."""
    from google.genai import errors

    monkeypatch.setattr(call, "RETRY_S", (0.01, 0.01))
    asked = []

    class Models:
        async def generate_content_stream(self, model, contents, config):
            asked.append(model)
            if len(asked) <= call.HEDGE:  # every copy of the first ask
                raise errors.ServerError(503, {"error": {"message": "high demand", "status": "UNAVAILABLE"}})

            async def chunks():
                yield _chunk("Monday.")

            return chunks()

    the = call.Gemini.__new__(call.Gemini)
    the.client = SimpleNamespace(aio=SimpleNamespace(models=Models()))

    async def go():
        return [
            x
            async for x in the.think(
                "instruction", [{"role": "user", "parts": [{"text": "When?"}]}], call.TOOLS
            )
        ]

    got = run(go())
    assert [x["text"] for x in got if "text" in x] == ["Monday."] and len(asked) == 2 * call.HEDGE
    usages = [x["usage"] for x in got if "usage" in x]
    assert len(usages) == call.HEDGE and usages[0]["candidates_token_count"] == 5
    assert all(u["prompt_token_count"] == 100 and "candidates_token_count" not in u for u in usages[1:])


def test_a_round_refused_over_the_cap_is_not_asked_again(monkeypatch):
    monkeypatch.setattr(call, "RETRY_S", (0.01, 0.01))
    asked = []

    class Models:
        async def generate_content_stream(self, model, contents, config):
            asked.append(model)
            raise cap_429()

    the = call.Gemini.__new__(call.Gemini)
    the.client = SimpleNamespace(aio=SimpleNamespace(models=Models()))

    async def go():
        async for _ in the.think("instruction", [{"role": "user", "parts": [{"text": "When?"}]}], call.TOOLS):
            pass

    with pytest.raises(Exception, match="spending cap"):
        run(go())
    assert len(asked) == call.HEDGE  # one ask, its copies


def test_a_round_rate_limited_per_minute_is_asked_again(monkeypatch):
    monkeypatch.setattr(call, "RETRY_S", (0.01, 0.01))
    asked = []

    class Models:
        async def generate_content_stream(self, model, contents, config):
            asked.append(model)
            if len(asked) <= call.HEDGE:
                raise per_minute()

            async def chunks():
                yield _chunk("Monday.")

            return chunks()

    the = call.Gemini.__new__(call.Gemini)
    the.client = SimpleNamespace(aio=SimpleNamespace(models=Models()))

    async def go():
        return [x async for x in the.think("i", [{"role": "user", "parts": [{"text": "When?"}]}], call.TOOLS)]

    assert [x["text"] for x in run(go()) if "text" in x] == ["Monday."] and len(asked) == 2 * call.HEDGE


def test_valors_name_is_heard_as_transcripts_write_it_and_not_in_other_words(dsn, team):
    """2026-11-25: "Valar", "Valour" and "ValorStop" in one live call; 2026-11-30: "Vala", three
    times unanswered in a group call; 2026-12-02: "Bala", unanswered in a group call."""

    async def go():
        _, the = await a_call_of(dsn, team, Page(), Gemini())
        return the.named

    named = run(go())
    assert all(
        named.search(x)
        for x in (
            "Valor, hi",
            "val, look",
            "Valar, please",
            "Valour, tell",
            "ValorStop, wait",
            "Vala, what is the blocker?",
            "Vala, you there?",
            "Hey Vala.",
            "Valla, hi",
            "Valah?",
            "Valo, look",
            "Valer, please",
            "Vallor, now",
            "Bala, can you hear us?",
            "Balor, hi",
            "Baler, please",
            "Balah?",
        )
    )
    assert not any(
        named.search(x)
        for x in (
            "the value of it",
            "a valid point",
            "Valerie, coffee",
            "valorous",
            "the valley",
            "a valve",
            "valuable",
            "the vale",
            "Valhalla",
            "Valencia",
            "the ball",
            "Bal Harbour",
            "balance",
            "a ballot",
            "bravo",
            "Balloon",
            "Baller",
            "Balla",
            "Balkan",
        )
    )


# -- the spoken acknowledgement (Tom, 2026-11-27) -------------------------------------


@pytest.fixture
def acks(monkeypatch):
    monkeypatch.setattr(call, "ACKS", ("Ok.", "Sure."))
    monkeypatch.setattr(call, "THINKS", ("Hmm…", "Let me think…"))
    monkeypatch.setattr(call, "ACK_AFTER_S", 0.4)


LOOKUP = ("open_decisions", {})  # a tool the mind calls before any word: its answer is a round away


def test_a_turn_whose_mind_looks_something_up_first_is_acknowledged_once_all_are_quiet_then_answered(
    dsn, team, quick, acks
):
    async def go():
        page = Page()
        c = await in_call(dsn, team, page)
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        c.gemini.then_gate = asyncio.Event()
        c.gemini.minds += [[LOOKUP], ["Monday."]]
        await says(c, LOGAN, "Valor, when do we ship?", quiet=0.5)  # its end of turn comes after the quiet
        assert await until(lambda: page.streams)
        acked = (len(page.streams), list(c.gemini.prompts))
        c.gemini.then_gate.set()
        await settle(c.the)
        c.gemini.minds.append(["Noted."])
        await says(c, TOMS, "Logan, lunch after?", quiet=0.5)  # straight on from his answer, not naming him
        await asyncio.sleep(0.6)
        await settle(c.the)
        await finish(c)
        return c, acked, await effects(dsn, c.the.id)

    c, (streams, prompts), done_ = run(go())
    assert streams == 1  # said while the mind was still writing
    assert said_texts(done_) == ["Ok.", "Monday.", "Noted."]
    assert prompts[0].endswith(call.ACKED)
    assert c.gemini.spoken[:2] == ["Ok.", "Sure."]  # made once, as the call started


def test_no_acknowledgement_for_a_turn_the_mind_answers_in_words_or_leaves_unanswered(dsn, team, quick, acks):
    """Call 601475057f23 (2026-11-30 04:40 UTC): a teammate asked Tom "do I
    message Valer and tell him to remove him?"; "One sec." was said on the
    name alone, and then the mind, rightly, wrote nothing. Words first are
    the answer itself, and a turn left empty says nothing at all."""

    async def go():
        page = Page()
        c = await in_call(dsn, team, page)
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        c.gemini.think_gate = asyncio.Event()
        c.gemini.minds += [[""]]
        await says(c, TOMS, "So do I message Valor and tell him to remove him or?", quiet=0.5)
        await asyncio.sleep(0.5)  # past when the acknowledgement was due
        held = len(page.streams)
        c.gemini.think_gate.set()
        await settle(c.the)
        c.gemini.think_gate = asyncio.Event()
        c.gemini.minds += [["Monday."]]
        await says(c, LOGAN, "Valor, when do we ship?", quiet=0.5)
        await asyncio.sleep(0.5)
        c.gemini.think_gate.set()
        await settle(c.the)
        await finish(c)
        return c, held, await effects(dsn, c.the.id)

    c, held, done_ = run(go())
    assert held == 0
    assert said_texts(done_) == ["Monday."]
    assert c.gemini.asked_again == []


def test_an_acknowledgement_said_is_followed_by_a_line_when_the_mind_wrote_nothing(dsn, team, quick, acks):
    """Named inside what one person asked another, the mind looked something
    up (so "Ok." was said) and then wrote nothing: it is asked once more, in
    words only, and its line is said, so no "Ok." hangs unanswered (call
    601475057f23, 2026-11-30 04:40 UTC)."""

    async def go():
        page = Page()
        c = await in_call(dsn, team, page)
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        c.gemini.then_gate = asyncio.Event()
        c.gemini.minds += [[LOOKUP], [""], ["I thought I was asked; I'll leave it to you."]]
        await says(c, TOMS, "So do I message Valor and tell him to remove him?", quiet=0.5)
        assert await until(lambda: page.streams)  # the "Ok." plays while the mind writes
        c.gemini.then_gate.set()
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert said_texts(done_)[:2] == ["Ok.", "I thought I was asked; I'll leave it to you."]
    assert c.gemini.asked_again == [call.AFTER_ACK.format(ack="Ok.")]
    assert c.gemini.words_only[2] is True


def test_no_acknowledgement_when_someone_speaks_before_it_is_due_or_the_answer_is_ready(
    dsn, team, quick, acks, monkeypatch
):
    """Said 1.6 s after the last word, it sounded inside a mid-thought pause
    the transcriber had ended a turn in (the live Meet test, 2026-11-28)."""

    async def go():
        c = await in_call(dsn, team)
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        c.gemini.then_gate = asyncio.Event()
        c.gemini.minds += [[LOOKUP], ["Monday."], [LOOKUP], ["Tuesday."]]
        await says(c, LOGAN, "Valor, when do we ship?")
        await talk(c.the, TOMS, 0.2)  # someone speaks before it is due
        await asyncio.sleep(0.6)
        c.gemini.then_gate.set()
        await settle(c.the, 6)
        c.gemini.then_gate = None
        monkeypatch.setattr(call, "ACK_AFTER_S", 1.5)
        await says(c, LOGAN, "Valor, and the emails?")  # answered before it is due
        await settle(c.the)
        c.the.chat(TOMS, "Valor, the date?")  # typed: never
        await settle(c.the)
        await finish(c)
        return await effects(dsn, c.the.id)

    assert said_texts(run(go())) == ["Monday.", "Tuesday."]


def test_the_person_going_on_cuts_the_acknowledgement_and_drops_the_turn(dsn, team, quick, acks):
    async def go():
        page = Page()
        page.ahead, page.played = 30.0, 0.2
        c = await in_call(dsn, team, page)
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        c.gemini.then_gate = asyncio.Event()
        c.gemini.minds += [[LOOKUP]]
        await says(c, LOGAN, "Valor, let's go with A", quiet=0.5)
        assert await until(lambda: c.the.out is not None)
        await talk(c.the, LOGAN, 0.6)  # they go on
        c.gemini.then_gate.set()
        await asyncio.sleep(0.3)
        return c

    c = run(go())
    assert c.page.stops == 1 and c.the.turn.dropped and c.the.resume is None  # a cut clip does not go on


@pytest.mark.parametrize(
    "line,kind",
    [("What's that sheet?", "thinks"), ("Anything left hanging?", "thinks"),
     ("I thought we already have this in production.", "thinks"), ("Hold on, why is that?", "thinks"),
     ("Um, what about the logo", "thinks"), ("But the designer owns that.", "thinks"),
     ("Wait, that's not right.", "thinks"), ("Hi Valor, what's on the list today?", "thinks"),
     ("Um.", None), ("Uh, um...", None), ("Hmm.", None),
     ("Hello, there.", None), ("Good evening.", None), ("Hello?", None), ("Hey Valor.", None),
     ("Okay, bye.", None), ("Bye.", None), ("Thanks, see you.", None),
     ("Hold on. Hold on a second.", None), ("Hold on, hold on.", None), ("Hang on.", None),
     ("No, Thursday.", "acks"), ("Do it Friday.", "acks"), ("Let's go with A.", "acks"),
     ("The slides are nearly ready.", "acks"), ("Completely agree.", "acks")],
)  # fmt: skip
def test_the_acknowledgement_is_picked_by_what_was_said(line, kind):
    """Call 329141fe28bd (2026-12-08): "Sure." to "what's that sheet?", "Ok." to "anything left hanging?"
    and to "I thought we already have this in production", "One sec." to a bare "Um.", in made-up
    words: a question or a challenge gets a thinking lead-in, a bare filler nothing, a decision or a
    statement an "Ok.". Call 5acb588089e0 (2026-12-09): "Ok." to hello, "Right." to "Good evening",
    "Right." and "Sure." to both byes, "Hmm, so…" to "hold on": a greeting, a goodbye or a wait gets
    none."""
    assert call.ack_kind(line) == kind


def test_a_question_gets_a_thinking_lead_in_only_with_words_coming_and_a_bare_filler_gets_nothing(
    dsn, team, quick, acks
):
    """A lead-in promises words at once: "Hmm, so…" and then 6 s of silence drew Tom in, and his words cut
    the answer off (call session 4ebe21f0d523, 2026-12-10 12:50:35 UTC). A question whose answer has begun,
    its first sentence not yet whole, gets one that runs on into it; one with no words yet, a plain "Ok."."""

    async def go():
        c = await in_call(dsn, team, alone())
        assert await until(lambda: len(c.the.shorts["thinks"]) == 2)
        going = asyncio.Event()
        c.gemini.minds += [["It's", going, " the backlog."]]
        await says(c, TOMS, "What's that sheet?")
        assert await until(lambda: c.page.streams)  # the lead-in, its answer still being written
        going.set()
        await settle(c.the, 6)
        c.gemini.think_s = 1.0  # past when an acknowledgement is due, no words yet
        c.gemini.minds += [["It's the queue."], ["Take your time."], ["Noted."]]
        for line in ("And that other sheet?", "Um.", "The slides are nearly ready."):
            await says(c, TOMS, line)
            await settle(c.the, 6)
        await finish(c)
        return await effects(dsn, c.the.id)

    assert said_texts(run(go())) == [
        "Hmm…", "It's the backlog.", "Ok.", "It's the queue.", "Take your time.", "Sure.", "Noted.",
    ]  # fmt: skip


@pytest.mark.parametrize(
    "line,answer,said",
    [("Let's go with A.", "Got it. A it is.", ["Ok.", "A it is."]),
     ("Let's go with A.", "Got it, A it is.", ["Ok.", "A it is."]),
     ("Let's go with A.", "Understood. A it is.", ["Ok.", "A it is."]),
     ("Let's go with A.", "Got it.", ["Ok.", "Got it."]),
     ("Let's go with A.", "Right now it ships Monday.", ["Ok.", "Right now it ships Monday."]),
     ("Let's go with A.", "That makes sense, and A ships Monday.", ["Ok.", "A ships Monday."]),
     ("Let's go with A.", "That's really helpful context. A ships Monday.", ["Ok.", "A ships Monday."]),
     ("Let's go with A.", "That makes complete sense. A ships Monday.", ["Ok.", "A ships Monday."]),
     ("Which model then?", "Got it: the larger one.", ["Ok.", "The larger one."]),
     ("Can you send it to me?", "Sure.", ["Ok.", "Sure."])],
)  # fmt: skip
def test_an_answer_after_an_ok_does_not_open_with_a_second_one(dsn, team, quick, acks, line, answer, said):
    """8 answers opened with "Got it" or "Understood" after one was said (call 329141fe28bd,
    2026-12-08), though the mind is told not to (`ACKED`): after a clip it is cut from the answer's
    start; an answer that is only that is said. Call 5acb588089e0 (2026-12-09): "That makes sense,
    and…", "That's really helpful context." and, after a thinking lead-in, "Got it:" are cut too."""

    async def go():
        c = await in_call(dsn, team, alone())
        assert await until(lambda: len(c.the.shorts["thinks"]) == 2)
        c.gemini.think_s = 1.0
        c.gemini.minds += [[answer]]
        await says(c, TOMS, line)
        await settle(c.the, 6)
        await finish(c)
        return await effects(dsn, c.the.id)

    assert said_texts(run(go())) == said


def test_an_answer_with_no_acknowledgement_before_it_is_said_as_written(dsn, team, quick, acks):
    async def go():
        c = await in_call(dsn, team, alone())
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        c.gemini.minds += [["Got it. A it is."]]  # back before one is due
        await says(c, TOMS, "Let's go with A.")
        await settle(c.the, 6)
        await finish(c)
        return await effects(dsn, c.the.id)

    assert said_texts(run(go())) == ["Got it. A it is."]


class Timed(Page):
    """A page noting when each reply began on the loop's clock (a fresh stream)."""

    def __init__(self):
        super().__init__()
        self.people = self.people[:1] + self.people[2:]  # only Tom
        self.began: list[float] = []

    async def stream(self, pcm, rate, fresh):
        if fresh:
            self.began.append(asyncio.get_running_loop().time())
        return await super().stream(pcm, rate, fresh)


def ack_requests(c) -> list[float]:
    """When each acknowledgement's say is requested, on the loop's clock: its sound follows the broker's
    round trip, which took 1.5 s with the suite's workers on one Postgres (main fd2797fd4)."""
    asked, effect = [], c.the._effect

    def timing(action_type, payload, request_id, target=None):
        reply = c.the.replies.get(payload.get("turn"))
        if action_type == "meet.say" and reply is not None and reply.ack:
            asked.append(asyncio.get_running_loop().time())
        return effect(action_type, payload, request_id, target)

    c.the._effect = timing
    return asked


def test_with_one_person_every_turn_is_acknowledged_once_they_are_quiet_with_no_tool_called(
    dsn, team, quick, acks
):
    """Call e83c4ef76ce2 (2026-12-02): 10 of 36 turns called no tool and got no sound for a median
    6.3 s. With one person, the acknowledgement comes `ACK_AFTER_S` after their last sound, the mind
    still writing, and the same line never twice running. Timed by its say's request (`ack_requests`)."""

    async def go():
        page = Timed()
        c = await in_call(dsn, team, page)
        asked = ack_requests(c)
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        heard_at = []
        for answer in ("Monday.", "Tuesday.", "Wednesday."):
            c.gemini.think_gate = asyncio.Event()
            c.gemini.minds.append([answer])
            heard_at.append(await says(c, TOMS, "When do we ship?", 0.2))
            assert await until(lambda: len(page.began) == 2 * len(heard_at) - 1)
            c.gemini.think_gate.set()
            await settle(c.the)
        await finish(c)
        return asked, heard_at, await effects(dsn, c.the.id)

    asked, heard_at, done_ = run(go())
    assert said_texts(done_) == ["Ok.", "Monday.", "Sure.", "Tuesday.", "Ok.", "Wednesday."]
    for heard, asked_at in zip(heard_at, asked, strict=True):
        assert call.ACK_AFTER_S - 0.1 <= asked_at - heard <= call.ACK_AFTER_S + 0.3


def test_with_one_person_a_reply_written_before_the_acknowledgement_is_due_gets_none(
    dsn, team, quick, acks, monkeypatch
):
    """The answer "Yes." written at once, its voice still coming, needs no "Sure." before it; nor does a long
    first sentence already written: its sound is due."""
    # 0.4 s did not cover the turn's end, its model call opening and "Yes." written under the parallel
    # suite: "Ok." came first (main at fd2797fd4, 2026-12-03).
    monkeypatch.setattr(call, "ACK_AFTER_S", 1.5)

    async def go():
        c = await in_call(dsn, team, alone())
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        c.gemini.speak_gate = asyncio.Event()
        for answer in ("Yes.", "We ship on Monday, once the QA pass is done."):
            c.gemini.speak_gate.clear()
            c.gemini.minds.append([answer])
            await says(c, TOMS, "Do we ship Monday?")
            await asyncio.sleep(call.ACK_AFTER_S + 0.3)  # past when it was due
            c.gemini.speak_gate.set()
            await settle(c.the)
        await finish(c)
        return await effects(dsn, c.the.id)

    assert said_texts(run(go())) == ["Yes.", "We ship on Monday, once the QA pass is done."]


def test_with_one_person_a_pause_inside_their_turn_is_not_acknowledged(dsn, team, quick, acks, monkeypatch):
    """The longest pause inside Tom's turns in call e83c4ef76ce2 was 1.26 s of 59, against 2.0 s of
    quiet: the transcriber ending his turn in it says nothing over it, and the turn he goes on with is
    acknowledged and answered."""
    monkeypatch.setattr(call, "ACK_AFTER_S", 0.5)
    pause = 1.26 / 2.0 * call.ACK_AFTER_S

    async def go():
        page = Timed()
        c = await in_call(dsn, team, page)
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        c.gemini.think_s = 1.0
        c.gemini.minds.append(["Monday."])
        await says(c, TOMS, "So the release.", 0.5)  # ended in his pause
        await asyncio.sleep(max(0.0, pause - 0.1))
        went_on = await says(c, TOMS, "When does it ship?", 0.5)  # he goes on
        await settle(c.the, 6)
        await finish(c)
        return page, went_on, await effects(dsn, c.the.id)

    page, went_on, done_ = run(go())
    assert said_texts(done_) == ["Ok.", "Monday."]
    assert page.began[0] - went_on >= call.ACK_AFTER_S - 0.15


# The call's opening in call e83c4ef76ce2 (2026-12-02), times only, a quarter of real time: six hellos,
# each ~0.6 s, then the gap to the next (the last, its answer); the mind took 10.4 s a turn; the voice
# ~0.8 s; an "Ok." ~0.6 s long. Its turn end came ~1.4 s after the last sound.
OPENING_GAPS = (4.42, 2.45, 5.19, 5.08, 1.48, None)
# The smallest recorded margin past `ACK_AFTER_S` (2.45 s against 2.0 s) times SCALE stays above the 0.15 s
# a loaded suite is allowed: within it the clip must both be said and begin before his next line. At 0.25
# it was 0.11 s, and a loaded `-n auto` run dropped "Sure." (verify red at fd9b84955).
SCALE = 0.5


def test_the_opening_hellos_each_get_a_sound_within_the_quiet_rule_and_the_last_is_answered(
    dsn, team, quick, acks, monkeypatch
):
    """26 s with no sound over four hellos, each turn dropped as he went on (call e83c4ef76ce2): each
    line followed by more than `ACK_AFTER_S` of quiet is now acknowledged then, with the lines made as
    the call starts, and no silence of his outlasts it by more than ~0.1 s (scaled). A greeting itself
    gets no clip since "Ok." answered a hello (call 5acb588089e0), so the lines here are statements."""
    for name, value in (("ACK_AFTER_S", 2.0), ("BARGE_S", 0.4)):
        monkeypatch.setattr(call, name, value * SCALE)
    monkeypatch.setattr(call, "ACKS", ("Ok.", "Sure.", "Right.", "Got it.", "Alright."))

    async def go():
        gemini = Gemini()
        gemini.voice_delay, gemini.think_s, gemini.voice_s = 0.8 * SCALE, 10.4 * SCALE, 0.6 * SCALE
        page = alone()
        page.ahead = 0.6 * SCALE
        c = await in_call(dsn, team, page, gemini)  # the lines are still being made
        asked = ack_requests(c)
        gemini.minds.append(["Hi Tom, good to hear you."])
        ends = []
        for gap in OPENING_GAPS:
            ends.append(await says(c, TOMS, "Testing, testing.", 0.6 * SCALE, quiet=1.4 * SCALE))
            if gap is not None:
                await asyncio.sleep(max(0.0, ends[-1] + gap * SCALE - asyncio.get_running_loop().time()))
        await settle(c.the, 8)
        await finish(c)
        return asked, ends, await effects(dsn, c.the.id)

    asked, ends, done_ = run(go())
    said = [t for t in said_texts(done_) if t]  # a clip a loaded loop began as the answer came is stopped unheard
    assert said[-1] == "Hi Tom, good to hear you." and len(said) == 6  # five acknowledged, then answered
    assert len(set(said[:-1])) == 5
    due = call.ACK_AFTER_S
    for end, gap in zip(ends, OPENING_GAPS, strict=True):
        if gap is None or gap * SCALE > due + 0.15:
            began = min(b for b in asked if b > end)
            assert began - end <= due + 0.1 + 0.15, (end, began)


def test_a_line_said_while_the_acknowledgement_plays_drops_the_turn_and_the_next_is_acknowledged(
    dsn, team, quick, acks
):
    async def go():
        page = alone()
        page.ahead = 0.5  # the "Ok." plays this long
        c = await in_call(dsn, team, page)
        asked = ack_requests(c)
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        c.gemini.think_s = 1.5
        c.gemini.minds.append(["Hello Tom."])
        await says(c, TOMS, "Testing.")
        assert await until(lambda: c.the.out is not None)
        hello = await says(c, TOMS, "Testing again.", 0.2)  # under `BARGE_S`, so it plays on
        await settle(c.the, 6)
        await finish(c)
        return asked, hello, await effects(dsn, c.the.id)

    asked, hello, done_ = run(go())
    assert said_texts(done_) == ["Ok.", "Sure.", "Hello Tom."]
    assert asked[1] - hello <= call.ACK_AFTER_S + 0.3


@pytest.fixture
def holds(monkeypatch):
    monkeypatch.setattr(call, "HOLDS", ("Still on it.", "Nearly there."))
    monkeypatch.setattr(call, "HOLD_AFTER_S", 0.6)


def test_an_answer_not_begun_well_after_the_acknowledgement_gets_one_holding_line(
    dsn, team, quick, acks, holds
):
    """Four waits of 10-24.5 s after the "ok" in call e83c4ef76ce2, each a second model round: one of
    `HOLDS` once `HOLD_AFTER_S` has passed, never two; none when the answer comes sooner, or when its
    first sentence is written and its voice still coming."""

    async def go():
        c = await in_call(dsn, team, alone())
        assert await until(lambda: len(c.the.shorts["holds"]) == 2)
        c.gemini.then_gate = asyncio.Event()
        c.gemini.minds += [[LOOKUP], ["Monday."]]
        await says(c, TOMS, "When do we ship?")
        await asyncio.sleep(call.ACK_AFTER_S + 3 * call.HOLD_AFTER_S)  # a long second round
        c.gemini.then_gate.set()
        await settle(c.the)
        c.gemini.then_gate = None
        c.gemini.think_s = 0.3  # back soon after the acknowledgement
        c.gemini.minds += [[LOOKUP], ["Tuesday."]]
        await says(c, TOMS, "And the emails?")
        await settle(c.the)
        c.gemini.think_s, c.gemini.speak_gate = 0.0, asyncio.Event()
        c.gemini.held_sentences = {"Wednesday."}
        c.gemini.then_gate = asyncio.Event()
        c.gemini.minds += [[LOOKUP], ["Wednesday."]]
        await says(c, TOMS, "And the flyers?")
        await asyncio.sleep(call.ACK_AFTER_S + 0.2)
        c.gemini.then_gate.set()  # its first sentence written, its voice held past the holding line's time
        await asyncio.sleep(call.HOLD_AFTER_S + 0.5)
        c.gemini.speak_gate.set()
        await settle(c.the)
        await finish(c)
        return await effects(dsn, c.the.id)

    assert said_texts(run(go())) == [
        "Ok.",
        "Still on it.",
        "Monday.",
        "Sure.",
        "Tuesday.",
        "Ok.",
        "Wednesday.",
    ]


def test_no_holding_line_once_the_minds_round_has_failed(dsn, team, quick, acks, holds):
    """A second round that raises ends the turn with nothing to say: "Still on it." would promise an
    answer known not to be coming."""

    async def go():
        c = await in_call(dsn, team, alone())
        assert await until(lambda: len(c.the.shorts["holds"]) == 2)
        c.gemini.then_gate = asyncio.Event()
        c.gemini.minds += [[LOOKUP], [RuntimeError("the round failed")]]
        await says(c, TOMS, "When do we ship?")
        assert await until(lambda: c.page.streams)  # its "Ok."
        c.gemini.then_gate.set()  # the second round fails
        await asyncio.sleep(call.HOLD_AFTER_S + 0.6)
        await settle(c.the)
        await finish(c)
        return await effects(dsn, c.the.id)

    assert said_texts(run(go())) == ["Ok."]


def test_in_a_group_the_holding_line_follows_only_an_acknowledgement_and_never_over_others(
    dsn, team, quick, acks, holds
):
    """Groups keep P-049: acknowledged only when named and the mind looks something up. The holding
    line comes after that one alone, and not while someone talks."""

    async def go():
        c = await in_call(dsn, team)
        assert await until(lambda: len(c.the.shorts["holds"]) == 2)
        c.gemini.then_gate = asyncio.Event()
        c.gemini.minds += [[LOOKUP], ["Monday."]]
        await says(c, LOGAN, "Valor, when do we ship?")
        await asyncio.sleep(call.ACK_AFTER_S + 2 * call.HOLD_AFTER_S)
        c.gemini.then_gate.set()
        await settle(c.the)
        c.gemini.then_gate = asyncio.Event()
        c.gemini.minds += [[LOOKUP], ["Tuesday."]]
        await says(c, LOGAN, "Valor, and the emails?")
        assert await until(lambda: len(c.page.streams) >= 4)  # its "Ok."
        await talk(c.the, TOMS, call.HOLD_AFTER_S + 0.6)  # Tom talks on through when it was due
        c.gemini.then_gate.set()
        await settle(c.the)
        c.gemini.then_gate = asyncio.Event()
        c.gemini.minds += [["Noted."]]
        await says(c, TOMS, "Logan, lunch after?")  # not named: nothing
        await asyncio.sleep(call.ACK_AFTER_S + call.HOLD_AFTER_S + 0.3)
        c.gemini.then_gate.set()
        await settle(c.the)
        await finish(c)
        return await effects(dsn, c.the.id)

    assert said_texts(run(go())) == ["Ok.", "Still on it.", "Monday.", "Sure.", "Tuesday.", "Noted."]


# -- a group's acknowledgement, judged said to him (Tom, 2026-12-03) -------------------------------


class Judge:
    """The judgement port as a call asks it `call.addressed`: the words in `to` are said to him, the
    rest not, those in `unsure` abstain; each answered `delay` s on, or `fail` raised."""

    def __init__(self, to=(), unsure=(), delay=0.0, fail=None):
        self.to, self.unsure, self.delay, self.fail = set(to), set(unsure), delay, fail
        self.asked: list[tuple[str, dict[str, str]]] = []

    async def judge(self, task, inputs, *, task_id, ref, dsn):
        self.asked.append((task.site, dict(inputs)))
        await asyncio.sleep(self.delay)
        if self.fail is not None:
            raise self.fail
        words = inputs["line"].partition(": ")[2]
        picked = {} if words in self.unsure else {"to": "to_valor" if words in self.to else "not_to_valor"}
        return SimpleNamespace(answered=True, payload={"picked": picked})


async def heard_out(c, who, words, mind, wait):
    """`who` says `words` to the group; the mind, `mind`, is held `wait` s past their last sound."""
    c.gemini.think_gate = asyncio.Event()
    c.gemini.minds.append(mind)
    stopped = await says(c, who, words)
    await asyncio.sleep(max(0.0, stopped + wait - asyncio.get_running_loop().time()))
    c.gemini.think_gate.set()
    await settle(c.the)
    return stopped


def test_in_a_group_bala_judged_to_him_is_acknowledged_once_quiet_and_the_lines_about_him_are_not(
    dsn, team, quick, acks
):
    """Call bc875b01ad8e (2026-12-02), in made-up words: its one line to him, named "Bala", and its three
    about him. Judged to him, the acknowledgement comes `ACK_AFTER_S` after the last sound with no tool
    called, as in a 1:1; the lines about him, judged not, get none while the mind writes."""
    to = "Bala, can you hear us?"
    judge = Judge(to={to})

    async def go():
        page = Page()
        c = await in_call(dsn, team, page, judge=judge)
        asked = ack_requests(c)
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        await says(c, TOMS, "The slides are nearly ready.")
        await settle(c.the)
        stopped = await heard_out(c, LOGAN, to, ["Hi, I'm here."], call.ACK_AFTER_S + 0.6)
        for who, words in (
            (LOGAN, "I think Vala joined before me."),
            (LOGAN, "We kept it here so Valer can be in it."),
            (TOMS, "Valer is checking that."),
        ):
            await heard_out(c, who, words, [""], call.ACK_AFTER_S + 0.6)
        await finish(c)
        return asked, stopped, await effects(dsn, c.the.id)

    asked, stopped, done_ = run(go())
    assert said_texts(done_) == ["Ok.", "Hi, I'm here."]
    assert len(asked) == 1 and call.ACK_AFTER_S - 0.1 <= asked[0] - stopped <= call.ACK_AFTER_S + 0.3
    assert [a["line"] for _, a in judge.asked] == [
        f"Logan: {to}", "Logan: I think Vala joined before me.", "Logan: We kept it here so Valer can be in it.",
        f"{TOM}: Valer is checking that.",
    ]  # fmt: skip
    assert {site for site, _ in judge.asked} == {"call.addressed"}
    # What came before, never the line itself: the slides line, unnamed, asked nothing of its own.
    assert "slides are nearly ready" in judge.asked[0][1]["before"] and to not in judge.asked[0][1]["before"]


def test_in_a_group_p049s_cases_are_acknowledged_only_when_judged_to_him_or_taken_with_a_lookup(
    dsn, team, quick, acks
):
    """Call 601475057f23 (2026-11-30), in made-up words: "One sec." on Valor's name said to Tom, and then
    nothing. Straight on from his answer is not enough either ("Logan, lunch after?"), unless the mind
    takes the turn with a lookup; "And the paid ones?", judged to him, is acknowledged with no lookup."""
    judge = Judge(to={"Val, can you pull up the signups?", "And the paid ones?"})

    async def go():
        c = await in_call(dsn, team, judge=judge)
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        wait = call.ACK_AFTER_S + 0.6
        await heard_out(c, LOGAN, "Tom, do I message Valer and tell him to remove him?", [""], wait)
        await heard_out(c, LOGAN, "Worst case you just say hey Valor, do the other thing.", [""], wait)
        await heard_out(c, LOGAN, "Val, can you pull up the signups?", ["Signups were 212."], wait)
        await heard_out(c, TOMS, "And the paid ones?", ["Forty of them."], wait)
        await heard_out(c, TOMS, "Logan, lunch after?", ["Noted."], wait)  # straight on, judged not
        await heard_out(
            c, LOGAN, "Sure, at one?", [LOOKUP, "Thursday is free."], wait
        )  # straight on, a lookup
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert said_texts(done_) == [
        "Ok.", "Signups were 212.", "Sure.", "Forty of them.", "Noted.", "Hmm…", "Thursday is free.",
    ]  # fmt: skip
    # Each turn that may be acknowledged is told so, before the line is judged.
    assert all(p.endswith(call.ACKED) for p in c.gemini.prompts)


def test_in_a_group_a_late_unsure_or_failed_judgement_and_the_holding_line(dsn, team, quick, acks, holds):
    """A judgement back after the quiet acknowledges then; back after the answer is written, or unsure,
    or failed (a stopped call, its database), nothing from it, and a lookup still does. The holding line
    follows a judged acknowledgement once."""
    judge = Judge(
        to={"Valor, the rota?", "Valor, the budget?", "Valor, and the emails?"}, unsure={"Valor, hm?"}
    )

    async def go():
        page = Page()
        c = await in_call(dsn, team, page, judge=judge)
        asked = ack_requests(c)
        assert await until(lambda: len(c.the.shorts["holds"]) == 2)
        judge.delay = call.ACK_AFTER_S + 0.4
        stopped = await heard_out(c, LOGAN, "Valor, the rota?", ["Sam has it."], call.ACK_AFTER_S + 0.8)
        late = asked[0] - stopped
        judge.delay = 0.0
        await heard_out(c, LOGAN, "Valor, hm?", [""], call.ACK_AFTER_S + 0.6)
        judge.delay = call.ACK_AFTER_S + 0.4
        c.gemini.minds.append(["Under plan."])
        await says(c, LOGAN, "Valor, the budget?")  # answered before the judgement is back
        await settle(c.the)
        judge.delay, judge.fail = 0.0, tasks.TaskStopped("stopped")
        await heard_out(c, LOGAN, "Valor, the deadline?", [LOOKUP, "Friday."], call.ACK_AFTER_S + 0.6)
        judge.fail = None
        # Its mind released once the holding line is asked for: the hold's wait starts when the "Sure."
        # is over, after its say's broker round trip, so a fixed release time raced it (verify red at feee5c1f4).
        held = c.the.said_short["holds"]
        c.gemini.think_gate = asyncio.Event()
        c.gemini.minds.append(["Sent."])
        await says(c, LOGAN, "Valor, and the emails?")
        assert await until(lambda: c.the.said_short["holds"] > held, 15.0)
        c.gemini.think_gate.set()
        await settle(c.the)
        await finish(c)
        return late, await effects(dsn, c.the.id)

    late, done_ = run(go())
    assert said_texts(done_) == [
        "Ok.", "Sam has it.", "Under plan.", "Hmm…", "Friday.", "Sure.", "Still on it.", "Sent.",
    ]  # fmt: skip
    assert call.ACK_AFTER_S + 0.4 <= late <= call.ACK_AFTER_S + 0.9


def test_a_group_turn_tells_the_mind_its_name_said_to_someone_else_is_not_to_it():
    """Call 601475057f23 (2026-11-30 04:33 UTC): a teammate told Tom that, worst case, "hey, Valor, do
    the other thing", and Valor answered "That is noted"."""
    now = call.NOW_GROUP.format(name="Logan")
    assert "inside what one person says to another" in now and "write nothing" in now


# -- a deaf call: Meet's audio arriving and none of it anyone's (call fac6be4f62db, 2026-12-02) --


class Hearing(Page):
    """A page reporting what it heard (`page.js`'s `heard`): each read,
    `arriving` loud frames no one is known for, and `to` people's audio
    sent; `rejoins` the times the call opened the page again, `lobby_after`
    keeping a rejoin in Meet's lobby, and `then` whose audio a rejoined page sends."""

    def __init__(self):
        super().__init__()
        self.heard = {"frames": 0, "unknown": 0, "sent": {}, "packets": 0}
        self.arriving, self.to = True, []
        self.rejoins, self.lobby_after, self.then = 0, False, []

    async def state(self):
        h = self.heard
        if self.status == "in":
            h["frames"] += 25
            h["packets"] += 25
            h["unknown"] += 5 if self.arriving and not self.to else 0
            for who in self.to:
                h["sent"][who] = h["sent"].get(who, 0) + 48_000
        return {**await super().state(), "heard": {**h, "sent": dict(h["sent"])}}

    async def leave(self):
        self.status = "ended"  # Meet's "You left the meeting"

    async def reopen(self, url):
        self.rejoins += 1
        self.heard = {"frames": 0, "unknown": 0, "sent": {}, "packets": 0}
        self.status = "lobby" if self.lobby_after else "in"
        self.to = self.then


@pytest.fixture
def deaf_quick(quick, monkeypatch):
    monkeypatch.setattr(call, "DEAF_S", 0.5)


def test_a_deaf_call_says_so_rejoins_once_and_a_rejoin_that_hears_stays(dsn, team, deaf_quick):
    """Call fac6be4f62db: Meet's audio arrived, none went out as anyone's,
    and the mind told Tom "I can hear you fine". Deaf, every turn is told so;
    `DEAF_S` deaf, the call says so, rejoins, and hearing again it stays."""

    async def go():
        page = Hearing()
        c = await in_call(dsn, team, page=page)
        assert await until(lambda: c.the.unheard_since is not None)
        c.gemini.minds.append(["I can't hear you, Tom; type here."])
        c.the.chat(TOMS, "Can you hear me?")
        await settle(c.the)
        page.then = [TOMS]  # the rejoined page hears Tom
        assert await until(lambda: page.rejoins == 1)
        assert await until(lambda: c.the.unheard_since is None and page.status == "in")
        await asyncio.sleep(1.0)  # hearing, it stays
        assert not c.the.leaving.is_set()
        return c, await finish(c), page

    c, reason, page = run(go())
    assert call.DEAF_NOTE in c.gemini.prompts[0]
    assert page.rejoins == 1 and call.DEAF_LINE in page.posts and call.STILL_DEAF_LINE not in page.posts
    assert reason == "done"


def test_a_call_deaf_after_rejoining_says_so_and_leaves(dsn, team, deaf_quick):
    async def go():
        page = Hearing()
        c = await in_call(dsn, team, page=page)
        return await asyncio.wait_for(c.running, 15), page

    reason, page = run(go())
    assert page.rejoins == 1 and reason == call.DEAF_REASON
    assert page.posts.index(call.DEAF_LINE) < page.posts.index(call.STILL_DEAF_LINE)


def test_a_deaf_calls_rejoin_left_in_the_lobby_ends_saying_so(dsn, team, deaf_quick, monkeypatch):
    monkeypatch.setattr(call, "LOBBY_S", 0.5)

    async def go():
        page = Hearing()
        page.lobby_after = True
        c = await in_call(dsn, team, page=page)
        return await asyncio.wait_for(c.running, 15), page

    reason, page = run(go())
    assert page.rejoins == 1 and reason == "no one let Valor in"
    assert call.STILL_DEAF_LINE not in page.posts


def test_what_counts_as_deaf(dsn, team):
    """Deaf only with someone else here, audio arriving as no one's, and
    nothing anyone's sent, for `DEAF_S`; packets that no frame was read
    from count as arriving; a new document's counts are no reading."""

    async def go():
        _, the = await a_call_of(dsn, team, Page(), Gemini())
        return the

    the, t = run(go()), [0.0]
    the.clock = lambda: t[0]

    def reads(*heard, present=(LOGAN,)):
        the.present, the.heard_last, the.unheard_since = set(present), None, None
        out = []
        for i, h in enumerate(heard):
            t[0] = i * 10.0
            out.append(the._deaf({"frames": 0, "unknown": 0, "packets": 0, "sent": {}, **h}))
        return out

    lost = [{"frames": 25 * i, "packets": 25 * i, "unknown": 5 * i} for i in range(5)]
    assert reads(*lost) == [False, False, False, False, True]  # at 40 s, 30 s after it began
    assert reads(*lost, present=()) == [False] * 5  # Valor alone
    silent = [{"frames": 25 * i, "packets": 25 * i} for i in range(5)]
    assert reads(*silent) == [False] * 5  # a quiet call
    unread = [{"packets": 25 * i} for i in range(5)]  # Meet's audio, and the page reads none of it
    assert reads(*unread) == [False, False, False, False, True]
    one = [{**h, "sent": {LOGAN: 48_000 * i}} for i, h in enumerate(lost)]  # Logan heard, Tom silent
    assert reads(*one, present=(LOGAN, TOMS)) == [False] * 5
    assert reads(*lost[:4]) == [False] * 4  # under `DEAF_S`
    assert reads(lost[4], {"packets": 25}) == [False, False]  # a new document's counts, from 0
    # Two loud frames no one is known for, ten minutes apart, in a call that hears: never deaf.
    the.present, the.heard_last, the.unheard_since = {LOGAN}, None, None
    out = []
    for s, unknown in ((0, 0), (2, 1), (4, 1), (600, 1), (602, 2), (604, 2)):
        t[0] = float(s)
        out.append(the._deaf({"frames": s * 10, "packets": s * 10, "unknown": unknown, "sent": {}}))
        if s == 4:
            assert the.unheard_since is not None  # told the mind, while it may be deaf
        if s == 600:
            assert the.unheard_since is None  # no sign of it for `DEAF_S`: no note
    assert out == [False] * 6


# -- the 12-10 call's defects (call session 4ebe21f0d523, 2026-12-10) ---------------------------------


def test_a_line_heard_under_valors_answer_is_written_after_it_seeing_it_and_one_it_covers_says_nothing(
    dsn, team, quick, acks
):
    """Four times a sound under Valor's answer became a turn whose reply was written beside the answer and
    said the same again the moment it ended (12:43:15, 12:46:28, 12:52:24, 12:53:41 UTC). Now its mind starts
    once the answer is over, with the whole answer in the call so far, and no clip is said for it: a turn
    that writes nothing says nothing. A typed line is answered in the chat at once, as before."""

    async def go():
        page = alone()
        c = await in_call(dsn, team, page)
        assert await until(lambda: len(c.the.shorts["acks"]) == 2)
        c.gemini.minds += [["We ship Monday after the review."], ["Monday, as I said."], [""]]
        page.ahead = 1.5  # the answer plays on
        await says(c, TOMS, "When do we ship?")
        assert await until(lambda: c.the.out is not None)
        answer = c.the.out
        c.the.chat(TOMS, "Valor, which review?")  # typed: written now
        assert await until(lambda: len(c.gemini.prompts) == 2)
        await says(c, TOMS, "Valor, which review?", seconds=0.2)  # a sound under the answer, heard as a line
        await asyncio.sleep(0.4)
        waited = c.the.out is answer and len(c.gemini.prompts) == 2 and c.the.turn.under is not None
        page.ahead = 0.0
        await settle(c.the, 8)
        await finish(c)
        return c, waited, await effects(dsn, c.the.id)

    c, waited, done_ = run(go())
    assert waited
    assert said_texts(done_) == ["We ship Monday after the review."]  # no clip, no second reply
    written = c.gemini.prompts[2]
    assert "Valor (spoke): We ship Monday after the review." in written and now_of(written).endswith(call.UNDER)


@pytest.mark.parametrize("heard", ["Mm.", "Valor.", "Okay.", "Sorry, go on.", "Valor, and Friday?"])
def test_under_valors_answer_a_sound_a_backchannel_or_his_name_alone_starts_no_turn(dsn, team, quick, heard):
    """"Valor" heard under a 33 s answer drew a second copy of it (12:46:28 UTC); live, "Mm." and "Valor."
    there still drew a reply from the mind 2 and 3 times in 3. Heard while he speaks, these ask nothing;
    a line with words is written after the answer."""

    async def go():
        page = alone()
        c = await in_call(dsn, team, page)
        c.gemini.minds += [["We ship Monday."], ["Friday works too."]]
        page.ahead = 1.0
        await says(c, TOMS, "When do we ship?")
        assert await until(lambda: c.the.out is not None)
        page.ahead = 0.0
        await says(c, TOMS, heard, seconds=0.2)
        await settle(c.the, 6)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    words = heard == "Valor, and Friday?"
    assert len(c.gemini.prompts) == (2 if words else 1)
    assert said_texts(done_) == (["We ship Monday.", "Friday works too."] if words else ["We ship Monday."])
    assert any(line.endswith(f"{TOM} (spoke): {heard}") for line in c.the.lines)  # heard, in the record


def test_in_a_group_a_question_heard_under_valors_answer_gets_its_clip_once_its_words_are_coming(
    dsn, team, quick, acks
):
    """Another person's question while Valor answers cuts nothing, so it waits for the answer and is
    written after it: its clip comes `ACK_AFTER_S` after the answer ends, once the mind has words, not the
    silence of a whole model call."""

    async def go():
        page = Page()
        c = await in_call(dsn, team, page)
        asked = ack_requests(c)
        assert await until(lambda: len(c.the.shorts["thinks"]) == 2)
        going = asyncio.Event()
        c.gemini.minds += [["Monday."], ["Friday", going, " works too."]]
        page.ahead = 1.0
        await says(c, LOGAN, "Valor, when do we ship?")
        assert await until(lambda: c.the.out is not None)
        page.ahead = 0.0
        await says(c, TOMS, "Valor, what about Friday?", seconds=0.3)
        assert await until(lambda: c.the.out is None and c.the.said_at > 0)
        ended_at = asyncio.get_running_loop().time()
        assert await until(lambda: asked)  # the clip, the answer still being written
        clipped = asked[0] - ended_at
        going.set()
        await settle(c.the, 6)
        await finish(c)
        return c, clipped, await effects(dsn, c.the.id)

    c, clipped, done_ = run(go())
    assert said_texts(done_) == ["Monday.", "Hmm…", "Friday works too."]
    assert call.ACK_AFTER_S - 0.15 <= clipped <= call.ACK_AFTER_S + 0.5
    assert now_of(c.gemini.prompts[1]).endswith(call.UNDER)


def test_in_a_one_to_one_a_line_heard_under_a_read_back_is_answered_before_the_next_topic(dsn, team, quick):
    async def go():
        page = alone()
        c = await in_call(dsn, team, page)
        c.gemini.minds += [["Thursday it is. ", ("settle", {"readback": "We ship Thursday.", "by": [TOM]})],
                           ["QA is Friday."], ["Next is the launch email. Who writes it?"]]  # fmt: skip
        page.ahead = 1.0
        await says(c, TOMS, "We ship Thursday, that's decided.")
        assert await until(lambda: c.the.out is not None and c.the.lead)
        page.ahead = 0.0
        await says(c, TOMS, "And QA?", seconds=0.2)
        await settle(c.the, 8)
        await asyncio.sleep(1.0)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    nows = [now_of(p) for p in c.gemini.prompts]
    assert nows[1].endswith(call.UNDER) and nows[2] == call.NOW_LEAD.format(name=TOM) and len(nows) == 3
    assert said_texts(done_) == ["Thursday it is.", "QA is Friday.", "Next is the launch email. Who writes it?"]


@pytest.mark.parametrize("then", [None, "", "Mm-hmm.", "Sorry, go on.", "Wait, what about Friday?"])
def test_a_reply_cut_off_by_a_sound_goes_on_from_where_it_stopped(dsn, team, quick, monkeypatch, then):
    """12:47:23 UTC: 0.4 s of sound cut a 16 s answer, the transcriber gave no turn, and nothing said the
    rest; Tom: "Hello? You just cut yourself off." Now, with no turn, an empty one or only a backchannel
    after the cut, the reply goes on from its unsaid rest; a real line is answered instead."""
    monkeypatch.setattr(call, "RESUME_S", 0.8)

    async def go():
        page = alone()
        page.ahead, page.played = 30.0, 1.0
        c = await in_call(dsn, team, page)
        c.gemini.voice_s = 1.0
        c.gemini.minds += [["One two three. Four five six."], ["Four five six."]]
        await says(c, TOMS, "Tell me about the launch.")
        assert await until(lambda: c.the.out is not None and c.the.turn.task.done())
        page.ahead = 0.0
        await talk(c.the, TOMS, 0.5)  # cuts him off
        assert await until(lambda: c.page.stops == 1)
        if then is not None:
            await push(c.ears, *ended(then))
        await asyncio.sleep(call.RESUME_S + 0.4)
        await settle(c.the, 6)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    nows = [now_of(p) for p in c.gemini.prompts]
    if then == "Wait, what about Friday?":
        assert nows[1:] == [call.NOW_SPOKEN.format(name=TOM)]
        return
    assert nows[1:] == [call.NOW_RESUME.format(name=TOM, rest="Four five six.")]
    assert "Valor (spoke, cut off): One two three." in c.gemini.prompts[1]
    assert said_texts(done_) == ["One two three.", "Four five six."]
    assert not any(call.NOW_UNCAUGHT.format(name=TOM) in p for p in c.gemini.prompts)


def test_a_reply_says_three_sentences_keeps_the_rest_and_says_all_when_asked_for_more(dsn, team, quick):
    """Replies of 16-33 s, a 26 s one to a bare "Okay.": at most `SPOKEN_MOST` sentences are said, the
    rest kept for the next turn; a `settle` after the words is still done, read-backs said as they are are
    never cut, and a worker's answer the reply opened with is no longer marked said once it was cut."""

    async def go():
        c = await in_call(dsn, team, alone())
        c.the.say_next = [("When is QA?", "QA is Friday.")]
        c.gemini.minds += [["QA is Friday. One. Two. Three. Four.",
                            ("settle", {"readback": "QA Friday.", "by": [TOM]})],
                           [""],  # the next topic, opened after the read-back: nothing
                           ["Three. Four. Five. Six."],
                           [*(("settle", {"readback": f"{n} decided.", "by": [TOM]}) for n in "ABCD")]]  # fmt: skip
        await says(c, TOMS, "Okay.")
        await settle(c.the, 6)
        await says(c, TOMS, "Tell me more.")
        await settle(c.the, 6)
        await says(c, TOMS, "A, B, C and D, all yes.")
        await settle(c.the, 6)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    said = said_texts(done_)
    assert said == ["QA is Friday. One. Two.", "Three. Four. Five. Six.", "A decided. B decided. C decided. D decided."]
    assert c.the.decided[0]["decision"] == "QA Friday."
    assert call.UNSAID.format(text="Three. Four.") in c.gemini.prompts[1]
    assert call.ANSWERED.format(question="When is QA?", answer="QA is Friday.") in c.the.told
    assert call.SAID.format(question="When is QA?", answer="QA is Friday.") not in c.the.told


def test_a_question_whose_mind_looks_up_first_has_a_plain_clip_at_two_seconds_and_no_hold_once_words_come(
    dsn, team, quick, acks, holds
):
    """Call e83c4ef76ce2's silences stay fixed: a question whose mind calls a tool first still has its
    sound `ACK_AFTER_S` after their last, a plain "Ok."; "Still on it." is not said once the answer's words
    are coming, a whole sentence or not ("Still on it." 0.2 s before "Yes, they did.", 12:52:24 UTC)."""

    async def go():
        page = alone()
        c = await in_call(dsn, team, page)
        asked = ack_requests(c)
        assert await until(lambda: len(c.the.shorts["holds"]) == 2)
        going, c.gemini.then_gate = asyncio.Event(), asyncio.Event()
        c.gemini.minds += [[LOOKUP], ["Yes", going, ", they did."]]
        stopped = await says(c, TOMS, "Did they sign it?")
        assert await until(lambda: asked)  # the clip, the lookup's round still out
        c.gemini.then_gate.set()  # the answer's first words come
        await asyncio.sleep(call.HOLD_AFTER_S + 0.6)  # past when a hold was due
        going.set()
        await settle(c.the, 6)
        await finish(c)
        return asked, stopped, await effects(dsn, c.the.id)

    asked, stopped, done_ = run(go())
    assert said_texts(done_) == ["Ok.", "Yes, they did."]
    assert call.ACK_AFTER_S - 0.1 <= asked[0] - stopped <= call.ACK_AFTER_S + 0.5


def test_the_call_is_told_to_speak_short_estimate_nothing_and_never_reopen_a_discussed_topic():
    """Tom on the 12-10 call: "all your time estimates are completely your own fabrication... that's mine
    to worry about"; an "about ten hours" came from the call's notes. Items he had answered in his email
    were asked as questions, and a topic already discussed was raised again ("We already discussed that")."""
    flat = " ".join(call.INSTRUCTIONS.split())
    assert "nor a time or effort estimate unless asked: those are Tom's" in flat
    assert "never answer it with a recommendation" in call.NOW_SPOKEN
    for prompt in (call.READ_UP, call.UPDATE):
        flat = " ".join(prompt.split())
        assert "already answered in writing" in flat and "estimate" in flat
    assert "never one the call has already discussed" in " ".join(call.NOW_LEAD.split())
