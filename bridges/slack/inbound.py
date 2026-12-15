"""From one Slack `message` event, or Tom's reaction on Valor's post, to
the fields of the port's `Inbound`.

The bridge decides nothing here: text is Slack's `text` as stored, with any forward quoted, Tom is
a `<team>/<user>` id the kernel compares, and a file is named by its
sha256, never by anything the sender chose.

One function, `person`, builds a person's id, live, in gap fill, and in
send: the team is the message's `user_team`, else its `team`, else that
of the workspace it came from. Slack sends `user_team` on some copies of a
message and not others, so the fallback makes both copies one person.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bridges.slack.wire import NotConnected, Skipped, SlackWire, WireError

log = logging.getLogger("valor.slack")

# Message subtypes that are someone saying something. Edits, deletions,
# joins and bot messages are not part of the port.
SUBTYPES = {None, "file_share", "thread_broadcast", "me_message"}
# Slackbot's user id: its DM posts (reminders, notices) carry no `bot_id`.
SLACKBOT = "USLACKBOT"
THREAD = 50  # the root and the replies before this one, at most
POSTED = 10  # Valor's own posts carried with a message, at most


def person(team: str, msg: dict[str, Any]) -> str:
    """`<team>/<user>` for the message's sender; `team` is the connected
    workspace's, used when the message names none."""
    return f"{(msg.get('user_team') or msg.get('team') or team).upper()}/{msg['user']}"


# A Slack event's `channel_type` as a chat's kind: a DM, a group DM
# ("group", as other channels name a group chat), or a channel, public or
# private ("channel"), which only a workspace's `/#*` catches.
KINDS = {"im": "dm", "mpim": "group", "channel": "channel", "group": "channel"}


def is_dm(chat: str) -> bool:
    """Whether a chat id names a person (a DM), not a channel."""
    return chat.partition("/")[2][:1] in ("U", "W")


def wanted(msg: dict[str, Any], own: str) -> bool:
    """A person's message, not Valor's own and not a bot's."""
    return (
        msg.get("subtype") in SUBTYPES
        and bool(msg.get("user"))
        and msg.get("user") not in (own, SLACKBOT)
        and not is_bot(msg)
    )


def is_bot(msg: dict[str, Any]) -> bool:
    """Whether a bot wrote `msg`. A person writing through an app with
    their own token (Yudame Tools, Geekbot) gets the app's `bot_id` too,
    and a `bot_profile` naming no bot user; a bot's own post names its
    user there. A `bot_id` with no `bot_profile` shows no person: a bot's."""
    if not msg.get("bot_id"):
        return False
    profile = msg.get("bot_profile")
    return not profile or profile.get("user_id") == msg.get("user")


async def reaction(
    wire: SlackWire, event: dict[str, Any], operators: tuple[str, ...]
) -> dict[str, Any] | None:
    """The `Inbound` fields of Tom's reaction (a `reaction_added` by one
    of `operators`) on one of Valor's own posts; None for any other. It is
    a record of kind `reaction`: its id is the post's `ts` and the emoji's
    name, its text the name as Slack writes it (`:+1:`), and it replies to
    the post, a real message, which its thread is."""
    item = event.get("item") or {}
    user = event.get("user")
    if item.get("type") != "message" or event.get("item_user") != wire.user_id or not user:
        return None
    sender = person(wire.team_id, event)
    if sender not in operators:
        return None
    dm = str(item.get("channel", "")).startswith("D")
    post, name = item["ts"], event.get("reaction", "")
    return {
        "channel": "slack",
        "chat_id": sender if dm else f"{wire.team_id}/{item['channel']}",
        "chat_kind": "dm" if dm else "group",
        "message_id": f"{post}/{name}",
        "sender_id": sender,
        "sender_name": await wire.user_name(user),
        "sent_at": datetime.fromtimestamp(float(event.get("event_ts") or post), UTC).isoformat(),
        "kind": "reaction",
        "text": f":{name}:",
        "reply_to": post,
        "topic_id": post,
        "headers": {},
    }


def named(text: str, own: str) -> str:
    """`text` with Valor's own mentions, stored by Slack as `<@U..>`,
    labelled `<@U..|valor>`, so the kernel's mention rule and the session
    reading it see that the message names Valor."""
    return text.replace(f"<@{own}>", f"<@{own}|valor>") if own else text


def shared(msg: dict[str, Any]) -> list[dict[str, Any]]:
    """The messages forwarded in `msg`: Slack puts each in `attachments`
    with `is_share`, its text and files there, and leaves `text` empty."""
    return [a for a in msg.get("attachments") or [] if a.get("is_share")]


def said(msg: dict[str, Any], own: str) -> str:
    """The message's words: its `text`, then each forwarded message quoted
    under the line naming who wrote it."""
    parts = [msg.get("text") or ""]
    for a in shared(msg):
        who = a.get("author_name") or (f"<@{a['author_id']}>" if a.get("author_id") else "someone")
        quoted = "\n".join(f"> {line}" for line in (a.get("text") or a.get("fallback") or "").splitlines())
        parts.append(f"Forwarded from {who}:\n{quoted}")
    return named("\n\n".join(p for p in parts if p), own)


def files_of(msg: dict[str, Any]) -> list[dict[str, Any]]:
    """The message's files, then those of each message it forwards."""
    return [*(msg.get("files") or []), *(f for a in shared(msg) for f in a.get("files") or [])]


def chat_of(team: str, channel: str, msg: dict[str, Any], *, dm: bool) -> str:
    """The port's `chat_id`: the other person's id for a DM, else
    `<team>/<channel>`."""
    return person(team, msg) if dm else f"{team.upper()}/{channel}"


def root(msg: dict[str, Any]) -> str | None:
    """The thread root of a reply; None for a top-level message."""
    thread = msg.get("thread_ts")
    return thread if thread and thread != msg["ts"] else None


def skipped(f: dict[str, Any], reason: str) -> dict[str, Any]:
    return {
        "name": f.get("name") or f.get("title") or "file",
        "mime": f.get("mimetype") or "",
        "bytes": f.get("size"),
        "skipped": reason,
    }


async def attachment(wire: SlackWire, f: dict[str, Any], inbound_dir: Path) -> dict[str, Any]:
    """Download one file into `inbound_dir/slack/`, named by its sha256.
    A lost connection is raised, so the message is taken again; a file
    Slack will not give is listed as skipped with the reason."""
    url = f.get("url_private_download") or f.get("url_private")
    if not url or f.get("mode") in ("tombstone", "hidden_by_limit", "external"):
        return skipped(f, "no download")
    folder = Path(inbound_dir) / "slack"
    try:
        got = await wire.download(url, folder)
    except Skipped as e:
        return skipped(f, str(e))
    path = folder / got.sha256
    os.replace(got.path, path)
    return {
        "name": f.get("name") or "file",
        "mime": f.get("mimetype") or "",
        "bytes": got.size,
        "path": str(path),
    }


async def _before(wire: SlackWire, channel: str, msg: dict[str, Any]) -> list[dict[str, Any]]:
    """Every message of this reply's thread before it, oldest first."""
    before: list[dict[str, Any]] = []
    cursor = None
    while True:
        page, cursor = await wire.replies(channel, root(msg), cursor=cursor)
        before += [m for m in page if m["ts"] < msg["ts"]]
        if cursor is None or (page and page[-1]["ts"] >= msg["ts"]):
            break
    return before


def thread(wire: SlackWire, top: str, before: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The thread before this reply, oldest first: the root and the last
    replies, `THREAD` in all, Valor's own posts included and marked
    (`valor`); nothing downloaded."""
    first = [m for m in before if m["ts"] == top]
    rest = [m for m in before if m["ts"] != top][-(THREAD - len(first)) :]
    return [
        {
            "id": m["ts"],
            "text": said(m, wire.user_id),
            "valor": m.get("user") == wire.user_id,
            "attachments": [skipped(f, "earlier message") for f in files_of(m)],
        }
        for m in first + rest
    ]


def posts(wire: SlackWire, before: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Valor's own posts at the end of `before` (oldest first), after the
    last message anyone else wrote, `POSTED` at most: what the session the
    message reaches may not have sent itself (Tom, 2026-11-10)."""
    run: list[dict[str, Any]] = []
    for m in reversed(before):
        if m.get("user") != wire.user_id:
            break
        run.append(m)
    return [
        {
            "id": m["ts"],
            "sent_at": datetime.fromtimestamp(float(m["ts"]), UTC).isoformat(),
            "text": said(m, wire.user_id),
            "files": [f.get("name") or f.get("title") or "file" for f in files_of(m)],
        }
        for m in reversed(run[:POSTED])
    ]


async def build(
    wire: SlackWire,
    chat: str,
    channel: str,
    msg: dict[str, Any],
    inbound_dir: Path,
    *,
    dm: bool,
    kind: str | None = None,
) -> dict[str, Any]:
    """The `Inbound` fields for one message in `chat` (Slack channel
    `channel`), of `kind` (`KINDS`) when the bridge knows it; a chat that
    is not a DM is otherwise recorded a "group"."""
    files = []
    for f in files_of(msg):
        try:
            files.append(await attachment(wire, f, inbound_dir))
        except NotConnected:
            raise
        except Exception as e:  # noqa: BLE001 - the message is recorded either way
            log.info("file %s of %s skipped: %s", f.get("id"), msg["ts"], e)
            files.append(skipped(f, f"download failed: {type(e).__name__}"))
    top = root(msg)
    before, failed = [], None
    if top is not None:
        before = await _before(wire, channel, msg)
    else:
        try:  # context, like a file: a failed read is named, not retaken
            page, _ = await wire.history(channel, latest=msg["ts"], limit=POSTED)
            before = list(reversed(page))
        except WireError as e:
            failed = f"{type(e).__name__}: {e}"
    return {
        "channel": "slack",
        "chat_id": chat,
        "chat_kind": "dm" if dm else kind or "group",
        "message_id": msg["ts"],
        "sender_id": person(wire.team_id, msg),
        "sender_name": await wire.user_name(msg["user"]),
        "sent_at": datetime.fromtimestamp(float(msg["ts"]), UTC).isoformat(),
        "text": said(msg, wire.user_id),
        "reply_to": top,
        "thread": thread(wire, top, before) if top else [],
        "topic_id": top,
        "attachments": files,
        "headers": {},
        "posted": posts(wire, before),
        "posted_failed": failed,
    }
