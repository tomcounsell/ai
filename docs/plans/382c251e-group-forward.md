# Group calls: Valor answers forward, never restates (task 382c251e)

Tom, #valor-dev, 2026-12-31 04:32 UTC (message 1798691533.764779): in a group call Valor "chimes in to
explicitly state the obvious"; in a 1:1 the read-back and question-answer style stays, which he likes.

## What happened (call 336ed64467f1, the Captain, 2026-12-31 04:00-04:22 UTC, head 0327b0753)

The team sat around Tom's microphone: on the line, **one participant** (meet.log, every turn "answering
Tom Counsell"; Yudame Tools' speakers: Tom, Valor). So the call ran as a **1:1**: Live was told "everything
they say is to you, so answer it" (`Call._here`, core/call.py:2849), the instruction's read-back rule
(INSTRUCTIONS :762) and the persona's "Restate what you heard" (conduct.md:120) applied, every line was
judged (`_gate` :1943), and a worker's answer was said at a pause (`_answer_when_quiet` :2485, 1:1 only).

Live began 27 turns; 18 were dropped unheard (judged not to him, or the person went on). **8 sounded**
(times from the recording's start):

| at | line answered | judged | what he said | kind |
|----|----|----|----|----|
| 3:44 | named | to_valor | greeting, then an unasked 1:1 lead question | forward (a lead) |
| 5:42 | "tell us what you got", unnamed | to_valor | a gap to check, one question | forward |
| 7:06 | a decision, unnamed | unsure | "I will note that ..." | **restates** |
| 15:03 | a question the team asked each other | (lookup from a turn judged late) | "I don't know when ..." | not forward: an unasked lookup's empty answer, said at a 1:1 pause |
| 20:08 | team talk, unnamed | late (2 s) | "That aligns with ..." | **restates** |
| 21:23 | about him ("if he would just say something") | late | "We have covered ..." | **restates** (a summary) |
| 21:45 | "Why are you telling us that?" | late | an apology and a promise | reply to the above |
| 22:19 | "See you, Valor" | late | "Goodbye." | forward (leave) |

Restatements heard: **3** (7:06, 20:08, 21:23), plus one unasked non-answer (15:03). Of Live's 27
replies, written or dropped, 15 opened as read-backs or confirmations ("I will note", "Understood, so",
"We established"): the instruction, not chance, writes them. All 3 sounded because the judgement did
not say `not_to_valor`: unsure once, and late (`JUDGE_S` 2 s, `_judge` :1958; 8 of 26 judgements late,
logged as `InvalidStateError`) twice; "unsure or late plays" is f1996893's rule for named lines.

## The fix: one split, `Call.group`, saying which rules apply

1. **A room is a group.** `Call.group` (a property): more than one other participant, or the one
   participant has had a line judged `not_to_valor` (they are talking to someone with them); once a
   group, the rest of the call is. It replaces `len(self.present) > 1 / == 1` where the 1:1/group
   *behaviour* is chosen: `_gate` (:1943), `_quiet_moment`/`_answer_when_quiet` (:2202, :2485) and
   `_here` (:2849). Who is speaking (:1767) and `settle`'s `by` (:2116) stay per participant.
2. **In a group, unsure is answered only when named.** A line naming Valor (misheard too) plays unless
   judged `not_to_valor`, as now; an unnamed one plays only when judged `to_valor` (unsure, failed or
   late drops). This is the persona's existing rule ("yours only when it names you or follows straight
   on"); in a room, where "follows" cannot be told by participant, the judgement says it. 1:1 unchanged.
3. **The words.** INSTRUCTIONS states both modes and `_here` names which holds now:
   - 1:1: as today (read back a decision, then `settle`; lead the next item as its own turn).
   - group: never restate, read back, summarise or agree with what was said; answer what was asked
     with something new (an answer, a fact, what is needed, a next step) in one or two sentences;
     nothing new, say nothing. A decision is not said: `settle` without words, or nothing, since the
     state update records it (`Decided:` lines, :2675). A task given gets "Noted." at most.
   - persona `conduct.md`: "Lead a 1:1; wait in a group" drops "ends with its read-back" for a group;
     one bullet **Forward in a group** with the above; "Listen, then help make the trade-off" restates
     in a 1:1 or in writing, never in a group call.
   - the `call.addressed` judgement's inputs say "a room" when `group` came from a judged line.

No new check, gate or judgement: the split, the gate and the judgement exist; this changes which
side of the split a room falls on and the gate's lean for unnamed lines. Docs: `docs/bridges/meet.md`.

## Out of scope

A room's first lines before any is judged not to Valor (3:44 above stays a 1:1 opener); reading the
invite's attendees; Live's VAD; `JUDGE_S` itself (named lines still play when late); Zoom labels.

## Tests

- `tests/test_call.py`, fake Live and judge, today's moments with made-up words: one participant,
  first line `to_valor` then one `not_to_valor` → `group` from then; the 7:06 (unsure), 20:08 and
  21:23 (late) unnamed lines → dropped, nothing said, posted or asked; the 13:16 `ask` from a late
  unnamed turn → not done, so no answer at a pause; 22:19 named and late → plays, leaves; named and
  unsure → plays. Boundaries: two participants, unnamed follow-on unsure → dropped; true 1:1 (every
  line `to_valor`) keeps read-back instruction, answers at a pause, unnamed unsure plays; a decision
  in a group with no `settle` is still recorded from the update's `Decided:` line; `_here` and the
  instruction carry the group/1:1 rules (text present per mode). Existing tests that assumed one
  participant is always a 1:1 are updated.
- Live, `tests/test_live_replay.py` style: today's call shape as made-up lines through gemini-live-1
  as one room, twice: restatements among sounded replies (must be 0), counted by reading each.
- Live Meet with Valor's devices (`tests/test_live_meet.py` `GROUP`, two devices, and one device as a
  room), twice each: team talk with decisions made among them, three named questions. Counts:
  restatements/read-backs/summaries (must be 0), unaddressed lines (0), named questions answered with
  something new (all), decisions recorded (all). And one 1:1 run: read-backs still said.
- Build step: listen to the Drive recording at 7:06, 20:08, 21:23, 15:03 to confirm the table.
- Full suite under 5 minutes; merge; each Mac's update job; heads confirmed.
