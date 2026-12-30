"""Valor in a real Zoom meeting (docs/bridges/zoom.md, step 3 of
docs/plans/5ccfbddc-zoom-calls.md).

Runs only when `VALOR_LIVE=1` and `VALOR_ZOOM_LIVE=1`, on a Mac set up as
for the live Meet test (tests/test_live_meet.py), with
`VALOR_ZOOM_HOST_PROFILE` a Chrome profile signed in to Valor's own Zoom
account. That account hosts a new meeting in a visible Chrome and stays
silent; the call runs as the kernel runs it, on this Mac's call profile.
`VALOR_ZOOM_URL`, when set, is a meeting
that account already hosts on another Mac (its guest link), and nothing is
hosted here. Two guest devices, each its own made-up name on a fresh
profile, speak Kokoro's voices through Zoom's page (`bridges/zoom`): eight
named questions (the delay per reply: median and p90), a typed line, a
decision, a cut-in while Valor speaks, the other guest talking over him,
both at once; then they say goodbye and the call leaves. Printed: the
delays, who each heard turn was put under (with both at once), the chat
both ways, the decision's read-back, the cuts, the summary,
how many joins Zoom took for a bot's, and why the call ended.
"""

import asyncio
import json
import os
import re
import statistics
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
# A long answer to cut into: on the call's topic, as Live declines a story (the live run, 2026-12-29).
LONG = "Valor, in five or six sentences, walk me through how the launch date affects support, pricing and marketing."
# Named questions, one reply each: enough replies for a median and a p90 of the delay.
NAMED = (
    "Valor, what are we here to talk about today?",
    "Valor, can you hear me clearly?",
    "Valor, what is still open on the launch?",
    "Valor, in one sentence, why does the launch date matter?",
    "Valor, who should own the launch checklist?",
    "Valor, is there anything you need from me today?",
    "Valor, what day of the week is the 4th?",
    "Valor, give me a one sentence recap so far.",
)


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

    async def video(self, name: str) -> list[list[bool]]:
        """Zoom's own camera fields for each person here named `name`, from
        this guest's store: `bVideoConnect` (a camera to send) and `bVideoOn`
        (sending it)."""
        return await self.page.evaluate("""(name) => {
            for (const el of document.querySelectorAll("#root, #root *")) {
                const key = Object.keys(el).find((k) => k.startsWith("__reactFiber"));
                for (let f = key && el[key]; f; f = f.return) {
                    const p = f.memoizedProps, s = (p && p.store) || (p && p.value && p.value.store);
                    if (!(s && s.getState && s.getState().attendeesList)) continue;
                    const al = s.getState().attendeesList;
                    const all = al.attendeesMap instanceof Map ? [...al.attendeesMap.values()] : al.attendeesList;
                    return all.filter((u) => u.displayName === name).map((u) => [!!u.bVideoConnect, !!u.bVideoOn]);
                }
            }
            return null; }""", name)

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
            hosting, url = (
                (None, os.environ["VALOR_ZOOM_URL"]) if os.environ.get("VALOR_ZOOM_URL") else await host(p)
            )
            number = (
                url.split("/wc/")[1].split("/")[0] if "/wc/" in url else url.split("/j/")[1].split("?")[0]
            )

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
                    # Valor's tile is his name, never Chrome's fake-camera test pattern (Tom, #valor-dev,
                    # 2026-12-30): no camera for Zoom to send, in Zoom's own fields, and the tile seen.
                    seen["video"] = await a.video("Valor Engels")
                    await a.page.page.screenshot(path=str(tmp_path / "valor-tile.png"))
                    print(f"live zoom: Valor's tile, as a guest sees it: {tmp_path / 'valor-tile.png'}")
                    await asyncio.sleep(5)
                    gaps = seen["gaps"]
                    for i, text in enumerate(NAMED):
                        gaps[f"named{i}"] = await a.ask(kokoro, text)
                    seen["typed"] = await a.typed("Valor, can you post the launch date here?")
                    gaps["decide"] = await a.ask(kokoro, DECIDE)
                    seen["barge_at"] = await a.cut_in(kokoro, LONG, "Valor, stop. Wait a moment.")  # fmt: skip
                    await asyncio.sleep(6)
                    await b.join(url)
                    await a.know("Sam Test")
                    await b.know("Logan Test")
                    await asyncio.sleep(6)
                    seen["both_at"] = time.time()
                    seen["both"] = await a.both(kokoro, "Valor, who covers support in launch week?", b,
                                                "Logan, could you send me the invoice after this?")  # fmt: skip
                    await asyncio.sleep(6)
                    seen["over_at"] = await a.cut_in(
                        kokoro, LONG, "Logan, could you send me the invoice after this?", by=b,
                    )  # fmt: skip
                    await asyncio.sleep(8)
                    await a.ask(kokoro, "Thanks, that's all for today. Goodbye!", wait=False)
                    await asyncio.sleep(8)
                    await a.page.leave()
                    await b.page.leave()
                    if hosting is not None:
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
    heard = [(r["payload"].get("name") or r["payload"].get("who"), r["payload"].get("text"), r["at"].timestamp())
             for r in rows if r["type"] == "call.heard"]  # fmt: skip
    says = [{**r["payload"]["result"], "at": r["at"].timestamp()} for r in rows
            if r["type"] == "effect.outcome" and "spoken_text" in (r["payload"]["result"] or {})]  # fmt: skip
    report = next(r["payload"]["text"] for r in asyncio.run(bridges.rows(dsn, asking_id))
                  if r["type"] == "child.reported" and r["payload"]["about_key"].endswith(":ended"))  # fmt: skip
    for step in ("barge_at", "over_at"):
        w = seen[step]
        w["cut"] = any(x["cut"] for x in says if w["over"] <= x["at"] <= w["over"] + 6)
    decided = [r["payload"]["payload"]["text"] for r in rows if r["type"] == "effect.held"
               and r["payload"]["action_type"] == "meet.send_message"
               and re.search(r"thursday", r["payload"]["payload"]["text"], re.IGNORECASE)]  # fmt: skip
    # Who the overlap was put under: what was heard in the 15 s after both spoke at once.
    overlap = [(n, t) for n, t, at in heard if seen["both_at"] <= at <= seen["both_at"] + 15]
    print(json.dumps({"gaps": seen["gaps"], "join_line": seen["join_line"], "typed": seen["typed"],
                      "both": seen["both"], "overlap_heard_as": overlap, "barge": seen["barge_at"],
                      "over": seen["over_at"], "decided": decided, "heard": [(n, t) for n, t, _ in heard],
                      "says": says, "chat": seen["chat"],
                      "valor_bot_refusals": f"{sum(joins)} of {len(joins)}",
                      "guest_bot_refusals": f"{sum(refused)} of {len(refused)}",
                      "video": seen["video"], "reason": reason, "left_after_s": seen["left_after_s"], "report": report}, indent=1))  # fmt: skip
    assert seen["join_line"], "the join line never reached the guests' chat"
    assert seen["video"] and all(v == [False, False] for v in seen["video"]), seen["video"]
    assert all(g < 30 for g in seen["gaps"].values()), seen["gaps"]
    d = sorted(g for k, g in seen["gaps"].items() if k.startswith("named") and g != float("inf"))
    print(f"live zoom: first sound after a named question, {len(d)} of {len(NAMED)} answered: median "
          f"{statistics.median(d):.2f} s, p90 {d[int(0.9 * (len(d) - 1))]:.2f} s, max {d[-1]:.2f} s")  # fmt: skip
    assert any(n == "Logan Test" for n, _, _ in heard), heard
    # The typed line answered in the chat, not aloud; the decision read back in the chat.
    assert seen["typed"]["chat"] and not seen["typed"]["frames"], seen["typed"]
    assert decided, "no read-back of the decision was posted"
    # Cut off by the person he answers; what cut him reached Live. The other guest talking over him is
    # printed, not asserted: Zoom's one mix goes under whoever Zoom shows speaking, which still shows
    # the person he answers as the other begins, so it cut him (the live run, 2026-12-29).
    assert seen["barge_at"]["cut"], seen["barge_at"]
    print(
        f"live zoom: the other guest talking over him {'cut him' if seen['over_at']['cut'] else 'did not cut him'}"
    )
    assert any(re.search(r"wait a moment", t, re.IGNORECASE) for _, t, _ in heard), heard
    # Left on the goodbye, or, the goodbye unheard, once everyone had gone (each seen live, 2026-12-29).
    assert reason in (call.LEAVES["wrapped up"], "everyone else had left"), reason
    # The call profile kept its Google sign-in through a Zoom call: after the first live run it had none
    # (2026-12-02), and Meet calls on that Mac would have had to sign in again.
    assert call.account(settings.meet_profile) == signed_in, (call.account(settings.meet_profile), signed_in)
