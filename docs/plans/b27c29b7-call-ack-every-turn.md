# Plan: a spoken acknowledgement on every 1:1 turn

Tom, #valor-dev 2026-12-02 (1796223371.439339), from task 51322df8129b's measurements of call
e83c4ef76ce2: first sound a median 5.3 s (p90 7.5 s) after Tom's last word, because the
acknowledgement (`ACKS`) plays only once the mind calls a tool (P-049).

## Build (all in `core/call.py`, one voice path, no flag)

1. **1:1: the acknowledgement on every turn.** In `_turn_end`, the alone branch arms the turn's
   acknowledgement as the turn is made (`_acknowledge` then `_ok`), with no wait for a tool call.
   `_ack_when_quiet` keeps its skips: 2.0 s (`ACK_AFTER_S`) from `last_voice` (the person's
   audio), and nothing if anyone spoke since, Valor is speaking (`self.out`), or the turn before
   is still playing. It gains one skip: a new `Turn.written` flag, set as the mind's last
   `_write` returns (before the voice has finished), is true and the reply is two words or fewer
   ("Yes." waiting on its voice gets no "Sure." ahead of it). An answer whose audio has begun has
   already committed, so the existing `t.committed` skip covers it.
   `ACKS` becomes six lines ("Ok.", "Sure.", "Right.", "Got it.", "One sec.", "Let me see."),
   picked so the same line never comes twice in a row. Group calls keep P-049 exactly as it is:
   an acknowledgement only when Valor is named and the mind calls a tool.
   **The voices are ready for the opening.** `_voice_acks` makes all the lines at once
   (`asyncio.gather`), not one after another, so every line is ready about one voice round
   (~0.8 s) after the call starts. Before that, a turn finds `self.acks` empty and gets nothing.
   Instead, `_acknowledge` is made to pick its line when it plays rather than when the turn is
   made, so a hello that arrives in the first second is still acknowledged once the lines exist.
2. **A second filler.** If the answer's first sound hasn't come `HOLD_AFTER_S` (6.0 s) after an
   acknowledgement finished, Valor says one `HOLDS` line ("Still on it.", "Nearly there.",
   "Bear with me."), at most once per turn. It goes through the same `_ack_when_quiet` path with
   the same skips, and becomes `t.ack`, so `_commit` waits for it and talking over it drops the
   turn the same way. This extends the group behaviour: a named group turn that already got an
   acknowledgement can get the filler too, under the same skips (nothing while others talk). The
   mind isn't told about the filler while it writes. If it wrote nothing, `AFTER_ACK` quotes the
   first acknowledgement, not the filler, and both `ACKED` and `AFTER_ACK` say not to repeat a
   holding line. `self.lines` keeps neither line, as today.
   **The slow round after `open_decisions`** (16-20 s at 14:31:22, 14:32:38, 14:35:51, 14:43:45).
   Measure on the Captain, read-only:
   - the size of the result (the board canvas is in it);
   - the prompt tokens of that round;
   - any retry inside `gemini.think`;
   - the worker update the tool itself starts (`self.prepare()`), which ran alongside each slow
     round.

   Fix whichever is a defect, with a test. If it is the model's own time, report it with the
   numbers.
3. **The opening.** The opening is replayed from the case: four hellos at their gaps, a fake
   voice delayed 0.8 s per line, and the acknowledgement lines still being made as the call
   starts. Where a hello is followed by more than 2.0 s of quiet, an acknowledgement must start
   within about 2.1 s of its last audio. No silence may last longer than about 2.1 s.
4. **The settle check.** On the Captain, read-only: in the PsyOPTIMAL record, did the next turn's
   `settle` (14:37:38, 14:40:27, 14:41:16) record the decision of each dropped turn (14:37:27,
   14:40:01, 14:41:03)? The comparison is done in-session only. Any decision that was lost gets a
   fix and a test.
5. **The timing log line.** One line per spoken turn, at its first audio. It gives the seconds
   from the turn's end to:
   - the mind's first sentence;
   - the voice's first audio;
   - the acknowledgement, if one was said.

## Tests (`tests/test_call.py`, fake mind and voice, case timings)

- **No tool, mind at 4.9 s:** the acknowledgement at 2.0 s, then the answer.
- **"Yes." back at 1.0 s, its voice slow:** no acknowledgement. A long reply at 1.0 s: none.
- **A 1.26 s pause inside a turn:** no acknowledgement inside the pause.
- **The person speaks over the acknowledgement:** the turn is dropped.
- **A hello repeated while an acknowledgement plays:**
  - the old turn is dropped;
  - the new turn's acknowledgement plays once the old one stops (`self.out` is cleared);
  - no silence longer than about 2.1 s.
- **Second round at 24.5 s:** exactly one filler at about 6 s. Answer at 4 s: no filler.
- **Group:**
  - named, with a tool and a slow second round: one filler;
  - the same, but others are talking at 6 s: no filler;
  - side talk: nothing;
  - the existing P-049 tests stay unchanged.
- **Six turns in a row:** no line said twice running.
- **The four-hello replay** (item 3).
- **Fixes from items 2 and 4:** each fix gets its own test.
- **Existing tests:** the ones that assumed no acknowledgement on a 1:1 turn without a tool are
  updated.

## Live run and rollout

The before and after both come from `tests/test_live_meet.py`, run on a test Meet with Valor's
second device, never a real call. Its main scenario has a third device, so I add a 1:1
scenario: one device asks about eight questions (some with a tool, some without, one long), and
includes a 1.2 s mid-thought pause. Its answer detector (`answered`, ~line 599) and its timing
(~line 237) tell an acknowledgement or filler from the answer by `spoken_text in ACKS + HOLDS`,
not by length.

The run reports:
- first-sound median and p90, from the device's last word;
- time to the answer;
- acknowledgements that started while the device was speaking.

The before run is the scenario run against main's `core/call.py`; the after run is the branch.
Then merge and run `core update --wait` on the four Macs.

## Out of scope

The transcriber's turn-end setting (the case says leave it), two people talking at once, and the
persona sections.

## Repo is public

Times, counts and turn ids only. No client names, no call content, nothing from the record in
commits, tests or reports. No new check, gate or guard; no governance grant needed.
