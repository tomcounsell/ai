"""Tom's Desk as cards in Tom's DM (docs/plans/desk-one-tap.md): one open
item at a time, with Approve, No, Later and "Answer in words" (a modal).

A tap is recorded (`record_desk_answer`), the card shows the answer with
an Undo button, and the next item is posted. Once the time to undo is over
(`UNDO_S`) the answer is passed on and the button goes. `tick` shows a card
when none is open and an item is, and retires one whose item was answered
elsewhere; it reads the Sheet at most every `LOOK_S`. Only the bridge
whose Mac has Tom's Slack DM as its operator chat shows cards; every
bridge passes on the answers of its own Mac's items.

Slack sends a tap over the app's own authenticated socket, so there is no
request signature to verify; it counts only from one of Tom's ids."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from bridges.slack.wire import SlackWire, WireError

log = logging.getLogger("valor.slack")

LOOK_S = 300
CUT = 600  # the most characters of one field on a card
PASSED = "Your answer was already passed on. Write to me here to change it."
FAILED = "That did not go through. Tap again."
BUTTONS = (("approve", "Approve"), ("no", "No"), ("later", "Later"), ("note", "Answer in words"))


def _cut(text: str, limit: int = CUT) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _button(action: str, label: str, value: dict[str, str]) -> dict[str, Any]:
    return {
        "type": "button",
        "action_id": f"desk:{action}",
        "text": {"type": "plain_text", "text": label},
        "value": json.dumps(value),
    }


def blocks(
    item: dict[str, str], face: str, said: str = "", *, undo: bool = False, buttons: bool = True
) -> list[dict[str, Any]]:
    """The card: the item, then its buttons, or what came of it (`said`)."""
    parts: list[dict[str, Any]] = [
        {"type": "text", "text": _cut(item["Needed"]), "style": {"bold": True}},
    ]
    context = next((line for line in item["Context"].splitlines() if line.strip()), "")
    if context:
        parts.append({"type": "text", "text": f"\n{_cut(context, 300)}"})
    parts.append({"type": "text", "text": f"\n\nValor recommends: {_cut(item['Recommendation'])}"})
    if item["Answer here"].startswith("http"):
        parts += [
            {"type": "text", "text": "\n"},
            {"type": "link", "url": item["Answer here"], "text": "Open the thread"},
        ]
    if said:
        parts.append({"type": "text", "text": f"\n\n{_cut(said)}", "style": {"italic": True}})
    value = {"key": item["Key"], "seen": face}
    choices = (("undo", "Undo"),) if undo else BUTTONS if buttons else ()
    return [
        {"type": "rich_text", "elements": [{"type": "rich_text_section", "elements": parts}]},
        *(
            [{"type": "actions", "elements": [_button(a, label, value) for a, label in choices]}]
            if choices
            else []
        ),
    ]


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

    async def tick(self) -> None:
        """Pass on what is due; look at the Sheet when it is time to."""
        desk, chat = self.kernel.desk, self.kernel.desk_chat
        async with self._lock, self.kernel.conn() as conn:
            await desk.settle(conn)
            wire = self.wires.get(chat.partition("/")[0]) if chat else None
            if wire is None or time.monotonic() - self._looked < LOOK_S or not await wire.connected():
                return
            self._looked = time.monotonic()
            items = await desk.open_items(conn)
            last = await desk.card(conn)
            if last is not None and last["key"] not in {i["Key"] for i in items}:
                await self._mark(conn, wire, last, "No longer waiting on you.")
            await self._show(conn, wire, items[0] if items else None)

    async def tap(self, wire: SlackWire, payload: dict[str, Any]) -> None:
        """One `interactive` envelope, already acked."""
        if f"{wire.team_id}/{(payload.get('user') or {}).get('id')}" not in self.kernel.operators:
            return
        view = payload.get("view") or {}
        if payload.get("type") == "view_submission" and view.get("callback_id") == "desk:note":
            said = view["state"]["values"]["note"]["note"]["value"]
            await self._answer(wire, json.loads(view["private_metadata"]), "note", said, time.time())
            return
        action = (payload.get("actions") or [{}])[0]
        kind, _, choice = (action.get("action_id") or "").partition(":")
        if payload.get("type") != "block_actions" or kind != "desk":
            return
        where = json.loads(action["value"]) | {"ts": payload["container"]["message_ts"]}
        if choice == "note":
            await wire.open_view(payload["trigger_id"], modal(where))
        elif choice == "undo":
            await self._undo(wire, where)
        else:
            await self._answer(wire, where, choice, None, float(action["action_ts"]))

    async def _answer(
        self, wire: SlackWire, where: dict[str, str], choice: str, note: str | None, tapped: float
    ) -> None:
        desk = self.kernel.desk
        async with self._lock, self.kernel.conn() as conn:
            card = await desk.card(conn, where["ts"])
            if card is None:
                return
            try:
                got = await desk.record_desk_answer(
                    conn, where["key"], choice, note, source="slack", seen=where["seen"]
                )
            except desk.Changed as e:
                await self._mark(conn, wire, card | {"item": e.item}, "")
                return
            except desk.Gone:
                await self._mark(conn, wire, card, "No longer waiting on you.")
                await self._show(conn, wire, next(iter(await desk.open_items(conn)), None))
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
            await self._show(conn, wire, got.next)
        await asyncio.sleep(desk.UNDO_S)
        async with self._lock, self.kernel.conn() as conn:
            await desk.settle(conn)
            card = await desk.card(conn, where["ts"])
            if not card["open"]:  # open again: he took it back
                await self._mark(conn, wire, card, said)

    async def _undo(self, wire: SlackWire, where: dict[str, str]) -> None:
        """The answer taken back: its card open again, in place of the one
        shown after it."""
        desk = self.kernel.desk
        async with self._lock, self.kernel.conn() as conn:
            card = await desk.card(conn, where["ts"])
            if card is None:
                return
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
    ) -> None:
        """The card as it stands now, on the ledger and in place in Slack:
        with `said` it is closed, unless `still` open."""
        item = card["item"]
        opened = still or not said
        await self.kernel.desk.carded(conn, item, card["channel"], card["ts"], opened)
        shown = blocks(item, self.kernel.desk.face(item), said, undo=undo, buttons=opened)
        try:
            await wire.update(card["channel"], card["ts"], _cut(item["Needed"]), shown)
        except WireError as e:
            log.warning("the card for %s was not updated: %s", item["Key"], e)

    async def _show(self, conn, wire: SlackWire, item: dict[str, str] | None) -> None:
        """A card for `item`, unless one is open."""
        desk = self.kernel.desk
        if item is None or await desk.card(conn) is not None:
            return
        channel = await wire.open_im(self.kernel.desk_chat.partition("/")[2])
        ts = await wire.post_blocks(channel, _cut(item["Needed"]), blocks(item, desk.face(item)))
        await desk.carded(conn, item, channel, ts, True)
