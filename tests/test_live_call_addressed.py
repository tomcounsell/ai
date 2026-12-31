"""The `call.addressed` judgement, live, through `JudgementPort.judge` as a call asks it
(`Call._judge`): is a call's line said to Valor, from its words? Made-up lines shaped as the recorded
cases: call 601475057f23 (2026-11-30, P-049's defect 5), call bc875b01ad8e (2026-12-02, the "Bala" line
and three about him), P-049's tests, lines held out from the wording; the four lines Live answered in
call a2d4eca19d19 (2026-12-30), none to him; a room around one microphone, one participant, talking
among themselves and then to him (Tom, 2026-12-30); and a 1:1's lines to him. Printed: the median and
p90 seconds of the whole port (its metering, both legs, its record), against `JUDGE_S`.

Runs only when `VALOR_LIVE=1`, with the vault `.env` holding `TYPESAFE_API_KEY` and `op` able to
read the Gemini key (`settings.google_key_ref`)."""

import asyncio
import os
import statistics
import time

import pytest

from core import credentials, db, judgement, tasks
from core.__main__ import port
from core.call import GOOGLE_KEY
from core.judgement_tasks import CALL_ADDRESSED
from core.settings import JEV_KEY, settings

pytestmark = [
    pytest.mark.spend(usd=0.05),
    pytest.mark.skipif(os.environ.get("VALOR_LIVE") != "1", reason="live judgement calls: VALOR_LIVE=1"),
]

# (the line, the lines before it, said to him)
LINES = [
    ("Logan: Bala, can you hear us?", "Tom: The slides are nearly ready.", True),
    ("Logan: I think Vala joined before me.", "Logan: Bala, can you hear us?\nValor: Hi, I'm here.", False),
    ("Logan: We kept it here so Valer can be in it.", "Logan: I think Vala joined before me.", False),
    ("Tom: Valer is checking that.", "Logan: We kept it here so Valer can be in it.", False),
    ("Logan: Tom, do I message Valer and tell him to remove him?", "Tom: That contractor still has access.", False),
    ("Logan: Worst case you just say hey Valor, do the other thing.", "Tom: What if the export fails again?", False),
    ("Logan: Vala, what is the current blocker on the reports?", "Tom: Let's do reports next.", True),
    ("Logan: Vala, you there?", "(nothing)", True),
    ("Logan: Hey Vala.", "(nothing)", True),
    ("Tom: Valor, when do we ship?", "Logan: The build is green.", True),
    ("Tom: And the paid ones?", "Logan: Val, can you pull up the signups from last week?\nValor: Signups were 212.", True),
    ("Tom: Logan, lunch after this?", "Logan: Val, can you pull up the signups?\nValor: Signups were 212.", False),
    ("Tom: Hey Valor, you're back? What's up?", "Logan: Oh, he's back.", True),
    ("Logan: Oh, okay. He's back. Oh, you're back.", "Valor: Valor here, recording for notes.", False),
    ("Tom: Can you check that, Valor?", "Logan: The invoice total looks off.", True),
    ("Logan: Valor said it would be Monday.", "Tom: When is the release?", False),
    # held out from the wording
    ("Sam: Bala, what's on the board today?", "Tom: Morning all.", True),
    ("Sam: Valer, are you still recording?", "(nothing)", True),
    ("Tom: I asked Valor about that yesterday.", "Sam: Did anyone check the logs?", False),
    ("Sam: Should we get Vala to draft it, Tom?", "Tom: The memo needs a rewrite.", False),
    ("Tom: Okay Valor, read that back to us.", "Sam: So we go Thursday.", True),
    ("Sam: Valor thinks it's the cache.", "Tom: Why is it slow?", False),
    ("Sam: If Valor can't find it, I'll ask Priya.", "Tom: Where's the contract?", False),
    # call a2d4eca19d19's four, in made-up words: none named him, one spoke about him
    ("Sam: so I think it's really smart to make sure everyone tries every form, because",
     "Sam: we should all fill out each of the forms ourselves", False),
    ("Kim: Yeah, totally.", "Sam: and he could fill them out too?\nKim: Love that.", False),
    ("Sam: He isn't meant to cut in. We've been trying him on a few calls.", "Tom: No, I", False),
    ("Tom: That's good.", "Valor: I am here to help the team stay on track.", False),
]  # fmt: skip
GROUP_HERE = "Logan, Tom, Sam, Kim"
# One participant that is a room of people around one microphone, talking among themselves, then to him.
# Its first line, with nothing before it, reads as a 1:1's would ("Hello?" is to him): None, not asserted.
ROOM = [
    ("Room 4: Did the printer ever send the proofs back?", "(nothing)", None),
    ("Room 4: No, I'll chase them after lunch. Can you take the slides?", "Room 4: Did the printer ever send the proofs back?", False),
    ("Room 4: Sure. I think Valor has the notes from last week anyway.", "Room 4: No, I'll chase them after lunch.", False),
    ("Room 4: Okay, let's ask. Valor, what did we decide about the launch date last week?",
     "Room 4: Sure. I think Valor has the notes from last week anyway.", True),
    ("Room 4: And who owns the pricing page?", "Room 4: Valor, what did we decide about the launch date?\nValor: Thursday the ninth.", True),
    ("Room 4: Great, thanks. Right, moving on, Jo, how's hiring going?", "Valor: Kim owns it.", False),
    # a decision among the room is theirs (the live room test, 2026-12-31)
    ("Room 4: Agreed, let's go with that. That's decided.",
     "Room 4: So the directory stays on the website for now and the app gets it later.", False),
]  # fmt: skip
# A 1:1: one person, talking to him.
ONE = [
    ("Tom: Hello?", "(nothing)", True),
    ("Tom: What's open for today?", "Valor: Hi Tom.", True),
    ("Tom: Can you check when the release went out?", "Valor: Two decisions are open.", True),
    # A decision told to him in a 1:1 is to him: he reads it back (Tom, 2026-12-31).
    ("Tom: Valor, the directory stays on the website for now, and the app gets it later. That's decided.",
     "(nothing)", True),
    ("Tom: Valor, the directory stays on the website for now and the app gets it later. That's decided.",
     "Valor: Valor here, recording for notes.", True),
    ("Tom: Valor, we go with the second vendor. That's decided.", "Valor: Hi Tom.", True),
]  # fmt: skip
CASES = [(line, before, to, GROUP_HERE) for line, before, to in LINES] + [
    (line, before, to, "Room 4") for line, before, to in ROOM] + [(line, before, to, "Tom") for line, before, to in ONE]


def test_call_addressed_judges_lines_to_valor_from_talk_among_others_and_about_him_by_the_words(
    dsn, tmp_path, monkeypatch
):
    keys = tmp_path / "keys"
    credentials.copy_keys(settings.vault_env, keys / "judgement-keys", [JEV_KEY])
    google = credentials.op_read(settings.google_key_ref, settings.vault_env)
    assert credentials.store_keys(keys / "google-key", {GOOGLE_KEY: google})[GOOGLE_KEY] in (
        "written",
        "kept",
    )
    the_port = port(str(keys / "judgement-keys"), str(keys / "google-key"))

    async def go():
        async with await db.connect(dsn) as conn:
            task_id = await tasks.start(conn, tasks.Brief(instruction="a call"))
        got, seconds = [], []
        for n, (line, before, _, here) in enumerate(CASES):
            began = time.monotonic()
            j: judgement.Judgement = await the_port.judge(
                CALL_ADDRESSED,
                {"line": line, "before": before, "here": here},
                task_id=task_id,
                ref={"turn_id": str(n)},
                dsn=dsn,
            )
            seconds.append(time.monotonic() - began)
            got.append((j.payload.get("picked") or {}).get("to") if j.answered else None)
        return got, seconds

    got, seconds = asyncio.run(go())
    s = sorted(seconds)
    print(f"\ncall.addressed through the port: {len(s)} lines, median {statistics.median(s):.2f} s, "
          f"p90 {s[int(0.9 * (len(s) - 1))]:.2f} s, max {s[-1]:.2f} s; labels {got}")  # fmt: skip
    # Not to him is never judged to him (Valor speaking unasked). To him is judged so or abstains (it
    # sounds), but for one: the room's unnamed follow-on to his answer was judged not to him 3 of 3 runs
    # (2026-12-30), the error away from talking over a room; there they name him.
    assert [n for n, c in enumerate(CASES) if c[2] is False and got[n] == "to_valor"] == []
    missed = [c[0] for n, c in enumerate(CASES) if c[2] and got[n] == "not_to_valor"]
    assert len(missed) <= 1, missed
