"""Zoom's web client: Valor in a Zoom meeting as itself, a guest under his
own name (docs/bridges/zoom.md).

The same call (`core/call.py`) and the same Chrome as a Meet call (Meet's
`Page`, on the account's signed-in call profile, not a fresh one: Valor's
decision on the day-1 report, 2026-12-02), with Zoom's own page in place
of Meet's: no script runs before Zoom's own (the spike's left its audio
silent both ways, 2026-12-02), Zoom is given a silent microphone, and once
in, `page.js` is run in the page. It reads who is here, the chat, the
active speaker and the waiting room from Zoom's Redux store, and sums
Valor's voice into, and reads the call's sound from, Zoom's audio worklet
node, found through Chrome's DevTools protocol. The call's sound is one
mix, put under the person Zoom shows speaking (`page.js` `speaker`), and
reaches the call through Meet's `Socket`.

I/O only: what is heard, said and posted is decided in `core/call.py`.
"""

import asyncio
import base64
import re
import tempfile
import wave
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from bridges import meet

HERE = Path(__file__).resolve().parent
PAGE_JS = (HERE / "page.js").read_text()
# A meeting's link: on zoom.us or a company's own subdomain of it, a meeting
# (`/j/<number>`, a personal meeting ID's too) or the web client's own
# (`/wc/join/<number>`, `/wc/<number>/join`). Not a webinar's, and not a
# personal link's name (`/my/<name>`), never joined in a test (2026-12-02).
ZOOM_URL = re.compile(
    r"https://(?:[a-z0-9-]+\.)*zoom\.us/(?:j/(?P<j>\d{9,11})|wc/join/(?P<w>\d{9,11})|wc/(?P<c>\d{9,11})/join)"
    r"/?(?:\?[\w.=&%~+-]*)?"
)
WEB_CLIENT = "https://app.zoom.us/wc/{number}/join"
# Zoom's microphone is Chrome's fake one, playing this silence: Valor's
# voice is summed into Zoom's node after it (`page.js` `stream`). No fake
# camera (`device-count=0`): the bare flag's showed its test pattern as
# Valor's video to everyone in the call (Tom, #valor-dev, 2026-12-30).
SILENCE = Path(tempfile.gettempdir()) / "valor-zoom-silence.wav"
ARGS = ("--use-fake-device-for-media-stream=device-count=0", f"--use-file-for-fake-audio-capture={SILENCE}")
JOIN_WAIT_S = 60
# Zoom's answer to a join it takes for an automated one, to every guest
# that tried from a fresh profile, now and then (3 of about 25, day 1,
# 2026-12-02); the next try got in. Tried once more (Valor's decision on the
# day-1 report, 2026-12-02).
BOT_TRIES = 2
BOT_REASON = (
    'Zoom refused Valor twice with "Automated bots aren\'t allowed to join this meeting"; '
    "the call can move to Meet"
)
NO_PASSCODE = "the Zoom link has no passcode and Zoom asked for one; send the link with its passcode"
# Zoom's screens past which the call takes over (`core.call.Call._let_in`):
# in, or one it waits on or ends with in plain words. Zoom may show any of
# them in place of the name field.
PAST = ("in", "lobby", "not-started", "browser-off", "encrypted", "ended", "removed")
# Zoom's chat box: its own editor since late December 2026 (live, 2026-12-29: every post
# failed on the old one's class), ProseMirror before.
CHAT_BOX = '.zmkit-TextEditor-contentEditable[contenteditable="true"], .ProseMirror[contenteditable="true"]'
# Zoom's buttons clicked while it settles in: its tips, then its audio.
AUDIO = ("Got it", "Join Audio by Computer", "join audio")


def is_zoom(url: str) -> bool:
    return bool(ZOOM_URL.fullmatch(url))


def meeting(url: str) -> tuple[str, str]:
    """A Zoom link's web-client page and its code, the meeting number."""
    m = ZOOM_URL.fullmatch(url)
    if m is None:
        raise ValueError(f"not a Zoom meeting link: {url}")
    number = m["j"] or m["w"] or m["c"]
    pwd = parse_qs(urlsplit(url).query).get("pwd")
    return WEB_CLIENT.format(number=number) + (f"?pwd={pwd[0]}" if pwd else ""), number


def silence():
    if not SILENCE.exists():
        with wave.open(str(SILENCE), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16_000)
            w.writeframes(bytes(32_000))


class Refused(RuntimeError):
    """Zoom would not let Valor in; the message says why, in plain words."""


class Page(meet.Page):
    """The call's Chrome window on a Zoom meeting, one per call."""

    ARGS = meet.CHROME_ARGS + ARGS

    def __init__(self, profile: str, *, name: str, headless: bool = True, account=None):
        super().__init__(profile, headless=headless, account=account)
        self.name = name
        self.url = ""
        self.port = 0

    async def open(self, url: str, port: int) -> None:
        silence()
        self.url, self.port = meeting(url)[0], port
        await self.launch()
        await self.page.goto(self.url, wait_until="domcontentloaded")

    async def reopen(self, url: str) -> None:
        await self.page.goto(meeting(url)[0], wait_until="domcontentloaded")

    async def _run(self) -> None:
        await self.evaluate(PAGE_JS)

    async def join(self, timeout_s: float = JOIN_WAIT_S) -> str:
        """Through Zoom's join screens: "Join from browser" on a link's
        launch page, the name, the passcode the link carries, then "Join";
        a join Zoom takes for an automated one is tried once more."""
        for attempt in range(BOT_TRIES):
            if attempt:
                await self.page.goto(self.url, wait_until="domcontentloaded")
            if await self._join(timeout_s):
                return "Join"
        raise Refused(BOT_REASON)

    async def _join(self, timeout_s: float) -> bool:
        """One try; False when Zoom took it for an automated one, True once
        Zoom shows a screen the call takes from there (`PAST`), with the
        name filled in or not."""
        clicked = False
        for _ in range(int(timeout_s * 2)):
            await self._run()
            status = await self.evaluate("window.valorZoom.status()")
            if status == "bot":
                return False
            if status in PAST:
                return True
            if not clicked:
                launch = self.page.get_by_text("Join from browser")
                if await launch.count() and await launch.first.is_visible():
                    await launch.first.click()
                passcode = self.page.locator("#input-for-pwd")
                shown = await passcode.count() and await passcode.first.is_visible()
                if shown and not await passcode.first.input_value():
                    raise Refused(NO_PASSCODE)
                box = self.page.locator("#input-for-name")
                if await box.count() and await box.first.is_visible():
                    await box.first.fill(self.name)
                    await self.page.get_by_role("button", name="Join", exact=True).click()
                    clicked = True
            await asyncio.sleep(0.5)
        if clicked:
            return True
        raise TimeoutError(f"Zoom showed no join screen at {self.page.url}")

    async def audio(self) -> bool:
        """One look for Zoom's audio once in: its audio buttons clicked, and
        its worklet node found (`_node`). The call keeps looking while it
        waits to be let in (`core.call.Call._let_in`)."""
        await self._run()
        await self.evaluate("(l) => window.valorZoom.click(l)", list(AUDIO))
        return await self._node()

    async def ready(self) -> None:
        """Once the audio is found: the microphone on, and `page.js` hearing
        Zoom's node and sending to the socket."""
        await self.evaluate("window.valorZoom.unmute()")
        await self.evaluate("(port) => window.valorZoom.hear(port, window.valorZoomNode)", self.port)

    async def shown(self, shot: str) -> dict[str, Any]:
        """What Zoom shows while its audio has not come (`page.js` `shown`),
        with a screenshot of the page at `shot`."""
        await self._run()
        await self.page.screenshot(path=shot)
        return await self.evaluate("window.valorZoom.shown()")

    async def _node(self) -> bool:
        """`window.valorZoomNode`: Zoom's audio worklet node, the newest
        live one that is not our own tap, found by its prototype."""
        cdp = await self.page.context.new_cdp_session(self.page)
        try:
            proto = await cdp.send("Runtime.evaluate", {"expression": "AudioWorkletNode.prototype"})
            found = await cdp.send("Runtime.queryObjects", {"prototypeObjectId": proto["result"]["objectId"]})
            out = await cdp.send("Runtime.callFunctionOn", {
                "objectId": found["objects"]["objectId"], "returnByValue": True,
                "functionDeclaration": """function () {
                    const live = this.filter((n) => { try { return !n.valorOwn && n.numberOfInputs === 1
                        && n.numberOfOutputs === 1 && n.context.state !== "closed"; } catch (e) { return false; } });
                    window.valorZoomNode = live[live.length - 1] || null;
                    return !!window.valorZoomNode; }""",
            })  # fmt: skip
            return bool(out["result"].get("value"))
        finally:
            await cdp.detach()

    async def state(self) -> dict[str, Any]:
        await self._run()
        return await self.evaluate("window.valorZoom.state()")

    async def post(self, text: str) -> bool:
        """Typed into Zoom's chat box, its panel opened first."""
        from playwright.async_api import Error

        box = self.page.locator(CHAT_BOX).first
        try:
            await self._run()
            if not (await box.count() and await box.is_visible()):
                await self.evaluate("(l) => window.valorZoom.click(l)", ["open the chat panel"])
                await box.wait_for(state="visible", timeout=meet.CHAT_WAIT_MS)
            await box.click()
            await box.fill(text)
            await box.press("Enter")
        except Error:
            return False
        return True

    async def stream(self, pcm: bytes, rate: int, fresh: bool) -> float:
        return float(await self.evaluate(
            "([b, r, f]) => window.valorZoom.stream(b, r, f)", [base64.b64encode(pcm).decode(), rate, fresh]
        ))  # fmt: skip

    async def stop(self) -> float:
        return float(await self.evaluate("window.valorZoom ? window.valorZoom.stop() : 0") or 0.0)

    async def leave(self) -> None:
        await self._run()
        if await self.evaluate("(l) => window.valorZoom.click(l)", ["Leave"]):
            await asyncio.sleep(1)
            await self.evaluate("(l) => window.valorZoom.click(l)", ["Leave Meeting", "Leave meeting"])
            await asyncio.sleep(1)
