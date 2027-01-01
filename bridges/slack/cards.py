"""Tom's Desk as cards in Tom's DM (docs/plans/desk-one-tap.md): one open
item at a time. Its buttons are its own words (`desk.choices`: the
recommendation, then the alternative its writer stated, else "Not yet";
Tom, 2027-01-01: "This cannot be left ambiguous for future cards"), then
Later and "Answer in words" (a modal). A tap records the button's words.

A tap is recorded (`record_desk_answer`), the card shows the answer with
an Undo button, and the next item is posted. Once the time to undo is over
(`UNDO_S`) the answer is passed on and the button goes. `tick` shows a card
when none is open and an item is, and retires one whose item was answered
elsewhere; it reads the Sheet at most every `LOOK_S`. Only the bridge
whose Mac has Tom's Slack DM as its operator chat shows cards; every
bridge passes on the answers of its own Mac's items. An item that waits at
Tom's computer has no card; one posted before it did says so (`AT_COMPUTER`).

Slack does not keep a tap made while this app's socket is down: Tom sees
its warning sign, and the card, which says it changes once he is heard,
does not. Back from such a gap the open card is posted again. After more
than `desk_answer.DOWN` Valor says so in the DM, once: from the Mac that
watches this one while it lasts, else from this one when it is back.

Slack sends a tap over the app's own authenticated socket, so there is no
request signature to verify; it counts only from one of Tom's ids."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from bridges.slack.wire import SlackWire, WireError
from core import desk as core_desk
from core import settings as core_settings

log = logging.getLogger("valor.slack")

LOOK_S = 300
CUT = 600  # the most characters of one field on a card
PASSED = "Your answer was already passed on. Write to me here to change it."
FAILED = "That did not go through. Tap again."
MISSED = "That did not go through. I will ask again in a minute."
OLD = "This card is out of date. Answer on the newest one."
AGAIN = "I may have missed a tap here, so I am asking again below."
REPLACED = "Replaced by a new card below."
# Tom, 2026-12-30: items that need his computer stop "repeatedly popping up until I'm ready".
AT_COMPUTER = "This one needs your computer, so it waits for you there, on your desk Sheet."
HINT = "This card changes once I have your answer. If it does not, tap again."
OFF = "My cards here stopped working at "  # how each notice of an outage starts
AWAY = timedelta(minutes=3)  # no beat for this long: the bridge was down, not slow
# A message link with no workspace in it (`record.link`): `p` and its ts without the dot.
BARE = re.compile(r"https://slack\.com/archives/([CDG][A-Z0-9]+)/p(\d{7,})(?:\?.*)?")
IN_THREAD = "1 file in the thread"
IMAGES = (".png", ".jpg", ".jpeg", ".gif")  # shown on the card itself as well (Slack's image block)
LAST = (("later", "Later"), ("note", "Answer in words"))  # after the card's own worded buttons
LABEL = 75  # the most characters Slack shows on a button


def _cut(text: str, limit: int = CUT) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _cut_lines(text: str, limit: int = CUT) -> str:
    """`text` with its line breaks, at most `limit` characters."""
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _button(action: str, label: str, value: dict[str, str]) -> dict[str, Any]:
    return {
        "type": "button",
        "action_id": f"desk:{action}",
        "text": {"type": "plain_text", "text": _cut(label, LABEL)},
        "value": json.dumps(value),
    }


def _choices(item: dict[str, str], value: dict[str, str]) -> list[dict[str, Any]]:
    """The answer buttons: each worded one with its own id (`pick:<n>`; Slack refuses two alike in one
    block) and the tag of its words, in a value kept short (Slack's is at most 2000 characters), then `LAST`."""
    worded = [
        _button(f"pick:{n}", words, value | {"tag": core_desk.tag(words)})
        for n, words in enumerate(core_desk.choices(item))
    ]
    return worded + [_button(a, label, value) for a, label in LAST]


def blocks(
    item: dict[str, str],
    face: str,
    said: str = "",
    *,
    undo: bool = False,
    buttons: bool = True,
    heading: str = "",
) -> list[dict[str, Any]]:
    """The card: when it opens a project's run after another project's, the
    line between them (`Between`) and a divider; its project's `heading` when it opens that
    project's run; the item, its thread (its `Link`, else `desk.thread` of its Links), its
    file (`desk.filed`: a link as "Open the file", a file once in the thread (`Filed`) or
    not on this Mac (`Missing`) said so, an image (`Shown`) on the card); then its
    buttons, or what came of it (`said`). An empty field
    is left out (Tom, 2026-12-29: "better to just leave the whole line out")."""
    parts: list[dict[str, Any]] = []
    for name, text in core_desk.shown_parts(item):  # the words an answer to it is recorded against
        lead = "" if not parts else "\n" if name == "Context" else "\n\n"
        parts.append({"type": "text", "text": lead + _field(name, text), **({"style": {"bold": True}} if name == "Question" else {})})
    file = core_desk.filed(item["Links"])
    if (url := item.get("Link") or core_desk.thread(item["Links"])).startswith("http"):
        parts += [
            {"type": "text", "text": "\n"},
            {"type": "link", "url": url, "text": "Open the thread"},
        ]
    if file.startswith("http"):
        parts += [
            {"type": "text", "text": "  ·  " if url.startswith("http") else "\n"},
            {"type": "link", "url": file, "text": "Open the file"},
        ]
    elif file and (item.get("Filed") or item.get("Missing")):
        told = IN_THREAD if item.get("Filed") else f"The file {Path(file).name} is not on this Mac yet."
        parts.append({"type": "text", "text": f"\n{told}"})
    worded = core_desk.choices(item)
    if buttons and not undo and any(len(w) > LABEL for w in worded):  # a cut button's words, whole
        parts.append({"type": "text", "text": "\n\n" + _cut("Buttons: " + " | ".join(worded))})
    if said:
        parts.append({"type": "text", "text": f"\n\n{_cut(said)}", "style": {"italic": True}})
    value = {"key": item["Key"], "seen": face}
    answering = buttons and not undo
    shown = [_button("undo", "Undo", value)] if undo else _choices(item, value) if buttons else []
    return [
        *(
            [
                {"type": "context", "elements": [{"type": "plain_text", "text": item["Between"]}]},
                {"type": "divider"},
            ]
            if item.get("Between")
            else []
        ),
        *(
            [{"type": "header", "text": {"type": "plain_text", "text": _cut(heading, 150)}}]
            if heading
            else []
        ),
        {"type": "rich_text", "elements": [{"type": "rich_text_section", "elements": parts}]},
        *(
            [{"type": "image", "slack_file": {"id": item["Filed"]}, "alt_text": Path(file).name}]
            if item.get("Shown") and item.get("Filed")
            else []
        ),
        *([{"type": "actions", "elements": shown}] if shown else []),
        *([_hint()] if answering else []),
    ]


def _field(name: str, text: str) -> str:
    """One shown field as the card shows it: the Context line by line, each field at most `CUT`."""
    if name != "Context":
        return _cut(text)
    return _cut_lines("\n".join(_cut(line) for line in text.splitlines() if line.strip()))


def cut(item: dict[str, str]) -> tuple[str, ...]:
    """The shown fields the card cut, for the tap's record to say so."""
    def whole(name: str, text: str) -> str:
        lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
        return "\n".join(lines) if name == "Context" else " ".join(text.split())

    return tuple(n for n, t in core_desk.shown_parts(item) if _field(n, t) != whole(n, t))


def _path(file: str) -> Path:
    """Where a card's file is on this Mac: `~` the home folder, a relative
    path in the shared Valor folder, an absolute one as written."""
    path = Path(file).expanduser()
    return path if path.is_absolute() else core_settings.VALOR_FOLDER / path


def _between(was: str, item: dict[str, str], items: list[dict[str, str]]) -> str:
    """The line between project `was` and `item`'s (Tom's Desk, 2026-12-31, option C): `was`
    done when none of its items is open, then the next project's open items and all of
    them, `item` counted in each."""
    keys = {i["Key"]: i["Project"] for i in items} | {item["Key"]: item["Project"]}
    now = item["Project"]
    done = "" if was in keys.values() else f"{was} done · "
    mine = sum(p == now for p in keys.values())
    return f"{done}next: {now}, {mine} waiting · {len(keys)} left in all"


def _hint() -> dict[str, Any]:
    return {"type": "context", "elements": [{"type": "plain_text", "text": HINT}]}


def modal(where: dict[str, str]) -> dict[str, Any]:
    return {
        "type": "modal",
        "callback_id": "desk:note",
        "private_metadata": json.dumps(where),
        "title": {"type": "plain_text", "text": "Answer in words"},
        "submit": {"type": "plain_text", "text": "Send"},
        "close": {"type": "plain_text", "text": "Cancel"},
        "blocks": [
            {
                "type": "input",
                "block_id": "note",
                "label": {"type": "plain_text", "text": "Your answer"},
                "element": {"type": "plain_text_input", "action_id": "note", "multiline": True},
            }
        ],
    }


class Cards:
    """The kernel port's `desk` is `core.desk_answer`; its `desk_chat` is
    Tom's DM (`<team>/<user>`) on the one Mac that shows cards, else None."""

    def __init__(self, wires: dict[str, SlackWire], kernel):
        self.wires, self.kernel = wires, kernel
        self._lock = asyncio.Lock()  # held from reading the Sheet to showing what it says
        self._looked = float("-inf")
        self._away = False  # the last beat found Slack down
        self._gap: datetime | None = None  # taps since then may be lost; None once the card was asked again

    async def beat(self) -> None:
        """Note that the cards are up, and a gap since they last were."""
        chat, now = self.kernel.desk_chat, datetime.now(UTC)
        wire = self.wires.get(chat.partition("/")[0]) if chat else None
        if wire is None:
            return
        if not await wire.connected():
            self._away = True
            return
        up = self.kernel.desk.last_up()
        if up is not None and (self._away or now - up > AWAY):
            self._gap = self._gap or up
        self._away = False
        self.kernel.desk.seen_up()

    async def tick(self) -> None:
        """Pass on what is due; look at the Sheet when it is time to."""
        desk, chat = self.kernel.desk, self.kernel.desk_chat
        async with self._lock, self.kernel.conn() as conn:
            await desk.settle(conn)
            await self._tell_outage(conn)
            wire = self.wires.get(chat.partition("/")[0]) if chat else None
            gap = self._gap
            looked = time.monotonic() - self._looked < LOOK_S
            restart = await desk.restarting(conn) if wire is not None else None
            if wire is None or (looked and gap is None and restart is None) or not await wire.connected():
                return
            self._looked = time.monotonic()
            if gap is not None and datetime.now(UTC) - gap > desk.DOWN:
                await self._notice(wire, chat, gap, " and are back now. A tap in between did not reach me.")
            items, computer = await desk.waiting(conn)
            top = items[0] if items else None
            if restart is not None:
                await self._start_over(conn, wire, items, computer)
                posted = await self._show(conn, wire, top, items, fresh=True)
                await desk.restarted(conn, restart)
            else:
                if (last := await desk.card(conn)) is not None:
                    same = next((i for i in items if i["Key"] == last["key"]), None)
                    if same is None:
                        gone = AT_COMPUTER if last["key"] in computer else "No longer waiting on you."
                        await self._mark(conn, wire, last, gone)
                    elif gap is not None:
                        await self._mark(conn, wire, last, AGAIN)
                        top = same
                posted = await self._show(conn, wire, top, items)
            if (card := await desk.card(conn)) is not None and card["ts"] != posted:
                await self._attach(conn, wire, card)  # each look, until its file is shown
            if self._gap == gap:
                self._gap = None

    async def _start_over(
        self, conn, wire: SlackWire, items: list[dict[str, str]], computer: set[str]
    ) -> None:
        """Each card whose item still waits on Tom, open or not, says it is
        replaced, with nothing answered, or that it waits at his computer
        when it now does (`computer`); an open one whose item does not wait
        any more says so. A card whose answer can still be undone stays, and
        so does one an earlier restart replaced. One Slack refuses is closed
        all the same, so the new card is still posted."""
        waiting = {i["Key"] for i in items}
        for card in await self.kernel.desk.cards(conn):
            if card.get("replaced"):
                continue
            if card["key"] in waiting:
                said = REPLACED
            elif card["key"] in computer:
                said = AT_COMPUTER
            else:
                said = "No longer waiting on you." if card["open"] else ""
            if not said:
                continue
            text = {"type": "section", "text": {"type": "plain_text", "text": said}}
            try:
                await wire.update(card["channel"], card["ts"], said, [text])
                replaced = True
            except WireError as e:
                log.warning("the card for %s was not replaced: %s", card["key"], e)
                replaced = False
            await self.kernel.desk.carded(
                conn,
                card["item"],
                card["channel"],
                card["ts"],
                False,
                card.get("heading", ""),
                replaced=replaced,
            )

    async def _tell_outage(self, conn) -> None:
        """Tell Tom that another Mac's cards are down, once."""
        found = await self.kernel.desk.outage(conn)
        if found is None:
            return
        for chat in self.kernel.operators:
            wire = self.wires.get(chat.partition("/")[0])
            if wire is not None and await wire.connected():
                await self._notice(wire, chat, found[1], ". A tap does not reach me until they are back.")
                await self.kernel.desk.told(conn, found[0])
                return

    async def _notice(self, wire: SlackWire, chat: str, since: datetime, rest: str) -> None:
        """The outage since `since`, said in Tom's DM unless this Mac or
        another already said it there."""
        channel = await wire.open_im(chat.partition("/")[2])
        said, _ = await wire.history(channel, oldest=f"{since.timestamp():.6f}")
        if any(m.get("user") == wire.user_id and m.get("text", "").startswith(OFF) for m in said):
            return
        await wire.post(channel, f"{OFF}{self.kernel.desk.clock(since)}{rest}", thread_ts=None, metadata=None)

    async def tap(self, wire: SlackWire, payload: dict[str, Any]) -> None:
        """One `interactive` envelope, already acked."""
        if f"{wire.team_id}/{(payload.get('user') or {}).get('id')}" not in self.kernel.operators:
            return
        view = payload.get("view") or {}
        if payload.get("type") == "view_submission" and view.get("callback_id") == "desk:note":
            said, where = (
                view["state"]["values"]["note"]["note"]["value"],
                json.loads(view["private_metadata"]),
            )
            if await self._known(wire, where):
                await self._answer(wire, where, "note", said, time.time())
            return
        action = (payload.get("actions") or [{}])[0]  # its id `desk:<choice>`, a worded one's `desk:pick:<n>`
        kind, _, choice = (action.get("action_id") or "").partition(":")
        if payload.get("type") != "block_actions" or kind != "desk":
            return
        at = payload["container"]
        where = json.loads(action["value"]) | {"ts": at["message_ts"], "channel": at["channel_id"]}
        if choice == "note":  # first: its trigger lasts 3 s
            await wire.open_view(payload["trigger_id"], modal(where))
        elif not await self._known(wire, where):
            return
        elif choice == "undo":
            await self._undo(wire, where)
        else:
            await self._answer(wire, where, choice, None, float(action["action_ts"]))

    async def _known(self, wire: SlackWire, where: dict[str, str]) -> bool:
        """Whether the ledger has the card tapped. If not, the card says so:
        it was posted and never recorded, or the ledger cannot be read, and
        then the item is asked again."""
        try:
            async with self.kernel.conn() as conn:
                known = await self.kernel.desk.card(conn, where["ts"]) is not None
            said = OLD
        except Exception:
            log.exception("the ledger did not take a tap on %s", where["key"])
            known, said, self._gap = False, MISSED, self._gap or datetime.now(UTC)
        if not known:
            text = {"type": "section", "text": {"type": "plain_text", "text": said}}
            await wire.update(where["channel"], where["ts"], said, [text])
        return known

    async def _answer(
        self, wire: SlackWire, where: dict[str, str], choice: str, note: str | None, tapped: float
    ) -> None:
        desk = self.kernel.desk
        choice, _, n = choice.partition(":")
        pick = (int(n), where.get("tag", "")) if choice == "pick" and n.isdigit() else None
        async with self._lock, self.kernel.conn() as conn:
            card = await desk.card(conn, where["ts"])
            try:
                item = (card or {}).get("item") or {}
                got = await desk.record_desk_answer(
                    conn, where["key"], choice, note, source="slack", seen=where["seen"],
                    cut=cut(item) if item else (), cut_at=CUT, pick=pick,
                )  # fmt: skip
            except desk.Changed as e:
                await self._mark(conn, wire, card | {"item": card["item"] | e.item}, "")  # its Link, file kept
                return
            except desk.Gone:
                await self._mark(conn, wire, card, "No longer waiting on you.")
                items = await desk.open_items(conn)
                await self._show(conn, wire, next(iter(items), None), items)
                return
            except desk.Passed:
                await self._mark(conn, wire, card, PASSED)
                return
            except Exception:
                log.exception("the answer to %s was not recorded", where["key"])
                await self._mark(conn, wire, card, FAILED, still=True)
                return
            log.info("answer to %s recorded %.2f s after the tap", where["key"], time.time() - tapped)
            said = f"You answered: {got.words}"
            await self._mark(conn, wire, card, said, undo=True)
            await self._show(conn, wire, got.next, list(got.items))
        await asyncio.sleep(desk.UNDO_S)
        async with self._lock, self.kernel.conn() as conn:
            await desk.settle(conn)
            card, a = await desk.card(conn, where["ts"]), await desk.standing(conn, where["key"])
            # Taken back, or answered again since and not yet passed on: that tap's own wait marks it.
            if not card["open"] and a is not None and (a["passed"] or a["choice"] == "later"):
                await self._mark(conn, wire, card, f"You answered: {desk.gave(a)}")

    async def _undo(self, wire: SlackWire, where: dict[str, str]) -> None:
        """The answer taken back: its card open again, in place of the one
        shown after it."""
        desk = self.kernel.desk
        async with self._lock, self.kernel.conn() as conn:
            card = await desk.card(conn, where["ts"])
            if not await desk.undo(conn, where["key"], source="slack"):
                await self._mark(conn, wire, card, PASSED)
                return
            last = await desk.card(conn)
            if last is not None and last["ts"] != card["ts"]:
                await self._mark(conn, wire, last, "I will ask this again after the one above.")
            await self._mark(conn, wire, card, "")

    async def _mark(
        self,
        conn,
        wire: SlackWire,
        card: dict[str, Any],
        said: str,
        *,
        undo: bool = False,
        still: bool = False,
    ) -> bool:
        """The card as it stands now, on the ledger and in place in Slack:
        with `said` it is closed, unless `still` open. Whether Slack took it."""
        opened = still or not said
        await self.kernel.desk.carded(conn, card["item"], card["channel"], card["ts"], opened, card.get("heading", ""))
        return await self._draw(wire, card, said, undo=undo, opened=opened)

    async def _draw(self, wire: SlackWire, card: dict[str, Any], said: str, *, undo: bool, opened: bool) -> bool:
        """The card redrawn in place in Slack; whether Slack took it."""
        item = card["item"]
        shown = blocks(item, self.kernel.desk.face(item), said, undo=undo, buttons=opened,
                       heading=card.get("heading", ""))  # fmt: skip
        try:
            await wire.update(card["channel"], card["ts"], _cut(item["Question"]), shown)
        except WireError as e:
            log.warning("the card for %s was not updated: %s", item["Key"], e)
            return False
        return True

    async def _show(
        self, conn, wire: SlackWire, item: dict[str, str] | None, items: list[dict[str, str]], *, fresh: bool = False
    ) -> str | None:
        """A card for `item`, unless one is open; `fresh`, the first of a new
        run; `items` the open ones, counted on the line between projects. Its ts."""
        desk = self.kernel.desk
        if item is None or await desk.card(conn) is not None:
            return None
        # The project named once, on the first card of its run (Tom, 2026-12-29), and after another
        # project's, the line between them (Tom's Desk, 2026-12-31: "option C with a line between projects").
        last = None if fresh else await desk.posted(conn)
        heading = item["Project"] if last is None or last["item"]["Project"] != item["Project"] else ""
        if heading and last is not None:
            item |= {"Between": _between(last["item"]["Project"], item, items)}
        thread = core_desk.thread(item["Links"])
        link = await self._link(thread)
        if link != thread:
            item = item | {"Link": link}  # kept with the card, so a redraw shows it too
        channel = await wire.open_im(self.kernel.desk_chat.partition("/")[2])
        ts = await wire.post_blocks(
            channel, _cut(item["Question"]), blocks(item, desk.face(item), heading=heading)
        )
        card = {"item": item, "channel": channel, "ts": ts, "heading": heading}
        await desk.carded(conn, item, channel, ts, True, heading)
        await self._attach(conn, wire, card)
        return ts

    async def _attach(self, conn, wire: SlackWire, card: dict[str, Any]) -> None:
        """The open card's file (Tom's Desk, 2026-12-31: "try all", the options page's a, b
        and c), from its `File:` line: a link is on the card already; a file is uploaded
        into the card's thread once it is on this Mac, said so on the card, and an image
        put on the card too once Slack takes it. Called again on each look until done."""
        item = card["item"]
        file = core_desk.filed(item["Links"])
        image = file.lower().endswith(IMAGES)
        if not file or file.startswith("http") or (item.get("Filed") and (item.get("Shown") or not image)):
            return
        if not item.get("Filed"):
            path = _path(file)
            if not path.is_file():
                if not item.get("Missing"):
                    await self._mark(conn, wire, card | {"item": item | {"Missing": "yes"}}, "")
                return
            try:
                got = await wire.upload(card["channel"], path.name, path.read_bytes(), thread_ts=card["ts"])
            except (WireError, OSError) as e:
                log.warning("the file of the card for %s was not uploaded: %s", item["Key"], e)
                return
            item = {k: v for k, v in item.items() if k != "Missing"} | {"Filed": got}
            if not image:
                await self._mark(conn, wire, card | {"item": item}, "")
                return
            await self.kernel.desk.carded(conn, item, card["channel"], card["ts"], True, card.get("heading", ""))
        shown = item | {"Shown": "yes"}  # Slack may refuse it while it still processes the file
        if await self._draw(wire, card | {"item": shown}, "", undo=False, opened=True):
            await self.kernel.desk.carded(conn, shown, card["channel"], card["ts"], True, card.get("heading", ""))
        elif "Filed" not in card["item"]:
            await self._draw(wire, card | {"item": item}, "", undo=False, opened=True)

    async def _link(self, url: str) -> str:
        """The workspace's own link to the message `url` names, which the
        Slack app opens in place where the bare `slack.com` one opens a
        browser (Tom, 2026-12-29), from whichever workspace knows it; `url`
        as it is when it names no message or none does (another person's DM)."""
        found = BARE.fullmatch(url)
        if found is None:
            return url
        room, digits = found.groups()
        for wire in self.wires.values():
            try:
                return await wire.message_link(room, f"{digits[:-6]}.{digits[-6:]}") or url
            except WireError:
                continue
        return url
