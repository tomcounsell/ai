"""A stand-in for `imsg rpc`, for tests/test_imessage.py: JSON-RPC over
stdin and stdout, scripted by the JSON file named in argv[1].

The script: `messages`, the rows a `watch.subscribe` emits after its
answer (those after `since_rowid`, when one is given), then a
`watch.overflow` when `overflow` is set; `services`, each chat id's
service; `sends`, the answer to each `send` in turn (`{"guid": ...}` or
`{"error": {...}}`); `search`, what `messages.search` returns. Every
request is appended to argv[2], one JSON line each.
"""

import json
import pathlib
import sys

script = json.loads(pathlib.Path(sys.argv[1]).read_text())
log = open(sys.argv[2], "a")  # noqa: SIM115  open for the process's life
sends = iter(script.get("sends") or [])


def say(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


for line in sys.stdin:
    req = json.loads(line)
    log.write(json.dumps(req) + "\n")
    log.flush()
    method, params, n = req["method"], req.get("params") or {}, req.get("id")
    if method == "watch.subscribe":
        say({"jsonrpc": "2.0", "id": n, "result": {"subscription": 1}})
        since = params.get("since_rowid") or 0
        for m in script.get("messages") or []:
            if m["id"] > since:
                say({"jsonrpc": "2.0", "method": "message", "params": {"subscription": 1, "message": m}})
        if script.pop("overflow", None):
            say({"jsonrpc": "2.0", "method": "watch.overflow",
                 "params": {"subscription": 1, "resume_after_rowid": since, "terminal": True}})  # fmt: skip
    elif method == "chats.get":
        say({"jsonrpc": "2.0", "id": n, "result": {"service": script["services"][str(params["chat_id"])]}})
    elif method == "send":
        got = next(sends, {"guid": "G-DEFAULT"})
        say(
            {
                "jsonrpc": "2.0",
                "id": n,
                **({"error": got["error"]} if "error" in got else {"result": {"ok": True, **got}}),
            }
        )
    elif method == "messages.search":
        say({"jsonrpc": "2.0", "id": n, "result": {"messages": script.get("search") or []}})
