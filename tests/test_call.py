"""Valor in a Meet call, its own process (`core/call.py`), driven without
Meet or Google: a page that records what it streams and posts, and a fake
Gemini whose Live sessions record what was sent them (audio, notes, tool
answers, context updates) and answer with scripted server messages
(google-genai's own types): a turn's tool calls, then its words and sound.

What is said aloud is one `meet.say` per Live turn, requested at its first
sound, its audio held until it is released and dropped when it is refused,
settled with what was said (cut where it was cut); a written answer is a
`meet.send_message`, copied to the thread once done. Tools are done as
Live calls them, a decision in the state before Live is answered. A typed
line is answered in the chat, never aloud. Live's usage is charged by
modality. A session that drops is resumed, a refused handle opens a fresh
one told the call so far, and one that cannot be opened is one line in the
chat and a leave. After the call Gemini summarises the recording, kept
whole in Yudame Tools' meeting store."""

import asyncio
import base64
import contextlib
import dataclasses
import inspect
import json
import re
import shutil
import sys
import time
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
from tests.simloop import SimLoop, run
from tests.test_kernel import at
from tests.test_meet import CODE, TOM, a_call

pytestmark = pytest.mark.spend(usd=0)
team = test_meet.team  # the project and its signed-in call profile, a fixture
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


class Session:
    """A Live session: what was sent to it, and an inbox of server
    messages `receive` yields a turn at a time, as the SDK's does. A note
    asking for a reply plays the next scripted turn (`Gemini.minds`)."""

    def __init__(self, gemini=None, instruction=""):
        self.instruction = instruction  # as configured, then as each context update replaced it
        self.sent: list[tuple[str, dict]] = []
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.handling = False  # a message yielded, its handling not yet back for the next
        self.gemini = gemini

    async def send_realtime_input(self, **kw):
        self.sent.append(("realtime", kw))

    async def send_client_content(self, **kw):
        self.sent.append(("content", kw))
        if kw.get("turn_complete") and self.gemini is not None:
            self.gemini.play(self, kw["turns"]["parts"][0]["text"].removeprefix("[note] "))

    async def send_tool_response(self, **kw):
        self.sent.append(("tool", kw))
        if self.gemini is not None and self.gemini.after_tools:
            self.gemini.after_tools.pop(0).set()

    async def send_context_update(self, **kw):
        self.sent.append(("context", kw))
        self.instruction = kw["system_instruction"]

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
            if m.server_content and m.server_content.turn_complete:
                return

    def contents(self) -> list[tuple[str, bool]]:
        """Each text sent as content, with its `turn_complete`."""
        return [
            (kw["turns"]["parts"][0]["text"], kw["turn_complete"]) for k, kw in self.sent if k == "content"
        ]

    def contexts(self) -> list[str]:
        """Each instruction sent mid-session, in order."""
        return [kw["system_instruction"] for k, kw in self.sent if k == "context"]

    def results(self) -> list[tuple[str, str]]:
        """Each tool's answer, as Live was given it."""
        return [(r.name, r.response["result"]) for k, kw in self.sent if k == "tool" for r in kw["function_responses"]]

    def audio_bytes(self) -> int:
        return sum(len(kw["audio"].data) for k, kw in self.sent if k == "realtime")


USAGE = {"prompt_token_count": 600, "response_token_count": 60, "thoughts_token_count": 40,
         "prompt_tokens_details": [{"modality": "TEXT", "token_count": 350}, {"modality": "AUDIO", "token_count": 220}],
         "response_tokens_details": [{"modality": "AUDIO", "token_count": 60}]}  # fmt: skip
MIND_USAGE = {"prompt_token_count": 3000, "candidates_token_count": 40,
              "prompt_tokens_details": [{"modality": "TEXT", "token_count": 3000}],
              "candidates_tokens_details": [{"modality": "TEXT", "token_count": 40}]}  # fmt: skip


class Gemini:
    """Gemini as the call uses it: each `connect` a new `Session` (or, while
    `fail` is above 0, a refusal raising `fail_with`), its config kept;
    `update` writes the state's updates (`updater`'s, else "no change");
    `summarise` records what it was given. `minds` scripts Live's turns,
    played on each line heard (`says`) or note asking a reply: a turn's
    rounds, each a list of text and `(tool, args)`, taken until one has words
    or calls no tool; its tools are called, each round's after the last's answer, then
    its words said, `voice_s` of sound for each text, and the turn done."""

    def __init__(self, notes=None):
        self.sessions: list[Session] = []
        self.configs: list = []
        self.fail = 0
        self.fail_with: Exception = ConnectionError("refused")
        self.connect_gate = None
        self.notes = notes or {"topic": "Launch plan", "sections": [{"heading": "The launch", "points": [
                                   {"text": "Shipping is Monday, after PR 12.", "details": ["ENG-633 first"]}]}],
                               "decisions": [{"decision": "Ship Monday", "by": ["Logan Reyes"]}],
                               "actions": [{"task": "Book QA", "owner": "Logan", "detail": "By Friday"}]}  # fmt: skip
        self.summarised: list[tuple[Path, str, bytes]] = []
        self.kinds: list[str] = []  # the platform each summary was asked for
        self.preps: list[str] = []
        self.recorded: list[str] = []
        self.updates: list[str] = []  # each state update's prompt
        self.updater = None  # writes the state's updates, when set
        self.minds: list[list] = []
        self.prompts: list[str] = []  # each turn's: Live's instruction then, and the note asking it
        self.spoken: list[str] = []  # each text a scripted turn said
        self.voice_s = 0.5
        self.after_tools: list[asyncio.Event] = []
        self.played: list[asyncio.Task] = []

    @property
    def instructions(self) -> list[str]:
        """Each session's instruction as it was opened."""
        return [c.system_instruction for c in self.configs]

    @property
    def tools(self) -> list[list[str]]:
        return [[f.name for f in c.tools[0].function_declarations] for c in self.configs]

    @property
    def results(self) -> list[tuple[str, str]]:
        return [r for session in self.sessions for r in session.results()]

    def play(self, session, now: str = "") -> None:
        """A turn of Live's on what it heard, or on `now`, a note asking one: its prompt kept (what Live
        was told then, and `now`), and the next scripted turn played (`minds`); with none, silence."""
        self.prompts.append(f"{session.instruction}\n\nNow: {now}")
        if not self.minds:
            session.inbox.put_nowait(done())
            return
        rounds = []
        while self.minds:
            rounds.append(self.minds.pop(0))
            if not any(isinstance(i, tuple) for i in rounds[-1]) or any(isinstance(i, str) for i in rounds[-1]):
                break
        self.played.append(asyncio.get_running_loop().create_task(self._turn(session, rounds)))

    async def _turn(self, session, rounds) -> None:
        words = []
        for items in rounds:
            calls = [i for i in items if isinstance(i, tuple)]
            words += [i for i in items if isinstance(i, str)]
            if calls:
                answered = asyncio.Event()
                self.after_tools.append(answered)
                session.inbox.put_nowait(types.LiveServerMessage(tool_call=types.LiveServerToolCall(
                    function_calls=[types.FunctionCall(id=f"fc-{n}-{k}", name=n, args=a) for k, (n, a) in enumerate(calls)])))  # fmt: skip
                await answered.wait()
        for text in words:
            self.spoken.append(text)
            session.inbox.put_nowait(said(text))
            session.inbox.put_nowait(audio(self.voice_s))
        session.inbox.put_nowait(done())

    @contextlib.asynccontextmanager
    async def connect(self, config):
        if self.connect_gate is not None:
            await self.connect_gate.wait()
        self.configs.append(config)
        if self.fail:
            self.fail -= 1
            raise self.fail_with
        session = Session(self, config.system_instruction)
        self.sessions.append(session)
        yield session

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


def sc(**kw) -> types.LiveServerMessage:
    return types.LiveServerMessage(server_content=types.LiveServerContent(**kw))


def audio(seconds=0.5) -> types.LiveServerMessage:
    data = b"\x01\x00" * int(seconds * call.OUT_RATE)
    return sc(
        model_turn=types.Content(parts=[types.Part(inline_data=types.Blob(data=data, mime_type="audio/pcm"))])
    )


def said(text):
    return sc(output_transcription=types.Transcription(text=text))


def heard(text) -> types.LiveServerMessage:
    return sc(input_transcription=types.Transcription(text=text))


def done(usage=USAGE):
    m = sc(turn_complete=True)
    if usage is not None:
        m.usage_metadata = types.UsageMetadata.model_validate(usage)
    return m


def resume(handle):
    return types.LiveServerMessage(
        session_resumption_update=types.LiveServerSessionResumptionUpdate(new_handle=handle, resumable=True)
    )


def go_away():
    return types.LiveServerMessage(go_away=types.LiveServerGoAway(time_left="5s"))


def reply(text, seconds=0.5, usage=USAGE) -> list[types.LiveServerMessage]:
    """A turn of Live's saying `text`: its words, its sound, its end."""
    return [said(text), audio(seconds), done(usage)]


@pytest.fixture(autouse=True)
def converted(monkeypatch):
    """The recording converted at once, as an m4a's header: the real `afconvert` a call runs when it
    ends sometimes never reported its exit under the suite's load, so `finish` timed out in one run's
    12 call tests at once (the kernel's merge runs, 2027-01-01). Every other program runs as it is."""
    real = asyncio.create_subprocess_exec

    class Done:
        returncode = 0

        async def wait(self):
            return 0

    async def exec_(*argv, **kw):
        if argv[0] != "afconvert":
            return await real(*argv, **kw)
        Path(argv[-1]).write_bytes(b"\x00\x00\x00\x18ftypM4A \x00\x00\x02\x00M4A isom")
        return Done()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", exec_)


@pytest.fixture(autouse=True)
def listened(monkeypatch):
    """A call's `db.listen` connection named to its `SimLoop` as quiet: it waits on notifications for the
    whole call, and its clock would otherwise never move."""
    listen = db.listen

    async def listening(*a, **kw):
        conn = await listen(*a, **kw)
        if isinstance(loop := asyncio.get_running_loop(), SimLoop):
            loop.listening(conn)
        return conn

    monkeypatch.setattr(db, "listen", listening)


def clock() -> float:
    """The call's clock, its loop's: simulated under `run`."""
    return asyncio.get_running_loop().time()


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(call, "STATE_S", 0.05)
    monkeypatch.setattr(call, "MIX_S", 0.02)
    monkeypatch.setattr(call, "STRETCH_S", 0.3)
    monkeypatch.setattr(call, "QUIET_S", 0.3)
    monkeypatch.setattr(call, "GAP_S", 0.0)  # Live's replies here come at once; its own wait is 1.8 s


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
    inviter=None,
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
    if inviter:
        info["inviter"] = inviter
    if preparer is not None:  # the state's updates, the call's model's
        gemini.updater = preparer
    the = call.Call(session_id, info, page, dsn=dsn, gemini=gemini, worker=worker or no_worker,
                    worker_ready=ready_now, reader=reader, project=team.project, store=str(team.profile.parent / "store" / "Meetings"),
                    judge=judge, clock=clock)  # fmt: skip
    update, the.updating = the._update, 0

    async def counted_update():  # `settle` waits for a state update running
        the.updating += 1
        try:
            await update()
        finally:
            the.updating -= 1

    the._update = counted_update
    return brief, the


async def in_call(dsn, team, page=None, gemini=None, **kw):
    """A call joined, its Live session open and who is here known."""
    page, gemini = page or Page(), gemini or Gemini()
    brief, the = await a_call_of(dsn, team, page, gemini, **kw)
    running = asyncio.create_task(the.run())
    assert await until(lambda: gemini.sessions and the.session is not None)
    assert await until(lambda: call.JOIN_LINE in page.posts)
    assert await until(lambda: len(the.present) == len([p for p in page.people if not p["me"]]))
    # Live told who is here, which follows knowing it (the kernel's suite at afe6e4225, under load).
    assert await until(lambda: all(the.names.get(w, w) in the.context_sent for w in the.present))
    return SimpleNamespace(brief=brief, the=the, page=page, gemini=gemini, running=running,
                           session=gemini.sessions[-1])  # fmt: skip


async def settle(the, s=3.0):
    """Until every message pushed to Live is handled, every job and usage write is done, every post is
    sent, and no state update is due or running. Before Live's usage was written beside the receive loop
    (task 18ee4bd5), its awaited write gave an update asked by a turn the time to begin."""

    def live_idle():
        return the.session is None or (the.session.inbox.empty() and not the.session.handling)

    def idle():
        return (
            live_idle() and the.posts.empty() and not the.asking and not the.due.is_set()
            and not getattr(the, "updating", 0) and not [j for j in [*the.jobs, *the.metering] if not j.done()]
        )  # fmt: skip

    for _ in range(int(s / 0.02)):
        await asyncio.sleep(0.02)
        if idle():
            await asyncio.sleep(0.05)
            if idle():
                return
    raise AssertionError("the call never settled")


async def push(session, *messages):
    for m in messages:
        session.inbox.put_nowait(m)
    await asyncio.sleep(0.1)


async def says(c, who, text, seconds=0.4, stall=0.0) -> float:
    """`who` speaks `text` and Live's transcript of it comes: when they stopped, on the loop's clock.
    `stall` blocks the machine that many real seconds between the two, as a loaded suite did."""
    await talk(c.the, who, seconds)
    stopped = asyncio.get_running_loop().time()
    await until(lambda: not len(c.the.buffers.get(who, ())))
    time.sleep(stall)  # noqa: ASYNC251  the stall is the point: after the sound is heard, before its words
    await push(c.the.session or c.session, heard(text))
    await c.the._show()
    c.gemini.play(c.the.session or c.session)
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
    """`who` speaking for `seconds`, as Meet sends it: in time on the loop's
    clock, kept 0.2 s ahead of the mix however late the loop wakes. Sent 50 ms a sleep,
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
    """What a turn was asked, the note asking it (none for what Live heard)."""
    return prompt.rpartition("\n\nNow: ")[2]


def said_texts(done_) -> list[str]:
    return [e["result"]["spoken_text"] for e in done_ if e["type"] == "meet.say"]


# -- speaking -------------------------------------------------------------------


def test_a_reply_is_one_say_its_audio_held_until_released_and_settled_with_what_was_said(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds.append(["We ship Monday.", " QA is done."])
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
    # Held until released, then one fresh chunk, the rest after it, never fresh.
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
        c.gemini.minds.append([])  # Live completes its turn with nothing in it
        await says(c, TOMS, "Valor, hang on a second.")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id), await bridges.rows(dsn, c.the.id)

    c, done_, rows = run(go())
    assert c.page.streams == [] and not said_texts(done_)
    assert [r["payload"]["text"] for r in rows if r["type"] == "call.heard"] == ["Valor, hang on a second."]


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
    Tom's call, 2026-11-06). Live is told what was heard of the reply."""

    async def go():
        page = Page()
        page.ahead, page.played = 30.0, 1.0
        c = await in_call(dsn, team, page)
        c.gemini.voice_s = 1.0
        c.gemini.minds.append(["one two three.", " four five six."])
        await says(c, LOGAN, "Valor, tell me about the launch.")
        assert await until(lambda: c.the.out is not None and c.the.reply is None)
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
    assert ("[note] Logan cut you off; they heard only: one two three.", False) in c.session.contents()


@pytest.mark.parametrize("quiet_between", [True, False])
def test_valor_answers_who_spoke_his_name_and_their_words_over_him_cut_him_and_side_talk_does_not(
    dsn, team, quick, quiet_between
):
    """Live took the side-talker before a question as the person answered,
    and their words over the reply cut Valor off (the live test,
    2026-11-06). A reply answers whoever spoke most since the last line."""

    async def go():
        page = Page()
        page.ahead, page.played = 30.0, 1.0
        c = await in_call(dsn, team, page)
        await says(c, TOMS, "Sam, did the invoice come?", 0.6)
        if quiet_between:
            await asyncio.sleep(0.5)
        c.gemini.minds.append(["one two three four five six."])
        await says(c, LOGAN, "Valor, tell me about the launch.", 0.6)
        assert await until(lambda: c.the.out is not None and c.the.reply is None)
        await talk(c.the, TOMS, 0.6)  # side talk over the reply
        side = c.page.stops
        await talk(c.the, LOGAN, 0.6)  # the person answered
        await settle(c.the)
        await finish(c)
        return c, side

    c, side = run(go())
    assert side == 0 and c.page.stops == 1 and c.the.answering == LOGAN


def test_valors_own_audio_is_not_sent_and_silence_is(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team)
        c.the.hear("devices/9", loud(), 48_000)  # Valor's own track
        await asyncio.sleep(0.3)
        await finish(c)
        return c.session

    session = run(go())
    sent = [kw["audio"] for k, kw in session.sent if k == "realtime"]
    assert session.audio_bytes() > 0 and all(b.mime_type == "audio/pcm;rate=16000" for b in sent)
    assert all(not any(b.data) for b in sent)


def test_each_stretch_heard_is_credited_to_whoever_was_loudest_in_it(dsn, team, quick):
    """What Live heard is a line once everyone is quiet `STRETCH_S` with no reply begun, or as Live
    begins one; said by whoever spoke most since the last."""

    async def go():
        c = await in_call(dsn, team)
        await talk(c.the, LOGAN, 0.5)
        await talk(c.the, TOMS, 0.1)
        await push(c.session, heard("I think Monday."))
        await asyncio.sleep(0.5)
        await talk(c.the, TOMS, 0.6)
        await push(c.session, heard("Tuesday is better."), *reply("Noted."))
        await settle(c.the)
        await finish(c)
        return c, await bridges.rows(dsn, c.the.id)

    c, rows = run(go())
    turns = [(r["payload"]["name"], r["payload"]["text"]) for r in rows if r["type"] == "call.heard"]
    assert turns == [("Logan", "I think Monday."), (TOM, "Tuesday is better.")]
    assert c.the.segments[1]["start"] <= c.the.segments[1]["end"] and c.the.answering == TOMS


def test_a_change_of_speaker_with_no_pause_ends_the_line_under_the_one_who_spoke(dsn, team, quick):
    """The live group test (2026-12-29): three people talking back to back were one line under one
    of them, and the reply to the next asking answered that one and was cut off by them. Someone else
    the loudest for `CHANGE_S` ends the line `LAG_S` later, under who spoke before."""

    async def go():
        c = await in_call(dsn, team)
        await talk(c.the, LOGAN, 0.6)
        await push(c.session, heard("The emails went out yesterday."))
        await talk(c.the, TOMS, 1.2)  # straight on, no pause
        await push(c.session, heard("Valor, are you hearing us?"), *reply("Yes, I hear you both."))
        await settle(c.the)
        await finish(c)
        return c, await bridges.rows(dsn, c.the.id)

    c, rows = run(go())
    lines = [(r["payload"]["name"], r["payload"]["text"]) for r in rows if r["type"] == "call.heard"]
    assert lines == [("Logan", "The emails went out yesterday."), (TOM, "Valor, are you hearing us?")]
    assert c.the.answering == TOMS


def test_with_one_other_person_live_is_told_all_they_say_is_to_valor(dsn, team, quick):
    """Tom's "Hello" in a call with only him got no answer (2026-11-05). Call bc875b01ad8e (2026-12-02):
    Tom talking to someone on another app was "to you", and the mind argued that aloud for two minutes;
    the line names the exception."""

    async def go():
        c = await in_call(dsn, team, alone())
        await finish(c)
        return c

    c = run(go())
    told = c.the.context_sent
    here = next(x for x in told.split("\n") if x.startswith(f"Only {TOM} is here with you"))
    assert "unless they are plainly talking to someone else" in here


def test_once_a_minute_the_log_says_what_the_call_heard_from_the_page_to_live_and_back(
    dsn, team, quick, monkeypatch, capsys
):
    """Call 2154b7225746 (2026-11-30) heard no one for 52 minutes and its log
    said nothing of why. Each line names each person's audio from the page,
    its loudest and seconds voiced, who sent none, the audio sent to Live and
    the sends that failed, and what came back."""
    monkeypatch.setattr(call, "HEARING_S", 0.6)

    async def go():
        c = await in_call(dsn, team)
        await talk(c.the, TOMS, 0.3)
        c.the.hear(LOGAN, np.full(2400, 0.001, np.float32), 48_000)  # under `SPEAKING`
        await push(c.session, heard("Morning all."))
        await asyncio.sleep(0.7)
        c.session.send_realtime_input = None  # the sends fail
        await talk(c.the, TOMS, 0.2)
        await asyncio.sleep(0.7)
        await finish(c)

    run(go())
    lines = [x for x in capsys.readouterr().out.splitlines() if ": heard in the last" in x]
    (first,) = [x for x in lines if "back from it 12 characters heard" in x]
    # Under load a window can close between Tom's audio and Live's transcript of it (the kernel's
    # suite at 27b2cbd44, load 15-20): what was heard before the transcript is in the lines up to it.
    upto = lines[: lines.index(first) + 1]
    assert any(re.search(r"Logan 0\.\d s \(loudest 0\.00\d, voiced 0\.0 s\)", x) for x in upto)
    assert any(re.search(rf"from the page {TOM} 0\.\d s \(loudest 0\.200, voiced 0\.\d s\)", x) for x in upto)
    assert all(re.search(r"sent to Live \d+\.\d s, 0 sends failed", x) for x in upto)
    assert any(re.search(r", [1-9]\d* sends failed \(\d+\.\d s lost\)", x) and "no audio from Logan" in x
               for x in lines[lines.index(first) + 1 :])  # fmt: skip


def test_a_decision_is_in_lives_instruction_before_it_is_answered_and_a_context_is_sent_only_changed(
    dsn, team, quick
):
    """2026-11-25: notes written before Tom's no relisted the item, and it was asked again three times.
    A `settle` is in the state, and in what Live is told, before Live hears it was recorded; the context
    goes again only once it changes."""

    async def go():
        c = await in_call(dsn, team, alone())
        await asyncio.sleep(0.3)
        before = len(c.session.contexts())
        c.gemini.minds += [[("settle", {"readback": "We launch Thursday the 4th."})], ["Thursday it is."]]
        await says(c, TOMS, "Let's launch Thursday, that's decided.")
        await settle(c.the)
        await asyncio.sleep(0.3)  # a few rounds of `watch`, nothing new
        await finish(c)
        return c, before

    c, before = run(go())
    kinds = [k for k, _ in c.session.sent if k in ("context", "tool")]
    told = kinds.index("tool")
    assert "context" in kinds[:told]  # the decision reached Live before the tool's answer did
    decided = [x for x in c.session.contexts() if "We launch Thursday the 4th." in x]
    assert decided and decided[0].count("- We launch Thursday the 4th.") == 1
    assert len(set(c.session.contexts())) == len(c.session.contexts())  # each sent once
    assert c.session.results() == [("settle", "recorded")] and before <= 1


def test_what_cuts_valor_off_while_lives_turn_still_runs_is_sent_again_once_it_is_over(dsn, team, quick):
    """Live hears nothing sent while its own turn runs: "we decided the launch is Thursday", said over a
    reply it was still sending, was in no transcript (2026-12-29; add2fe625, 2026-11-19: gaps of up to
    13 s, the words that settled an item lost). From the `BARGE_S` that cut him, what the person says
    until that turn is over is sent again once it is; after it, nothing is sent twice."""

    async def go():
        page = Page()
        page.ahead, page.played = 30.0, 1.0
        c = await in_call(dsn, team, page)
        await talk(c.the, LOGAN, 0.4)
        await push(c.session, heard("Valor, tell me a story."), said("Once upon"), audio(1.0))  # no end yet
        assert await until(lambda: c.the.out is not None)
        await talk(c.the, LOGAN, 1.2)  # cuts in, and goes on, while Live's turn still runs
        assert c.page.stops == 1 and c.the.kept is not None
        sent_before = c.session.audio_bytes()
        await push(c.session, said(" a time."), audio(0.5), done())
        assert await until(lambda: c.the.kept is None)
        await asyncio.sleep(0.2)
        resent = c.session.audio_bytes() - sent_before
        await talk(c.the, LOGAN, 0.4)
        await asyncio.sleep(0.2)
        await finish(c)
        return c, resent

    c, resent = run(go())
    chunks = [len(kw["audio"].data) for k, kw in c.session.sent if k == "realtime"]
    assert resent >= 2 * int(1.2 * call.RATE)  # all he said over it, again, from the cut
    assert max(chunks) >= 2 * int(1.2 * call.RATE) and sorted(chunks)[-2] < 2 * int(0.5 * call.RATE)


def test_what_is_heard_while_the_session_reconnects_is_sent_to_the_next(dsn, team, quick):
    """Nothing said is lost across a reconnect: the mix kept while no session is open goes to the next."""

    async def go():
        c = await in_call(dsn, team)
        c.gemini.connect_gate = asyncio.Event()  # the next open waits
        await push(c.session, go_away())
        assert await until(lambda: c.the.session is None)
        await talk(c.the, TOMS, 0.5)
        c.gemini.connect_gate.set()
        assert await until(lambda: len(c.gemini.sessions) == 2 and c.gemini.sessions[1].audio_bytes() > 0)
        await asyncio.sleep(0.2)
        await finish(c)
        return c.gemini.sessions[1]

    first = next(kw["audio"].data for k, kw in run(go()).sent if k == "realtime")
    assert len(first) >= 2 * int(0.4 * call.RATE) and any(first)  # Tom's half second, in one send


# -- whether a reply Live began may sound (call a2d4eca19d19, 2026-12-30) ------------------------------


class Judge:
    """The judgement port as a call asks it `call.addressed`: the words in `to` are said to him, the
    rest not, those in `unsure` abstain; each answered `delay` s on, or `fail` raised."""

    def __init__(self, to=(), unsure=(), delay=0.0, fail=None, stubborn=False, late=()):
        self.to, self.unsure, self.delay, self.fail, self.stubborn = set(to), set(unsure), delay, fail, stubborn
        self.late = set(late)  # these words answered a second on, past a test's `JUDGE_S`
        self.asked: list[dict[str, str]] = []
        self.answered = 0  # judgements returned, for a test to wait on rather than the clock

    async def judge(self, task, inputs, *, task_id, ref, dsn):
        assert task.site == "call.addressed"
        self.asked.append(dict(inputs))
        try:
            await asyncio.sleep(1.0 if inputs["line"].partition(": ")[2] in self.late else self.delay)
        except asyncio.CancelledError:  # stubborn: finishing its record's write first, as the port's
            if not self.stubborn:
                raise
            await asyncio.sleep(self.delay)
        if self.fail is not None:
            raise self.fail
        words = inputs["line"].partition(": ")[2]
        picked = {} if words in self.unsure else {"to": "to_valor" if words in self.to else "not_to_valor"}
        self.answered += 1
        return SimpleNamespace(answered=True, payload={"picked": picked})


def unheard(c) -> list[str]:
    return [t for t, _ in c.session.contents() if t.startswith("[note] Not said, and no one heard it")]


def test_in_a_group_the_four_lines_live_answered_unaddressed_are_dropped_unheard_and_a_named_one_is_said(
    dsn, team, quick
):
    """Call a2d4eca19d19 (2026-12-30), in made-up words: Live answered a person mid-thought, an "absolutely"
    with an unasked read-back (`settle`), a line about him, and a "that's good", none naming him, and he
    was asked to leave. Each is dropped before a sound: no say, no audio, its tool not done (no read-back
    posted, no decision recorded), Live told; none is judged, as none names him. Then a line naming him,
    judged to him, is said."""
    judge = Judge(to={"Valor, what's the launch date?"})

    async def go():
        c = await in_call(dsn, team, judge=judge)
        c.gemini.minds += [
            ["I'm caught up and ready."],
            [("settle", {"ids": ["t1/q1"], "readback": "That settles everyone trying every form."})],
            ["That settles it."],
            ["I'm here to help the team."],
            ["We're on track."],
            ["Thursday the ninth."],
        ]
        for who, words in ((LOGAN, "so it's smart that everyone tries every form, because"),
                           (TOMS, "Yeah, totally."),
                           (LOGAN, "He isn't meant to cut in. We've been trying him on a few calls."),
                           (TOMS, "That's good."), (LOGAN, "Valor, what's the launch date?")):  # fmt: skip
            await says(c, who, words)
            await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert said_texts(done_) == ["Thursday the ninth."]
    assert len(c.page.streams) == 1 and c.page.posts == [call.JOIN_LINE]
    assert not c.the.decided and ("settle", call.NOT_DONE) in c.gemini.results
    assert len(unheard(c)) == 4
    assert [a["line"] for a in judge.asked] == ["Logan: Valor, what's the launch date?"]
    assert judge.asked[0]["here"] == f"Logan, {TOM}"


@pytest.mark.parametrize(
    ("words", "judged", "sounds"),
    [
        ("Valor, can you hear us?", {"to": {"Valor, can you hear us?"}}, True),
        ("Vala, can you hear us?", {"to": {"Vala, can you hear us?"}}, True),  # misheard
        ("I think Valor joined before me.", {}, False),  # about him
        ("We kept it here so Valer can see it.", {}, False),
        ("Valor, can you hear us?", {"unsure": {"Valor, can you hear us?"}}, True),
        ("Valor, can you hear us?", {"fail": RuntimeError("down")}, True),
        ("Valor, can you hear us?", {"delay": 1.0}, True),  # later than `JUDGE_S`
        ("Valor, can you hear us?", {"delay": 1.0, "stubborn": True, "to": ()}, True),  # not cancelled
    ],
)
def test_in_a_group_a_line_naming_him_sounds_unless_judged_not_to_him(dsn, team, quick, monkeypatch, words,
                                                                      judged, sounds):
    monkeypatch.setattr(call, "JUDGE_S", 0.3)
    judge = Judge(**judged)

    async def go():
        c = await in_call(dsn, team, judge=judge)
        c.gemini.minds.append(["Yes."])
        await says(c, LOGAN, words)
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert said_texts(done_) == (["Yes."] if sounds else [])
    assert [a["line"] for a in judge.asked] == [f"Logan: {words}"]
    assert len(unheard(c)) == (0 if sounds else 1)


@pytest.mark.parametrize("then", ["the one answered", "someone else", "a second line"])
def test_in_a_group_only_the_answered_persons_next_line_follows_his_answer(dsn, team, quick, then):
    """Straight on from his answer is the first line of the person he answered, judged; another
    person's line ("Logan, lunch after?") or their line after another is not to him."""
    judge = Judge(to={"Valor, when do we ship?", "And QA?"})

    async def go():
        c = await in_call(dsn, team, judge=judge)
        c.gemini.minds += [["Monday."], ["Done Friday."]]
        await says(c, LOGAN, "Valor, when do we ship?")
        await settle(c.the)
        if then == "a second line":
            c.gemini.minds.insert(0, [])
            await says(c, LOGAN, "Okay.")
            await settle(c.the)
        await says(c, TOMS if then == "someone else" else LOGAN, "And QA?")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    _, done_ = run(go())
    follows = then == "the one answered"
    assert said_texts(done_) == ["Monday.", *(["Done Friday."] if follows else [])]
    assert len(judge.asked) == (2 if follows else 1)


def test_a_dropped_reply_asks_the_worker_nothing_and_keeps_the_answer_to_say(dsn, team, quick):
    """Its tool calls are answered before they act: an `ask` that ran would bring an answer to say
    unasked. An answer it was told to say stays to say, for a reply to him."""
    asked = []

    async def worker(question):
        asked.append(question)
        return "x"

    async def go():
        c = await in_call(dsn, team, worker=worker, judge=Judge())
        c.the.say_next = [("When did the import ship?", "Tuesday.")]
        await c.the._show()
        c.gemini.minds += [[("ask", {"question": "What is the error rate?"})], ["Let me check, and Tuesday."]]
        await says(c, LOGAN, "The import went fine I think.")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert asked == [] and said_texts(done_) == [] and ("ask", call.NOT_DONE) in c.gemini.results
    assert c.the.say_next == [("When did the import ship?", "Tuesday.")]


@pytest.mark.parametrize("named", [True, False])
def test_a_dropped_reply_still_leaves_when_the_words_name_him(dsn, team, quick, named):
    """"Valor, you can leave" with talk to the others after it, judged not to him, left him in the call
    (call a2d4eca19d19 replayed, 2026-12-30): leaving says nothing over anyone. Unnamed, it stays."""
    words = ("Valor, you can leave. Anyway, I think that's a good step." if named
             else "You can leave it there. Anyway, that's a good step.")  # fmt: skip

    async def go():
        c = await in_call(dsn, team, judge=Judge())
        c.gemini.minds += [[("leave", {"why": "asked"})], ["Goodbye."]]
        await says(c, LOGAN, words)
        await settle(c.the)
        left = c.the.leaving.is_set()
        await finish(c)
        return c, left, await effects(dsn, c.the.id)

    _, left, done_ = run(go())
    assert left == named and said_texts(done_) == []


def test_a_turn_the_call_asks_for_is_said_and_one_begun_on_new_words_is_judged(dsn, team, quick):
    """A failed post said aloud (`_say_unposted`) is a turn the call asked for: said, unjudged. Words heard
    before Live's reply to it began are what it answers, so that reply is judged."""
    judge = Judge()

    async def go():
        page = Page()
        c = await in_call(dsn, team, page, judge=judge)
        c.gemini.minds.append(["The notes link is in the thread."])
        c.the.unposted.append("the notes link")
        assert await until(lambda: c.page.streams)
        await settle(c.the)
        c.the.asked_turn = True  # asked for, and the reply begun after new words
        c.gemini.minds.append(["Something else."])
        await says(c, TOMS, "Lunch after this?")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    _, done_ = run(go())
    assert said_texts(done_) == ["The notes link is in the thread."]
    assert [a["line"] for a in judge.asked] == []  # unnamed in a group: dropped unjudged


def test_one_participant_may_be_a_room_so_every_line_is_judged_by_its_words(dsn, team, quick):
    """Tom, 2026-12-30: the team around a table, Valor on speaker, one participant's audio. Their talk
    among themselves is dropped; a line to him is said."""
    judge = Judge(to={"Valor, what did we decide on the launch?"})

    async def go():
        c = await in_call(dsn, team, alone(), judge=judge)
        c.gemini.minds += [["I don't know."], ["Thursday."]]
        await says(c, TOMS, "Did the printer send the proofs? No, I'll chase them.")
        await settle(c.the)
        await says(c, TOMS, "Valor, what did we decide on the launch?")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    _, done_ = run(go())
    assert said_texts(done_) == ["Thursday."] and len(judge.asked) == 2


# -- a group call answers forward, a 1:1 reads back (call 336ed64467f1, 2026-12-31) --------------------

# Made-up words in the shape of that call's moments: the team around one microphone, Valor named at the
# start and the end, talk among themselves between.
ROOM = [
    ("Okay, Valor, you're online.", "to", ["Hello, I'm here."]),
    ("No, it was Jo's idea, anyway.", "not", ["I'll note Jo as owner."]),
    ("So Jo needs to know whether the QA pass goes first.", "not", ["Since QA is booked, it can go first."]),
    ("Tell us what you've got so far and the gaps.", "to", ["No one has asked for it yet: that's the gap to check."]),  # 5:42
    ("We ship Thursday then, after QA signs off.", "unsure", ["I will note that we ship Thursday after QA."]),  # 7:06
    ("When did the last release go out?", "late", [("ask", {"question": "When did the last release go out?"})]),  # 13:13
    ("We don't want the pricing page late if QA slips a day.", "late", ["That aligns with keeping the date."]),  # 20:08
    ("I'd be curious if he would just say something.", "late", ["We have covered the ship date and QA."]),  # 21:23
    ("I'm good. See you, Valor, we're done now.", "late", [("leave", {"why": "wrapped up"}), "Goodbye."]),  # 22:19
]


def test_a_room_on_one_microphone_is_a_group_after_two_asides_and_says_nothing_it_was_not_asked(
    dsn, team, quick, monkeypatch
):
    """Call 336ed64467f1 (2026-12-31): the team around Tom's microphone, one participant, ran as a 1:1;
    three unasked restatements sounded (one judged unsure, two late) and a lookup no one asked him for
    was said at a pause. Two lines not to him make it a group: from then the group cut, an unnamed line
    plays only judged to him, and a named one late still plays."""
    monkeypatch.setattr(call, "JUDGE_S", 0.3)
    judge = Judge(to={w for w, j, _ in ROOM if j == "to"}, unsure={w for w, j, _ in ROOM if j == "unsure"},
                  late={w for w, j, _ in ROOM if j == "late"})  # fmt: skip
    asked, cut = [], []

    async def worker(question):
        asked.append(question)
        return "Nothing records it."

    async def go():
        c = await in_call(dsn, team, alone(), judge=judge, worker=worker)
        for n, (words, _, mind) in enumerate(ROOM):
            c.gemini.minds.append(mind)
            await says(c, TOMS, words)
            await settle(c.the)
            # A late judgement's result comes: waited for, not 1.1 s of a wall a loaded suite outran.
            assert await until(lambda: judge.answered == len(judge.asked), 10)
            await settle(c.the)
            cut.append(c.the.group)
        told = c.the.context_sent
        await finish(c)
        return c, told, await effects(dsn, c.the.id)

    c, told, done_ = run(go())
    assert cut[:3] == [False, False, True] and all(cut[2:])
    assert said_texts(done_) == ["Hello, I'm here.", "No one has asked for it yet: that's the gap to check.", "Goodbye."]
    assert asked == [] and ("ask", call.NOT_DONE) in c.gemini.results and c.the.leaving.is_set()
    assert told.startswith(c.the.instructions[True]) and "(several people around one microphone)" in told


def test_a_second_aside_judged_after_judge_s_still_makes_the_room_a_group(dsn, team, quick, monkeypatch):
    """Eight of that call's 26 judgements came after `JUDGE_S`: the room is told from each one's result,
    whenever it comes, and Live is shown the group cut then."""
    monkeypatch.setattr(call, "JUDGE_S", 0.3)
    judge = Judge(late={"And the second one?"})

    async def go():
        c = await in_call(dsn, team, alone(), judge=judge)
        c.gemini.minds += [["Mm."], ["Mm."]]
        for words in ("Is the first one done?", "And the second one?"):
            await says(c, TOMS, words)
            await settle(c.the)
        assert await until(lambda: c.the.group)
        await settle(c.the)
        told = c.the.session.instruction
        await finish(c)
        return c, told, await effects(dsn, c.the.id)

    c, told, done_ = run(go())
    # Late, the second was said as a 1:1's would be; its result, when it came, made the room a group.
    assert said_texts(done_) == ["Mm."] and len(c.the.asides) == 2
    assert told.startswith(c.the.instructions[True])


def test_a_one_to_one_with_one_aside_keeps_its_read_backs_and_answers_an_unsure_line(dsn, team, quick):
    """One aside (Tom on another app, call bc875b01ad8e) leaves a 1:1 one: its cut, read-backs and all,
    and a line the judgement is unsure of is answered."""

    async def go():
        c = await in_call(dsn, team, alone(), judge=Judge(unsure={"And the price?"}))
        c.gemini.minds += [["Mm."], ["Forty a seat."]]
        await says(c, TOMS, "Hang on, I'm on the other call.")
        await settle(c.the)
        await says(c, TOMS, "And the price?")
        await settle(c.the)
        told = c.the.context_sent
        await finish(c)
        return c, told, await effects(dsn, c.the.id)

    c, told, done_ = run(go())
    assert not c.the.group and len(c.the.asides) == 1 and said_texts(done_) == ["Forty a seat."]
    assert told.startswith(c.the.instructions[False]) and "read it back in a sentence" in told


def test_one_line_judged_again_and_again_is_one_aside_and_the_call_stays_a_one_to_one(dsn, team, quick):
    """The live 1:1 test (2026-12-31): Live asked again after each dropped reply, and the one line it
    answered was judged nine times; counted nine asides, the 1:1 turned group. One line is one aside."""

    judge = Judge()

    async def go():
        c = await in_call(dsn, team, alone(), judge=judge)
        c.gemini.minds += [["Mm."]]
        await says(c, TOMS, "Hang on, I'm on the other call.")
        await settle(c.the)
        for _ in range(3):  # Live begins replies again to the same line
            c.gemini.minds.append(["Mm."])
            c.gemini.play(c.session)
            await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert len(judge.asked) == 4 and len(c.the.asides) == 1 and not c.the.group


def test_a_post_of_his_own_after_a_named_question_leaves_his_answer_to_it_to_sound(dsn, team, quick):
    """The live group test (2026-12-31): a decision the others made was posted in the chat (recorded from
    the state) as Logan asked him what was open, and the reply Live began after its tool's answer was
    dropped as "nothing was said to you". Only what he says is a reply; his post is not."""
    judge = Judge(to={"Valor, what's open for us today?"})

    async def go():
        c = await in_call(dsn, team, judge=judge)
        await says(c, LOGAN, "Valor, what's open for us today?")
        await settle(c.the)
        c.the.lines.append("[0:09] Valor (typed): We ship Thursday.")
        c.gemini.minds.append(["The support rota is open."])
        c.gemini.play(c.session)
        await settle(c.the)
        await finish(c)
        return await effects(dsn, c.the.id)

    assert said_texts(run(go())) == ["The support rota is open."]


@pytest.mark.parametrize("words", ["Valor, who covers launch week?", None])
def test_a_reply_begun_before_its_words_were_transcribed_is_gated_on_them_when_they_come(dsn, team, quick, words):
    """The live room test (2026-12-31): Live answered "who covers launch week?" before its transcript of
    it came, and the reply was dropped as said to no one. Words within `LAG_S` are the line it answers;
    none, it is dropped."""
    judge = Judge(to={"Valor, who covers launch week?"})

    async def go():
        c = await in_call(dsn, team, judge=judge)
        await talk(c.the, LOGAN, 0.4)
        c.gemini.minds.append(["Kim covers it."])
        c.gemini.play(c.session)  # Live begins with no words yet heard
        await asyncio.sleep(0.1)
        if words:
            await push(c.session, heard(words))
        await settle(c.the)
        await finish(c)
        return await effects(dsn, c.the.id)

    assert said_texts(run(go())) == (["Kim covers it."] if words else [])


def test_in_a_group_an_unnamed_line_the_judgement_is_unsure_of_is_not_answered(dsn, team, quick):
    """With two others, a line straight on from his answer is judged; unsure, it was said (task
    f1996893), and now waits: in a group, only a named line leans answered."""

    async def go():
        c = await in_call(dsn, team, judge=Judge(to={"Valor, when do we ship?"}, unsure={"And QA?"}))
        c.gemini.minds += [["Monday."], ["QA is Friday."]]
        await says(c, LOGAN, "Valor, when do we ship?")
        await settle(c.the)
        await says(c, LOGAN, "And QA?")
        await settle(c.the)
        await finish(c)
        return await effects(dsn, c.the.id)

    assert said_texts(run(go())) == ["Monday."]


def test_a_group_decision_on_a_line_not_to_him_is_recorded_from_the_update_and_said_nowhere(
    dsn, team, quick, monkeypatch
):
    """In a group most decisions are made among the others: Live's reply to one is dropped and its
    `settle` not done, so the state's update records it (`DECIDED`), said by no one: the call's chat
    has it as every recorded decision (its `settles`), never a voice."""
    monkeypatch.setattr(call, "UPDATE_LINES", 50)
    words = "Right, we ship Thursday then, Logan."

    async def preparer(prompt):
        if words not in prompt:
            return "Topics: the ship date, open."
        return f"Topics: the ship date.\nDecided: #{line_of(prompt, words)}: We ship Thursday."

    async def go():
        c = await an_invited_call(dsn, team, preparer, judge=Judge())
        c.gemini.minds += [[("settle", {"readback": "We ship Thursday."}), "So we ship Thursday."]]
        await says(c, TOMS, words)
        await settle(c.the, 6)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert [(d["decision"], d["by"]) for d in c.the.decided] == [("We ship Thursday.", [TOM])]
    assert said_texts(done_) == [] and ("settle", call.NOT_DONE) in c.gemini.results
    assert c.page.posts == [call.JOIN_LINE, "We ship Thursday."]


def test_a_call_that_gains_or_loses_a_person_is_told_the_other_cut(dsn, team, quick):
    """Who is here is read every `STATE_S`, and Live's instruction replaced when it changes (`_show`):
    a group thinning to one is a 1:1 again, read-backs back."""

    async def go():
        page = Page()
        c = await in_call(dsn, team, page)
        group = c.the.session.instruction
        page.people = page.people[:2]
        assert await until(lambda: not c.the.group)
        assert await until(lambda: c.the.session.instruction.startswith(c.the.instructions[False]))
        await finish(c)
        return c, group

    c, group = run(go())
    assert group.startswith(c.the.instructions[True]) and c.the.instructions[True] != c.the.instructions[False]


def test_the_call_is_told_in_two_cuts_of_one_text_the_group_one_never_to_restate():
    """Tom, 2026-12-31 (thread 1798691533.764779): in a 1:1 the read-back and leading stay; in a group
    stating what everyone understood takes it backward, and his 04:55 "bifurcate the system prompt".
    Each cut carries its own section and its own lines, none of the other's, from one text."""
    one, group = (" ".join(call.system("acme", group=g).split()) for g in (False, True))
    sections = {g: " ".join(persona.section(settings.persona_dir, call.CUTS[g]["section"]).split())
                for g in call.CUTS}  # fmt: skip
    shared = " ".join(persona.section(settings.persona_dir, "In a call").split())
    assert shared in one and shared in group
    assert sections[False] in one and sections[False] not in group
    assert sections[True] in group and sections[True] not in one
    for line in ("read it back in a sentence", "Nothing follows the read-back", "Restate what you heard",
                 "reads it back", "Lead the call", "open the next item or open question"):  # fmt: skip
        assert line in one and line not in group, line
    for line in ("Never restate, read back, summarise, confirm or agree", "Forward, never back",
                 "call `settle` once for each and say nothing of it", "Never add a comment no one asked for", "never opening with \"Understood\""):  # fmt: skip
        assert line in group and line not in one, line
    # The persona's every-turn process carries no restating into any call, chat or task.
    for kind in ("task", "chat"):
        assert "Restate what you heard" not in persona.render(settings.persona_dir, kind)
    assert "Restate what you heard" not in persona.section(settings.persona_dir, "How product decisions are made")


@pytest.mark.parametrize("over", ["a backchannel", "the one answered goes on", "talk going on"])
def test_a_reply_waits_for_quiet_for_its_first_sound_and_never_starts_over_someone(
    dsn, team, quick, monkeypatch, over
):
    """Two of call a2d4eca19d19's four began as a person went on. A reply holds its first sound for
    `GAP_S` of quiet: a backchannel from another delays it; the person answered going on drops it (what
    they say next is answered afresh); talk going on past `HOLD_S` drops it, its answer kept for them."""
    monkeypatch.setattr(call, "GAP_S", 0.5)
    monkeypatch.setattr(call, "HOLD_S", 1.0)
    loop_times = []

    async def go():
        page = Page()
        page.on_stream = lambda: loop_times.append(asyncio.get_running_loop().time())
        c = await in_call(dsn, team, page, judge=Judge(to={"Valor, status?"}))
        c.gemini.minds.append(["All green."])
        await says(c, LOGAN, "Valor, status?")
        who, seconds = {"a backchannel": (TOMS, 0.3), "the one answered goes on": (LOGAN, 0.6),
                        "talk going on": (TOMS, 1.6)}[over]  # fmt: skip
        await talk(c.the, who, seconds)
        stopped = asyncio.get_running_loop().time()
        await asyncio.sleep(1.0)
        await settle(c.the)
        await finish(c)
        return c, stopped, await effects(dsn, c.the.id)

    c, stopped, done_ = run(go())
    if over == "a backchannel":
        assert said_texts(done_) == ["All green."] and loop_times[0] >= stopped + 0.4
    else:
        assert said_texts(done_) == [] and c.page.streams == [] and len(unheard(c)) == 1
    assert (call.UNHEARD.format(name="Logan") in c.the.told) == (over == "talk going on")


def test_in_a_group_live_is_told_to_answer_only_what_names_him_or_follows_his_answer(dsn, team, quick):
    """Side talk with Sam was answered once Sam had left (2026-11-05); in a group Valor does not lead
    (Tom, 2026-11-17). Live decides what is to him, told so with who is here."""

    async def go():
        c = await in_call(dsn, team)
        await finish(c)
        return c

    told = run(go()).the.context_sent
    assert f"In the call with you: Logan, {TOM}." in told
    assert "Answer only what names you or follows straight on from your answer" in told


def test_live_is_told_who_is_here_the_meeting_now_the_kept_notes_and_a_fresh_session_the_call_so_far(
    dsn, team, quick, monkeypatch
):
    """Live reads the state (P-041) as its instruction, replaced as it changes: the decisions on top, a
    stale reading never beside it; the kept notes take at most a quarter of `CALL_SO_FAR`, the newest
    first kept. A fresh session in a call under way (a resumption refused) is told the call so far
    in what is left, cut from its start; a resumed one is not."""

    async def go():
        c = await in_call(dsn, team, alone())
        monkeypatch.setattr(call, "CALL_SO_FAR", 1600)
        c.the.decided.append({"decision": "Ship Monday.", "by": [TOM], "at": "01:00"})
        c.the.topics = "1. Shipping: decided.\n2. Emails: open."
        c.the.told = ["an old answer", "x" * 900, "the newest answer"]
        c.the.lines = [f"[00:{i:02d}] {TOM} (spoke): line {i:02d} of the call" for i in range(40)]
        assert await until(lambda: "Ship Monday" in c.session.instruction)
        told = c.session.instruction
        await push(c.session, resume("h1"), go_away())
        assert await until(lambda: len(c.gemini.sessions) == 2)
        c.gemini.fail = 1  # the handle refused: a fresh session
        await push(c.gemini.sessions[1], ConnectionError("dropped"))
        assert await until(lambda: len(c.gemini.configs) == 4)
        await finish(c)
        return c, told

    c, told = run(go())
    assert told.startswith(c.the.instruction)
    here, state = told.removeprefix(c.the.instruction).strip().split("\n\n")[:2]
    assert here == call.Call._here([TOM]) and state.startswith("The meeting now")
    assert f"- Ship Monday. ({TOM}, 01:00)" in told and "2. Emails: open." in told
    assert "Kept for you:\n- the newest answer\n" in told + "\n" and "x" * 900 not in told
    assert "The call so far" not in told
    resumed, _refused, fresh = c.gemini.configs[1:]
    assert resumed.session_resumption.handle == "h1" and "The call so far" not in resumed.system_instruction
    assert fresh.session_resumption.handle is None
    so_far = fresh.system_instruction.partition(call.FRESH)[2].strip().split("\n")
    assert so_far[-1].endswith("line 39 of the call") and "line 00 " not in fresh.system_instruction
    assert len(fresh.system_instruction.partition(call.FRESH)[2]) < 1600  # cut to fit beside the state and notes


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


# -- a turn's effects wait for its first sound ------------------------------------------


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
    assert now_of(c.gemini.prompts[0]) == (
        f"Logan typed in the call's chat: Valor, where is the invoice?\n{call.NOW_TYPED.format(name='Logan')}"
    )
    assert c.page.streams == [] and not said_texts(done_)
    # The ask is done as Live calls it, so its answer may be posted before the reply that called it.
    assert c.page.posts[1] == "It is in the ledger."
    assert sorted(c.page.posts[2:4]) == sorted(["I will check.", 'On "When is the launch?": Monday.'])
    post = next(
        e
        for e in done_
        if e["type"] == "meet.send_message" and e["payload"]["text"] == "It is in the ledger."
    )
    copy = next(e for e in done_ if e["type"] == "slack.send_message")
    assert post["kind"] == "done" and copy["target"] == team.chat
    assert copy["payload"] == {"text": "It is in the ledger.", "reply_to": at(1)}
    assert not c.the.aloud and not c.the.say_next  # asked in the chat, answered in the chat


def test_a_typed_line_whose_turn_only_posts_leaves_its_follow_on_unspoken_and_unposted(dsn, team, quick):
    """The live Meet test (2026-12-29): Live posted the launch date with `post` and said nothing, then,
    in the turn after, "I've posted that update to the chat for everyone." aloud. A typed line's turn is
    the chat's until a reply with words ends it; what Live posted itself is not posted again."""

    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds += [[("post", {"text": "Launch: Thursday the 4th."})], []]
        c.the.chat(LOGAN, "Valor, can you post the launch date here?")
        await settle(c.the)
        c.gemini.minds.append(["I've posted that update to the chat for everyone."])
        c.gemini.play(c.the.session)
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert c.page.streams == [] and not said_texts(done_)
    assert c.page.posts[1:] == ["Launch: Thursday the 4th."] and not c.the.typed


def test_lives_thinking_in_its_transcript_is_never_posted_or_recorded_as_said(dsn, team, quick):
    """The live Meet test (2026-12-29): a typed answer was posted as "The launch date<ctrl94>thought ...
    <ctrl95> fourth.": Live's transcript of its speech carried its reasoning."""

    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds.append(["The launch date<ctrl94>thought\nConstraint Check: answer in the chat.<ctrl95> is Thursday."])
        c.the.chat(LOGAN, "Valor, what's the launch date?")
        await settle(c.the)
        c.gemini.minds.append(["We ship<ctrl94>thought\nkeep it short<ctrl95> Monday."])
        await says(c, LOGAN, "Valor, and the ship date?")
        await settle(c.the)
        c.gemini.minds += [[("post", {"text": "Launch<ctrl94>thought\nplain, no preamble<ctrl95>: Thursday."})], []]
        c.the.chat(LOGAN, "Valor, post it here?")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert c.page.posts[1:] == ["The launch date is Thursday.", "Launch: Thursday."]
    assert said_texts(done_) == ["We ship Monday."]
    assert not any("ctrl" in x or "Constraint" in x for x in [*c.the.lines, *c.page.posts])


def test_speech_after_a_typed_line_whose_turn_only_posted_is_answered_aloud(dsn, team, quick):
    """The live Meet test (2026-12-29): after a typed line Live answered with `post` alone, the next
    spoken question's reply was taken as typed: its lookup's answer was posted, not said."""

    async def go():
        c = await in_call(dsn, team, worker=_answers("0.4 percent."))
        c.gemini.minds += [[("post", {"text": "Launch: Thursday the 4th."})], []]
        c.the.chat(LOGAN, "Valor, can you post the launch date here?")
        await settle(c.the)
        c.gemini.minds += [[("ask", {"question": "What is the error rate?"})], ["I'll check."]]
        await says(c, LOGAN, "Valor, what is the import's error rate?")
        await settle(c.the)
        await finish(c)
        return c, await effects(dsn, c.the.id)

    c, done_ = run(go())
    assert said_texts(done_) == ["I'll check."] and c.the.aloud
    assert not any("0.4 percent" in p for p in c.page.posts)


def test_a_reply_answers_who_said_the_last_line_once_it_was_written_before_live_began(dsn, team, quick):
    """What was heard is a line after `STRETCH_S` of quiet; a reply Live begins after that answers its
    speaker, so the person it answers, not side talk, cuts it off."""

    async def go():
        page = Page()
        page.ahead, page.played = 30.0, 1.0
        c = await in_call(dsn, team, page)
        await talk(c.the, LOGAN, 0.5)
        await push(c.session, heard("Valor, tell me about the launch."))
        assert await until(lambda: c.the.lines and "Logan (spoke)" in c.the.lines[-1], 3)
        await push(c.session, *reply("one two three.", 1.0))
        assert await until(lambda: c.the.out is not None)
        await talk(c.the, TOMS, 0.6)  # side talk
        side = c.page.stops
        await talk(c.the, LOGAN, 0.6)
        await settle(c.the)
        await finish(c)
        return c, side

    c, side = run(go())
    assert c.the.answering == LOGAN and side == 0 and c.page.stops == 1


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
    assert [now_of(p).endswith(call.NOW_TYPED.format(name="Logan")) for p in c.gemini.prompts] == [True]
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
    assert not any("chat" in t for t in [*c.the.told, say])
    # A reply told to say it may have left it out as overtaken: it is kept as given, never as said.
    assert "have said" not in c.the.told[0] and "Say it only when asked" in c.the.told[0]


def test_an_answer_that_comes_while_a_reply_is_under_way_is_still_said_at_the_next_pause(
    dsn, team, quick, monkeypatch
):
    """The live Meet test (2026-12-29): the worker's answer came while Live was saying "I'm still waiting
    on the data"; that reply, begun before Live was told the answer, was taken as giving it, and it was
    never said. Only a reply begun after Live was told it gives it. Its usage still being written (the
    kernel's suite run on b74f3167c: a slow database held the reply unread until the answer was told)."""

    gate, metered = asyncio.Event(), asyncio.Event()
    meter = call.Call._meter

    async def slow_meter(self, model, usage):
        await metered.wait()
        await meter(self, model, usage)

    monkeypatch.setattr(call.Call, "_meter", slow_meter)

    async def worker(question):
        await gate.wait()
        return "0.4 percent."

    async def go():
        page = alone()
        page.ahead = 0.0
        c = await in_call(dsn, team, page, worker=worker)
        c.gemini.minds += [[("ask", {"question": "What is the error rate?"})], ["I'll check."]]
        await says(c, TOMS, "Valor, what's the error rate?")
        assert await until(lambda: c.the.out is None and c.the.reply is None and c.the.asking)
        await push(c.session, said("I'm still waiting"))  # a reply begun before the answer is in
        gate.set()
        assert await until(lambda: c.the.say_next)
        await c.the._show()
        metered.set()  # the reply under way is read once Live has been told the answer
        c.gemini.minds.append(["It is 0.4 percent."])
        await push(c.session, said(" on the data."), audio(0.3), done())
        assert await until(lambda: "It is 0.4 percent." in c.gemini.spoken, 6)
        await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    assert any(now_of(p) == call.NOW_ANSWER.format(name=TOM) for p in c.gemini.prompts)
    assert not c.the.say_next and c.the.told[-1].startswith('Your worker answered "What is the error rate?"')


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
    assert say in new and now_of(new) == ""  # a turn on what Live heard
    assert "Open this reply with it" not in say and "after the reply's own answer" in say
    assert "not at all when the call has moved past it" in say and "chat" not in say
    assert say not in c.gemini.prompts[2] and not c.the.say_next


# "the person goes on, the machine stalled": the merge runs' failure (task ae60af4f, 2027-01-01), the call
# speaking at a pause that came only because the loaded machine delayed the transcript past `QUIET_S`.
@pytest.mark.parametrize("case", ["a pause", "after valor asked", "the person goes on",
                                  "the person goes on, the machine stalled", "a group", "a lookup"])  # fmt: skip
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
            assert await until(lambda: c.the.out is None and c.the.reply is None)
        c.gemini.minds += [["I'd walk it Monday, since the tests miss real users."], ["Fine."]]
        gate.set()
        if case.startswith("the person goes on"):
            await says(c, TOMS, "Valor, and the link test?", stall=0.5 if "stalled" in case else 0.0)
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
    assert not any("chat" in now_of(p) for p in alone_turns)
    say = call.SAY_ANSWER.format(question=q, answer="Walk it Monday: the tests miss real users.")
    if case in ("a pause", "the person goes on", "the person goes on, the machine stalled", "a lookup"):
        assert say in c.gemini.prompts[-1] and not c.the.say_next
    else:
        assert c.the.say_next  # for the next reply

@pytest.mark.parametrize("asks", [True, False])
def test_a_view_that_comes_in_while_a_reply_waits_to_be_released_waits_for_it(dsn, team, quick, monkeypatch, asks):
    """The kernel's suite under load (2026-12-30): a reply Live had finished waited for its `meet.say`
    to be released, with nothing under way and no line of Valor's yet; the view came in, the call
    took that for a pause, and gave the view over his "shall we ...?". A reply waiting to be released
    is under way: the view waits for it, and after a question is kept for the next reply; after a
    plain line it is given once the reply has played."""
    say = call.Call._say

    async def slow(self, payload):
        await asyncio.sleep(0.5)  # the release, slower than `QUIET_S`
        return await say(self, payload)

    monkeypatch.setattr(call.Call, "_say", slow)
    gate = asyncio.Event()
    second = "Meanwhile, shall we take the link test next?" if asks else "Meanwhile, the link test is green."

    async def worker(question):
        await gate.wait()
        return "Walk it Monday: the tests miss real users."

    async def go():
        c = await in_call(dsn, team, alone(), worker=worker)
        q = "Which walk is best for stage?"
        c.gemini.minds += [["Let me think that through properly.", ("ask", {"question": q, "view": True})]]
        c.gemini.minds += [[second]]
        await says(c, TOMS, "Valor, what do you think?")
        assert await until(lambda: c.the.asking)
        await says(c, TOMS, "Ok.")
        assert await until(lambda: second in c.gemini.spoken)
        c.gemini.minds += [["I'd walk it Monday, since the tests miss real users."]]
        gate.set()  # in while the second reply waits to be released
        assert await until(lambda: c.the.say_next or c.the.told[-1:] and "already made" in c.the.told[-1])
        assert await until(lambda: any(second in line for line in c.the.lines if "] Valor (spoke" in line))
        await asyncio.sleep(1.0)
        await settle(c.the)
        turns = [p for p in c.gemini.prompts if call.NOW_VIEW.format(name=TOM) in p]
        await finish(c)
        return c, turns

    c, turns = run(go())
    assert len(turns) == (0 if asks else 1)
    assert bool(c.the.say_next) == asks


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
    said = post["payload"].pop("said")
    assert post["payload"] == {"text": "Ship Monday; drop IE.", "settles": [
        {"task_id": "t1", "question_id": "q1"}, {"task_id": "t2", "question_id": "q2"}]}  # fmt: skip
    # Beside it, what Tom said, as transcribed, for the session that answers the questions it settles.
    assert said["gave"].endswith("Tom Counsell (spoke): Valor, ship Monday and drop IE.") and said["spoken"]
    assert said["by"] == "Tom Counsell" and "Ship Monday; drop IE." not in ledger.heard(said)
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
    assert name == "settle" and "t4, zz named no open decision" in result and "q4a" not in str(post)
    # Nothing to say: a line it scripted was said aloud and cut the read-back (call bec971ea354c, 2026-12-30).
    assert "Say nothing more about it." in result and "in a sentence" not in result and "say that" not in result
    assert post["payload"]["text"].endswith("Rename it.")  # the read-back still posted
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
    assert c.gemini.results[-1] == (
        "open_decisions",
        "1 open. Say only that count and ask whether to start with the most important or whether they know "
        "where to start; never read the list. The most important is the first open topic of the meeting now; "
        "for an open decision to say, call `open_decisions` again.",
    )


def test_open_decisions_gives_the_count_then_one_item_per_call_never_one_given_before(
    dsn, team, quick, monkeypatch
):
    """The whole list was read out, 7 items in 18.6 s, and an item already
    discussed was raised again (call bec971ea354c, 2026-12-30). Tom, the same
    day: say the count and ask whether to start with the most important or
    where they would start. The count names no item and uses none up; each
    later call gives the next item only, then says nothing else is open."""

    async def decisions(conn, project):
        return "Open for Tom:\n- t1/q1: Ship Monday?\n- t2/q2: Drop IE?"

    monkeypatch.setattr(call, "decisions", decisions)

    async def go():
        c = await in_call(dsn, team, alone())
        for line in ("What's on today?", "Go on.", "And next?", "Anything else?"):
            c.gemini.minds += [[("open_decisions", {})], ["Next."]]
            await says(c, TOMS, line)
            await settle(c.the)
        await finish(c)
        return c

    c = run(go())
    count, *given = [r for n, r in c.gemini.results if n == "open_decisions"]
    assert count.startswith("2 open. ") and "Ship Monday" not in count and "Drop IE" not in count
    assert "ask whether to start with the most important or whether they know where to start" in count
    assert "never read the list" in count and "first open topic of the meeting now" in count
    assert given == [
        "Say this one, by what it is, in your own words: Ship Monday?\n"
        "Its id t1/q1 is for `settle` only: never say or post it. 1 more open.",
        "Say this one, by what it is, in your own words: Drop IE?\n"
        "Its id t2/q2 is for `settle` only: never say or post it. 0 more open.",
        "Nothing else is open.",
    ]


def test_a_settle_with_no_ids_or_no_board_still_posts_its_readback_and_records_none(dsn, team, quick):
    """With no ids, or bare ids on a project with no board, the read-back
    is still posted and in the state as decided, with no `settles`, never
    an error."""

    async def go():
        c = await in_call(dsn, team, alone())
        c.gemini.minds += [[("settle", {"readback": "Keep it weekly."})], ["Keep it weekly."],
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
    (first, (name, result)) = c.gemini.results  # a read-back matching nothing goes back to Live
    assert first == ("settle", "recorded") and name == "settle" and "q9 named no open decision" in result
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
    assert results["open_decisions"].startswith(("1 open.", "2 open.", "Say this one", "Nothing else is open."))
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
    assert "say nothing at all: you stay silent" in text and "never lists, ids or symbols" in text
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


def test_the_live_session_speaks_in_valors_voice_hears_english_told_his_name_and_resumes(monkeypatch):
    """Live on `settings.call_model` (task f65b0b74), in `settings.call_voice`, a turn ended after 1.8 s
    of quiet, its transcripts both ways, what it hears hinted English and told Valor's name (untold, Tom's "Hey, Valor" came back
    "Hey, bye." and ended the call, call 6e20beed4f17, 2026-12-09); its own barge-in off (the call cuts
    him off only for the person he answers); compression, so it outlasts 15 minutes; resumption from a
    handle; the call's tools, `backlog` with a Sheet. The config is the SDK's own, so a renamed field
    fails here."""
    got = {}

    class Live:
        def connect(self, model, config):
            got.update(model=model, config=config)

    the = call.Gemini.__new__(call.Gemini)
    the.client = SimpleNamespace(aio=SimpleNamespace(live=Live()))
    the.connect(call.live_config("Be Valor.", "h1", sheet=True))
    config = got["config"]
    assert got["model"] == settings.call_model == "gemini-live-1" and config.response_modalities == ["AUDIO"]
    assert config.speech_config.voice_config.prebuilt_voice_config.voice_name == settings.call_voice == "Alnilam"
    assert config.system_instruction == "Be Valor." and config.session_resumption.handle == "h1"
    assert config.input_audio_transcription.language_codes == ["en-US"]
    name = persona.identity(settings.persona_dir)["name"].split()[0]
    assert config.input_audio_transcription.custom_vocabulary == [name, "Yudame"]
    assert config.output_audio_transcription is not None
    assert config.realtime_input_config.activity_handling == types.ActivityHandling.NO_INTERRUPTION
    # Never inside a mid-thought pause of 1.4 s: at Live's default it answered in one, 4 of 4 (2026-12-29).
    assert config.realtime_input_config.automatic_activity_detection.silence_duration_ms == 1800
    assert config.context_window_compression.sliding_window.target_tokens == call.CALL_CONTEXT // 2
    names = [f.name for f in config.tools[0].function_declarations]
    assert names == [t["name"] for t in call.TOOLS] + ["backlog"]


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


def test_each_live_turn_and_state_update_is_opened_then_charged_by_modality(dsn, team, quick):
    """Live's usage as it comes, each turn's at `gemini-live-1`'s rates by modality; the state's updates
    at `call_notes_model`'s."""

    async def go():
        c = await in_call(dsn, team, alone())
        c.gemini.minds.append(["Hi."])
        await says(c, TOMS, "Hello.")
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
    live, notes = (spending.gemini_price(m) for m in ("gemini-live-1", "gemini-3.8-flash"))
    assert by["gemini-live-1"] == [spending.gemini_cost(USAGE, live)] * 2
    assert by["gemini-3.8-flash"] == [spending.gemini_cost(MIND_USAGE, notes)] * updates
    assert all(not o["unpriced"] for o in opened.values())
    first = next(o for o in opened.values() if o["model"] == "gemini-live-1")
    assert first["holder"] is None or first["holder"].startswith("run:")


def test_live_usage_that_comes_as_the_call_leaves_is_still_charged(dsn, team, quick, monkeypatch):
    """Live's usage is written beside the receive loop (`_meter`); usage read as the call leaves, still
    being written when the lanes stop, is charged before the call ends, and no write is left running."""
    meter = call.Call._meter

    async def slow_meter(self, model, usage):
        await asyncio.sleep(0.3)
        await meter(self, model, usage)

    monkeypatch.setattr(call.Call, "_meter", slow_meter)

    async def go():
        c = await in_call(dsn, team, alone())
        leave = c.page.leave

        async def slow_leave():
            await asyncio.sleep(0.2)
            return await leave()

        c.page.leave = slow_leave
        c.the.leave("done")
        c.session.inbox.put_nowait(done())  # read by the Live lane while the page leaves
        await asyncio.wait_for(c.running, 15)
        return await bridges.rows(dsn, c.the.id), c.the.metering

    rows, metering = run(go())
    opened = {r["payload"]["call_id"] for r in rows if r["type"] == "gateway.opened"
              and r["payload"]["model"] == "gemini-live-1"}  # fmt: skip
    charged = [r for r in rows if r["type"] == "gateway.charged" and r["payload"]["call_id"] in opened]
    assert len(charged) == 1 and not metering


def test_an_answer_told_while_what_was_heard_is_written_is_not_taken_as_given(dsn, team, quick):
    """A reply begins with Live's first message of it: an answer Live is told while the line heard
    before it is still being written (`_close_stretch`) came after, and is still to be said."""
    answer = ("What is the error rate?", "0.4 percent.")

    async def go():
        c = await in_call(dsn, team, alone())
        await push(c.session, heard("Hm."))
        heard_ = c.the._heard

        async def slow_heard(*a):
            await asyncio.sleep(0.3)
            await heard_(*a)

        c.the._heard = slow_heard
        await push(c.session, said("Right."))  # the reply begins; what was heard is being written
        c.the.say_next.append(answer)
        await c.the._show()
        await push(c.session, audio(0.3), done())
        await settle(c.the)
        say_next, told = list(c.the.say_next), list(c.the.told)
        await finish(c)
        return say_next, told

    say_next, told = run(go())
    assert say_next == [answer] and not any(t.startswith("Your worker answered") for t in told)


def test_gemini_prices_each_modality_its_output_by_either_name_and_an_unknown_model_at_the_top():
    price = spending.gemini_price("gemini-3.8-flash")
    assert spending.gemini_cost(MIND_USAGE, price) == -(-(3000 * 750_000 + 40 * 3_750_000) // 1_000_000)
    # Live's audio in and out at their own rates (the pricing page, 2026-12-29: $3 and $12 a million).
    live = spending.gemini_price("gemini-live-1")
    assert (live["text_in"], live["audio_in"], live["text_out"], live["audio_out"]) == (
        750_000, 3_000_000, 4_500_000, 12_000_000
    )
    usage = {"prompt_token_count": 100, "prompt_tokens_details": [{"modality": "AUDIO", "token_count": 100}],
             "response_token_count": 10, "response_tokens_details": [{"modality": "AUDIO", "token_count": 10}]}  # fmt: skip
    assert spending.gemini_cost(usage, live) == -(-(100 * 3_000_000 + 10 * 12_000_000) // 1_000_000)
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


def test_two_failed_opens_of_the_live_session_post_one_line_and_leave(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team)
        c.gemini.fail = 5
        await push(c.session, ConnectionError("dropped"))
        return c, await asyncio.wait_for(c.running, 15)

    c, reason = run(go())
    assert reason == "Valor lost its hearing connection"
    assert c.page.posts.count(call.LOST_LINE) == 1 and len(c.gemini.sessions) == 1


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
def test_a_live_session_google_refuses_the_key_says_so_and_promises_no_summary(
    dsn, team, quick, error, refused
):
    """The case: call 963b41414886 (2026-11-30) could not open its
    voice over the project's spend cap, posted LOST_LINE ("the summary
    will follow") and left. A refused key is said as one, with what clears it;
    a 1011 that is not a refusal is still a lost line."""

    async def go():
        c = await in_call(dsn, team, gemini=Gemini(notes=cap_429() if refused else None))
        c.gemini.fail, c.gemini.fail_with = 5, error
        await push(c.session, ConnectionError("dropped"))
        reason = await asyncio.wait_for(c.running, 15)
        return c, reason, ended_report(await bridges.rows(dsn, c.brief.id))

    c, reason, report = run(go())
    if refused:
        assert reason == call.REFUSED_REASON and c.page.posts.count(call.REFUSED_LINE) == 1
        assert call.LOST_LINE not in c.page.posts and "https://ai.studio/spend" in call.REFUSED_LINE
        assert len(c.gemini.sessions) == 1  # tried once more at most: a refusal is not a drop
        assert f"ended: {call.REFUSED_REASON}." in report and "summary will follow" not in report
        assert "Gemini could not summarise it (Google refused Valor's Gemini key (raised at" in report
        assert "say so, and why the call ended, in the thread" in report
    else:
        assert reason == "Valor lost its hearing connection" and c.page.posts.count(call.LOST_LINE) == 1
        assert call.REFUSED_LINE not in c.page.posts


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
        c.gemini.minds += [[("leave", {"why": why} if why else {})], ["Goodbye, everyone."]]
        await says(c, LOGAN, "Thanks everyone, that's all for today. Bye, Valor!")
        reason_ = await asyncio.wait_for(c.running, 10)
        return reason_, await effects(dsn, c.the.id)

    got, done_ = run(go())
    assert got == reason and said_texts(done_) == ["Goodbye, everyone."]  # left once it is said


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
        assert await until(lambda: c.the.out is not None and c.the.reply is None)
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
    summary = {"title": title, "decisions": ["Ship *Monday*"], "sections": [
        {"heading": "The *launch*", "points": [
            {"text": "Shipping is Monday, after PR #12 (https://github.com/acme/app/pull/12).",
             "details": ["QA on Friday", "the [beta] list first"]},
            {"text": "Logan asked about the rollback.", "details": []}]},
        {"heading": "What is still open", "points": [{"text": "The pricing page.", "details": []}]}],
        "actions": [{"task": "Send the [notes]", "owner": "Logan", "detail": "To the team, by Friday"}, {"task": "Book QA"}]}  # fmt: skip
    start, end = datetime(2026, 11, 5, 10, tzinfo=UTC), datetime(2026, 11, 5, 10, 12, 30, tzinfo=UTC)
    meta = json.loads(call.meta_json(title, start, end, "GMT", segments))
    want = json.loads((FIXTURES / "meta.json").read_text())
    pairs = lambda u: {(u[i], json.dumps(u[i + 1])) for i in range(0, len(u), 2)}
    assert pairs(meta.pop("uploads")) == pairs(want.pop("uploads")) and meta == want
    assert json.loads(json.dumps(segments)) == json.loads((FIXTURES / "transcript.json").read_text())
    assert call.transcript_md(title, segments) == (FIXTURES / "transcript.md").read_text()
    assert call.notes_md(title, summary) == (FIXTURES / "notes.md").read_text()
    assert summary == json.loads((FIXTURES / "summary.json").read_text())
    assert json.loads(call.share_json()) == {"wanted": ["notes", "transcript", "recording"], "shared": [], "problems": {}}


def meeting_summary(got: dict) -> None:
    """`got` decodes as Yudame Tools' `MeetingSummary` with sections (Notes.swift): only its keys, each
    section a `heading` and `points`, each point a `text` and a list of `details`, each action a `task`
    and an optional `owner` and `detail`, and no old-shape `summary` paragraph."""
    assert set(got) <= {"title", "sections", "decisions", "actions"} and got["sections"]
    for section in got["sections"]:
        assert set(section) == {"heading", "points"} and isinstance(section["heading"], str)
        for point in section["points"]:
            assert set(point) == {"text", "details"} and isinstance(point["text"], str)
            assert isinstance(point["details"], list) and all(isinstance(d, str) for d in point["details"])
    assert all(isinstance(d, str) for d in got["decisions"])
    for action in got["actions"]:
        assert set(action) <= {"task", "owner", "detail"} and isinstance(action["task"], str)


def test_after_the_call_gemini_summarises_the_recording_and_the_folder_appears_in_the_store_whole(
    dsn, team, quick
):
    async def go():
        c = await in_call(dsn, team)
        c.gemini.minds.append(["Monday."])
        await says(c, LOGAN, "Valor, when do we ship?")
        await settle(c.the)
        # Valor's reply is a line once it is said, after the call settles (the kernel's suite at afe6e4225).
        assert await until(lambda: any("Valor (spoke): Monday." in x for x in c.the.lines))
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
    assert folder.name == f"{c.the.started_at.astimezone().strftime('%Y-%m-%d %H%M')} {title}"
    assert sorted(p.name for p in folder.iterdir()) == sorted(
        ["audio.m4a", "meta.json", "transcript.json", "transcript.md", "summary.json", "notes.md", "share.json"]
    )
    assert not [p for p in store.parent.iterdir() if p.name.startswith(".valor-call-")]
    meta = json.loads((folder / "meta.json").read_text())
    assert meta["recording"] is False and meta["soundChecked"] and not meta["summaryPending"]
    assert meta["speakers"] == ["Logan", "Valor Engels"] and meta["title"] == title
    assert (folder / "transcript.md").read_text().startswith(f"# {title} - Transcript")
    # The app's notes, which it backs up as the Doc: a reference followed by its URL, which survives the
    # app's escaping and Drive makes a link.
    pr, eng = "PR 12 (https://github.com/acme/app/pull/12)", "ENG-633 (https://linear.app/acme/issue/ENG-633)"
    summary = json.loads((folder / "summary.json").read_text())
    meeting_summary(summary)
    assert summary["sections"] == [{"heading": "The launch", "points": [
        {"text": f"Shipping is Monday, after {pr}.", "details": [f"{eng} first"]}]}]  # fmt: skip
    assert summary["title"] == title and summary["actions"] == [{"task": "Book QA", "owner": "Logan", "detail": "By Friday"}]
    notes = (folder / "notes.md").read_text()
    assert notes == call.notes_md(title, summary) and notes.startswith(f"# {title} - Notes\n\n## The launch")
    assert f"- Shipping is Monday, after {pr}.\n  - {eng} first\n" in notes and "  - By Friday" in notes
    assert json.loads((folder / "share.json").read_text())["wanted"] == ["notes", "transcript", "recording"]
    assert c.gemini.preps == ["The launch: two decisions open."]
    (got,) = c.gemini.summarised
    _, transcript, head = got
    assert head[4:8] == b"ftyp"  # an m4a
    assert "Logan (spoke): Valor, when do we ship?" in transcript and "Valor (spoke): Monday." in transcript
    (ended,) = [
        r["payload"]
        for r in rows
        if r["type"] == "child.reported" and r["payload"]["about_key"].endswith(":ended")
    ]
    # No file to attach: the notes come as the app's Doc, its link in a later `notes` report.
    assert "a `notes` report brings the Doc's link" in ended["text"] and "Attach no file" in ended["text"]
    assert "files" not in ended["text"] and "Gemini's summary" not in ended["text"]
    (kept,) = [r["payload"] for r in call_rows if r["type"] == "call.ended"]
    assert kept["folder"] == str(folder) and f"Shipping is Monday, after {pr}." in kept["notes"]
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
            "topic": "Q4: launch/rollout\nplan", "sections": [{"heading": "The call", "points": [{"text": "s", "details": []}]}], "decisions": [], "actions": []}))  # fmt: skip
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
    notes = {"topic": "Tests", "sections": [{"heading": "The call", "points": [{"text": "s", "details": []}]}], "actions": [], "superseded": [1],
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
    assert got == (f"PR 12 ({pull}12), PR #13 ({pull}13), pull request 14 ({pull}14), issue 7 ({issue}7), "
                   f"issue #8 ({issue}8) and ENG-633 (https://linear.app/acme/issue/ENG-633).")  # fmt: skip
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


def drive_state(folder: Path, link: str | None = None, shared: bool = False, problems: dict | None = None):
    """The folder as Yudame Tools leaves it after a pass: `meta.json`'s flat `links` with the notes Doc's
    link (as the 29 Dec call's), and `share.json` with what Drive has been told."""
    meta = json.loads((folder / "meta.json").read_text())
    meta["links"] = ["recording", "https://drive.google.com/file/d/r1/view?usp=drivesdk"] + (["notes", link] if link else [])
    (folder / "meta.json").write_text(json.dumps(meta))
    share = json.loads((folder / "share.json").read_text())
    (folder / "share.json").write_text(json.dumps({**share, "shared": ["notes"] if shared else [], "problems": problems or {}}))


async def ended_call(dsn, team):
    c = await in_call(dsn, team)
    c.gemini.minds.append(["Monday."])
    await says(c, LOGAN, "Valor, when do we ship?")
    await settle(c.the)
    await finish(c)
    (folder,) = c.the.store.iterdir()
    return c, folder


async def notes_reports(dsn, c) -> dict[str, list[str]]:
    rows = await bridges.rows(dsn, c.brief.id)
    got: dict[str, list[str]] = {}
    for r in rows:
        key = r["payload"].get("about_key") or "" if r["type"] == "child.reported" else ""
        if key.startswith(f"call:{c.the.id}:notes"):
            got.setdefault(key.rsplit(":", 1)[1], []).append(r["payload"]["text"])
    return got


DOC = "https://docs.google.com/document/d/1notesDoc/edit?usp=drivesdk"


def test_the_notes_docs_link_is_reported_once_yudame_tools_has_put_it_in_drive_and_shared_it(dsn, team, quick):
    """Tom, 2026-12-29: a call's notes come as Yudame Tools users' do, a Google Doc, its link in the
    thread with at most one short line; the kernel's sweep brings it once the app has shared it."""

    async def go():
        c, folder = await ended_call(dsn, team)
        seen = []
        async with await db.connect(dsn) as conn:
            await call.sweep(conn)
            seen.append(await notes_reports(dsn, c))
            drive_state(folder, link=DOC)  # in Drive, not yet shared
            await call.sweep(conn)
            seen.append(await notes_reports(dsn, c))
            drive_state(folder, link=DOC, shared=True)
            sent = await call.notes_due(conn)
            await call.sweep(conn)  # the next tick reports nothing again
            seen.append(await notes_reports(dsn, c))
        return c, sent, seen

    c, sent, (before, unshared, after) = run(go())
    assert before == {} and unshared == {} and c.the.id in sent
    (text,) = after["notes"]
    assert DOC in text and "open to anyone at yuda.me with the link" in text
    assert "with at most one short line beside it; attach no file and paste no notes" in text
    assert "reply_to " in text and "notes-late" not in after


def test_notes_not_in_drive_and_shared_half_an_hour_on_are_said_late_once_and_a_link_after_still_comes(
    dsn, team, quick
):
    async def go():
        c, folder = await ended_call(dsn, team)
        async with await db.connect(dsn) as conn:
            # In Drive, but its share failed: not done, whatever the link.
            drive_state(folder, link=DOC, problems={"notes": "Drive refused the permission."})
            later = datetime.now(UTC) + timedelta(minutes=31)
            await call.notes_due(conn, later)
            await call.notes_due(conn, later)
            late = await notes_reports(dsn, c)
            drive_state(folder, link=DOC, shared=True)
            await call.notes_due(conn, later)
            then = await notes_reports(dsn, c)
        return late, then

    late, then = run(go())
    (text,) = late["notes-late"]
    assert "not in Drive yet" in text and "has not shared them" in text
    assert "Drive refused the permission." in text and "in one line" in text and "valor-record call" in text
    assert "notes" not in late and len(then["notes-late"]) == 1 and DOC in then["notes"][0]


def test_notes_of_a_call_on_another_mac_or_over_an_hour_ago_are_left_alone(dsn, team, quick, monkeypatch):
    import dataclasses

    async def go():
        c, folder = await ended_call(dsn, team)
        drive_state(folder, link=DOC, shared=True)
        async with await db.connect(dsn) as conn:
            with monkeypatch.context() as m:
                m.setattr(call, "settings", dataclasses.replace(call.settings, machine="Another Mac"))
                await call.sweep(conn)
            elsewhere = await notes_reports(dsn, c)
            await call.notes_due(conn, datetime.now(UTC) + timedelta(minutes=61))
            old = await notes_reports(dsn, c)
        return elsewhere, old

    assert run(go()) == ({}, {})


def test_a_failed_summary_is_named_in_the_report_and_no_other_is_written(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team, gemini=Gemini(notes=RuntimeError("quota")))
        await says(c, LOGAN, "Hello?")
        await settle(c.the)
        c.the.decided.append({"decision": "Ship the shed Monday", "by": [TOM], "at": "00:01", "settles": [], "source": "s"})
        await finish(c)
        return await bridges.rows(dsn, c.brief.id), await bridges.rows(dsn, c.the.id)

    rows, call_rows = run(go())
    (ended,) = [
        r["payload"]
        for r in rows
        if r["type"] == "child.reported" and r["payload"]["about_key"].endswith(":ended")
    ]
    assert "Gemini could not summarise it (RuntimeError: quota; the call's files are kept in" in ended["text"]
    # No summary, no folder: what the call recorded is still reported, once, and no notes Doc is awaited.
    assert ended["text"].count("- Ship the shed Monday") == 1 and "`notes` report" not in ended["text"]
    assert "folder" not in next(r["payload"] for r in call_rows if r["type"] == "call.ended")
    assert "write no summary of your own" in ended["text"]
    assert "Its transcript, where any task given in the call is: `valor-record call" in ended["text"]


def test_a_decision_only_the_summary_names_is_no_fact_and_the_report_says_to_ask_again(dsn, team, quick):
    """Tom, 2026-12-30, 08:47 UTC: "only what a human read and said can be
    entered in the decision log". A decision in Gemini's summary that no
    line of the call shows anyone saying is no `decision` fact: the end
    report lists it as not recorded, to ask again if it matters;
    `call.ended` keeps the title and the notes the search reads."""
    from core import memory, workspace

    notes = {"topic": "Launch plan", "sections": [{"heading": "The call", "points": [{"text": "Shipping is Monday.", "details": []}]}], "actions": [],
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
        _, text, kept, facts = run(go())
    finally:
        memory.reset()
    claims = {f["claim"] for f in facts}
    assert not any(c.startswith(("Ship Monday", "Drop the beta")) for c in claims)  # the summary's words only
    assert "Not recorded, since no line of the call shows who said it (the summary's words only): ask again" in text
    assert "\n- Ship Monday\n- Drop the beta" in text and "(fact " not in text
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

    notes = {"topic": "Shed", "sections": [{"heading": "The call", "points": [{"text": "The shed.", "details": []}]}], "actions": [],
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
    # The fact is what Logan said, as transcribed, under what Valor said before it; never the read-back.
    (fact,) = [f for f in during if "Logan (spoke): Let's paint the shed teal." in f["claim"]]
    claim = fact["claim"]
    assert claim.startswith("Shown to Logan (Meet call, as transcribed, ") and "Paint the shed teal." not in claim
    assert claim.endswith(f"Logan said, as transcribed:\n{claim.split(chr(10) + 'Logan said, as transcribed:' + chr(10))[1]}")
    assert claim.endswith(f"\n{ledger.REACH}\n(settles t1/q1)") and fact["about"] == ["Logan"]
    assert [f["claim"] for f in after].count(claim) == 1 and not [
        f for f in after if "goes teal" in f["claim"]
    ]
    assert not [f for f in after if "Order the teal paint" in f["claim"]]  # the summary's words alone
    assert c.gemini.recorded == ["1. Paint the shed teal."]
    (folder,) = store.iterdir()
    assert json.loads((folder / "summary.json").read_text())["decisions"] == [
        "Paint the shed teal.", "Order the teal paint by Friday"]  # fmt: skip
    assert "Paint the shed teal." in (folder / "notes.md").read_text()
    assert f"- Paint the shed teal. (fact {fact['fact']})" in text
    assert "ask again if it matters:\n- Order the teal paint by Friday" in text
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
    notes = {"topic": "Gate", "sections": [{"heading": "The call", "points": [{"text": "s", "details": []}]}], "actions": [], "decisions": []}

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
    assert len(calls) == 2 and calls[0] == calls[1] and len(calls[0]) == 1
    assert "Tom Counsell said, as transcribed:\n[0:00] Tom Counsell (spoke): Valor, fix the gate hinge first." in calls[0][0]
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
        await push(c.session, *[m for n in range(24) for m in [heard(f"Line {n} of the talk among themselves."), done()]])
        assert await until(lambda: any("Line 0 of the talk" in u for u in updates))
        await push(c.session, *[m for n in range(5) for m in [heard(f"Then {n}."), done()]])  # heard as it runs: no second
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


def test_a_long_state_reaches_live_whole_and_a_fresh_sessions_call_so_far_is_cut_instead(dsn, team):
    """A state over a quarter of `CALL_SO_FAR` is in Live's instruction whole,
    beside the newest of the call so far for a fresh session."""
    topics = (
        "\n".join(f"- Topic {i}: open; " + "detail " * 40 for i in range(60)) + "\n- The last topic: open."
    )
    assert len(topics) > call.CALL_SO_FAR // 4

    async def go():
        _, the = await a_call_of(dsn, team, Page(), Gemini())
        the.topics = topics
        the.lines = [f"[00:{i % 60:02d}] Logan (spoke): line {i} " + "word " * 30 for i in range(400)]
        return the._context(so_far=True), the.instruction

    prompt, instruction = run(go())
    assert topics in prompt and the_last(prompt) and len(prompt) <= len(instruction) + call.CALL_SO_FAR + 1000


def the_last(prompt):
    return "line 399 " in prompt and "line 0 " not in prompt


def test_with_memory_off_the_report_lists_what_the_call_decided_as_not_recorded(
    dsn, team, quick, monkeypatch
):
    from core import memory

    notes = {"topic": "Launch plan", "sections": [{"heading": "The call", "points": [{"text": "s", "details": []}]}], "actions": [],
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
    # The summary's decisions alone: none is a fact, memory on or off; each is to ask again.
    assert "no line of the call shows who said it (the summary's words only): ask again" in off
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
            return SimpleNamespace(text=json.dumps({"sections": [{"heading": "The call", "points": [{"text": "s", "details": []}]}], "decisions": [], "actions": []}),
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
    assert notes["sections"][0]["points"][0]["text"] == "s" and usage == {"prompt_token_count": 10}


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
        assert await until(lambda: gemini.sessions and the.session is not None)
        assert await until(lambda: call.JOIN_LINE in page.posts)
        await asyncio.sleep(0.3)
        async with await db.connect(dsn) as conn:
            await ledger.append(
                conn, the.id, "message.steered", {"text": "Logan is running five minutes late."}
            )
        assert await until(lambda: len(page.posts) == 2)
        c = SimpleNamespace(the=the, page=page, gemini=gemini, running=running, session=gemini.sessions[-1])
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
    assert f"\n\nOnly {TOM} is here with you" in c.gemini.prompts[0]
    assert reason == "everyone else had left"


def test_a_call_only_a_notetaker_came_to_is_one_no_one_came_to(dsn, team, quick, monkeypatch):
    monkeypatch.setattr(call, "ALONE_S", 0.3)

    async def go():
        page = Page()
        page.people = [ME, BOT, {"id": "devices/8", "name": "Otter.ai", "me": False}]
        _brief, the = await a_call_of(dsn, team, page, Gemini())
        return await asyncio.wait_for(the.run(), 10)

    assert run(go()) == "no one else came"


def test_a_call_no_one_else_came_to_makes_no_notes_doc_and_no_notes_report(dsn, team, quick, monkeypatch):
    """Call ec61411344a2 (2026-12-31) ended "no one else came" and still made a notes Doc and a `notes`
    report. Tom: "No need to even create any notes if there was no meeting". With a line of Valor's own
    in the call, nothing is summarised or kept in the store, so the app has no Doc to make, and the sweep
    sends no notes report; the ended report still says no one came."""
    monkeypatch.setattr(call, "ALONE_S", 0.3)

    async def go():
        page, gemini = Page(), Gemini()
        page.people = [ME, BOT]
        brief, the = await a_call_of(dsn, team, page, gemini)
        gemini.minds.append(["Hello?"])
        the.lines.append("[00:00] Valor (typed): Valor here, recording for notes.")
        reason = await asyncio.wait_for(the.run(), 10)
        async with await db.connect(dsn) as conn:
            sent = await call.notes_due(conn, datetime.now(UTC) + timedelta(minutes=61))
        return the, gemini, reason, sent, await bridges.rows(dsn, brief.id), await bridges.rows(dsn, the.id)

    the, gemini, reason, sent, rows, call_rows = run(go())
    assert reason == "no one else came" and the.lines
    assert gemini.summarised == [] and not (the.store.exists() and list(the.store.iterdir()))
    (kept,) = [r["payload"] for r in call_rows if r["type"] == "call.ended"]
    assert "folder" not in kept and sent == []
    keys = [r["payload"]["about_key"] for r in rows if r["type"] == "child.reported"]
    assert not [k for k in keys if ":notes" in k]
    (ended,) = [r["payload"]["text"] for r in rows if r["type"] == "child.reported"
                and r["payload"]["about_key"].endswith(":ended")]  # fmt: skip
    assert "ended: no one else came" in ended and "Google Doc" not in ended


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
            # Queued, waited on and stopped in one evaluate, each chunk's end read on the audio clock:
            # a loaded suite's round trip outlasted a chunk, drained the queue and counted as a gap.
            ends, played = await page.evaluate("""async (b) => {
                const clock = () => window.botOutputManager.audioContext.currentTime;
                const ends = await Promise.all([0, 1, 2].map(
                    (i) => window.valorStream(b, 24000, i === 0).then((a) => a + clock())));
                // Stopped 0.1 s into the second chunk on the audio clock, not 300 ms of the wall's: under
                // load the audio clock lags the wall, and a wall wait stopped it before one chunk played.
                while (clock() < ends[0] + 0.1) await new Promise((r) => setTimeout(r, 10));
                return [ends, window.valorStop()];
            }""", chunk)
            fresh = await page.evaluate(stream, [chunk, True])
            await browser.close()
            return ends, played, fresh

    ends, played, fresh = asyncio.run(go())  # a real Chrome, on the wall clock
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
            # 1.5 s of the first turn, the next turn after it, and the stop, in one evaluate, each end read on
            # the audio clock: four round trips under a loaded suite outlasted the queue, which then played.
            ends, played, stopped = await page.evaluate("""async (b) => {
                const clock = () => window.botOutputManager.audioContext.currentTime;
                const ends = [];
                for (const f of [true, false, false, true]) ends.push(await window.valorStream(b, 24000, f) + clock());
                return [ends, window.valorStop(), window.stopped];
            }""", chunk)
            await browser.close()
            return ends, played, stopped

    ends, played, stopped = asyncio.run(go())  # a real Chrome, on the wall clock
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

    heard, sent = asyncio.run(go())  # a real Chrome, on the wall clock
    assert {who for who, _ in sent} == {"devices/1", "devices/2"}
    assert all(n == 960 for _, n in sent)  # 20 ms at 48 kHz a frame
    assert heard["frames"] >= len(sent) and heard["packets"] > 0
    assert heard["sent"]["devices/1"] > 0 and heard["sent"]["devices/2"] > 0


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
        return c.session.contents()

    assert [text for text, asked in run(go()) if asked] == []  # the call asks Live for no reply


def test_a_lane_that_fails_ends_the_call_saying_why(dsn, team, quick, monkeypatch, capsys):
    """The mixer stopped mid-call and Valor heard nothing more, with
    nothing in the log (the live test, 2026-11-05)."""

    async def broken(self, due):
        raise ValueError("the mix broke")

    monkeypatch.setattr(call.Call, "_tick", broken)

    async def go():  # not `in_call`: its waits race the call this ends at once (the kernel's suite, 2026-12-30)
        _brief, the = await a_call_of(dsn, team, Page(), Gemini())
        return await asyncio.wait_for(the.run(), 15)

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
                        worker_ready=ready, project=team.project, store=str(team.profile.parent / "store"), clock=clock)  # fmt: skip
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


def test_a_projects_dm_gets_a_call_as_its_group_chat_does():
    """Tom, 2026-12-31: a DM tied to a project gets a call "same as if it
    was requested in the respective projects Ops group channel"; the rule
    that a DM gets none is gone, and a thread-less chat's reply_to is named."""
    converse = " ".join((Path(__file__).parent.parent / "skills/sdlc/converse.md").read_text().split())
    calls = converse[converse.index("**Calls.**") : converse.index("**An invited call.**")]
    assert calls.startswith("**Calls.** In a project's chat, a group or a DM")
    assert "A DM gets no call" not in converse and "calls start from a group chat" not in converse
    assert "on iMessage and WhatsApp, which have no threads, the asking message's id" in calls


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
        assert await until(lambda: the.gemini.sessions and the.session is not None)
        the.gemini.minds.append(["Hi."])
        await says(SimpleNamespace(the=the, session=the.gemini.sessions[-1], gemini=the.gemini), LOGAN, "Valor, hi.")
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
        second.count("The meeting now (replaces") == 1 and "two decisions open" not in second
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
    notes = {"topic": "Dossiers", "sections": [{"heading": "The call", "points": [{"text": "s", "details": []}]}], "decisions": [],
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
    ]:
        assert line in flat and line in told
    # Leading is the 1:1's (Tom, 2026-11-17), in its own section and its cut alone.
    lead = "Opening it means explaining it; ask a yes only when that item needs one."
    assert lead in " ".join(persona.section(settings.persona_dir, "In a 1:1 call").split()) and lead in told
    assert lead not in " ".join(call.system("acme", group=True).split())
    # `open_decisions` walks the items by these lines, said once, in "In a call".
    assert 'walk through the items as "In a call" below says, one item per call.' in told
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


def test_the_call_is_told_to_speak_short_estimate_nothing_and_never_reopen_a_discussed_topic():
    """Tom on the 12-10 call: "all your time estimates are completely your own fabrication... that's mine
    to worry about"; an "about ten hours" came from the call's notes. Items he had answered in his email
    were asked as questions, and a topic already discussed was raised again ("We already discussed that")."""
    flat = " ".join(call.INSTRUCTIONS.split())
    assert "nor a time or effort estimate unless asked: those are Tom's" in flat
    for prompt in (call.READ_UP, call.UPDATE):
        flat = " ".join(prompt.split())
        assert "already answered in writing" in flat and "estimate" in flat
    assert "never open again" in " ".join(call.UPDATE.split())


# -- the 12-30 Zoom test call's defects (call bec971ea354c, 2026-12-30) ----------------------------


def test_the_call_names_things_by_what_they_are_and_claims_done_only_what_a_tool_did():
    """Item ids and acronyms from the notes were said aloud and a list of ids posted (Tom raised it twice);
    "noted on the desk sheet" was said with no tool doing it."""
    flat = " ".join(call.INSTRUCTIONS.split())
    assert (
        "Never say something is done that no tool did in this call; else say it will be done after "
        "the call." in flat
    )
    assert "never for a read-back or an answer, nor with an id, code or acronym." in flat
    for prompt in (call.READ_UP, call.UPDATE):
        assert "Name each thing by what it is, never its id, code or acronym." in " ".join(prompt.split())


def _pages(team, hang=None):
    async def pages(conn, spec):
        assert spec.name == team.project
        if hang is not None:
            await hang.wait()
        return {"tom counsell": {"person": "m/1", "name": TOM, "text": "<confidential>Tom's page</confidential>"}}

    return pages


def test_each_person_in_the_call_known_by_name_has_their_page_in_its_context(dsn, team, quick, monkeypatch):
    """Tom, 2026-12-30: on a call, the page of every known person present, added
    as they join (docs/memory.md, People); someone unknown adds nothing."""
    from core import memory

    monkeypatch.setattr(memory, "pages", _pages(team))

    async def go():
        c = await in_call(dsn, team)  # Tom and Logan
        assert await until(lambda: "<confidential>Tom's page</confidential>" in c.the.context_sent)
        return c.the.context_sent

    sent = run(go())
    assert sent.count("<confidential>") == 1  # nothing on Logan


def test_a_page_read_that_hangs_holds_up_no_check_of_who_is_here(dsn, team, quick, monkeypatch):
    from core import memory

    monkeypatch.setattr(memory, "pages", _pages(team, asyncio.Event()))
    monkeypatch.setattr(call, "EMPTY_S", 0.3)

    async def go():
        c = await in_call(dsn, team)
        c.page.people = [ME]
        reason = await asyncio.wait_for(c.running, 10)
        return reason, c.the.context_sent

    reason, sent = run(go())
    assert reason == "everyone else had left" and "<confidential>" not in sent


# -- the inviter present (guard invite.inviter_present; docs/plans/d88aebc6-listed-inviters-and-threads.md) --

INVITER = {"email": "tom@example.com", "name": TOM}


def without_tom() -> Page:
    page = Page()
    page.people = [p for p in page.people if p["id"] != TOMS]
    return page


def asked_worker(asked):
    async def worker(question):
        asked.append(question)
        return "Monday."

    return worker


def test_an_invited_call_whose_inviter_never_comes_hears_says_posts_and_asks_nothing_then_leaves(
    dsn, team, quick, monkeypatch
):
    """Tom, 2027-01-01: "the person who invited you also shows up to that meeting and is always
    present". With Logan alone, the join line, a typed question, a worker ask and a steer's post all
    wait, and go nowhere once Valor leaves without the inviter."""
    monkeypatch.setattr(call, "ALONE_S", 0.8)
    asked = []

    async def go():
        page, gemini = without_tom(), Gemini()
        _brief, the = await a_call_of(dsn, team, page, gemini, inviter=INVITER, worker=asked_worker(asked))
        running = asyncio.create_task(the.run())
        assert await until(lambda: the.session is not None and LOGAN in the.present)
        the.chat(LOGAN, "Valor, send me the client's contract")
        the._ask("Send Logan the contract")
        the.posts.put_nowait(call.Post(None, "A steer's line", False))
        await talk(the, LOGAN, 0.3)
        heard = len(the.buffers.get(LOGAN, ()))
        reason = await asyncio.wait_for(running, 10)
        return page, gemini, the, reason, heard, await effects(dsn, the.id)

    page, gemini, _the, reason, heard, done_ = run(go())
    assert reason == call.NO_INVITER
    assert page.posts == [] and page.streams == [] and asked == [] and gemini.prompts == []
    assert heard == 0 and done_ == []


def test_an_invited_call_starts_once_its_inviter_comes_in(dsn, team, quick, monkeypatch):
    monkeypatch.setattr(call, "ALONE_S", 5.0)

    async def go():
        page, gemini = without_tom(), Gemini()
        _brief, the = await a_call_of(dsn, team, page, gemini, inviter=INVITER)
        running = asyncio.create_task(the.run())
        assert await until(lambda: the.session is not None and LOGAN in the.present)
        await asyncio.sleep(0.3)
        before = list(page.posts)
        page.people = Page().people  # Tom joins
        assert await until(lambda: call.JOIN_LINE in page.posts)
        the.leave("done")
        await asyncio.wait_for(running, 10)
        return before

    assert run(go()) == []


def test_once_the_inviter_leaves_nothing_is_heard_posted_or_asked_and_valor_leaves_after_them(
    dsn, team, quick, monkeypatch
):
    monkeypatch.setattr(call, "EMPTY_S", 0.8)
    asked = []

    async def go():
        c = await in_call(dsn, team, inviter=INVITER, worker=asked_worker(asked))
        await settle(c.the)
        posted = list(c.page.posts)
        c.page.people = without_tom().people
        assert await until(lambda: not c.the.inviter_here.is_set())
        c.the.chat(LOGAN, "Valor, send me the client's contract")
        c.the._ask("Send Logan the contract")
        c.the.posts.put_nowait(call.Post(None, "A steer's line", False))
        reason = await asyncio.wait_for(c.running, 10)
        return c, posted, reason

    c, posted, reason = run(go())
    assert reason == call.INVITER_LEFT and asked == [] and c.page.posts == posted
    assert len(c.gemini.prompts) == 0


def test_an_inviter_who_drops_and_comes_back_in_time_keeps_the_call(dsn, team, quick, monkeypatch):
    monkeypatch.setattr(call, "EMPTY_S", 1.0)

    async def go():
        c = await in_call(dsn, team, inviter=INVITER)
        c.page.people = without_tom().people
        assert await until(lambda: not c.the.inviter_here.is_set())
        await asyncio.sleep(0.3)
        c.page.people = Page().people
        assert await until(lambda: c.the.inviter_here.is_set())
        await asyncio.sleep(1.2)
        going = not c.running.done()
        return going, await finish(c)

    assert run(go()) == (True, "done")


@pytest.mark.parametrize(
    ("name", "inviter", "is_"),
    [
        ("Tom Counsell", "Tom Counsell", True),
        ("tom counsell", "Tom Counsell", True),
        ("Tom J. Counsell", "Tom Counsell", True),
        ("Tom", "Tom Counsell", False),
        ("Tom Jones", "Tom Counsell", False),
        ("Ana Maria", "Ana", True),
        ("", "Ana", False),
        ("Logan", "", False),
    ],
)
def test_the_inviter_is_told_by_their_name_whole_by_first_and_last_word_or_one_word_by_first(
    name, inviter, is_
):
    assert call.is_inviter(name, {"name": inviter}) is is_


def test_a_call_with_no_inviter_keeps_todays_rules(dsn, team, quick):
    async def go():
        c = await in_call(dsn, team, page=without_tom())
        ok = c.the.inviter_here.is_set()
        return ok, await finish(c)

    assert run(go()) == (True, "done")
