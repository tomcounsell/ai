# Call voice on Google's newest live models (task f65b0b74)

Tom, #valor-dev, 2026-12-29 06:07 UTC: rebuild the call voice on Google's latest live models, "try duplex
again"; compare `gemini-live-duplex-1` and `gemini-live-1` against the 2026-11-25 client call (a decided item
re-asked three times, task 46b4e09c0f89) beside today's one-mind voice (P-042); deploy the better one.
Standing direction: move to Google's latest even with drawbacks. So the winner of the two is deployed even if
the baseline beats it, each drawback named. "Better", by default: fewer re-asked decisions, then fewer
talk-overs, then lower median delay.

## Found in planning (observed, 2026-12-29)

- Both are in Google's changelog (2026-12-16) and listed on Valor's key. **Live 1**: GA, turn-based with
  barge-in, VAD knobs, `BidiGenerateContent` and Live Interactions, tools (`NON_BLOCKING` default, `BLOCKING`
  allowed), `send_context_update` mid-call, compression and resumption (15 min without), $3/M audio in,
  $12/M out. It opened on SDK 2.34 in Alnilam, first audio 0.38 s on a text prompt. **Duplex 1**: `v1beta`,
  Live Interactions only (SDK 3.12, experimental), full duplex, backchannels, automatic turn-taking only,
  tools run asynchronously by a bundled background model while the voice talks (two minds, the drift P-042
  removed), `system_instruction` fixed at creation, no text turns mid-call (tools-only updates), presets
  only, Alnilam unconfirmed, $0.09/min, 10 concurrent sessions at tier 1.
- The call's recording is on Drive (the call's `meta.json` link; the local copy is deleted). Stereo:
  left Valor, right Tom.

## Steps

1. **Probe** (hours): Duplex on SDK 3.12 on Valor's key: opens, Alnilam or nearest preset, both
   transcriptions, a tool round trip, a tools update carrying the state. Live 1: `send_context_update`
   replacing the state, `BLOCKING` `settle`, transcriptions. Results in the report, dated.
2. **Replay harness**: `tests/test_live_replay.py` (`VALOR_LIVE=1`; audio and the call's opening state from
   env paths outside the repo). A fake bridge (`tests/bridges`) feeds Tom's channel in real time into a
   `Call`, his segments split by `transcript.json`, original pauses kept inside a turn; his next turn starts
   after Valor's reply ends plus his original gap (cap 20 s). The worker is stubbed with the call's reading
   from its ledger rows; the record is the test DB. Logged: end of Tom's turn to Valor's first sound;
   Valor's sound while Tom's turn plays (a talk-over; backchannels counted apart); re-asks graded by
   `gemini-3.1-pro-preview` from the transcript and the replay's own decided items, spot-checked by me.
   Counts and times only leave the task folder.
3. **Candidates** behind one seam in the branch: Live 1 on `BidiGenerateContent` from the Live session at
   `83fde7b64^:core/call.py` (connect, config, notes, resumption, fresh-session rebuild), the state sent by
   `send_context_update` on each change; Duplex on `interactions.connect`, the state through tool results
   and tools updates. Each replays twice, the baseline (main) twice.
4. **Switch** (one change, `core/call.py`, `core/settings.py`, `core/spending.py`): the winner replaces the
   ears, mind and TTS path; the losing candidate and the seam are deleted. Kept unchanged: Meet and Zoom
   bridges, the mixer, `Recording`, `state()`, `settle` recording, UPDATE, the tools and handlers, the record
   (`heard` from input transcription, said from output transcription cut at barge-in), the summary, typed
   lines answered in the chat, the group-call addressed rule (as instruction where the model gives no gate).
   Removed: `Gemini.hear/think/speak`, the transcriber reopen, held-effect commit, `HEDGE`/`first_of`,
   `sentences`, `ACKS` (the model says its own short line before a lookup; the live test checks it),
   `call_ears_model`, `call_voice_model`; `call_model` returns. Price added (per minute for Duplex).
   SDK to 3.12 if Duplex wins. `docs/bridges/meet.md`, `core/README.md` updated.
5. **Live Meet test** with Valor's devices (`tests/test_live_meet.py` rewritten): P-041's acceptance, delay
   per reply, talk-overs, a lookup, a group call. Merge; check each of the four Macs runs the merge after its
   update job, and its call service restarted.

## Tests (fake session, `tests/test_call.py`; old Live fakes reused from `83fde7b64^:tests/test_call.py`)

Mixer audio reaches the session; model audio plays through `meet.say`; each tool runs its handler and
returns its result; `settle` lands in the state before the model speaks of it; a state change reaches the
session once; worker answers, steers and reading reach it; a typed line's reply is posted, not spoken;
barge-in cuts playback and the record keeps only what played; a dropped session resumes with no audio lost,
a refused handle opens fresh told the call so far; `leave`; usage metered at the new price; group call
speaks only when addressed. Suite under 5 min.

## Out of scope

Any non-Google vendor; changes to P-041's state and recording; a flag keeping two voices; any new check or
gate. Client calls cited by code and date; no call content in the repo. Done is Tom using it on a real call.
