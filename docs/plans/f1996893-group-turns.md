# Group calls: Valor speaks only when spoken to (task f1996893)

A defect with a recorded case (Tom, #valor-dev, 2026-12-30 14:13 UTC): in a client's group Zoom
call (call a2d4eca19d19, 2026-12-30 13:44-13:48 UTC, the Captain, gemini-live-1 at fcac3cc00)
Valor spoke four times, none of them to him, and was asked to leave.

## What happened (recording 0:00 = 13:44:47 UTC; the recording's two channels measured per 0.1 s)

| # | rec. | meet.log | Live's turn | What Valor said | Addressed? | Someone talking at his first sound? |
|---|------|----------|-------------|-----------------|------------|------|
| 1 | 1:49.6 | 2284-2285 | 13febbe58260 | a "joined late, caught up" line | no name in what Live heard | yes: a person had resumed 0.7 s before, under him to 1:50.3 |
| 2 | 2:09.5 | 2288-2292 | d96bd3a4bd89 | a decision read-back (`settle`, unasked) | no name in what Live heard | no; the person spoke 0.6 s in and cut him off |
| 3 | 2:38.2 | 2296-2298 | 7b2ce9e85d45 | "here to support the team" | no: spoken *about* him, third person | in a 1.0 s pause, mid-sentence |
| 4 | 2:52.3 | 2301-2302 | 5ca413e7e6cd | "tracking well, ready for what's next" | no | the person resumed 0.1 s after |

Observed: 8 turn ends from Live, 4 spoken, 4 empty; 0 of the 4 named him. No lookup, nudge, agenda
opener or worker answer was involved (no `told Live (a reply asked)` line). Gemini, asked to listen to
the recording, heard each one start as a person was mid-sentence or about to go on.

## The cause

Live's own turn-taking. Since f2ed4737b (2026-12-29) Live decides every turn itself: automatic
activity detection ends a turn after `END_SILENCE_MS` and Live may reply to any of them
(`core/call.py` `live_config`, line ~1040). The group rule is only text in its instruction
(`Call._here`, line ~2680, "Answer only what names you or follows straight on from your answer");
the code rule the one mind had (`_turn_end`: `self.named.search(text) or follows`) went with it.
Live ignored the text 4 of 4 times. Nothing in a group stops a reply starting while someone else
speaks: before his first sound only the person answered counts (`_speakers`, line ~1690), and Live's
picture of who spoke is the mix.

## The fix (Live keeps deciding; the call decides what is heard)

In a group (more than one other person), in `Call._begin`, when Live begins a reply:

1. **Spoken to, or dropped.** The reply plays only when it is a turn the call asked for (a worker's
   answer, a failed post, a typed line: `_answer`), or what it answers names Valor (`self.named`, the
   stretch or the line before it with Valor silent since), or follows straight on from his own spoken
   answer. Otherwise it is dropped before any sound, through the one cut-off path (`_cut_off`, its note
   generalised): no audio, what is said meanwhile resent once Live's turn ends (`kept`), and Live told
   it was not said and why. A dropped turn's `post` is not posted and its `settle` records the decision
   with no read-back posted.
2. **Never over someone.** At his first sound (`_say`, release), anyone voiced in the last
   `CHANGE_S` drops the reply the same way; once he is sounding, only the person answered cuts him off
   (the 2026-11-05 rule, kept).

1:1 calls unchanged. `_here`'s text stays: it is the judgement of whether a named line is to him;
the code is the floor under it (as the one mind had name/follows, then `call.addressed`). This is the
call's turn rule (Tom, 2026-11-17 and this case), not governance: it limits no capability of Valor's
work. Docs: `docs/bridges/meet.md`'s "Live decides itself" paragraph.

## Out of scope

Typed lines in a group (answered in the chat, as now); Live's VAD settings; the transcript missing a
line (case 2's "should he take them too", heard on the recording, not in Live's transcript); Zoom
speaker labels.

## Tests

- `tests/test_call.py`, the case replayed with the fake Live: the four moments (an unnamed stretch,
  an unasked `settle`, a line about him, an unnamed follow-up), each begun by Live and dropped: no
  `meet.say` released, no audio, no read-back post, the decision still recorded, Live told. Boundaries:
  his name in the stretch; in the line before with him silent since; the next line after his own answer;
  a misheard name (`MISHEARD`); a worker's answer asked aloud; someone voiced at his first sound (dropped)
  and voiced 1 s before (plays); the answered person cutting in after he starts (cut, as now); a 1:1
  unnamed line (still answered). Existing tests whose group replies assume Live may answer unnamed lines
  are updated.
- Live, on this Mac with Valor's own devices (`tests/test_live_meet.py`, the `GROUP` script it holds:
  two devices talking to each other and about him, with named questions between): count of Valor's
  replies to `side`/`about` lines (must be 0) and named questions answered (all, gap each).
- Live replay of this call's other channel (`tests/test_live_replay.py`, recording outside the repo)
  before and after: times Valor spoke, times over someone. Times and counts only.
- Full suite under 5 minutes; merge; each Mac's update job; heads confirmed.
