"""Stop and PreToolUse (the Slack MCP post): the send check of a chat
session's messages before they go (guard `send.check`, core/send_check.py).

At Stop it reads the turn's send effects in `.valor/effects/`; before
`mcp__slack__post` or `mcp__slack__send_attachment`, the post. With no
message it makes no call. It asks the kernel at `$VALOR_RECORD_URL/sendcheck`;
feedback is a block (Stop) or a deny (PreToolUse) whose reason is the
kernel's lines, and the turn goes on. Any error, or no answer in `TIMEOUT_S`,
prints nothing: the message goes. The kernel sets `VALOR_SEND_CHECK` only
in a chat session's turn; each send carries its payload's field."""

import json
import os
import sys
import urllib.request

SENDS = ("slack.send_message", "telegram.send_message", "imessage.send_message", "whatsapp.send_message",
         "local.send_message", "email.send")  # fmt: skip
FIELDS = ("claims_done_only_on_what_was_tried_since_the_last_change",)
ACTS = ("task.start", "task.steer", "task.answer")
POSTS = {"mcp__slack__post": "text", "mcp__slack__send_attachment": "message"}
TIMEOUT_S = 12


def read(path: str):
    """An effect file's JSON, or None. (Two clauses: this runs on the system
    Python, older than the tuple-free `except` the formatter writes.)"""
    try:
        with open(path) as f:
            return json.load(f)
    except OSError:
        return None
    except ValueError:
        return None


def files(cwd: str):
    """The turn's effect files: (name, effect)."""
    folder = os.path.join(cwd, ".valor", "effects")
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [(n, read(os.path.join(folder, n))) for n in names if n.endswith(".json")]


def acts(cwd: str) -> list[str]:
    """The task actions the turn's effect files request (performed when it
    ends): each can carry a promise the turn makes."""
    return [e["action_type"] for _, e in files(cwd) if isinstance(e, dict) and e.get("action_type") in ACTS]


def effects(cwd: str) -> list[dict]:
    """The sends among the turn's effect files, with what the reader reads."""
    out = []
    for name, e in files(cwd):
        if (
            not isinstance(e, dict)
            or e.get("action_type") not in SENDS
            or not isinstance(e.get("payload"), dict)
        ):
            continue
        p = e["payload"]
        if e["action_type"] == "email.send":
            text = "\n\n".join(v for v in (p.get("subject"), p.get("body")) if isinstance(v, str) and v)
        else:
            text = p.get("text") if isinstance(p.get("text"), str) else ""
        if text.strip():
            m = {"name": name, "action_type": e["action_type"], "text": text}
            # The payload's field as the turn set it (core/bridge.py FIELDS); a missing one is None.
            m["fields"] = {f: p.get(f) for f in FIELDS}
            out.append(m)
    return out


def messages(event: dict) -> tuple[str, list[dict]]:
    if event.get("hook_event_name") == "PreToolUse":
        field = POSTS.get(event.get("tool_name"))
        text = (event.get("tool_input") or {}).get(field) if field else None
        if not isinstance(text, str) or not text.strip():
            return "post", []
        return "post", [{"name": "the Slack post", "action_type": "slack.post", "text": text}]
    return "stop", effects(event.get("cwd") or os.getcwd())


def ask(url: str, body: dict):
    req = urllib.request.Request(
        url + "/sendcheck", json.dumps(body).encode(), {"content-type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        got = json.load(r)
    return got.get("feedback") if isinstance(got, dict) and isinstance(got.get("feedback"), str) else None


def main() -> None:
    url = os.environ.get("VALOR_RECORD_URL", "")
    # Only the kernel's "1" in a chat turn: a VALOR_SEND_CHECK=off passed through is not it.
    if os.environ.get("VALOR_SEND_CHECK") != "1" or not url:
        return
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    if not isinstance(event, dict):
        return
    kind, found = messages(event)
    if not found:
        return
    # The kernel unreachable, slow or failing (an OSError: URLError, HTTPError, a
    # timeout), or its answer unreadable: the message goes.
    try:
        said = ask(url, {"kind": kind, "messages": found, "transcript_path": event.get("transcript_path"),
                         "acts": acts(event.get("cwd") or os.getcwd())})  # fmt: skip
    except OSError:
        return
    except ValueError:
        return
    if not said:
        return
    if kind == "post":
        out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                      "permissionDecisionReason": said}}  # fmt: skip
    else:
        out = {"decision": "block", "reason": said}
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    sys.stdout.flush()


if __name__ == "__main__":
    main()
