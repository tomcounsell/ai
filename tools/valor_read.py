#!/usr/bin/env python3
"""valor-telegram read [CHAT] [--search TEXT] [--limit N] [--before ID] [--json]
valor-telegram chats [--search TITLE] [--limit N] [--json]
valor-telegram members [CHAT] [--search NAME] [--limit N] [--json]
valor-slack read [CHAT] [--search TEXT] [--limit N] [--before TS] [--json]

Reads a chat's history, or searches it, through the channel's running
bridge (`core.bridge.reads` on 127.0.0.1), which reads with Valor's own
account. The name it is run by picks the channel. CHAT is the chat id as
the ledger has it (`-1009503296801`, `T0ABC/C0DEF`, `T0ABC/U0GHI`), with or
without a `<channel>:` prefix; with none, `$VALOR_CHAT`, the turn's own
chat. Prints oldest first, one message per line. On Telegram, `chats`
lists every chat Valor's account is in (id, kind, last active, title) and
`members` a chat's members (id, name, username), to find a chat's id:
metadata only, any chat, listed in a project or not. Standard library
only, and Python 3.9 (macOS's own `python3`), so it runs in any workspace.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

PORTS = {"telegram": ("VALOR_TELEGRAM_READ_PORT", "8712"), "slack": ("VALOR_SLACK_READ_PORT", "8713")}


def utc(when) -> str:
    try:
        return datetime.fromisoformat(str(when)).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")  # noqa: UP017  3.9 has no UTC
    except ValueError:
        return "an unknown time"


def line(m: dict) -> str:
    """One message, in the shape a chat session's prompt shows one."""
    who = m.get("sender_name") or m.get("sender_id") or "someone"
    if m.get("out"):
        who = f"{who} (you)"
    ids = f"message {m['id']}" + (f", replying to {m['reply_to']}" if m.get("reply_to") else "")
    said = (m.get("text") or "").strip() or "(no text)"
    media = m.get("media")
    files = f" [{media['kind']}: {media['name']}]" if media else ""
    return f"[{utc(m.get('sent_at'))}] {who} ({ids}): {said}{files}"


def chat_line(c: dict) -> str:
    active = utc(c["last_active"]) if c.get("last_active") else "never"
    return f"{c['id']}  {c['kind']}  {active}  {c.get('title') or '(no title)'}"


def member_line(m: dict) -> str:
    handle = f" (@{m['username']})" if m.get("username") else ""
    return f"{m['id']}  {m.get('name') or '(no name)'}{handle}" + (" [bot]" if m.get("bot") else "")


def main(argv: list[str] | None = None, prog: str | None = None) -> int:
    prog = os.path.basename(prog or sys.argv[0])
    channel = prog.removeprefix("valor-")
    if channel not in PORTS:
        print(f"{prog}: run as valor-telegram or valor-slack", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(prog=prog, description=f"Read or search a {channel} chat's history.")
    sub = parser.add_subparsers(dest="verb", required=True)
    read = sub.add_parser("read", help="the chat's latest messages, or those matching --search")
    read.add_argument("chat", nargs="?", help="the chat id; default $VALOR_CHAT")
    read.add_argument("--search", "-s", help="text to search for")
    read.add_argument("--limit", "-n", type=int, default=50, help="how many (at most 100)")
    read.add_argument("--before", help="only messages older than this message id")
    read.add_argument("--json", action="store_true", help="print the bridge's JSON")
    if channel == "telegram":
        chats = sub.add_parser("chats", help="every chat Valor is in: id, kind, last active, title")
        chats.add_argument("--search", "-s", help="only titles containing this")
        members = sub.add_parser("members", help="a chat's members: id, name, username")
        members.add_argument("chat", nargs="?", help="the chat id; default $VALOR_CHAT")
        members.add_argument("--search", "-s", help="only members Telegram matches to this")
        for p in (chats, members):
            p.add_argument("--limit", "-n", type=int, default=100, help="how many (at most 1000)")
            p.add_argument("--json", action="store_true", help="print the bridge's JSON")
    args = parser.parse_args(argv)

    query = {"limit": args.limit, "q": args.search}
    if args.verb != "chats":
        chat = args.chat
        if chat is None:
            mine = os.environ.get("VALOR_CHAT", "")
            if not mine.startswith(f"{channel}:"):
                print(f"{prog}: name the chat; this turn's own chat is {mine or 'not set'}", file=sys.stderr)
                return 2
            chat = mine
        query["chat"] = chat.removeprefix(f"{channel}:")
    if args.verb == "read":
        query["before"] = args.before
    path, key, show = {
        "read": ("history", "messages", line),
        "chats": ("chats", "chats", chat_line),
        "members": ("members", "members", member_line),
    }[args.verb]
    env, default = PORTS[channel]
    port = os.environ.get(env, default)
    url = f"http://127.0.0.1:{port}/{path}?" + urllib.parse.urlencode(
        {k: v for k, v in query.items() if v is not None}
    )
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            out = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            said = json.loads(e.read()).get("error")
        except ValueError:
            said = None
        print(f"{prog}: {said or e}", file=sys.stderr)
        return 1
    except OSError:  # URLError is one
        print(f"{prog}: the {channel} bridge is not answering on 127.0.0.1:{port}", file=sys.stderr)
        return 1
    found = out[key]
    if args.json:
        print(json.dumps(found, indent=2, ensure_ascii=False))
    elif not found:
        print(f"no {key} found")
    else:
        # Messages come newest first and print oldest first; chats print as listed.
        for item in reversed(found) if args.verb == "read" else found:
            print(show(item))
    return 0


if __name__ == "__main__":
    sys.exit(main())
