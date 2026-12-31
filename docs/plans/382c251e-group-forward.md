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

## The fix: two cuts of one instruction, chosen by one split (`Call.group`)

Tom, thread 1798691533.764779, 04:55 UTC: "does it make sense to bifurcate the system prompt and context
for calls that are 1:1 vs group?"; answered yes: rendered in two cuts from the same texts, no copy.

1. **The split.** `Call.group` (a property): more than one other participant, or the one participant
   has had **two** lines judged `not_to_valor` (a room: they talk to people with them). One aside in a
   true 1:1 (Tom on another app, call bc875b01ad8e) stays a 1:1; the cost, accepted: a 1:1 with two
   asides becomes a group for the rest of the call, losing the read-backs then. Taken from each
   judgement's **eventual** result (a done-callback on the judgement task in `_judge` :1958), never only
   in-time ones (8 of 26 were late here). The room count, once set, holds; a group by participants
   thinning to one is a 1:1 again (unless the room count holds). `group` replaces `len(self.present)`
   where behaviour is chosen: `_gate` (:1943), `_quiet_moment`/`_answer_when_quiet` (:2202, :2485),
   `_here` (:2849). Who is speaking (:1767) and `settle`'s `by` (:2116) stay per participant.
2. **Two cuts, one renderer.** `system(project, sheet, kind, group)` renders the instruction from shared
   text plus one mode's lines:
   - INSTRUCTIONS keeps what both share; its two mode-specific bullets (when to speak and leading;
     the decision read-back, :753, :758-763) become `ONE_TO_ONE` and `GROUP` line blocks, one of
     which `system` puts in. Group: never restate, read back, summarise, confirm or agree with what
     was said; answered, add something new (an answer, a fact, what is needed, a next step) in one or
     two sentences, else say nothing; a decision is recorded with `settle` and no words.
   - `persona/conduct.md` "In a call" is split into "In a call" (shared bullets), "In a 1:1 call"
     ("Lead a 1:1", the read-back, opening the next item, a confirming question) and "In a group call"
     (speak when addressed in a group, wait for the next item, **Forward in a group**). `ONLY` gives the
     two new sections to the call, as it does "In a call" (task bd6f7c51), so no task or chat turn
     changes; `system` reads the shared section and one mode's (`persona.section`).
   - `_here` gives who is here and, in a room, that one participant is several people.
   - "How product decisions are made" reaches calls too (`{process}`, :972, :783), with "Restate what
     you heard in their terms". The clause moves to "In a 1:1 call"; the bullet keeps "name what each
     option costs and buys, and recommend one". Chats and tasks lose the clause: written work already
     has "no restating the request" (voice.md) and read-backs stay out of Slack threads (Tom, earlier);
     named in the delivery.
   No text exists twice; `test_bloat` and a test that each cut lacks the other's lines hold it.
3. **Switching mid-call.** `self.instruction` (set once at :3260) becomes the two cuts rendered at
   the call's start; `_context` takes the one for `self.group` each time; `_show` replaces
   Live's system instruction with `send_context_update` whenever the context changes. A second person
   joining is seen on the page's next state (`STATE_S`, 2 s) and shown then; a room's second
   `not_to_valor` shows at once from the callback; a fresh or resumed session opens with the current
   cut. So the other cut reaches Live within about 2 s, before its next turn in practice.
4. **In a group, unsure is answered only when named.** Named lines play unless `not_to_valor`, as
   now. An unnamed line plays only when judged `to_valor`; unsure, failed or late drops, including a
   follow-on to his own answer (f1996893 lets an unsure follow-on play: changed, and named in the
   delivery). 1:1 unchanged.

No new check, gate or judgement: the split, the gate, the judgement and the context update exist; this
chooses texts by the split and changes the gate's lean on unnamed group lines. Docs: `docs/bridges/meet.md`.

## Out of scope

A room's first lines before two are judged not to Valor (3:44 above stays a 1:1 opener); reading the
invite's attendees; Live's VAD; `JUDGE_S` itself (named lines still play when late); Zoom labels.

## Tests

- `tests/test_call.py`, fake Live and judge, today's moments with made-up words: one participant,
  first line `to_valor`, one `not_to_valor` → still 1:1, a second → `group` (also when it
  arrives after `JUDGE_S`); a true 1:1 with one aside keeps the 1:1 cut; two participants thinning
  to one → 1:1; the 7:06 (unsure), 20:08 and
  21:23 (late) unnamed lines → dropped, nothing said, posted or asked; the 13:16 `ask` from a late
  unnamed turn → not done, so no answer at a pause; 22:19 named and late → plays, leaves; named and
  unsure → plays. Boundaries: two participants, unnamed follow-on unsure → dropped; true 1:1 (every
  line `to_valor`) keeps read-back instruction, answers at a pause, unnamed unsure plays; a decision
  in a group on an unnamed line: two participants, the decision line not to Valor, its Live turn
  dropped (its `settle` NOT_DONE), nothing said, and the decision then in `decided` from the update's
  `Decided:` line; the group cut holds no restate, read-back or summary wording from any source; each cut has its
  mode's lines and none of the other's; a switch sends the other cut in the next context update. Existing tests that assumed one
  participant is always a 1:1 are updated.
- Live, `tests/test_live_replay.py` style: today's call shape as made-up lines through gemini-live-1
  as one room, twice: restatements among sounded replies (must be 0), counted by reading each.
- Live Meet with Valor's devices (`tests/test_live_meet.py` `GROUP`, two devices, and one device as a
  room), twice each: team talk with decisions made among them, three named questions. Counts:
  restatements/read-backs/summaries (must be 0), each cut's word count, unaddressed lines (0), named questions answered with
  something new (all), decisions recorded (all). And one 1:1 run: read-backs still said.
- Build step: listen to the Drive recording at 7:06, 20:08, 21:23, 15:03 to confirm the table.
- Full suite under 5 minutes; merge; each Mac's update job; heads confirmed.
