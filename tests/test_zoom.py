"""Valor in a Zoom meeting (docs/bridges/zoom.md): the links `meet.join`
takes, Zoom's page (`bridges/zoom`) in a real Chrome against a page
standing in for Zoom's web client (its Redux store, its audio worklet
node, its join, chat and leave), and the call (`core/call.py`) on a Zoom
page: no Google sign-in, Zoom's own waits and refusals said in plain
words, audio with no one shown speaking, and a deaf call's rejoin.
Names and meeting numbers are made up."""

import asyncio
import base64
import subprocess
import time
from functools import partial
from types import SimpleNamespace

import numpy as np
import pytest

from bridges import meet, zoom
from core import call
from routines.invites import runner
from tests import test_call, test_meet
from tests.test_call import LOGAN, TOMS, Gemini, a_call_of, effects, finish, settle, talk, until

quick = test_call.quick  # the call's waits made short, a fixture
listened, converted = test_call.listened, test_call.converted  # autouse, as in test_call

pytestmark = pytest.mark.spend(usd=0)
team = test_meet.team
run = test_call.run  # the call's loop, on a simulated clock
NUMBER = "81234567890"
LINK = f"https://us05web.zoom.us/j/{NUMBER}?pwd=AbC123.1"


# -- the links --


@pytest.mark.parametrize(
    "link, page, code",
    [
        (LINK, f"https://app.zoom.us/wc/{NUMBER}/join?pwd=AbC123.1", NUMBER),
        (f"https://zoom.us/j/{NUMBER}", f"https://app.zoom.us/wc/{NUMBER}/join", NUMBER),
        (f"https://acme.zoom.us/j/{NUMBER}?pwd=x", f"https://app.zoom.us/wc/{NUMBER}/join?pwd=x", NUMBER),
        (f"https://app.zoom.us/wc/join/{NUMBER}", f"https://app.zoom.us/wc/{NUMBER}/join", NUMBER),
        (
            f"https://app.zoom.us/wc/{NUMBER}/join?pwd=y",
            f"https://app.zoom.us/wc/{NUMBER}/join?pwd=y",
            NUMBER,
        ),
    ],
)
def test_each_zoom_meeting_link_opens_the_web_client_with_its_passcode(link, page, code):
    assert zoom.is_zoom(link) and zoom.meeting(link) == (page, code)


@pytest.mark.parametrize(
    "link",
    [
        f"https://zoom.us.evil.com/j/{NUMBER}",
        f"http://zoom.us/j/{NUMBER}",
        f"https://zoom.us/w/{NUMBER}",
        "https://zoom.us/j/1",
        "https://zoom.us/my/acme.pm",  # a personal link by name: never joined in a test
        "https://meet.google.com/abc-defg-hij",
    ],
)
def test_what_is_no_zoom_meeting_link(link):
    assert not zoom.is_zoom(link)


def test_a_zoom_link_joins_with_the_call_profile_signed_out_of_google_and_is_named_zoom(dsn, team):
    """Zoom needs no Google sign-in: the profile Google signed out still joins."""
    (team.profile / "Default" / "Preferences").write_text('{"account_info": []}')

    async def go():
        brief = await test_meet.asking_session(dsn, team)
        started = []
        out = await test_meet.join(dsn, brief, started, target=LINK)
        return out, started

    out, started = run(go())
    assert out.kind == "done", out
    assert started == [out.result["session_id"]]


def test_meet_join_refuses_a_zoom_webinar_naming_what_it_takes(dsn, team):
    async def go():
        return await test_meet.join(dsn, await test_meet.asking_session(dsn, team), [],
                                    target=f"https://zoom.us/w/{NUMBER}")  # fmt: skip

    out = run(go())
    assert out.kind == "refused" and "Zoom meeting link" in out.error


# -- invites --


def event(**more):
    return {"status": "confirmed", "organizer": {"email": "jo@acme.test"}, "start": {"dateTime": "2026-12-10T09:00:00Z"},
            "attendees": [{"email": "valor@yuda.me", "self": True, "responseStatus": "needsAction"}], **more}  # fmt: skip


@pytest.mark.parametrize(
    "where",
    [
        {"conferenceData": {"entryPoints": [{"entryPointType": "video", "uri": LINK}]}},
        {"location": f"Zoom: {LINK}"},
        {"description": f'<a href="{LINK}">Join Zoom Meeting</a> Passcode: 123'},
    ],
)
def test_an_invite_with_a_zoom_link_counts_and_its_wake_names_that_link(where):
    e = event(**where)
    assert runner._counts(e) and runner._link(e) == LINK
    text = runner._wake_text(e, call.datetime.now(call.UTC), None, SimpleNamespace(email="valor@yuda.me"), None)
    assert f"Link: {LINK}" in text


def test_an_invite_with_no_call_link_does_not_count():
    assert not runner._counts(event(location="Room 4", description="no link here"))
    # A Zoom link written into an event Google gave a Meet is the call (an invite with both, 2026-12-29).
    assert runner._link(event(hangoutLink="https://meet.google.com/abc-defg-hij", location=LINK)) == LINK


# -- Zoom's page in a real Chrome --

# Zoom's web client as the page reads it: its store, found through React's
# fiber on #root, its join screen, chat button and box, and its audio
# worklet node (`makeZoomNode`), which plays `level` as the call's sound and
# reports how loud its microphone input is.
FIXTURE = """<html><body><div id="root"><div id="screen"></div>
<input id="input-for-name"><button id="join">Join</button>
<button aria-label="open the chat panel 1 unread message" onclick="document.getElementById('box').style.display='block'">Chat</button>
<div id="box" class="zmkit-TextEditor-contentEditable" contenteditable="true" style="display:none"></div></div>
<script>
const state = { meeting: { meetingJoinStatus: "init", currentUser: { userId: 1, bHold: false } },
  attendeesList: { attendeesMap: new Map(), attendeeIds: [] }, video: { activeNodeId: 0 }, newChat: { meetingChat: [] } };
window.fakeStore = { state, ls: [], getState() { return this.state; }, subscribe(f) { this.ls.push(f); },
                     emit() { this.ls.forEach((f) => f()); } };
document.getElementById("root").__reactFiber$test = { memoizedProps: { store: window.fakeStore }, return: null };
window.posted = [];
document.getElementById("box").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { window.posted.push(e.target.innerText.trim()); e.target.innerText = ""; } });
document.getElementById("join").onclick = () => {
  if (window.BOT) document.getElementById("screen").innerText = "Automated bots aren't allowed to join this meeting.";
  else state.meeting.meetingJoinStatus = "joined"; };
window.makeZoomNode = async () => {
  const ctx = new AudioContext();
  const code = `registerProcessor("fakeZoom", class extends AudioWorkletProcessor {
    constructor() { super(); this.level = 0; this.t = 0; this.n = 0; this.mic = 0;
      this.port.onmessage = (e) => { this.level = e.data; }; }
    process(inputs, outputs) {
      const i = inputs[0]; if (i && i[0]) for (const v of i[0]) this.mic = Math.max(this.mic, Math.abs(v));
      for (const ch of outputs[0]) for (let k = 0; k < ch.length; k++) ch[k] = this.level * Math.sin((this.t + k) / 8);
      this.t += 128; if (++this.n % 40 === 0) { this.port.postMessage(this.mic); this.mic = 0; } return true; } });`;
  await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([code], { type: "text/javascript" })));
  const node = new AudioWorkletNode(ctx, "fakeZoom", { numberOfOutputs: 1, outputChannelCount: [1] });
  node.connect(ctx.destination);
  window.zoomNode = node; window.mic = 0;
  node.port.onmessage = (e) => { window.mic = Math.max(window.mic, e.data); };
  await ctx.resume();
};
// Zoom's people: a Map by id, as its web client keeps them since late December 2026, or with
// `window.OLD_ZOOM` the array it kept before.
window.people = (list, active) => {
  const users = list.map(([userId, displayName, spoke, bHold]) => ({ userId, displayName, lastSpokenTime: spoke || 0, bHold: !!bHold }));
  state.attendeesList = window.OLD_ZOOM ? { attendeesList: users }
    : { attendeesMap: new Map(users.map((u) => [u.userId, u])), attendeeIds: users.map((u) => u.userId) };
  state.video.activeNodeId = active; };
window.user = (i) => window.OLD_ZOOM ? state.attendeesList.attendeesList[i] : [...state.attendeesList.attendeesMap.values()][i];
</script></body></html>"""
AT = f"https://zoom.test/wc/{NUMBER}/join"
# Lines anyone could type in the chat, each carrying words of a Zoom screen.
CHAT_LINES = (
    "ok, the meeting has ended for me, bye",
    "Automated bots aren't allowed to join this meeting, it said",
    "You have been removed from the list",
    "they disabled joining from a browser last time",
    "is this end-to-end encrypted?",
    "waiting for the host to start, as usual",
)


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    """One headless Chrome, with the flags a Zoom call's has, for the
    module's page tests, each attached to it in a context of its own: a
    Chrome launched per test (about 35) left the parallel suite failing at
    launch (the review, 2026-12-03). Each test runs its own event loop, which
    Playwright's objects cannot outlive, so Chrome is started here and
    reached over its DevTools port."""
    zoom.silence()
    profile = tmp_path_factory.mktemp("zoom-chrome")
    port, log = profile / "DevToolsActivePort", profile.parent / f"{profile.name}.log"
    with log.open("wb") as out:
        chrome = subprocess.Popen(
            [call.CHROME, "--headless=new", f"--user-data-dir={profile}", "--remote-debugging-port=0",
             "--no-sandbox",  # as Playwright launches it: without it each page's renderer crashed
             "--no-first-run", "--no-default-browser-check", *zoom.Page.ARGS, "about:blank"],
            stdout=out, stderr=out,
        )  # fmt: skip
    # 180 s, Playwright's own launch timeout: one worker's Chrome was not up in 60 s under the suite.
    for _ in range(1800):
        if (port.exists() and port.read_text().strip()) or chrome.poll() is not None:
            break
        time.sleep(0.1)
    if not (port.exists() and port.read_text().strip()):
        chrome.kill()
        raise RuntimeError(f"Chrome never came up: {log.read_text(errors='replace')[-2000:]}")
    try:
        yield f"http://127.0.0.1:{port.read_text().split()[0]}"
    finally:
        chrome.terminate()
        chrome.wait(15)


async def zoom_page(p, chrome, *, bot_times=0, screen=None):
    """A page in the module's Chrome (`chrome`) on the fixture, and Zoom's
    `Page` driving it; `bot_times` the first loads whose join Zoom takes for
    an automated one; `screen` words Zoom shows in place of its name field.
    Closing the returned browser drops its context and leaves Chrome running."""
    browser = await p.chromium.connect_over_cdp(chrome)
    page = await (await browser.new_context()).new_page()
    loads = []

    async def serve(route):
        loads.append(route.request.url)
        bot = "true" if len(loads) <= bot_times else "false"
        body = FIXTURE.replace("<script>", f"<script>window.BOT = {bot};", 1)
        if screen is not None:
            body = body.replace('<div id="screen"></div>', f'<div id="screen">{screen}</div>')
            body = body.replace('<input id="input-for-name"><button id="join">Join</button>', "")
        await route.fulfill(body=body, content_type="text/html")

    await page.route("https://zoom.test/**", serve)
    await page.goto(AT)
    zp = zoom.Page("unused", name="Valor Engels")
    zp.page, zp.url = page, AT
    return browser, zp, loads


class Heard:
    """The socket's side: each chunk's speaker, in order, and the chat."""

    def __init__(self):
        self.who: list[str] = []
        self.loud: list[str] = []
        self.chat: list[tuple[str, str]] = []
        self.socket = meet.Socket(self.hear, lambda w, t: self.chat.append((w, t)), lambda u: None)

    def hear(self, who, x, rate):
        self.who.append(who)
        if np.abs(x).max() > 0.01:
            self.loud.append(who)


async def hearing(p, heard, chrome):
    browser, zp, _ = await zoom_page(p, chrome)
    zp.port = await heard.socket.start()
    await zp.page.evaluate("window.people([[1, 'Valor Engels'], [2, 'Ann'], [3, 'Bob']], 2)")
    await zp.page.evaluate("window.fakeStore.state.meeting.meetingJoinStatus = 'joined'")
    await zp.page.evaluate("window.makeZoomNode()")
    assert await zp.audio()
    await zp.ready()
    return browser, zp


ZOOMS_CLOCK = "window.zoomNode.context.currentTime"  # the fixture's Zoom node: the audio the page hears


async def on_the_audio_clock(read, check, *, wall_s=10.0, audio_s=2.0):
    """Whether `check(t)` came true, `t` the page's audio clock as `read` gives it. Given up only once
    both `wall_s` of wall and `audio_s` of audio clock have passed, or the audio clock stood still for
    `wall_s`: a loaded Mac starves headless Chrome's audio thread, whose clock then ran 0.3 s in 10 s
    of wall (the merge checks, 2027-01-02), so a wall bound alone failed on sound still coming."""
    loop = asyncio.get_running_loop()
    began = moved = loop.time()
    start = last = await read()
    while True:
        t = await read()
        if check(t):
            return True
        now = loop.time()
        if t != last:
            last, moved = t, now
        if now - moved >= wall_s or (now - began >= wall_s and t - start >= audio_s):
            return False
        await asyncio.sleep(0.05)


async def played(read, s):
    """`s` of the page's audio clock played, then `DELAY_MS` for the page's queue to send it (`page.js`)."""
    t0 = await read()
    assert await on_the_audio_clock(read, lambda t: t >= t0 + s)
    await asyncio.sleep(0.15)


@pytest.mark.parametrize(
    "rate, met, held",
    [
        (1.0, 5.0, True),  # a clock at speed and a slow socket: the 10 s of wall still holds
        (0.05, 20.0, True),  # a clock at a twentieth of the wall's speed: 1 s of sound, waited out
        (1.0, None, False),  # never: given up at 10 s of wall
        (0.05, None, False),  # never, on a slow clock: given up at 2 s of sound (40 s of wall)
        (0.0, None, False),  # a clock standing still: given up at 10 s of wall
        (1.0, 0.0, True),  # already so: at once
    ],
)
def test_a_page_wait_gives_up_on_the_audio_clock_not_the_walls_alone(rate, met, held, monkeypatch):
    now = [0.0]  # the wall, moved by each sleep the wait asks for

    async def sleep(s):
        now[0] += s

    monkeypatch.setattr(asyncio, "sleep", sleep)

    async def go():
        asyncio.get_running_loop().time = lambda: now[0]

        async def read():
            return 7.0 + rate * now[0]

        return await on_the_audio_clock(read, lambda t: met is not None and now[0] >= met)

    assert asyncio.run(go()) is held
    gave_up = {1.0: 10.0, 0.05: 40.0, 0.0: 10.0}[rate]
    assert now[0] == pytest.approx(gave_up if met is None else met, abs=0.06)


def test_the_page_hears_zooms_mix_under_who_zoom_shows_speaking(chrome):
    """The mix goes out under the person Zoom shows speaking, tagged once
    Zoom has had `DELAY_MS` to name them, so nothing after a switch is the
    last speaker's; under the only other person when Zoom shows Valor or no
    one, else under no one (`UNSHOWN`); silence is not sent."""
    from playwright.async_api import async_playwright

    async def go():
        heard = Heard()
        async with async_playwright() as p:
            browser, zp = await hearing(p, heard, chrome)
            clock = partial(zp.page.evaluate, ZOOMS_CLOCK)
            await zp.page.evaluate("window.zoomNode.port.postMessage(0.2)")
            assert await on_the_audio_clock(clock, lambda _t: heard.loud.count("2") > 5)
            await zp.page.evaluate("window.fakeStore.state.video.activeNodeId = 3")
            assert await on_the_audio_clock(clock, lambda _t: heard.loud.count("3") > 5)
            switch = heard.loud.index("3")
            await zp.page.evaluate("window.fakeStore.state.video.activeNodeId = 1")  # Valor himself
            assert await on_the_audio_clock(clock, lambda _t: heard.loud.count(call.UNSHOWN) > 5)
            await zp.page.evaluate("window.people([[1, 'Valor Engels'], [2, 'Ann']], 1)")  # Bob left
            mark = len(heard.loud)
            assert await on_the_audio_clock(clock, lambda _t: heard.loud[mark + 10 :].count("2") > 5)
            await zp.page.evaluate("window.zoomNode.port.postMessage(0)")
            await played(clock, 0.5)
            quiet = len(heard.who)
            await played(clock, 0.5)
            state = await zp.state()
            await browser.close()
            await heard.socket.close()
            return heard, switch, quiet, state

    heard, switch, quiet, state = asyncio.run(go())
    after = heard.loud[switch:]
    assert "2" not in after[: after.index(call.UNSHOWN)]  # no chunk after the switch went to Ann
    assert len(heard.who) == quiet  # silence sends nothing
    assert state["status"] == "in" and state["heard"]["frames"] > 0
    assert state["heard"]["sent"]["2"] > 0 and state["heard"]["sent"]["3"] > 0
    assert call.UNSHOWN not in state["heard"]["sent"]  # no one's: the deaf rule can still see it (`_deaf`)
    assert state["people"] == [
        {"id": "1", "name": "Valor Engels", "me": True},
        {"id": "2", "name": "Ann", "me": False},
    ]


@pytest.mark.parametrize("old", [False, True])
def test_people_are_read_from_zooms_map_and_from_the_array_it_kept_before(old, chrome):
    """Zoom's web client keeps who is here in a Map (live, 2026-12-29: read as the array it kept
    before, no one was here and every sound went under no one); a meeting on the older client
    still keeps the array. Either way the call has each person's name and their sound."""
    from playwright.async_api import async_playwright

    async def go():
        heard = Heard()
        async with async_playwright() as p:
            browser, zp, _ = await zoom_page(p, chrome)
            zp.port = await heard.socket.start()
            await zp.page.evaluate(f"window.OLD_ZOOM = {'true' if old else 'false'}")
            await zp.page.evaluate("window.people([[1, 'Valor Engels'], [2, 'Ann'], [3, 'Bob']], 3)")
            await zp.page.evaluate("window.fakeStore.state.meeting.meetingJoinStatus = 'joined'")
            await zp.page.evaluate("window.makeZoomNode()")
            assert await zp.audio()
            await zp.ready()
            clock = partial(zp.page.evaluate, ZOOMS_CLOCK)
            await zp.page.evaluate("window.zoomNode.port.postMessage(0.2)")
            assert await on_the_audio_clock(clock, lambda _t: heard.loud.count("3") > 5)
            state = await zp.state()
            await browser.close()
            await heard.socket.close()
            return state

    state = asyncio.run(go())
    assert [(p["id"], p["name"], p["me"]) for p in state["people"]] == [
        ("1", "Valor Engels", True), ("2", "Ann", False), ("3", "Bob", False)
    ]  # fmt: skip
    assert state["heard"]["sent"]["3"] > 0 and call.UNSHOWN not in state["heard"]["sent"]


def test_two_people_of_one_name_are_two_people(chrome):
    from playwright.async_api import async_playwright

    async def go():
        async with async_playwright() as p:
            browser, zp, _ = await zoom_page(p, chrome)
            await zp.page.evaluate("window.people([[1, 'Valor Engels'], [2, 'Sam Lee'], [3, 'Sam Lee']], 3)")
            await zp.page.evaluate("window.fakeStore.state.meeting.meetingJoinStatus = 'joined'")
            state = await zp.state()
            await browser.close()
            return state

    assert [p["id"] for p in asyncio.run(go())["people"] if p["name"] == "Sam Lee"] == ["2", "3"]


def test_someone_shown_speaking_with_no_sound_heard_is_sound_arriving_as_no_ones(chrome):
    """A stuck tap, or Zoom's audio never joined: Zoom says Ann spoke and no
    loud sound went out, so `unknown` rises (the call's `_deaf`); spoken
    over loud sound, it does not."""
    from playwright.async_api import async_playwright

    async def go():
        heard = Heard()
        async with async_playwright() as p:
            browser, zp = await hearing(p, heard, chrome)
            clock = partial(zp.page.evaluate, ZOOMS_CLOCK)
            spoke = "(t) => { window.user(1).lastSpokenTime = t; }"
            out = []
            for t, level in ((1, 0), (2, 0), (3, 0), (4, 0.2), (5, 0.2)):
                await zp.page.evaluate(f"window.zoomNode.port.postMessage({level})")
                mark = len(heard.loud)
                await played(clock, 0.5)
                if level:  # the loud sound's chunks out to the socket, after the page's queue
                    assert await on_the_audio_clock(clock, lambda _t, m=mark: len(heard.loud) > m + 2)
                await zp.page.evaluate(spoke, t)
                out.append((await zp.state())["heard"]["unknown"])
            await browser.close()
            await heard.socket.close()
            return out

    # The first read is where her speaking is counted from; then silent while she spoke, then heard.
    assert asyncio.run(go()) == [0, 1, 2, 2, 2]


def test_zooms_chrome_has_the_fake_microphone_and_no_camera(chrome):
    """Valor's tile in Zoom is his name, never Chrome's fake-camera test pattern (Tom, #valor-dev,
    2026-12-30): the Chrome a Zoom call runs has no camera at all, and its fake microphone still."""
    from playwright.async_api import async_playwright

    async def go():
        async with async_playwright() as p:
            browser, zp, _ = await zoom_page(p, chrome)
            try:
                return await zp.page.evaluate("""async () => {
                    const kinds = (await navigator.mediaDevices.enumerateDevices()).map((d) => d.kind);
                    let video;
                    try { await navigator.mediaDevices.getUserMedia({video: true}); video = "camera"; }
                    catch (e) { video = e.name; }
                    const mic = await navigator.mediaDevices.getUserMedia({audio: true});
                    return [kinds.includes("videoinput"), video, mic.getAudioTracks().length]; }""")
            finally:
                await browser.close()

    assert asyncio.run(go()) == [False, "NotFoundError", 1]


def test_valors_voice_goes_into_zooms_microphone_input_and_a_stop_says_what_played(chrome):
    from playwright.async_api import async_playwright

    chunk = base64.b64encode(np.full(int(0.2 * call.OUT_RATE), 8000, np.int16).tobytes()).decode()

    async def go():
        heard = Heard()
        async with async_playwright() as p:
            browser, zp = await hearing(p, heard, chrome)
            clock = "window.valorZoomNode.context.currentTime"
            # Where each chunk ends on the audio clock, read beside what is queued, so time passing
            # between the calls (0.07 s under load) is no gap between the chunks.
            end = f"async ([b, r, f]) => (await window.valorZoom.stream(b, r, f)) + {clock}"
            ends = [await zp.page.evaluate(end, [chunk, call.OUT_RATE, i == 0]) for i in range(3)]
            began = ends[0] - 0.2
            # 0.3 s of it by the audio clock, which a loaded Mac runs behind the wall's (0.11 s played in
            # 0.3 s), counted from where it began, not from before the round trips that queued it.
            assert await on_the_audio_clock(partial(zp.page.evaluate, clock), lambda t: t >= began + 0.3)
            played = await zp.stop()
            after = await zp.page.evaluate(clock)
            mic = await zp.page.evaluate("window.mic")
            # A fresh turn after what is still queued: a stop reaches both (call 5acb588089e0).
            await zp.page.evaluate("""() => { const ctx = window.valorZoomNode.context;
                const made = ctx.createBufferSource.bind(ctx); window.stopped = 0;
                ctx.createBufferSource = () => { const s = made(); const stop = s.stop.bind(s);
                    s.stop = (...a) => { window.stopped++; return stop(...a); }; return s; }; }""")
            # All three in one evaluate: a round trip between them (0.2 s under load) let the first
            # chunk finish before the third was queued, and a finished chunk needs no stop.
            await zp.page.evaluate(
                """async ([b, r]) => { for (const f of [true, false, true]) await window.valorZoom.stream(b, r, f); }""",
                [chunk, call.OUT_RATE],
            )
            await zp.stop()
            stopped = await zp.page.evaluate("window.stopped")
            await browser.close()
            await heard.socket.close()
            return ends, played, after - began, mic, stopped

    ends, played, since, mic, stopped = asyncio.run(go())
    assert ends[2] - ends[0] == pytest.approx(0.4, abs=0.05)  # back to back
    assert 0.29 <= played <= min(since, 0.6) + 0.01 and mic > 0.1  # what had played by the stop
    assert stopped == 3


def test_the_chat_is_read_from_zooms_store_and_valors_own_posts_are_not(chrome):
    from playwright.async_api import async_playwright

    add = """(m) => { window.fakeStore.state.newChat.meetingChat = [...window.fakeStore.state.newChat.meetingChat, m];
                      window.fakeStore.emit(); }"""

    async def go():
        heard = Heard()
        async with async_playwright() as p:
            browser, zp = await hearing(p, heard, chrome)
            await zp.page.evaluate(
                add, {"msgId": "a", "senderId": 2, "isMyMessage": False, "content": {"text": "Hi Valor"}}
            )
            await zp.page.evaluate(
                add, {"msgId": "b", "senderId": 1, "isMyMessage": True, "content": {"text": "Mine"}}
            )
            await zp.page.evaluate(add, {"msgId": "c"})  # a day's divider
            await zp.page.evaluate(
                add, {"msgId": "a", "senderId": 2, "isMyMessage": False, "content": {"text": "Hi Valor"}}
            )
            await until(lambda: heard.chat, 3)
            await asyncio.sleep(0.3)
            await browser.close()
            await heard.socket.close()
            return heard.chat

    assert asyncio.run(go()) == [("2", "Hi Valor")]


def test_a_post_opens_zooms_chat_panel_and_types_into_its_box(chrome):
    from playwright.async_api import async_playwright

    async def go():
        async with async_playwright() as p:
            browser, zp, _ = await zoom_page(p, chrome)
            ok = await zp.post("Valor here, recording for notes.")
            posted = await zp.page.evaluate("window.posted")
            await browser.close()
            return ok, posted

    assert asyncio.run(go()) == (True, ["Valor here, recording for notes."])


def test_a_post_types_into_the_chat_box_of_zooms_older_client_too(chrome):
    """Zoom's chat box is its own editor (the fixture's, live 2026-12-29: posts into the old one's
    class all failed); a meeting on the older client still shows ProseMirror's."""
    from playwright.async_api import async_playwright

    async def go():
        async with async_playwright() as p:
            browser, zp, _ = await zoom_page(p, chrome)
            await zp.page.evaluate("document.getElementById('box').className = 'ProseMirror'")
            ok = await zp.post("Valor here.")
            posted = await zp.page.evaluate("window.posted")
            await browser.close()
            return ok, posted

    assert asyncio.run(go()) == (True, ["Valor here."])


@pytest.mark.parametrize(
    "setup, status",
    [
        ("", "joining"),
        ("screen('Automated bots aren\\'t allowed to join this meeting.')", "bot"),
        ("screen('The host has removed you from the meeting.')", "removed"),
        ("screen('This meeting has been ended by host')", "ended"),
        ("history.pushState({}, '', '/wc/')", "ended"),
        ("screen('This meeting is end-to-end encrypted. Join from the Zoom app.')", "encrypted"),
        ("screen('The host has disabled joining from a browser.')", "browser-off"),
        ("screen('Waiting for the host to start this meeting')", "not-started"),
        # Live, a free-plan host's meeting while its host was in another (2026-12-15).
        ("screen('The host has another meeting in progress')", "not-started"),
        ("screen('Host has joined. We\\'ve let them know you\\'re here.')", "lobby"),
        ("s.meeting.meetingJoinStatus = 'joined'; s.meeting.currentUser.bHold = true", "lobby"),
        ("s.meeting.meetingJoinStatus = 'joined'", "in"),
        # Joined, the page holds the chat: words anyone types there are no screen of Zoom's (the review,
        # 2026-12-02: a chat line ended the call), and only Zoom's own modal ends it.
        *[(f"s.meeting.meetingJoinStatus = 'joined'; chat({line!r})", "in") for line in CHAT_LINES],
        ("s.meeting.meetingJoinStatus = 'joined'; modal('This meeting has been ended by host')", "ended"),
        (
            "s.meeting.meetingJoinStatus = 'joined'; modal('The host has removed you from the meeting.')",
            "removed",
        ),
    ],
)
def test_zooms_screens_are_each_status_the_call_knows(setup, status, chrome):
    from playwright.async_api import async_playwright

    async def go():
        async with async_playwright() as p:
            browser, zp, _ = await zoom_page(p, chrome)
            await zp.page.evaluate(
                "(code) => { const s = window.fakeStore.state;"
                " const screen = (t) => { document.getElementById('screen').innerText = t; };"
                " const add = (cls, t) => { const d = document.createElement('div'); d.className = cls;"
                " d.innerText = t; document.getElementById('root').append(d); };"
                " const chat = (t) => add('chat-item', t), modal = (t) => add('ReactModal__Content', t);"
                " eval(code); }",
                setup,
            )
            got = (await zp.state())["status"]
            await browser.close()
            return got

    assert asyncio.run(go()) == status


@pytest.mark.parametrize(
    "screen, status",
    [
        ("The host has disabled joining from a browser.", "browser-off"),
        ("This meeting is end-to-end encrypted. Join from the Zoom app.", "encrypted"),
        ("Waiting for the host to start this meeting", "not-started"),
        ("This meeting has been ended by host", "ended"),  # a meeting already over, an old link
        ("The host has removed you from the meeting.", "removed"),
    ],
)
def test_a_screen_shown_in_place_of_the_name_field_ends_the_join_for_the_call_to_say(screen, status, chrome):
    """Their place in Zoom's join is not known (never seen live): the join
    ends on them, name filled in or not, and the call says why (`_let_in`)."""
    from playwright.async_api import async_playwright

    async def go():
        async with async_playwright() as p:
            browser, zp, _ = await zoom_page(p, chrome, screen=screen)
            try:
                return await asyncio.wait_for(zp.join(timeout_s=20), 10), (await zp.state())["status"]
            finally:
                await browser.close()

    assert asyncio.run(go()) == ("Join", status)


def test_a_join_zoom_takes_for_a_bot_is_tried_once_more_then_refused_in_plain_words(chrome):
    """Valor's decision on the day-1 report (2026-12-02): retry once, as the next try got in, and when it
    still fails say so in plain words; nothing that hides what Valor is."""
    from playwright.async_api import async_playwright

    async def go(bot_times):
        async with async_playwright() as p:
            browser, zp, loads = await zoom_page(p, chrome, bot_times=bot_times)
            try:
                return await zp.join(timeout_s=5), len(loads), await zp.page.input_value("#input-for-name")
            except zoom.Refused as exc:
                return str(exc), len(loads), None
            finally:
                await browser.close()

    assert asyncio.run(go(0)) == ("Join", 1, "Valor Engels")
    assert asyncio.run(go(1)) == ("Join", 2, "Valor Engels")
    assert asyncio.run(go(2)) == (zoom.BOT_REASON, 2, None)


# -- the call on a Zoom page --


class ZoomPage(test_call.Page):
    """Zoom's page as the call drives it: no Google sign-in, statuses
    `waits` read one per state while joining, `joins` counted."""

    def __init__(self, waits=(), refuse=None):
        super().__init__()
        self.people = [{"id": "1", "name": "Valor Engels", "me": True},
                       {"id": LOGAN, "name": "Logan", "me": False}, {"id": TOMS, "name": "Tom Counsell", "me": False}]  # fmt: skip
        self.waits, self.refuse, self.joins = list(waits), refuse, 0
        self.sound, self.looks, self.words, self.shots = True, 0, "", []

    async def join(self):
        self.joins += 1
        if self.refuse:
            raise zoom.Refused(self.refuse)
        return "Join"

    async def renew(self, back):
        raise AssertionError("a Zoom call never signs in to Google")

    async def audio(self):
        self.looks += 1
        return self.sound

    async def shown(self, shot):
        self.shots.append(shot)
        return {"words": self.words, "join": "joined", "hold": False}

    async def state(self):
        if self.waits:
            return {"status": self.waits.pop(0), "people": self.people}
        return await super().state()


async def zoom_call(dsn, team, page, gemini=None, starts=None):
    gemini = gemini or Gemini()
    brief, the = await a_call_of(dsn, team, page, gemini, target=LINK, starts=starts)
    return brief, the, gemini


def test_a_zoom_call_waits_to_be_let_in_saying_each_wait_once_in_the_thread(dsn, team, quick):
    async def go():
        page = ZoomPage(waits=["not-started", "not-started", "lobby", "lobby"])
        _, the, _ = await zoom_call(dsn, team, page)
        running = asyncio.create_task(the.run())
        assert await until(lambda: call.JOIN_LINE in page.posts, 15)
        the.leave("done")
        await asyncio.wait_for(running, 15)
        return the, page, await effects(dsn, the.id, link=True)

    the, page, done_ = run(go())
    assert the.kind == "Zoom" and page.joins == 1
    copies = [e["payload"]["text"] for e in done_ if e["type"] == "slack.send_message"]
    assert copies.count(call.WAITING["not-started"]) == 1 and copies.count(call.WAITING["lobby"]) == 1
    assert copies.index(call.WAITING["not-started"]) < copies.index(call.WAITING["lobby"])
    assert any(t.startswith("I'm in: " + LINK) for t in copies)


@pytest.mark.parametrize("status", ["browser-off", "encrypted"])
def test_a_zoom_meeting_that_keeps_browsers_out_ends_saying_why(dsn, team, quick, status):
    async def go():
        page = ZoomPage(waits=[status])
        _, the, _ = await zoom_call(dsn, team, page)
        reason = await asyncio.wait_for(the.run(), 15)
        return reason, await test_meet.reports(dsn, the.id)

    reason, _ = run(go())
    assert reason == call.ENDS[status]


def test_zoom_refusing_valor_as_a_bot_ends_the_call_saying_so(dsn, team, quick):
    async def go():
        page = ZoomPage(refuse=zoom.BOT_REASON)
        _, the, _ = await zoom_call(dsn, team, page)
        reason = await asyncio.wait_for(the.run(), 15)
        return reason, await test_meet.reports(dsn, the.id)

    reason, _ = run(go())
    assert reason == zoom.BOT_REASON


@pytest.mark.parametrize("status", sorted(call.ENDS))
def test_every_status_that_ends_a_call_ends_it_in_the_call_too(dsn, team, quick, status):
    async def go():
        page = ZoomPage()
        _, the, _ = await zoom_call(dsn, team, page)
        running = asyncio.create_task(the.run())
        assert await until(lambda: call.JOIN_LINE in page.posts, 15)
        page.status = status
        return await asyncio.wait_for(running, 15)

    assert run(go()) == call.ENDS[status]


def test_sound_shown_as_no_ones_is_the_answered_persons_while_valor_speaks_and_dropped_otherwise(
    dsn, team, quick
):
    async def go():
        page = ZoomPage()
        page.ahead, page.played = 30.0, 1.0
        _, the, gemini = await zoom_call(dsn, team, page)
        c = SimpleNamespace(the=the, page=page, gemini=gemini, running=asyncio.create_task(the.run()))
        assert await until(lambda: gemini.sessions and the.session is not None)
        c.session = gemini.sessions[-1]
        assert await until(lambda: len(the.present) == 2)
        the.hear(call.UNSHOWN, test_call.loud(0.2), 48_000)
        dropped = dict(the.buffers)
        gemini.voice_s = 1.0
        gemini.minds.append(["one two three.", " four five six."])
        await test_call.says(c, LOGAN, "Valor, tell me about the launch.")
        assert await until(lambda: the.out is not None and the.reply is None)
        await talk(the, call.UNSHOWN, 0.6)  # Logan cuts in while Zoom still shows no one
        await settle(the)
        await finish(c)
        return dropped, page

    dropped, page = run(go())
    assert dropped == {} and page.stops == 1


class DeafZoom(ZoomPage, test_call.Hearing):
    pass


def test_a_deaf_zoom_call_rejoins_through_zooms_own_join(dsn, team, quick, monkeypatch):
    monkeypatch.setattr(call, "DEAF_S", 0.5)

    async def go():
        page = DeafZoom()
        _, the, _ = await zoom_call(dsn, team, page)
        reason = await asyncio.wait_for(the.run(), 20)
        return reason, page

    reason, page = run(go())
    assert page.rejoins == 1 and page.joins == 2 and reason == call.DEAF_REASON


def test_a_zoom_calls_decisions_are_sourced_to_the_zoom_call(dsn, team, quick):
    async def go():
        page = ZoomPage()
        _, the, _ = await zoom_call(dsn, team, page)
        running = asyncio.create_task(the.run())
        assert await until(lambda: call.JOIN_LINE in page.posts, 15)
        the._decide(None, "Ship on Friday.", ["Logan"], [], "Logan", [])
        await settle(the)
        the.leave("done")
        await asyncio.wait_for(running, 15)
        return the

    assert run(go()).decided[0]["source"].startswith(f"Zoom call {NUMBER} ")


def test_admitted_after_a_wait_longer_than_the_join_screens_valor_stays(dsn, team, quick, monkeypatch):
    """Live (2026-12-02): admitted from the waiting room, Zoom's page reads
    "joining" a second before "in"; after a wait past `JOIN_S` that one read
    ended the call as stuck on the join screen."""
    monkeypatch.setattr(call, "JOIN_S", 1.5)

    async def go():
        page = ZoomPage(waits=["lobby"] * 3 + ["joining"])
        _, the, _ = await zoom_call(dsn, team, page)
        running = asyncio.create_task(the.run())
        assert await until(lambda: call.JOIN_LINE in page.posts or running.done(), 20)
        the.leave("done")
        return await asyncio.wait_for(running, 15)

    assert run(go()) == "done"


def test_never_admitted_from_the_waiting_room_ends_saying_no_one_let_valor_in(dsn, team, quick, monkeypatch):
    monkeypatch.setattr(call, "LOBBY_S", 2)

    async def go():
        page = ZoomPage(waits=["lobby"] * 30)
        _, the, _ = await zoom_call(dsn, team, page)
        return await asyncio.wait_for(the.run(), 20), await effects(dsn, the.id, link=True)

    reason, done_ = run(go())
    assert reason == "no one let Valor in"
    assert [e["payload"]["text"] for e in done_ if e["type"] == "slack.send_message"].count(
        call.WAITING["lobby"]
    ) == 1


def test_a_zoom_call_is_named_zoom_to_the_mind_the_summariser_the_store_and_the_answer_report(
    dsn, team, quick
):
    """Live says every word Valor says, so on a client's Zoom meeting
    it must not be told it is in a Google Meet call; nor the summariser, the
    meeting store's record, or a settled question's provenance."""
    import json

    async def go():
        page = ZoomPage()
        _, the, gemini = await zoom_call(dsn, team, page)
        c = SimpleNamespace(the=the, page=page, gemini=gemini, running=asyncio.create_task(the.run()))
        assert await until(lambda: gemini.sessions and the.session is not None)
        c.session = gemini.sessions[-1]
        gemini.minds.append(["Monday."])
        await test_call.says(c, LOGAN, "Valor, when do we ship?")
        await settle(the)
        await finish(c)
        return the, gemini

    the, gemini = run(go())
    # The persona names Google Meet as a channel (Tom, 2026-12-14); the call is never said to be one.
    assert "live Zoom call" in the.instruction and "live Google Meet call" not in the.instruction
    assert gemini.kinds == ["Zoom"]
    (folder,) = the.store.iterdir()
    assert json.loads((folder / "meta.json").read_text())["app"] == "Zoom"
    assert "a Zoom call Valor Engels" in call.SUMMARY.format(app=call.app("Zoom"), prep="", recorded="")
    assert "live Google Meet call" not in call.system("acme", kind="Zoom")


# -- in Zoom with no audio (call 3dd97f17e7ba, 2026-12-15: Zoom's store said
# joined at once, the call said "I'm in", and Zoom's audio never came) --


async def joined_rows(dsn, session_id):
    return [r for r in await test_call.bridges.rows(dsn, session_id) if r["type"] == "call.joined"]


def copies(done_):
    return [e["payload"]["text"] for e in done_ if e["type"] == "slack.send_message"]


def no_audio_line(words):
    return call.WAITING["no-audio"].format(shown=f'"{words}"')


def test_an_invited_call_in_zoom_with_no_audio_waits_says_what_zoom_shows_and_stays_once_it_comes(
    dsn, team, quick, monkeypatch
):
    """The host starts it after more than the join screen's `JOIN_S`: Valor
    waits, says once what Zoom shows, and is in once the audio comes."""
    monkeypatch.setattr(call, "JOIN_S", 1.5)
    monkeypatch.setattr(call, "AUDIO_S", 0.5)

    async def go():
        page = ZoomPage()
        page.sound, page.words = False, "Waiting for the host"
        starts = (call.datetime.now(call.UTC) + call.timedelta(seconds=60)).isoformat()
        _, the, _ = await zoom_call(dsn, team, page, starts=starts)
        running = asyncio.create_task(the.run())
        assert await until(lambda: page.shots, 15)
        assert not await joined_rows(dsn, the.id) and call.JOIN_LINE not in page.posts
        await asyncio.sleep(call.JOIN_S + 1)
        assert not running.done()
        page.sound = True
        assert await until(lambda: call.JOIN_LINE in page.posts, 15)
        joined = await joined_rows(dsn, the.id)
        the.leave("done")
        reason = await asyncio.wait_for(running, 15)
        return reason, page, joined, await effects(dsn, the.id, link=True)

    reason, page, joined, done_ = run(go())
    assert reason == "done" and len(joined) == 1
    assert copies(done_).count(no_audio_line("Waiting for the host")) == 1
    assert not any(t.startswith("I'm in: ") for t in copies(done_))  # invited: its own post has the link
    assert page.shots[0].endswith(".png")


def test_an_asked_call_whose_zoom_audio_never_comes_ends_in_plain_words_and_never_says_im_in(
    dsn, team, quick, monkeypatch
):
    monkeypatch.setattr(call, "AUDIO_S", 0.5)
    monkeypatch.setattr(call, "LOBBY_S", 3)

    async def go():
        page = ZoomPage()
        page.sound = False
        _, the, _ = await zoom_call(dsn, team, page)
        reason = await asyncio.wait_for(the.run(), 20)
        return reason, page, await joined_rows(dsn, the.id), await effects(dsn, the.id, link=True)

    reason, page, joined, done_ = run(go())
    assert reason == call.NO_AUDIO and page.looks > 1 and not joined
    assert copies(done_).count(call.WAITING["no-audio"].format(shown="no message.")) == 1
    assert not any(t.startswith("I'm in: ") for t in copies(done_))


def test_an_asked_zoom_call_says_im_in_only_after_its_audio_is_found(dsn, team, quick):
    async def go():
        page = ZoomPage()
        said = []
        found = page.audio

        async def audio():
            said.append(any(t.startswith("I'm in") for t in copies(await effects(dsn, the.id, link=True))))
            return await found()

        page.audio = audio
        _, the, _ = await zoom_call(dsn, team, page)
        running = asyncio.create_task(the.run())
        assert await until(lambda: call.JOIN_LINE in page.posts, 15)
        the.leave("done")
        await asyncio.wait_for(running, 15)
        return said, await effects(dsn, the.id, link=True)

    said, done_ = run(go())
    assert said == [False] and any(t.startswith("I'm in: " + LINK) for t in copies(done_))


class RejoinZoom(DeafZoom):
    """A deaf Zoom page whose rejoin shows `again` before it is in."""

    def __init__(self, waits, again, sound=True):
        super().__init__()
        self.waits, self.again, self.sound_after = list(waits), list(again), sound

    async def reopen(self, url):
        await super().reopen(url)
        self.waits, self.sound = list(self.again), self.sound_after
        self.to = [LOGAN]  # heard once back in


@pytest.mark.parametrize("wait", ["not-started", "lobby"])
def test_a_deaf_rejoin_that_waits_says_so_again_though_the_first_join_did(
    dsn, team, quick, monkeypatch, wait
):
    monkeypatch.setattr(call, "DEAF_S", 0.5)

    async def go():
        page = RejoinZoom([wait, wait], [wait, wait])
        _, the, _ = await zoom_call(dsn, team, page)
        running = asyncio.create_task(the.run())
        assert await until(lambda: page.rejoins == 1 and not page.waits, 20)
        await asyncio.sleep(1)
        the.leave("done")
        return await asyncio.wait_for(running, 15), await effects(dsn, the.id, link=True)

    reason, done_ = run(go())
    assert reason == "done" and copies(done_).count(call.WAITING[wait]) == 2


def test_a_deaf_rejoin_whose_zoom_audio_never_comes_ends_in_plain_words(dsn, team, quick, monkeypatch):
    monkeypatch.setattr(call, "DEAF_S", 0.5)
    monkeypatch.setattr(call, "AUDIO_S", 0.5)
    monkeypatch.setattr(call, "LOBBY_S", 2)

    async def go():
        page = RejoinZoom([], [], sound=False)
        _, the, _ = await zoom_call(dsn, team, page)
        return await asyncio.wait_for(the.run(), 30), page

    reason, page = run(go())
    assert page.rejoins == 1 and reason == call.NO_AUDIO


def test_what_zoom_shows_is_its_dialogs_words_and_its_stores_join_fields(chrome, tmp_path):
    from playwright.async_api import async_playwright

    async def go():
        async with async_playwright() as p:
            browser, zp, _ = await zoom_page(p, chrome)
            await zp.page.evaluate(
                "() => { window.fakeStore.state.meeting.meetingJoinStatus = 'joined';"
                " const d = document.createElement('div'); d.setAttribute('role', 'dialog');"
                " d.innerText = 'Please wait,\\n the host will start soon'; document.getElementById('root').append(d); }"
            )
            got = await zp.shown(str(tmp_path / "shot.png"))
            await browser.close()
            return got

    got = asyncio.run(go())
    assert got == {"words": "Please wait, the host will start soon", "join": "joined", "hold": False}
    assert (tmp_path / "shot.png").exists()
