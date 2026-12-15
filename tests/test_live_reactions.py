"""The two reaction questions, live, on the five messages of a practice call's thread
(2026-12-15): two links to join, "I can't join. You have to join mine.", "Get ready and I'll
send you another link", and "What's taking so long?". They got 🙈 (read from Valor's own
apology above them in the thread), 🧐 and ⏳; Tom: "This is hardly appropriate emoji
reactions to a time sensitive action". Each is replayed with the thread as the bridge gives it
now (whose each line is) and the `did` and `replied` its turn had; links are made up.

Runs only when `VALOR_LIVE=1`, with the vault `.env` holding `TYPESAFE_API_KEY` and `op` able
to read the Gemini key (`settings.google_key_ref`)."""

import asyncio
import os

import pytest

from core import credentials, db, judgement, reactions, tasks
from core.__main__ import port
from core.call import GOOGLE_KEY
from core.judgement_tasks import COMPLETED, HANDLING
from core.settings import JEV_KEY, settings

pytestmark = [
    pytest.mark.spend(usd=0.05),
    pytest.mark.skipif(os.environ.get("VALOR_LIVE") != "1", reason="live judgement calls: VALOR_LIVE=1"),
]

LINK1, LINK2 = "https://zoom.example/j/111?pwd=a", "https://zoom.example/j/222?pwd=b"
ROOT = (
    "Valor: Your audio rule is in now. Live audio is Google Meet, or a Zoom link I'm invited to. "
    "It's live on one Mac now and reaches the others at their next update."
)
BEFORE = [
    ROOT,
    "them: we have a zoom call on Wednesday with a client. remind me to practice tomorrow a Zoom call with you",
    "Valor: will do, I'll ping you here tomorrow morning your time to set up a practice Zoom with me",
    (
        "Valor: Reminder: practice Zoom call with me today, before Wednesday's client call. Sorry this is "
        "later than morning, my reminder didn't fire. Drop a Zoom link here and I'll join."
    ),
]
FIRST = [
    f"them: {LINK1}\nJoin here",
    "Valor: Starting a call, link in a moment",
    f"Valor: I'm in: {LINK1}",
]
FAILED = (
    "That one didn't work: I got through Zoom's join screen but its audio never started, so I dropped "
    "out after 2 minutes. Ready for the next link, I'll join as soon as it lands."
)
LATE = "sorry, that was me being slow to pick up your link, not the call. joining now"
TOLD = "replied in this chat to message 1: "
# (message, thread lines, the done's did, its replied)
CASES = [
    (f"{LINK1}\nJoin here", BEFORE, ["call"], TOLD + "Starting a call, link in a moment"),
    ("I can't join. You have to join mine.", BEFORE + FIRST, ["lookup"], TOLD + FAILED),
    (
        "Get ready and I'll send you another link",
        BEFORE + FIRST[:1] + ["them: Let's try again in a minute"],
        ["lookup"],
        TOLD + FAILED,
    ),
    (f"Join\n{LINK2}", BEFORE + FIRST + [f"Valor: {FAILED}"], ["call"], TOLD + LATE),
    (
        "What's taking so long?",
        BEFORE + FIRST + [f"Valor: {FAILED}", f"them: Join\n{LINK2}"],
        ["call"],
        TOLD + LATE,
    ),
]
# What each may get, handling then done: on it, the call, or a plain okay; never a joke.
ACT = {"task", "call", "working", "ok", "thumbs_up", "check", "zap"}
DONE = {"task", "call", "ok", "thumbs_up", "check"}
NEVER = {"oops", "lookup", "grin", "rofl", "raised_eyebrow", "moai", "yawn", "angel", "thinking", "shrug"}


def test_time_sensitive_messages_get_on_it_or_the_call_never_a_joke(dsn, tmp_path):
    keys = tmp_path / "keys"
    credentials.copy_keys(settings.vault_env, keys / "judgement-keys", [JEV_KEY])
    google = credentials.op_read(settings.google_key_ref, settings.vault_env)
    assert credentials.store_keys(keys / "google-key", {GOOGLE_KEY: google})[GOOGLE_KEY] in (
        "written",
        "kept",
    )
    the_port = port(str(keys / "judgement-keys"), str(keys / "google-key"))

    async def pick(site, inputs, task_id, n):
        j: judgement.Judgement = await the_port.judge(site, inputs, task_id=task_id, ref={"n": n}, dsn=dsn)
        return (j.payload.get("picked") or {}).get("reaction") if j.answered else None

    async def go():
        async with await db.connect(dsn) as conn:
            task_id = await tasks.start(conn, tasks.Brief(instruction="a team chat"))
        got = []
        for n, (message, thread, did, replied) in enumerate(CASES):
            given = {"message": message, "thread": "\n".join(thread), "bound_as": "steer"}
            handling = await pick(HANDLING, given, task_id, f"{n}h")
            shown = reactions.PALETTE[handling][0] if handling in reactions.PALETTE else "none"
            done_in = {
                **given,
                "handling": shown,
                "did": ", ".join(did),
                "replied": replied,
                "outcome": "done",
            }
            got.append((handling, await pick(COMPLETED, done_in, task_id, f"{n}d")))
        return got

    got = asyncio.run(go())
    print(f"\nreactions on the 2026-12-15 thread: {list(zip([c[0][:24] for c in CASES], got))}")
    picks = [p for pair in got for p in pair if p is not None]
    assert not set(picks) & NEVER, got
    assert all(h in ACT | {None} and d in DONE | {None} for h, d in got), got
    assert got[-1][0] != "working", got  # a complaint gets no waiting emoji
    # A done's activity emoji is one its turn did: no call claimed by a turn that joined none.
    assert all(d not in reactions.ORDER or d in did for (_, _, did, _), (_, d) in zip(CASES, got)), got
