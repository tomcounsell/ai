# Plan: a spoken acknowledgement on every 1:1 turn

Tom, #valor-dev 2026-12-02 (1796223371.439339), from task 51322df8129b's measurements of
call e83c4ef76ce2: first sound a median 5.3 s (p90 7.5 s) after Tom's last word, because the
acknowledgement (`ACKS`) plays only once the mind calls a tool (P-049).

## Build (all in `core/call.py`, one voice path, no flag)

1. **1:1: the acknowledgement on every turn.** `_turn_end`'s alone branch arms the turn's
   acknowledgement at once (`_acknowledge` then `_ok`), and doesn't wait for a tool call.
   `_ack_when_quiet` already waits `ACK_AFTER_S` (2.0 s) from `last_voice` (the person's audio)
   and skips if anyone spoke since, Valor is speaking, or the turn before is still playing. It
   now also skips when the answer's first audio has already arrived (`t.reply.held` or `said`),
   or when the mind is back (`t.task.done()`) with a reply of two words or fewer. Groups stay
   as they are: `_ok` fires on a tool call, and only when Valor is named.
   `ACKS` grows to about six short lines in Valor's voice ("Ok.", "Sure.", "Right.", "Got it.",
   "One sec.", "Let me see."). They are made once at the start, and the next one is never the
   same as the last.
2. **A second filler.** If the answer's first sound hasn't come `HOLD_AFTER_S` (6.0 s) after
   an acknowledgement finished, Valor says one `HOLDS` line ("Still on it.", "Nearly there.",
   "Bear with me."), at most once per turn. It uses the same `_ack_when_quiet` path with the
   same skips and becomes `t.ack`, so `_commit` waits for it and a barge-in drops it the same
   way. It applies wherever an acknowledgement was said, group calls included.
   **The slow round after `open_decisions`** (rounds of 16-20 s in the log at 14:31:22,
   14:32:38, 14:35:51, 14:43:45). Measure on the Captain, read-only: the result's size (the
   board canvas is in it), the round's prompt tokens, any retry inside `gemini.think`, and the
   worker update that `open_decisions` itself starts (`self.prepare()`), which ran alongside
   each slow round. Fix whichever is a defect (for example, a trimmed canvas, or no `prepare`
   from that tool), with a test. If it is the model's own time, say so with the numbers.
3. **The opening.** A replay test of the four hellos at the case's gaps (taken from the
   Captain's meet.log and transcript.json, times only) shows an acknowledgement within about
   2.1 s of each hello's last audio wherever the next one came more than 2.0 s later, and no
   silence longer than about 2.1 s. If it doesn't, fix it so it does.
4. **The settle check.** On the Captain, read-only, check the PsyOPTIMAL record for the three
   dropped turns (14:37:27, 14:40:01, 14:41:03): was each decision recorded by the next turn's
   `settle` (14:37:38, 14:40:27, 14:41:16)? Compare in-session only. If any was lost, fix the
   cause with a test.
5. **The timing log line.** One line per spoken turn, at its first audio: how long after the
   turn end the mind's first sentence came and the voice's first audio came, and whether an
   acknowledgement was said and when.

## Tests (`tests/test_call.py`, fake mind and voice, case timings)

- A no-tool 1:1 turn with the mind at 4.9 s: the acknowledgement at 2.0 s from the last audio,
  then the answer after it.
- The mind back at 1.0 s with "Yes.": no acknowledgement. Back at 1.0 s with a long reply
  whose first audio has arrived: no acknowledgement.
- A pause of 1.26 s inside a turn (the case's longest): no acknowledgement within it, and the
  turn goes on.
- The person speaks over the acknowledgement: the turn is dropped (unchanged).
- The mind's second round at 24.5 s: one filler at 6 s after the acknowledgement, never two.
  The answer ready at 4 s after it: no filler.
- Six turns in a row: no word repeated back to back.
- Group: named with a tool call gets the acknowledgement, named without one gets none, and
  side talk gets none (existing P-049 tests unchanged).
- The four-hello opening replay (item 3).
- Whatever fixes come out of items 2 and 4.
- Existing tests that assumed no acknowledgement on a no-tool 1:1 turn get updated.

Full suite, under 5 minutes.

## Live and rollout

Run `tests/test_live_call_voice.py` as a 1:1 test Meet with Valor's second device, never a
real call, once on main (before) and once on the branch (after). Report first-sound median and
p90 for each, and count the acknowledgements that cut into the device's speech. Merge, then
run `core update --wait` on the four Macs.

## Out of scope

- The transcriber's turn-end setting, which the case advised leaving alone.
- The group acknowledgement rule.
- Two people talking at once.
- The persona sections in the instruction.

## Repo is public

Times, counts and turn ids only. No client names, no call content, nothing from the record in
commits, tests or reports.

No new check, gate or guard; no governance grant needed.
