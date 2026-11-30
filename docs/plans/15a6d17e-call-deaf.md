# A call that heard nothing for 52 minutes, and "Vala" (15a6d17e)

Two defects, each a fix with a test (CLAUDE.md rule 9). This file is removed
once the work is merged. No check, gate or guard is added; the new lines are
log lines.

## The cases (observed, the Cowboy, Meet vof-vrow-kgz, 2026-11-30)

1. Call 2154b7225746, 03:05:51 to 03:58 UTC, group of four plus a notetaker
   bot. Join line spoken (played 2.15 s), people seen (four `call.participant`
   rows), then no `call.heard` row and no error; meet.log has only the
   transcriber reopening at exactly 480 s six times. `_ears_due` reopens at
   480 s only when nobody has been voiced for 1 s (`last_voice`) and the
   transcriber holds no words: six of six at the first 0.2 s tick, with four
   people talking, says no person's level reached `SPEAKING` in the mixer
   (inferred from the code; the recording was deleted, as `summarise` drops
   a call with no lines). The next session, 601475057f23 (03:59, same Meet,
   same people), heard from its first second. Not the difference: the chat
   box ("not there") failed in both.
2. Call 601475057f23, 04:00 UTC: "Vala, ..." twice and "Hey Vala." got no
   answer in a group, because `MISHEARD` lacks "vala" and `self.named` misses it.

## What is built

1. **Hearing in the log** (`core/call.py`, the mix and `_receive`). Once a
   minute, one meet.log line: for each person, the seconds of audio the page
   sent, the loudest RMS and seconds voiced against `SPEAKING`; the seconds sent
   to the transcriber and the sends that failed (today swallowed silently
   in `_tick`); and what came back (characters of words, activity starts and
   ends, turns ended). In the bridge, a line each time Meet loads a new top
   document after the join (`Page`). That line, from 03:06, would have shown
   which of these was zero. The bridge's I/O only; nothing acts on it.
2. **The cause, found live before it is fixed.** With 1 in place, a test Meet
   of Valor's own (`tests/test_live_meet.py`, through the kernel's call path, on
   the Cowboy once no real call runs: `pgrep -f meet-chrome`), with three other
   devices of Valor's account (copies of the profile, as the test makes two
   now), so Valor hears four voices plus one silent device, as the case had.
   Join after people are already in and talking, and also straight after a
   call that left on a failed transcriber open, as 963b41414886 did. Read the
   minute lines: page audio per person, levels, sent, returned. The leading
   suspect from the code: `Page.ready` turns the payload's media sending
   on once (`enableMediaSending`), and a new document Meet loads after it
   (which `Page.evaluate` already survives) runs the payloads with sending off:
   people and the voice still work, but no audio comes. The others still in
   play: the payload finding no person for a stream (no audio sent), levels
   below `SPEAKING`, or sends to the transcriber failing. The fix follows what
   the lines show, at the cause (for the suspect: media sending turned on in
   each new document of the call, not only the first). If it does not reproduce,
   the delivery says so plainly and keeps the logging, and no speculative fix lands.
3. **Test replaying case 1**, at the layer the cause lives in: the call's
   `Call`/`Socket`/`Page` with stand-ins (as `tests/test_call.py` and
   `tests/test_meet.py` do): four people and a silent bot sending audio as
   the case did, the failing step reproduced, and a `call.heard` row for a
   person's words afterwards. A unit test that the minute line reports page
   audio, levels, sent, failed sends and returned words.
4. **"Vala" and its family.** `self.named` matches Valor's name and the
   transcriber's spellings of it as one pattern, not a list grown one at a
   time: "val", "vala", "valah", "valla", "valer", "valar", "valor",
   "valour", "valo", "ValorStop"; never "value", "valid", "Valerie", "valley",
   "valve", "valorous". Extend `tests/test_call.py`'s existing name test with
   each, and a group turn "Vala, are you there?" answered.

## Not in scope

The chat box "not there" on join (both sessions; named in the delivery as a
product note, not fixed here). Two people at once losing a question. Any
new threshold or retry unless the live lines show it is the cause.

## Done

Full suite under 5 min, green, separating pre-existing failures. The live
test with five participants passes and its minute lines show audio, levels,
sends and words. Merged; `core update --wait` on the four Macs (each in its
kernel job's launchctl environment, detached; the Cowboy via `ssh localhost`
with PATH=/opt/homebrew/bin), heads confirmed, none while a real call runs
(one was running at 04:01 UTC; the rollout waits for it to end). Report in
plain lines: what was wrong, what changed, what the test call proved.
