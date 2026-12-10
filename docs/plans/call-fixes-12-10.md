# Call fixes from the 2026-12-10 review (task d3a56b4e)

Defects from the review of call session 4ebe21f0d523 (task 03a42f68d7d3, its delivery is the
evidence; ledger rows cited, no call content here). Each is a bug-fix commit with its test, in
`core/call.py` unless named. No guard is added; nothing here is governance.

1. **A line heard under Valor's own answer is written after it, seeing it.** Cause: the turn's
   prompt (`prompt`, :2108) holds only lines said out (`_finish` appends at :2537), and `_commit`
   (:2293) then plays it straight after the answer (rows 288136, 288314, 288716; 12:52:24).
   Fix: a turn whose `after` is committed and not done (its reply is being written or played) is
   *deferred*: `_turn` waits for `after.done()` before building its prompt, so the full spoken
   (or cut) line is in "the call so far"; its `now` says it was heard while Valor spoke and to
   write nothing when it adds nothing his reply did not already answer. Such a turn gets no
   acknowledgement or hold (`ack=False`), so writing nothing plays nothing and no `AFTER_ACK` nudge.
2. **Cut off, then silent.** A cut (`_cut_off`, `BARGE_S` unchanged) of a non-acknowledgement reply
   arms a resume: once the person has been quiet `RESUME_S` (3.0 s: turn ends come 1.3-1.4 s after
   the last word) with no line heard and no newer turn, a turn `NOW_RESUME` picks up where the cut
   line (in the call so far as "spoke, cut off") stopped, in a few words, without repeating it. An
   empty turn end after a cut resumes instead of asking "didn't catch that". Any heard line cancels it.
3. **Fillers out of step.** A hold (`HOLDS`) is not said once the mind has streamed any words
   (a partial sentence counts; today only a whole first sentence stops it, :2058). A thinking
   lead-in (`THINKS`) is said when the mind's first words arrive, so it runs on into the answer;
   none by `HOLD_AFTER_S`, a hold is said instead. Acks (`ACKS`) keep their 2 s timing.
4. **Short replies, no invented estimates.** The voice says at most `SPOKEN_MOST` = 3 sentences of a
   reply (worker answers opened with count); the rest is not said and not in the call's lines, so
   "more?" gets the next part. `INSTRUCTIONS` and the persona-backed call text: replies one to three
   short sentences; a bare "okay" is not an opening for a recommendation; never a time or effort
   estimate unless asked, and then only one the record holds, with its source. `READ_UP` and
   `UPDATE` write no estimate of their own (the "about ten hours" came from the notes).
5. **Settled things asked.** `READ_UP`: an item the person already answered in writing (an email,
   the thread, a message) is status with their answer, not a question. `UPDATE`/`NOW_LEAD`: a topic
   the call has already discussed is never opened again as the next topic, decided or not.
   Prompt-only: it may not hold; verified live (below).
6. **A newer spec key breaks a running process.** Still true on main: `Spec.from_dict`
   (`core/workspace.py:222-226`) refuses unknown keys, `board.spec_of` returns None, the call says
   no decisions are open and settles with no ids. Fix: unknown keys are ignored with one log line
   naming them, so an older process reads a newer spec; `tests/test_email_cc.py:120` updated.

**Out of scope:** the transcriber reversing meaning; a name-hint bias under Valor's voice; changing
`BARGE_S`; posting cut text to the chat.

**Tests** (scripted Gemini and page, `tests/test_call.py`):
- 1: a line heard mid-answer → its mind starts only after the answer is said out, its prompt holds
  the whole answer line, no clip plays, and writing nothing plays nothing; the same under a cut
  answer holds the cut line; a line after the answer ended keeps its ack as before; a typed line
  under an answer is not deferred.
- 2: a 0.4 s sound cuts an answer, no turn end → a resume turn after `RESUME_S` with the cut line in
  its prompt; a transcribed line in that window → no resume; an empty turn end → resume, no
  "didn't catch that"; a cut acknowledgement → no resume.
- 3: mind streaming a partial first sentence at `HOLD_AFTER_S` → no hold; a question → "Hmm…" only
  when words arrive, immediately followed by the answer; nothing by `HOLD_AFTER_S` → a hold.
- 4: five sentences written → three said, the line holds three, a `settle` after the words is done.
- 6: a spec with an unknown key loads, its known keys intact, the key logged; `board.covering`
  finds it.
- Full suite under 5 minutes; then `tests/test_live_call_voice.py` run by hand with a made-up 1:1
  (a faint "mm" under an answer, a bare "Okay.", a settled topic) and its result in the delivery.

**Rollout:** after the kernel merges, `update` on the Captain, Cowboy, Pirate and the fourth Mac,
each checked at the merged commit; a call in progress is not restarted.
