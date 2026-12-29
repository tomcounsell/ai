# A session reads a person's desk: land, roll out, prove; Tom's canvas rule for sending a desk

Task 83e35af2, 2026-12-29.

## What is already built

The cause and its fix are task f73248a6's, built, reviewed once (pass),
rebased onto `27828b848` and in its second review at 16:47 UTC today:

- Cause (read in code): a turn's sandbox profile denies the kernel's
  Postgres (`core/workspace.py`); every `valor-record` verb reaches kernel
  data through the gateway's record route (`core/gateway.py` ->
  `core/record.py`), but `python -m core desk rows|open` called
  `db.connect()` itself, so it fails in every session on every Mac.
- Fix (commits 36f5b0fe1, 6cc42fbda on `valor/f73248a6`): `valor-record desk
  rows NAME` and `valor-record desk open NAME --folder F --email E`, served
  by the record for the turn's own project's client; `core desk rows/open`
  removed; the skill and docs name the new verbs; empty `VALOR_PGPORT` is
  unset. Its test drives both verbs through a live record connection
  (turn-shaped: `VALOR_RECORD_URL` + turn token, no database), including
  that another client's rows never show.

Building it a second time here would be a second mechanism for one concern
(rule 4) and a merge conflict. This task builds on it, it does not redo it.

## What this task builds

1. **Precondition.** f73248a6 merged to `main`. The build turn rebases on
   `main` first; if f73248a6 has not merged (refused or stalled), it
   cherry-picks 36f5b0fe1 and 6cc42fbda onto this branch so the fix lands
   with this task, with their tests.
2. **Tom's rule, word for word** (wording only, one commit with a test):
   - `skills/valor/skills/toms-desk/SKILL.md`, Someone else's desk, the
     "Open it" bullet, and `skills/sdlc/roles/ops.md`, the line telling a
     session to send "they're on your desk sheet" with the link: a desk
     Sheet goes to no one until its Desk canvas is built with Gemini
     (`docs/desk-standard.md`, Building the canvas) and checked against
     that standard's checklist as a close enough match. Quoted: Tom,
     #valor-dev, 2026-12-29 16:32 UTC: "you shouldn't send any desk sheets
     to anyone unless you've built the canvas using Gemini for it and
     checked its a close enough match to our ideal canvas".
   - It replaces nothing and adds no check: it is a rule a session reads.
3. **Roll out** to the four Macs (`docs/rollout.md`): the Cowboy updates
   itself; the Bald, Captain and Pirate run `python -m core update` over
   ssh in the kernel job's environment. Each reports the merged commit and
   a restarted kernel (the gateway serves the new verb).
4. **Prove on the Bald.** The old command no longer exists; its successor
   from that client session's checkout and environment is `valor-record desk
   rows NAME` with the person from the observed case. Run it on the Bald in a turn-shaped environment for that
   client project (the record URL and that project's turn token, under the turn sandbox
   profile), and show it prints their rows with no Postgres error. If a
   task cannot mint that turn's environment, the proof is the delivery
   asking the Valor session to steer that client room to run that one
   command and post nothing; the delivery says which.

## Out of scope

Opening any desk; sending any desk link to anyone; building any canvas;
posting anything. No sandbox change; no new check.

## Tests

- f73248a6's tests (record verbs, cross-client exclusion, empty setting).
- New: the toms-desk skill's per-person section and ops.md's desk-sheet
  line each carry Tom's sentence verbatim with its date; the old send line
  in ops.md is not left standing without it.
- Full suite under 5 minutes on base and head.

Stakes: low; wording plus the rollout of a reviewed fix, all reversible by
a revert and `core update`.
