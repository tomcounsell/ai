# Call fixes from the 2026-12-10 review (task d3a56b4e)

Bug fixes (hard rule 9): each lands as its own commit with its test. This page exists only because
the task's stage asks for one. Evidence is task 03a42f68d7d3's delivery (call session 4ebe21f0d523);
commits cite ledger rows and times, no call content. `core/call.py` unless named. No guard is added.

1. **A line heard under Valor's answer is written after it, seeing it.** Cause: `prompt` (:2108)
   holds only lines said out (`_finish` appends at :2537), and `_commit` (:2293) plays the new turn
   straight after the answer (rows 288136, 288314, 288716; 12:52:24). Fix: a turn whose `after` is
   committed and not done is *deferred*: `_turn` waits for `after.done()` before building its prompt,
   so the whole spoken (or cut) line is in "the call so far"; its `now` adds that it was heard while
   Valor spoke, and to write nothing when his reply already answered it. It gets no clip
   (`ack=False`), so writing nothing plays nothing. A deferred turn is answered before the next topic:
   `_lead_when_quiet` does not start `NOW_LEAD` while `self.turn` is uncommitted and not dropped, it
   waits for that turn and leads only after it (the `lead` stays armed). Whether the mind really
   writes nothing for a covered line rests on the prompt: the live test (below) checks it.
2. **Cut off, then silent** (12:47:23, row 288378; `BARGE_S` unchanged). A cut answer (not a clip)
   arms a resume: its unsaid rest is kept (`reply.text` past `_cut`). After `RESUME_S` = 3.0 s of
   quiet (turn ends come 1.3-1.4 s after the last word) with no newer turn, a turn `NOW_RESUME` is
   given the unsaid rest and continues from it in a few words, without repeating what was said. An
   empty turn end, or a bare backchannel (`FILLER.fullmatch`, "mm-hmm", "go on") in that window,
   resumes instead of being answered; any other heard line cancels it and is answered as now.
3. **Fillers out of step** (12:50:35, row 288541; 12:52:24). The plain clip stays at 2 s
   (`ACK_AFTER_S`) for every kind when no words are written yet, so a question with a tool call still
   has sound at ~2 s (the silence call e83c4ef76ce2 fixed). A question whose first words are already
   in at 2 s gets `THINKS` run straight into the answer; a question still wordless at 2 s gets a plain
   `ACKS` line instead of "Hmm, so…" (which promises words at once). `HOLDS` is counted from the end of
   the clip, as now, and is not said once any words have streamed (a partial sentence counts; today
   only a whole sentence stops it, `_short` :2058).
4. **Short replies, no invented estimates** (rows of the 26 s and 16-33 s replies; "about ten
   hours"). The voice says at most `SPOKEN_MOST` = 3 sentences of a reply; the unsaid rest is kept for
   the next turn as a note like `SAID` ("you also had this to say; give it only when asked for more").
   Not capped: an `as_is` read-back or goodbye, and a turn answering an explicit ask for more or a
   catch-up (`MORE` regex: "more", "go on", "explain", "catch me up", "details"). `INSTRUCTIONS`:
   replies one to three short sentences; a bare "okay" is no opening for a recommendation; no time or
   effort estimate unless asked, and then only one the record holds, with its source. `READ_UP` and
   `UPDATE` write no estimate of their own.
5. **Settled things asked.** `READ_UP`: an item the person already answered in writing (an email, the
   thread) is status with their answer, not a question. `UPDATE` and `NOW_LEAD`: a topic the call has
   already discussed is never opened again as the next topic, decided or not. Prompt-only, so it may
   not hold; the live test checks it.
6. **A newer spec key breaks a running process.** Still true on main: `Spec.from_dict`
   (`core/workspace.py:222-226`) refuses unknown keys, `board.spec_of` returns None, the call says no
   decisions are open and settles with no ids. Fix: unknown keys are ignored with one log line naming
   them, so an older process reads a newer spec. Cost: a misspelt key is logged, not refused. The
   fixtures that relied on it, `tests/test_email_cc.py:43,120` and `tests/test_google_accounts.py:42`
   (asserted at :69, :218, :266), are broken another way (an unknown `kind`) so they still test a spec
   that does not load.

**Out of scope:** the transcriber reversing meaning; a name-hint bias under Valor's voice; changing
`BARGE_S`.

**Tests** (scripted Gemini and page, `tests/test_call.py`, `tests/test_projects.py`):
- 1: a line heard mid-answer → its mind starts only after the answer is said out, its prompt holds
  the whole answer line, no clip; writing nothing plays nothing; under a cut answer, the cut line;
  with `lead` set, the deferred turn is answered and `NOW_LEAD` comes after it, not instead; a line
  after the answer ended keeps its clip; a typed line is not deferred.
- 2: 0.4 s of sound cuts an answer, no turn end → a resume turn after `RESUME_S` whose prompt holds
  the unsaid rest; an empty turn end or "mm-hmm" in the window → resume, no "didn't catch that"; a
  real line → no resume, the line answered; a cut clip → no resume.
- 3: a question with a tool call → first sound at ~`ACK_AFTER_S` after the turn end (a plain ack);
  a question with words in at 2 s → "Hmm…" then the answer; a partial sentence streamed at
  `HOLD_AFTER_S` → no hold; nothing by then → a hold.
- 4: five sentences written → three said, the line holds three, the rest in the next turn's notes; a
  `settle` after the words is done; three `as_is` read-backs all said; "tell me more" → uncapped.
- 6: a spec with an unknown key loads with its known keys and logs the key; `board.covering` finds
  it; the two fixtures still fail to load.
- Full suite under 5 minutes. Then `tests/test_live_call_voice.py` by hand, a made-up 1:1 with a
  faint "mm" under an answer, a bare "Okay." and a topic already discussed; the delivery reports
  whether the queued reply stayed silent and the topic stayed closed.

**Rollout:** after the kernel merges, `update` on valor-the-captain, valor-the-cowboy,
valor-the-pirate and valor-the-bald, each checked at the merged commit; a call in progress is not
restarted.
