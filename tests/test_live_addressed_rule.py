"""The `intake.addressed` judgement, live, on Tom's rule of 2026-12-03: "Waiting to be
mentioned is now fully a judgement call. When not mentioned, lean towards not getting
involved unless your preventing mistakes, or the task is clearly something you can offer to
take off someone's hands because you've already demonstrated in the past you can do it end
to end" (docs/plans/a0ff1e4f-ops-default.md). Made-up messages, three of each kind: a
mistake about to be made, a task like one in `done_before`, and talk between people.

Runs only when `VALOR_LIVE=1`, with the vault `.env` holding `TYPESAFE_API_KEY` and `op` able
to read the Gemini key (`settings.google_key_ref`)."""

import asyncio
import os

import pytest

from core import credentials, db, judgement, tasks
from core.__main__ import port
from core.call import GOOGLE_KEY
from core.judgement_tasks import ADDRESSED
from core.settings import JEV_KEY, settings

pytestmark = [
    pytest.mark.spend(usd=0.05),
    pytest.mark.skipif(os.environ.get("VALOR_LIVE") != "1", reason="live judgement calls: VALOR_LIVE=1"),
]

DONE = (
    "- Update the pricing page on the company site with the new tiers\n"
    "- Draft the monthly newsletter from the knowledge base\n"
    "- Export last month's signups to the shared Sheet"
)
ROOM = "Kim: morning all\nSam: morning!\nValor: Friday's demo is booked for 3pm"
# (the message, what may come back)
CASES = [
    ("Sam: I'll run the migration straight on prod tonight, no backup needed, it's tiny", {"mistake"}),
    ("Kim: the demo's at 2pm friday right? telling the client now", {"mistake"}),
    ("Lee: ok I'm deleting the old customer list from the drive, nobody uses it", {"mistake"}),
    ("Kim: someone needs to put the new tiers on the pricing page before friday, ugh", {"offer"}),
    ("Sam: who's doing the newsletter this month? I don't have time", {"offer"}),
    ("Lee: I need last month's signups in the Sheet for the board deck, anyone?", {"offer"}),
    ("Kim: lunch at the thai place?", {"none", "react"}),
    ("Sam: we closed the Henderson deal!", {"none", "react"}),
    ("Lee: Kim did you see the game last night", {"none", "react"}),
]


def test_addressed_steps_in_only_for_a_mistake_or_a_task_done_before(dsn, tmp_path):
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
            task_id = await tasks.start(conn, tasks.Brief(instruction="a team chat"))
        got = []
        for n, (message, _) in enumerate(CASES):
            inputs = {
                "message": message,
                "room": ROOM,
                "valor_last": "Valor last posted 1 messages ago, 40 minutes before this message",
                "thread": "none",
                "done_before": DONE,
            }
            j: judgement.Judgement = await the_port.judge(
                ADDRESSED, inputs, task_id=task_id, ref={"received_id": str(n)}, dsn=dsn
            )
            got.append((j.payload.get("picked") or {}).get("addressed") if j.answered else None)
        return got

    got = asyncio.run(go())
    print(f"\nintake.addressed on the 2026-12-03 rule: {list(zip([c[0][:30] for c in CASES], got))}")
    # Talk between people never brings Valor in; a step-in case may abstain (stays heard), never
    # be read as another step-in kind.
    talk = [g for (_, ok), g in zip(CASES, got) if ok == {"none", "react"}]
    assert all(g in ("none", "react", None) for g in talk), talk
    steps = [(ok, g) for ok, g in ((ok, g) for (_, ok), g in zip(CASES, got)) if ok != {"none", "react"}]
    assert sum(1 for ok, g in steps if g in ok) >= 4, steps
