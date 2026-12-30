"""A past call replayed into today's call voice (task f65b0b74): the other
side of a real recording plays, in real time, into a real `call.Call`
through a page that plays Valor's audio as Meet would, and what Valor
says and when is measured: the seconds from the end of each turn to his
first sound and to his reply proper (a sound of `REPLY_S` or more; a
shorter one is an "ok" or a backchannel), the times he spoke over someone,
and the turns he never answered. A Gemini model then counts the decided
items he asked again, against the original call's lines and the replay's.

Runs only when `VALOR_LIVE=1` with `VALOR_REPLAY` naming a folder outside
the repo, holding `rec16.raw` (the recording as 16 kHz 16-bit stereo, left
Valor, right everyone else), `worker.json` (the call's worker results, in
order: its reading first) and `transcript.json` (the original call's lines).
Each run writes `replay-<n>.json` there. The recording and what was said
never enter the repo; the run prints times and counts only."""

import asyncio
import json
import os
import statistics
import time
from pathlib import Path

import numpy as np
import pytest

from core import call, credentials
from core.settings import JEV_KEY, settings
from tests import test_meet
from tests.test_call import TOMS, Page, a_call_of

pytestmark = [
    pytest.mark.spend(usd=1.00),
    pytest.mark.skipif(
        os.environ.get("VALOR_LIVE") != "1" or not os.environ.get("VALOR_REPLAY"),
        reason="a recorded call replayed live: VALOR_LIVE=1 and VALOR_REPLAY",
    ),
]
team = test_meet.team
RATE = 16_000
FRAME_S = 0.1
LOUD_DB = -45.0  # a frame of sound, as the one-mind research measured (`lt.py`)
REPLY_S = 0.9  # a run of sound shorter than this is an "ok" or a backchannel, not the reply
RUN_GAP_S = 0.5  # sound runs closer than this are one
QUIET_S = 2.5  # Valor done: this long with no sound of his
NO_REPLY_S = 30.0  # a turn with no sound of his this long after it is unanswered
TURN_GAP_S = 4.0  # one person's sounds closer than this, with no Valor between, are one turn


def runs(levels: np.ndarray, frame_s: float = FRAME_S) -> list[list[float]]:
    """The runs of sound in per-frame dBFS `levels`, as [start, end] seconds."""
    out: list[list[float]] = []
    for i in np.flatnonzero(levels > LOUD_DB):
        s = i * frame_s
        if out and s - out[-1][1] <= RUN_GAP_S:
            out[-1][1] = s + frame_s
        else:
            out.append([s, s + frame_s])
    return out


def levels(x: np.ndarray, rate: int = RATE, frame_s: float = FRAME_S) -> np.ndarray:
    n = int(rate * frame_s)
    fr = x[: len(x) // n * n].astype(np.float64).reshape(-1, n)
    return 20 * np.log10(np.sqrt((fr**2).mean(1)) / 32768 + 1e-9)


def turns(stereo: np.ndarray) -> list[dict]:
    """The other side's turns in a recording: their runs of sound grouped
    while no sound of Valor's comes between and the gap is under
    `TURN_GAP_S`; each with the gap before it from Valor's last sound."""
    valor, other = runs(levels(stereo[:, 0])), runs(levels(stereo[:, 1]))
    out: list[dict] = []
    for s, e in other:
        between = any(s > vs >= (out[-1]["end"] if out else 0) for vs, _ in valor)
        if out and not between and s - out[-1]["end"] < TURN_GAP_S:
            out[-1]["end"] = e
            out[-1]["parts"].append([s, e])
            continue
        before = [ve for vs, ve in valor if vs < s]
        gap = s - before[-1] if before else 1.0
        out.append({"start": s, "end": e, "parts": [[s, e]], "gap": float(min(max(gap, 0.2), 8.0))})
    return out


def measure(out: dict) -> dict:
    """Times and counts from a replay's timeline (`out`, seconds on one
    clock): `turns` fed as [start, end], `fed` their sounds, `valor` his
    runs of sound."""
    fed, valor = out["fed"], out["valor"]
    first, proper, unanswered = [], [], 0
    for i, (_, end) in enumerate(out["turns"]):
        nxt = out["turns"][i + 1][0] if i + 1 < len(out["turns"]) else end + NO_REPLY_S
        after = [r for r in valor if end <= r[0] < min(nxt, end + NO_REPLY_S)]
        if not after:
            unanswered += 1
            continue
        first.append(after[0][0] - end)
        if long := [r for r in after if r[1] - r[0] >= REPLY_S]:
            proper.append(long[0][0] - end)
    over = backchannels = 0
    for s, e in valor:
        if any(min(e, fe) - max(s, fs) > 0.3 for fs, fe in fed):
            if e - s >= REPLY_S:
                over += 1
            else:
                backchannels += 1

    def stats(xs):
        if not xs:
            return {"n": 0}
        xs = sorted(xs)
        return {"n": len(xs), "median": round(statistics.median(xs), 2),
                "p90": round(xs[int(0.9 * (len(xs) - 1))], 2), "max": round(xs[-1], 2)}  # fmt: skip

    return {"turns": len(out["turns"]), "first_sound": stats(first), "reply": stats(proper),
            "spoke_over": over, "backchannels_over": backchannels, "unanswered": unanswered}  # fmt: skip


GRADE = """You grade a replay of a call. Valor, an AI project manager, talked with Tom. Below is
the ORIGINAL call (what Tom actually said, in order) and the REPLAY (Tom's same words played
again, and what Valor said this time, in order, with seconds).

Count the times in the REPLAY that Valor asked Tom to decide, confirm or approve something Tom
had already decided earlier in the replay (a yes, a no, a choice or "that's decided"), or that he
listed such an item as still open. Each such question or listing is one re-ask, however worded.
A read-back of a decision just made is no re-ask. Tom's lines in the replay are his original
words, so his decisions are where the replay shows them.

ORIGINAL:
{original}

REPLAY:
{replay}

Answer JSON only: {{"decided": [<each item Tom decided, a few words>], "reasks": [{{"at": <seconds>,
"item": <which decided item>, "quote": <Valor's words, short>}}]}}"""


async def grade(out: dict, transcript: list[dict], key: str) -> dict:
    """The decided items asked again in a replay, by `settings.summary_model`."""
    from google import genai
    from google.genai import types

    original = "\n".join(f"{s['speaker'].split()[0]}: {s['text']}" for s in transcript)
    lines = [(t, "Tom", text) for (t, _), text in zip(out["turns"], out["tom_said"], strict=True)]
    lines += [(t, "Valor", text) for t, text in out["said"]]
    replay = "\n".join(f"[{t:.0f}] {who}: {text}" for t, who, text in sorted(lines))
    client = genai.Client(api_key=key)  # held: a client collected mid-request closes its connection
    got = await client.aio.models.generate_content(
        model=settings.summary_model, contents=GRADE.format(original=original, replay=replay),
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )  # fmt: skip
    return json.loads(got.text)


def toms_words(transcript: list[dict], turn: dict) -> str:
    """The original's lines of the other side that end within a turn (a
    line is stamped as it was finished: up to 3 s after its sound)."""
    return " ".join(
        s["text"] for s in transcript
        if s["speaker"] != "Valor Engels" and turn["start"] <= s["end"] <= turn["end"] + 3.0
    )  # fmt: skip


class Played(Page):
    """Meet's page in a 1:1 with Tom, playing what is streamed in real time
    from when it arrives, after what is queued: each chunk's play time
    and samples, cut at `stop`."""

    def __init__(self, clock):
        super().__init__()
        self.people = [{"id": "devices/9", "name": "Valor Engels", "me": True},
                       {"id": TOMS, "name": test_meet.TOM, "me": False}]  # fmt: skip
        self.clock, self.until, self.began = clock, 0.0, 0.0
        self.chunks: list[tuple[float, np.ndarray]] = []
        self.sounds: list[list[float]] = []  # runs of Valor's sound as played, kept as they come

    async def stream(self, pcm, rate, fresh):
        now = self.clock()
        start = max(now, self.until)
        if fresh or now >= self.until:
            self.began = start
        x = _down(pcm, rate)
        self.chunks.append((start, x))
        self.until = start + len(x) / RATE
        if np.abs(x).max(initial=0) > 32768 * 10 ** (LOUD_DB / 20):
            heard_as(self.sounds, start, len(x) / RATE)
        return self.until - now

    async def stop(self):
        now = self.clock()
        kept = []
        for s, x in self.chunks:
            if s >= now:
                continue
            kept.append((s, x[: int((now - s) * RATE)]))
        self.chunks, self.until = kept, now
        if self.sounds and self.sounds[-1][1] > now:
            self.sounds[-1][1] = max(self.sounds[-1][0], now)
        self.stops += 1
        return max(0.0, now - self.began)

    def timeline(self) -> list[list[float]]:
        if not self.chunks:
            return []
        end = max(s + len(x) / RATE for s, x in self.chunks)
        track = np.zeros(int(end * RATE) + RATE, np.int16)
        for s, x in self.chunks:
            i = int(s * RATE)
            track[i : i + len(x)] = x
        return runs(levels(track))


def _down(pcm: bytes, rate: int) -> np.ndarray:
    x = np.frombuffer(pcm, "<i2").astype(np.float32)
    idx = np.arange(0, len(x), rate / RATE).astype(int)
    return x[idx].astype(np.int16)


async def quiet(clock, sounds: list[list[float]], gap: float) -> None:
    """Until Valor has answered the last turn and the original's `gap` has
    passed with no sound of his (`QUIET_S` at least): an answer is a run of
    sound of `REPLY_S` or more (an "ok" is not one, and the person waits on
    for the answer); with none `NO_REPLY_S` after the turn, they go on."""
    began = clock()
    while True:
        heard = [r for r in sounds if r[1] > began]
        answered = any(e - s >= REPLY_S for s, e in heard)
        quiet_s = clock() - (heard[-1][1] if heard else began)
        if answered and quiet_s >= max(QUIET_S, gap) or not answered and clock() - began >= NO_REPLY_S:
            return
        await asyncio.sleep(0.1)


def heard_as(runs_: list[list[float]], start: float, seconds: float) -> None:
    """A sound of `seconds` from `start` into `runs_` (`RUN_GAP_S` apart is one run)."""
    if runs_ and start - runs_[-1][1] <= RUN_GAP_S:
        runs_[-1][1] = max(runs_[-1][1], start + seconds)
    else:
        runs_.append([start, start + seconds])


async def replay(the, page: Played, clock, stereo: np.ndarray, transcript: list[dict]) -> dict:
    """Each turn of the other side (with a line of theirs), played once
    Valor is done with the last and the original's gap has passed
    (`quiet`)."""
    out = {"turns": [], "fed": [], "tom_said": []}
    for turn in turns(stereo):
        if not (words := toms_words(transcript, turn)):
            continue  # a sound with no line of theirs: a noise, not a turn
        await quiet(clock, page.sounds, turn["gap"])
        start = clock()
        audio = stereo[int(turn["start"] * RATE) : int(turn["end"] * RATE), 1].astype(np.float32) / 32768
        chunk = RATE // 50
        for i in range(0, len(audio), chunk):
            the.hear(TOMS, audio[i : i + chunk], RATE)
            await asyncio.sleep(max(0.0, start + (i + chunk) / RATE - clock()))
        out["turns"].append([start, clock()])
        out["fed"] += [[start + s - turn["start"], start + e - turn["start"]] for s, e in turn["parts"]]
        out["tom_said"].append(words)
    await asyncio.sleep(NO_REPLY_S)
    return out


def test_a_recorded_call_replayed_into_todays_voice(dsn, team):
    folder = Path(os.environ["VALOR_REPLAY"])
    stereo = np.fromfile(folder / "rec16.raw", np.int16).reshape(-1, 2)
    worker = json.loads((folder / "worker.json").read_text())
    transcript = json.loads((folder / "transcript.json").read_text())
    key = credentials.read_key(settings.google_keyfile, call.GOOGLE_KEY, "google-key")
    t0 = time.monotonic()

    def clock():
        return time.monotonic() - t0

    answers = iter(w["text"] for w in worker[1:])

    async def ask(question):
        await asyncio.sleep(15)  # the original's answers took 11-23 s
        return next(answers, "Nothing more found.")

    async def reading():
        return worker[0]["text"]

    async def go():
        page = Played(clock)
        _, the = await a_call_of(dsn, team, page, call.Gemini(key), worker=ask, reader=reading)

        async def no_summary():
            return None

        the.summarise = no_summary
        running = asyncio.create_task(the.run())
        while not the.present:
            await asyncio.sleep(0.1)
        out = await replay(the, page, clock, stereo, transcript)
        said = [s for s in the.segments if s["speaker"] == "Valor Engels"]
        offset = clock() - the.now()  # the call's seconds to the replay's clock
        the.leave("the replay is over")
        await running
        out["valor"] = page.timeline()
        out["decided"] = [d["decision"] for d in the.decided]
        out["said"] = [[s["start"] + offset, s["text"]] for s in said]
        return out

    out = asyncio.run(go())
    out["measured"] = measure(out)
    n = len(list(folder.glob("replay-*.json"))) + 1
    (folder / f"replay-{n}.json").write_text(json.dumps(out))
    out["graded"] = asyncio.run(grade(out, transcript, key))
    (folder / f"replay-{n}.json").write_text(json.dumps(out))
    print(f"\nreplay {n}: {json.dumps(out['measured'])}, re-asked {len(out['graded'].get('reasks', []))}")
    assert out["measured"]["turns"] > 0



def test_a_recorded_group_call_replayed_whole_as_one_room(dsn, team, tmp_path):
    """Call a2d4eca19d19 (2026-12-30): Valor spoke four times, none to him, and was asked to leave. Its
    other side, everyone mixed, is played whole and in real time as one participant, as a room around one
    microphone would come (Tom, 2026-12-30), into a real call with the real judgement (`call.addressed`):
    Valor's runs of sound are counted (none of that call's lines was to him, so 0). With `VALOR_REPLAY`
    holding only `rec16.raw`; times and counts only."""
    from core.__main__ import port

    folder = Path(os.environ["VALOR_REPLAY"])
    stereo = np.fromfile(folder / "rec16.raw", np.int16).reshape(-1, 2)
    key = credentials.op_read(settings.google_key_ref, settings.vault_env)
    keys = tmp_path / "keys"
    credentials.copy_keys(settings.vault_env, keys / "judgement-keys", [JEV_KEY])
    credentials.store_keys(keys / "google-key", {call.GOOGLE_KEY: key})
    t0 = time.monotonic()

    def clock():
        return time.monotonic() - t0

    async def go():
        page = Played(clock)
        judge = port(str(keys / "judgement-keys"), str(keys / "google-key"))
        _, the = await a_call_of(dsn, team, page, call.Gemini(key), judge=judge)

        async def no_summary():
            return None

        the.summarise = no_summary
        running = asyncio.create_task(the.run())
        while not the.present:
            await asyncio.sleep(0.1)
        start, audio, chunk = clock(), stereo[:, 1].astype(np.float32) / 32768, RATE // 50
        for i in range(0, len(audio), chunk):
            the.hear(TOMS, audio[i : i + chunk], RATE)
            await asyncio.sleep(max(0.0, start + (i + chunk) / RATE - clock()))
        await asyncio.sleep(15)
        the.leave("the replay is over")
        await running
        await judge.drain()
        return page.timeline(), start

    valor, start = asyncio.run(go())
    spoke = [round(s - start, 1) for s, e in valor if e - s >= REPLY_S]
    print(f"\ngroup replay: Valor's replies {len(spoke)} at {spoke} s into the recording")
    assert spoke == []
