"""A stand-in for `bridges/whatsapp/child/wa.mjs run`, for
tests/test_whatsapp.py: JSON-RPC over stdin and stdout, scripted by the
JSON file named in argv[1].

The script: `notes`, emitted in order at start (`state` and `message`
notifications); `media`, the bytes each `media.download` writes, by message
id (absent: an error, as when the message is no longer held); `sends`, the
answer to each `send` in turn (`{"id": ...}` or `{"error": {...}}`, else the
requested `message_id`); `seen`, the ids `sent.seen` reports acked; `log`, a
line written to stderr at start, as wa.mjs writes states. Every request is
appended to argv[2], one JSON line each.
"""

import hashlib
import json
import pathlib
import sys

script = json.loads(pathlib.Path(sys.argv[1]).read_text())
log = open(sys.argv[2], "a")  # noqa: SIM115  open for the process's life
sends = iter(script.get("sends") or [])


def say(obj):
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", **obj}) + "\n")
    sys.stdout.flush()


for line in script.get("log") or []:
    sys.stderr.write(line + "\n")
for n in script.get("notes") or []:
    say({"method": n.pop("method"), "params": n})

for line in sys.stdin:
    req = json.loads(line)
    log.write(json.dumps(req) + "\n")
    log.flush()
    method, params, n = req["method"], req.get("params") or {}, req.get("id")
    if method == "media.download":
        data = (script.get("media") or {}).get(params["id"])
        if data is None:
            say({"id": n, "error": {"code": -32020, "message": "the message is no longer held"}})
            continue
        sha = hashlib.sha256(data.encode()).hexdigest()
        path = pathlib.Path(params["dir"]) / sha
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode())
        say({"id": n, "result": {"path": str(path), "sha256": sha, "bytes": len(data)}})
    elif method == "send":
        got = next(sends, None) or {"id": params["message_id"]}
        say({"id": n, **({"error": got["error"]} if "error" in got else {"result": got})})
    elif method == "sent.seen":
        say({"id": n, "result": {"seen": params["id"] in (script.get("seen") or [])}})
