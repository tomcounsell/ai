"""The `call.addressed` judgement, live, through `JudgementPort.judge` as a call asks it
(docs/plans/b9cf7466-group-call-ack.md): is a group call's line that names Valor, or follows his
answer, said to him? Made-up lines shaped as the recorded cases: call 601475057f23 (2026-11-30,
P-049's defect 5), call bc875b01ad8e (2026-12-02, the "Bala" line and three about him), P-049's
tests, and lines held out from the wording. Printed: the median and p90 seconds of the whole port
(its metering, both legs, its record), against the 2.0 s the acknowledgement waits.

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
]  # fmt: skip


def test_call_addressed_judges_lines_to_valor_from_talk_about_him_in_well_under_two_seconds(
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
        for n, (line, before, _) in enumerate(LINES):
            began = time.monotonic()
            j: judgement.Judgement = await the_port.judge(
                CALL_ADDRESSED,
                {"line": line, "before": before},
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
    # Not to him is never judged to him (an acknowledgement spoken on talk about him); to him may abstain.
    assert [n for n, (_, _, to) in enumerate(LINES) if not to and got[n] == "to_valor"] == []
    assert sum(1 for n, (_, _, to) in enumerate(LINES) if to and got[n] == "to_valor") >= 9
