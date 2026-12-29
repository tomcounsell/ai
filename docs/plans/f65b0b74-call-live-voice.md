# Call voice on Google's newest live models (task f65b0b74)

Tom, #valor-dev, 2026-12-29 06:07 UTC: rebuild the call voice on Google's latest live models, "try duplex
again"; compare `gemini-live-duplex-1` and `gemini-live-1` on the 2026-11-25 client call (a decided item
re-asked three times, task 46b4e09c0f89) beside today's one-mind voice (P-042); deploy the better one.
Standing direction: Google's latest even with drawbacks, so the better of the two ships even if the
baseline beats both, each drawback named. "Better": fewer re-asks, then fewer talk-overs, then lower median
delay, each counted only when the gap exceeds the run-to-run spread; a tie on all three goes to Live 1 (GA,
one mind).

## Found in planning (observed, 2026-12-29)

- Both in Google's changelog (2026-12-16), both listed on Valor's key. **Live 1**: GA, turn-based with
  barge-in and VAD knobs, `BidiGenerateContent`, `BLOCKING` tools, `send_client_content` (user turns) and
  `send_context_update` mid-call, compression and resumption (15 min without); $3/M audio in, $12/M out;
  opened on SDK 2.34 in Alnilam. **Duplex 1**: `v1beta`, Live Interactions only (SDK 3.12, experimental),
  full duplex, automatic turn-taking only, tools run async by a bundled background model, instruction fixed
  at creation, no text turns mid-call (tools-only updates; silent seeding at creation), 60 s idle timeout,
  legs drain at 60 min and resume by `interaction.id`; presets only, Alnilam unconfirmed; $0.09/min.
- The call's recording is on Drive (local copy deleted). It is a 1:1: `transcript.json` has two speakers,
  Tom and Valor; its stereo is left Valor, right Tom.

## Steps

1. **Probe** Duplex on SDK 3.12 (opens, Alnilam or nearest preset, transcriptions, a tool round trip, a
   tools update, silent seeding, resume by id) and Live 1 (`send_context_update`, `BLOCKING` settle).
2. **Replay** `tests/test_live_replay.py` (`VALOR_LIVE=1`; audio, opening state and the original decisions
   from env paths outside the repo). A fake bridge feeds each `transcript.json` speaker other than Valor as
   its own person (here one: Tom), in real time, pauses inside a turn kept; the next turn starts after
   Valor's reply ends plus the original gap, or 30 s after the turn if no reply starts (counted as
   unanswered). Worker stubbed with the call's reading from its ledger. Logged per run: end of speech to
   first sound (median, p90), talk-overs (Valor's sound while a person speaks; backchannels apart),
   unanswered turns, and re-asks graded by `gemini-3.1-pro-preview` against the original call's decisions
   (its ledger rows and transcript) plus what the replay records, spot-checked by me. Three runs per voice;
   the report gives each run and the spread. Counts and times only leave the task folder.
3. **Candidates** behind one seam in the branch. Only the Live session pieces of `83fde7b64^:core/call.py`
   (connect, config, resumption, fresh-session rebuild) are taken, grafted onto today's `Call` and its Meet
   and Zoom bridge interface, platform naming, deaf-call rejoin and addressed judgement; no 2026-11 `Call` path.
4. **Switch** in one change: the winner replaces ears, mind and TTS; the seam and the loser are deleted.
   Kept unchanged: bridges, mixer, `Recording`, `state()`, `settle` recording, the notes lane (`Call._update`
   on `call_mind_model`, writing notes, not speech), tools and handlers, the record, the summary, addressed rule.

**Each P-042-era rule under the winner** (Live 1 / Duplex). Kept ones get a test; lost ones are drawbacks.

| Rule (commit) | Live 1 | Duplex |
|---|---|---|
| Worker answer said at next pause, never posted (NOW_ANSWER, 7396050ea) | context update + instruction; kept | a `news` tool it is told to call; carried |
| Steers, reading, state changes | `send_context_update`; kept | tools update / `news`; carried |
| Typed line answered in chat | user turn, reply posted; kept | needs a text model: a second mind; drawback |
| Fresh session told the call so far | rebuild; kept | silent seeding; kept |
| Under own voice: a sound or name starts no turn (9f8eff3b7, dfd9757e5) | VAD + instruction; partly lost | instruction only; partly lost |
| One reply at a time (58ebbd349) | one audio stream; kept | kept |
| Words before the act (44ad3084b); one ask per reply (ab04efe12) | instruction; carried | instruction; carried (async tools) |
| View thought through (dc8aec38a) | `ask` with view, own holding line; carried | same |
| "Yoodah May" respelling (f7995de3e) | text respelling impossible; instruction; drawback | same |
| THINKS, HOLDS, ACKS fillers | model's own short lines; lost as fixed lines | same; backchannels native |

Removed: `Gemini.hear/think/speak`, transcriber reopen, held-effect commit, `HEDGE`/`first_of`, `sentences`,
`SAYS`, `ACKS`/`THINKS`/`HOLDS`, `call_ears_model`, `call_voice_model`; `call_model` returns. Price added (per
minute for Duplex); SDK to 3.12 if Duplex wins. `docs/bridges/meet.md`, `core/README.md` updated.

5. **Live Meet test** with Valor's devices (`tests/test_live_meet.py` rewritten): P-041's acceptance, delay,
   talk-overs, a lookup, a group call, past 15 min (Live 1) or 60 min drain (Duplex). Merge; each of the four
   Macs checked on the merge after its update job, call service restarted.

## Tests (fake session in `tests/test_call.py`, old Live fakes reused from `83fde7b64^`)

Each "kept" and "carried" row above; mixer audio in, model audio out through `meet.say`; each tool on its
handler; `settle` in the state before the model speaks of it; barge-in cut keeps only what played; resume
with no audio lost; `leave`; usage metered; group call speaks only when addressed. Suite under 5 min.

## Out of scope

Non-Google vendors; changes to P-041's state and recording; a flag keeping two voices; any new check or
gate. Client calls cited by code and date; no call content in the repo. Done is Tom using it on a real call.

## Measured (2026-12-29, the 2026-11-25 call replayed; times and counts only)

Reply = end of speech to the reply's first sound of 0.9 s or more; per run, median (p90). Re-asks graded
by `gemini-3.1-pro-preview` against the original call and the replay. Over = his sound of 0.9 s+ over Tom.

| Voice | Runs | Reply, s | Re-asks | Over |
|---|---|---|---|---|
| One mind (main) | 3 | 4.15 (5.91), 4.28 (6.75), 4.43 (5.88) | 6, 1, 3 | 3, 1, 2 |
| Duplex 1 (prototype) | 3 | 1.17 (2.67), 1.25 (3.22), 1.10 (1.88) | 0, 1, 0 | 4, 3, 5 |
| Live 1 (prototype) | 3 | 1.06 (1.31), 1.08 (1.38), 1.06 (1.26) | 0, 1, 2 | 0, 2, 2 |
| Live 1 built, 1.8 s turn end | 2 | 2.03 (2.26), 2.05 (2.33) | 3, 1 | 0, 0 |

Duplex also made 7-10 short sounds over Tom a run. Live 1 chosen on talk-over; Duplex not built.
Through Meet (`tests/test_live_meet.py`), Live 1 built: 2.26-2.37 s median over 7 runs.
