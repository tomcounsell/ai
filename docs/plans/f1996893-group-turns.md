# Group calls: Valor speaks only when spoken to (task f1996893)

A defect with a recorded case (Tom, #valor-dev, 2026-12-30 14:13 UTC): in a client's group Zoom call
(call a2d4eca19d19, 2026-12-30 13:44-13:48 UTC, the Captain, gemini-live-1 at fcac3cc00) Valor spoke
four times, none to him, and was asked to leave.

## What happened (recording 0:00 = 13:44:47 UTC; both channels measured per 0.1 s)

| # | rec. | meet.log | Live's turn | Valor said | Line it answered (Live's transcript) | Someone talking at his first sound? |
|---|------|----------|-------------|-----------|------|------|
| 1 | 1:49.6 | 2284-2285 | 13febbe58260 | a "joined late" line | a person's mid-sentence, no name | yes, 0.7 s into their going on |
| 2 | 2:09.5 | 2288-2292 | d96bd3a4bd89 | an unasked `settle` read-back | "Yeah, absolutely.", no name | no; cut off 0.6 s in |
| 3 | 2:38.2 | 2296-2298 | 7b2ce9e85d45 | "here to support the team" | about him in the third person, "he"/"him", no name | in a 1.0 s mid-sentence pause |
| 4 | 2:52.3 | 2301-2302 | 5ca413e7e6cd | "tracking well" | "That's good.", no name | the person went on 0.1 s after |

Observed: no answered line matched `Call.named` (moment 3's included); no lookup, nudge, agenda
opener, worker answer or `told Live (a reply asked)` in the log.

**Cause.** Since f2ed4737b Live decides every turn (`live_config`, core/call.py:1040, a turn ends after
`END_SILENCE_MS`); the group rule is only instruction text (`Call._here`, :2680), ignored 4 of 4.
The one mind's code rule (`_turn_end`: named or follows, then `call.addressed`) went with it, and before
his first sound only the person answered could stop a reply (`_speakers`, :1690).

## The fix: Live still decides when; the call decides whether it plays (group only, 1:1 unchanged)

1. **Spoken to.** In `_begin` a group reply gets a verdict, a future that its audio release (`_say`)
   and its tool calls (`_tools`) await before acting. A *candidate* is the stretch it answers when it
   matches `named` (misheard too), or follows: the first line from the person Valor answered
   (`reply.to`) with Valor's own spoken line the last before it. A candidate is judged by the
   `call.addressed` judgement restored from f2ed4737b^ (rule 10: Gemini first, 48 of 48 on that
   plan's cases, 0.48 s median; given the line and the six before), so a line *about* him, or the
   person turning to someone else, is not to him. `to_valor` plays; `not_to_valor` drops; an abstention,
   a failure or no answer in 2 s plays (a named line leans answered: unanswered named questions were
   the 2026-11-18 case). Not a candidate: dropped with no judgement. A typed line's reply is the chat's
   and is not judged.
2. **Dropped** means no `meet.say`, no audio, and every tool call in it answered "not done: no one
   spoke to you; say nothing" with none acting (no `ask`, `post`, `settle` recorded, `backlog`,
   `open_decisions` offering or counting, `person`, `leave`); at turn_complete its `say` answers stay in
   `say_next` (not given); `kept` resends what was said meanwhile; Live is told once it was not heard
   and why (the cut-off note, generalised).
3. **Turns the call asks for.** A failed post said aloud (`_say_unposted`) answers what was asked or is
   the recording notice; it stays a turn (`_answer` marks `asked_turn`), unjudged only when the next
   reply begins with nothing new heard, else judged as any; cleared on that reply or an empty turn.
5. **One participant may be a room** (Tom, 2026-12-30: the team around a table, Valor on speaker). With
   one other participant every line is a candidate and judged from its words; the judgement is told who
   is here and that one participant may be several people.
4. **Never over someone.** A reply that plays holds its first sound until no one has been voiced for
   `GAP_S` (0.5 s): a backchannel delays it. The person it answers speaking `BARGE_S` in the hold drops
   it (they went on; what they say next is judged afresh). Still held after `HOLD_S` (8 s), it drops, and
   a kept note says its answer to that person was not heard, to give when they next speak to him.
   Once sounding, only the person answered cuts him off (2026-11-05, kept).

This is the call's turn rule (Tom, 2026-11-17, and this case), restoring a removed behaviour; it
limits no capability. The restored judgement task's `guard` field says so. Docs: `docs/bridges/meet.md`.

## Out of scope

Typed lines; Live's VAD settings; a name the transcriber missed (the recording has one before moment 2
not in Live's transcript); Zoom speaker labels.

## Tests

- `tests/test_call.py` with the fake Live and a fake judge: the four moments replayed, each dropped
  (no say, no audio, no post, no decision recorded, Live told). Boundaries: named + `to_valor` plays;
  named + `not_to_valor` (about him) drops; misheard name; judge fails or is slow (plays); follows:
  the answered person's first line plays, another person's line and their second line drop; a tool
  call as a dropped reply's first event acts on nothing; a dropped reply keeps `say_next`; a failed
  post in a group is a note, never a turn; first sound held over a 0.3 s backchannel then plays;
  answered person going on in the hold drops; held past `HOLD_S` drops with the note; 1:1 unnamed
  still answered. Existing tests assuming unnamed group replies are updated.
- Live, Valor's own devices (`tests/test_live_meet.py`, its `GROUP` script: two devices talking to
  each other and about him, named questions between), run twice: replies to `side`/`about` lines
  (must be 0), replies whose first sound fell while another device was voiced (must be 0), each named
  question answered with its gap.
- Full suite under 5 minutes; merge; each Mac's update job; heads confirmed.
