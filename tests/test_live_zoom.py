"""Valor in a real Zoom meeting (docs/bridges/zoom.md, step 3 of
docs/plans/5ccfbddc-zoom-calls.md).

Runs only when `VALOR_LIVE=1` and `VALOR_ZOOM_LIVE=1`, on a Mac set up as
for the live Meet test (tests/test_live_meet.py), with
`VALOR_ZOOM_HOST_PROFILE` a Chrome profile signed in to Valor's own Zoom
account. That account hosts a new meeting in a visible Chrome and stays
silent; the call runs as the kernel runs it, on this Mac's call profile.
Two guest devices, each its own made-up name on a fresh profile, speak
Kokoro's voices through Zoom's page (`bridges/zoom`): a named question, a
typed line, a decision, a cut-in while Valor speaks, both at once; then
they leave, the host closes, and the call leaves on its own. Printed: the
delay per reply, who each heard turn was put under (with both at once),
the chat both ways, the decisions, the cut, the summary, how many joins
Zoom took for a bot's, and why the call ended.
"""

import asyncio
import json
import os
import time
from pathlib import Path

import pytest

from bridges import zoom
from core import call
from core.settings import settings
from tests import bridges
from tests.test_live_meet import Device, asked_call, live

pytestmark = [
    pytest.mark.spend(usd=0.50),
    pytest.mark.skipif(
        os.environ.get("VALOR_LIVE") != "1" or os.environ.get("VALOR_ZOOM_LIVE") != "1",
        reason="a live Zoom meeting: VALOR_LIVE=1 and VALOR_ZOOM_LIVE=1",
    ),
]
DECIDE = "Valor, on the launch date: we go Thursday the 4th, not Monday. That's decided."


class Guest(Device):
    """A guest device in the Zoom meeting under `name`: Valor's voice is
    any sound here not put under another guest."""

    class Page(zoom.Page):
        """A guest's page, its joins counted apart from Valor's."""

    def __init__(self, home: Path, seen: dict, name: str, refused: list):
        super().__init__(home, seen)
        self.name, self.refused = name, refused

    async def join(self, url: str) -> None:
        from bridges.meet import Socket

        def hear(who, samples, rate):
            if who not in self.others and float(abs(samples).mean()) > 0.003:
                self.voice.append(time.time())

        self.socket = Socket(hear, lambda who, text: self.seen["chat"].append(text), lambda u: None)
        await self.socket.start()
        self.page = Guest.Page(str(self.home), name=self.name)
        tries = self.page._join

        async def counted(timeout_s):
            ok = await tries(timeout_s)
            self.refused.append(not ok)
            return ok

        self.page._join = counted
        await self.page.open(url, self.socket.port)
        await self.page.join()
        for _ in range(60):
            if (await self.page.state())["status"] == "in" and await self.page.audio():
                break
            await asyncio.sleep(1)
        await self.page.ready()
        self.joined_at = time.time()

    async def know(self, *names: str) -> None:
        """The other guests by their names, so their sound is not Valor's."""
        people = (await self.page.state())["people"]
        self.others = {p["id"] for p in people if p["name"] in names}


async def host(p) -> tuple[object, str]:
    """A new meeting of Valor's Zoom account, started in a visible Chrome: its context and guest link."""
    ctx = await p.chromium.launch_persistent_context(
        os.environ["VALOR_ZOOM_HOST_PROFILE"], channel="chrome", headless=False,
        ignore_default_args=["--enable-automation"], args=list(zoom.Page.ARGS),
        permissions=["microphone", "camera"],
    )  # fmt: skip
    page = ctx.pages[0]
    await page.goto("https://zoom.us/start/webmeeting", wait_until="commit")
    await page.get_by_text("Join from browser").click(timeout=30_000)
    for _ in range(60):
        for f in page.frames:  # the last run's meeting, its host closed without ending it
            other = f.get_by_text("End other meeting")
            if await other.count():
                await other.first.click()
        frame = next((f for f in page.frames if "/wc/" in f.url and "pwd=" in f.url), None)
        if frame:
            number = frame.url.split("/wc/")[1].split("/")[0]
            pwd = frame.url.split("pwd=")[1].split("&")[0]
            return ctx, f"https://app.zoom.us/wc/{number}/join?pwd={pwd}"
        await asyncio.sleep(1)
    raise AssertionError("Valor's Zoom account started no meeting")


def test_valor_in_a_real_zoom_meeting(dsn, tmp_path, monkeypatch):
    from playwright.async_api import async_playwright

    kernel, kokoro, seen = live(tmp_path, monkeypatch, "- Launch date: open; recommend Monday the 1st.")
    signed_in = call.account(settings.meet_profile)
    monkeypatch.setattr(call, "EMPTY_S", 30)
    refused: list[bool] = []
    joins = []
    tries = zoom.Page._join

    async def valors(self, timeout_s):
        ok = await tries(self, timeout_s)
        if not isinstance(self, Guest.Page):
            joins.append(not ok)
        return ok

    monkeypatch.setattr(zoom.Page, "_join", valors)

    async def go():
        async with async_playwright() as p:
            hosting, url = await host(p)
            number = url.split("/wc/")[1].split("/")[0]

            async def space():
                return url, number

            async with asked_call(tmp_path, dsn, space=space) as (_, session, asking, _join):
                a = Guest(tmp_path / "a", seen, "Logan Test", refused)
                b = Guest(tmp_path / "b", seen, "Sam Test", refused)
                calling = None
                try:
                    await a.join(url)
                    calling = asyncio.create_task(kernel._call(session))
                    for _ in range(120):
                        if call.JOIN_LINE in seen["chat"]:
                            break
                        await asyncio.sleep(1)
                    seen["join_line"] = call.JOIN_LINE in seen["chat"]
                    await asyncio.sleep(5)
                    gaps = seen["gaps"]
                    gaps["named"] = await a.ask(kokoro, "Valor, what are we here to talk about today?")
                    seen["typed"] = await a.typed("Valor, can you post the launch date here?")
                    gaps["decide"] = await a.ask(kokoro, DECIDE)
                    seen["barge"] = await a.cut_in(kokoro, "Valor, tell me a story of five or six sentences about "
                                                   "a launch party.", "Valor, stop. Wait a moment.")  # fmt: skip
                    await asyncio.sleep(6)
                    await b.join(url)
                    await a.know("Sam Test")
                    await b.know("Logan Test")
                    await asyncio.sleep(6)
                    seen["both"] = await a.both(kokoro, "Valor, who covers support in launch week?", b,
                                                "Logan, could you send me the invoice after this?")  # fmt: skip
                    await asyncio.sleep(6)
                    await a.ask(kokoro, "Thanks, that's all for today. Goodbye!", wait=False)
                    await asyncio.sleep(8)
                    await a.page.leave()
                    await b.page.leave()
                    await hosting.close()
                    seen["left_at"] = time.time()
                    reason = await asyncio.wait_for(calling, 400)
                    seen["left_after_s"] = round(time.time() - seen["left_at"], 1)
                    calling = None
                finally:
                    if calling is not None:
                        calling.cancel()
                    await a.close()
                    await b.close()
                return session, asking.id, reason

    session, asking_id, reason = asyncio.run(go())
    rows = asyncio.run(bridges.rows(dsn, session))
    heard = [(r["payload"].get("name") or r["payload"].get("who"), r["payload"].get("text"))
             for r in rows if r["type"] == "call.heard"]  # fmt: skip
    says = [r["payload"]["result"] for r in rows
            if r["type"] == "effect.outcome" and "spoken_text" in (r["payload"]["result"] or {})]  # fmt: skip
    report = next(r["payload"]["text"] for r in asyncio.run(bridges.rows(dsn, asking_id))
                  if r["type"] == "child.reported" and r["payload"]["about_key"].endswith(":ended"))  # fmt: skip
    print(json.dumps({"gaps": seen["gaps"], "join_line": seen["join_line"], "typed": seen["typed"],
                      "both": seen["both"], "heard": heard, "says": says, "chat": seen["chat"],
                      "valor_bot_refusals": f"{sum(joins)} of {len(joins)}",
                      "guest_bot_refusals": f"{sum(refused)} of {len(refused)}",
                      "reason": reason, "left_after_s": seen["left_after_s"], "report": report}, indent=1))  # fmt: skip
    assert seen["join_line"], "the join line never reached the guests' chat"
    assert all(g < 30 for g in seen["gaps"].values()), seen["gaps"]
    assert any(n == "Logan Test" for n, _ in heard), heard
    assert any(x.get("cut") for x in says), says
    assert reason == "everyone else had left", reason
    # The call profile kept its Google sign-in through a Zoom call: after the first live run it had none
    # (2026-12-02), and Meet calls on that Mac would have had to sign in again.
    assert call.account(settings.meet_profile) == signed_in, (call.account(settings.meet_profile), signed_in)
