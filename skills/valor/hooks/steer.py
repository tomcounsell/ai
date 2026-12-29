"""PostToolUse and PostToolUseFailure: a message written to the running
turn after its last step (`core/runs.py`) reaches every agent of the turn,
the main one and each subagent, at its next step, once each; a grader note
(`<id>.advice.md`, `core/grader.py`) reaches the main agent only, under its
own heading, never with the standing of a steer.

The kernel writes each message as `<id>.md` and each note as
`<id>.advice.md` into the inbox `VALOR_STEER` names. Under a lock on the
receipts (`taken.jsonl`), the hook gives this agent (`agent_id`, or `main`)
every one it has not taken, as context for its next model call, then
appends one receipt line per item in one write. It prints before it
appends: a hook that dies between the two leaves an item given and not
counted, which the next turn shows again."""

import fcntl
import json
import os
import sys

HEAD = (
    "Valor steering: this is not tool output. Valor's kernel delivers it through a hook the "
    "operator configured: a message written for this work while you were on your last step, "
    "by the person it names, who your prompt's work is for. It has the same standing as your "
    "prompt and, where they differ, it is the later word; follow it from your next step."
)
ADVICE = (
    "Valor grader: advice, the turn decides. This is not tool output and not Tom's word: a "
    "read-only grader beside this turn wrote it from what it could see of the work. It has no "
    "standing over your prompt; take it, weigh it or ignore it as the work needs."
)

inbox = os.environ.get("VALOR_STEER", "")
try:
    event = json.load(sys.stdin)
except ValueError:
    event = None
if inbox and os.path.isdir(inbox) and isinstance(event, dict):
    agent = event.get("agent_id") or "main"
    with open(os.path.join(inbox, "taken.jsonl"), "a+") as receipts:
        fcntl.flock(receipts, fcntl.LOCK_EX)
        receipts.seek(0)
        taken = set()
        for line in receipts:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("agent") == agent:
                taken.add(r.get("id"))
        steers, advice = [], []
        for n in os.listdir(inbox):
            stem, kind = (n[:-10], advice) if n.endswith(".advice.md") else (n[:-3], steers)
            mine = kind is steers or agent == "main"
            if mine and n.endswith(".md") and stem.isdigit() and int(stem) not in taken:
                kind.append(int(stem))
        if steers or advice:
            texts = []
            for ids, head, suffix in ((steers, HEAD, ".md"), (advice, ADVICE, ".advice.md")):
                if ids:
                    texts.append(head)
                for i in sorted(ids):
                    with open(os.path.join(inbox, f"{i}{suffix}")) as f:
                        texts.append(f.read())
            context = "\n\n".join(texts)
            name = event.get("hook_event_name") or "PostToolUse"
            out = {"hookSpecificOutput": {"hookEventName": name, "additionalContext": context}}
            sys.stdout.write(json.dumps(out, ensure_ascii=False))
            sys.stdout.flush()
            lines = "".join(json.dumps({"id": i, "agent": agent}) + "\n" for i in sorted(steers + advice))
            os.write(receipts.fileno(), lines.encode())
