# Plan: call fixes 1–4 from the 8 Dec 1:1 review

Tom, #valor-dev 2026-12-09 (1796781377.231839): fixes 1–4 of task 6ad1e7938cd9's review, then he runs
a 1:1. Evidence (that task's "Evidence for the build", code at 2ea510000, same lines on main): call
329141fe28bd, 26 heard lines, 23 answers, first sound median 5.8 s, p90 8.2 s. Fixes 5–7 are out.

## Build (`core/call.py`, `persona/conduct.md`; one voice path, no flag)

1. **One ask per reply.**
   - `INSTRUCTIONS` (:677): the read-back stands alone; nothing after it in that reply. A new
     line: ask one thing per reply, the next waits for the answer.
   - **The 1:1 lead (P-038) becomes a turn of its own.** A 1:1 spoken turn that did a `settle`
     and played out uncut is followed, once the person has been quiet `ACK_AFTER_S`, by a turn
     with `now = NOW_LEAD`: open the next open topic from the meeting now, explained in their
     terms, with at most one question; none open, ask what to take next. Built on `_answer` like
     `_say_unposted`. Skipped if they spoke, a newer turn exists, the call is leaving, or more
     people joined. Groups: unchanged, no lead.
   - `persona/conduct.md` "Lead a 1:1" (:308) and "Context first, one item at a time" are reworded
     to match.
   - `UPDATE` (:788–802): "the next two open topics" becomes the next one. A topic holds one ask;
     an item with several asks is split into topics, in the order to ask them. `READ_UP` gets the
     same rule.
2. **Answer first, settle after.** `INSTRUCTIONS` (:673) says to write the read-back, then call
   `settle` in the same answer, after the words. The code already does a `settle` arriving after
   the first sound (`_turn`'s `t.committed` branch). The one new loss is a cut-off reply: today
   `_cut_off` cancels the turn mid-stream, so a `settle` written after the words would be lost.
   A cut-off spoken turn now finishes its current round unsaid: no more `_sentence` audio, no
   further rounds, no `AFTER_ACK`. Its held `settle`, `ask` and `post` are done; `leave` is not
   (item 4). A turn dropped before its first sound is unchanged: it is written again from what
   the person went on to say.
3. **The acknowledgement fitted to the line.** `_turn_end` stores the heard line on the turn.
   `_short` picks its set by a rule on that text (`_ack_kind`):
   - **Filler only** ("um", "uh", "hmm", "er"; no other word): no clip.
   - **A question or challenge** (ends in "?"; opens with a wh-word or an auxiliary; or opens
     "but", "I thought", "wait", "hold on", "no", "actually", "isn't"): a thinking lead-in,
     `THINKS = ("Hmm, let me think…", "Hmm…", "Let me think about that…")`. Each is made with a
     voice instruction to trail off, not end on a falling stop.
   - **Anything else:** `ACKS = ("Ok.", "Got it.", "Right.", "Sure.")`.
   - "One sec." and "Let me see." go: 8 said, 1 lookup. `HOLDS` stays. Same timing, skips,
     rotation per set, and group path.
   - **No second ack.** Once a short line was said, a leading acknowledgement ("ok", "okay",
     "got it", "understood", "sure", "right", "alright", "noted") is cut from the reply's first
     sentence; a sentence of only that is not said. The prompt alone (`ACKED`) failed 8 times.
4. **Bug: a cut-off reply never leaves.** `_leave_after` (:2242) leaves only if the turn's reply
   played out uncut (`not t.reply.dropped`). `INSTRUCTIONS` (:696): `leave` only on a goodbye or
   an ask to leave in the person's last line. A challenge, a pause, or Valor's own sense that the
   call is done is no goodbye. Committed alone first, as a bug fix with its test.

## Tests (`tests/test_call.py`, fake mind and voice, the case's moments)

- **03:55 replay:** a challenge line; the mind writes `settle`, `leave` and a 6.6 s reply; "Hold
  on, hold on" at 6.57 s. The call stays, the decision is recorded, and "Hold on" is answered.
  An uncut goodbye still leaves (the existing test holds).
- **Settle after the words:** recorded with the first sound before it. Cut off mid-reply: still
  recorded once. A further round is not run.
- **Lead:** 1:1 settle, then 2 s of quiet: one `NOW_LEAD` turn. Person speaks first: none. Cut
  off: none. Group: none. No settle: none.
- **Ack by line:** "what's that sheet?" and "I thought we already have this…": a `THINKS` line.
  A bare "Um.": none. A statement: an `ACKS` line. Rotation within each set never repeats
  back-to-back. "Got it. Thursday it is." after a clip is said as "Thursday it is."; "Got it."
  alone after a clip is not said; "Got it." with no clip before it is said.
- **Prompts:** `INSTRUCTIONS`, `UPDATE`, `READ_UP` and the persona carry the new wording.
- **Existing tests:** any that assume settle-first, "One sec.", or the same-reply lead are updated.

## Live run and rollout

`tests/test_live_meet.py`'s 1:1 scenario, on a test Meet with Valor's second device, never a
real call. Made-up lines: two questions, a challenge, a bare "um", two decisions, a statement.
It reports:
- first-sound median and p90;
- filler clips said, by set;
- replies with more than one "?".

The before run is on main, the after on the branch. Then merge, run each Mac's own update job
on the four Macs, and confirm each head. Times and counts only.

## Out of scope

Fixes 5–7, the transcriber's turn end, group turn-taking, and whether to answer a bare "um" at all
(it gets no clip; the mind still decides).

## Stakes and governance

This is the live voice in every client call, on four Macs; a revert undoes it. No check, gate or
guard is added: the line rule picks words, the ack trim fixes output, and the leave fix is a bug
fix. No grant needed. The repo is public: no client names or call content.
