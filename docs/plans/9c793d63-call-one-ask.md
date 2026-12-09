# Plan: call fixes 1–4 from the 8 Dec 1:1 review

Tom, #valor-dev 2026-12-09 (1796781377.231839): fixes 1–4 of task 6ad1e7938cd9's review, then he runs
a 1:1. Evidence (that task's "Evidence for the build", code at 2ea510000, same lines on main): call
329141fe28bd, 26 heard lines, 23 answers, first sound median 5.8 s, p90 8.2 s. Fixes 5–7 are out.

## Build (`core/call.py`, `persona/conduct.md`; one voice path, no flag)

1. **One ask per reply.**
   - `INSTRUCTIONS` (:677): the read-back stands alone; nothing after it in that reply. A new
     line: ask one thing per reply, the next waits for the answer.
   - **The 1:1 lead (P-038) as its own short turn.** A `settle` done in a 1:1 sets `Call.lead`.
     Two ways it is opened, whichever comes first:
     - **Quiet:** the read-back played out uncut, then `ACK_AFTER_S` with no one speaking: a turn
       `_answer(NOW_LEAD, who, ack=False)`, `who` the 1:1 person (so `_quiet` and barge-in work
       as for any reply to them, and no clip comes first). `NOW_LEAD`: open the next open topic
       from the meeting now, explained in their terms, with at most one question; none open, ask
       what to take next.
     - **They reply first** ("great", "ok", "yep"): that turn's `now` gets `LEAD_NOTE`: if their
       line only acknowledges the read-back, open the next topic as `NOW_LEAD` says; otherwise
       answer it.
     `Call.lead` clears when a later Valor turn is said uncut, when they speak over the lead
     turn, or when another person joins. Groups: unchanged, no lead.
   - `persona/conduct.md` "Lead a 1:1" (:308) and "Context first, one item at a time", and the
     P-038 paragraph in `docs/persona.md` (:538-540), are reworded to match. The assertion of the
     old wording in `tests/test_call.py` (:3883) is replaced with the new wording.
   - `UPDATE` (:788–802): "the next two open topics" becomes the next one. A topic holds one ask;
     an item with several asks is split into topics, in the order to ask them. `READ_UP` gets the
     same rule.
2. **Answer first, settle after.** `INSTRUCTIONS` (:673) says to write the read-back, then call
   `settle` in the same answer, after the words. The code already does a `settle` arriving after
   the first sound (`_turn`'s `t.committed` branch).
   - **A cut-off reply finishes its round unsaid.** Today `_cut_off` cancels the turn mid-stream,
     so a `settle` written after the words would be lost. Now it marks the turn cut: no more
     `_sentence` audio, no further rounds, no `AFTER_ACK`. Its held `settle`, `ask` and `post`
     are done; `leave` is not (item 4).
   - **The person's next turn does not wait for it.** `_commit` stops waiting on `t.after` once
     `t.after.reply` was cut, so the answer to "hold on" is not held behind the old round.
   - A turn dropped before its first sound is unchanged: it is written again from what the
     person went on to say.
   - **The backstop when the mind forgets `settle`:** the update's `Decided: #n` lines
     (`DECIDED`) record it. That path exists; it gets a test here.
3. **The acknowledgement fitted to the line.** `_turn_end` stores the heard line on the turn.
   `_short` picks its set by a rule on that text (`_ack_kind`):
   - **Filler only** ("um", "uh", "hmm", "er"; no other word): no clip.
   - **A question or challenge.** That means any of:
     - it ends in "?";
     - it opens with a wh-word;
     - it opens with "but", "I thought", "wait", "hold on", "actually" or "isn't";
     - it opens with "no" or an auxiliary, only when it also ends in "?".

     So "No, Thursday." and "Do it Friday." are decisions, and get `ACKS`. A question or challenge
     gets a thinking lead-in, `THINKS = ("Hmm, let me think…", "Hmm…", "Let me think about that…")`.
   - **Anything else:** `ACKS = ("Ok.", "Got it.", "Right.", "Sure.")`.
   - "One sec." and "Let me see." go: 8 said, 1 lookup. `HOLDS` stays. Same timing, skips,
     rotation per set, and group path.
   - **How the lead-ins trail off.** `GeminiCall.speak(text, style=None)` takes an optional
     style. With one, the contents are the TTS model's own style form, `"{style}: {text}"`, as
     Gemini's speech docs show. Only `_voice_acks` passes one, for `THINKS`: "Say this slowly,
     trailing off as if still thinking, voice not falling to a stop". The live run checks that
     each clip says only its words, transcribed, and that its pitch does not fall at the end.
   - **No second ack, only after an `ACKS` clip.** A leading "ok", "okay", "got it",
     "understood", "sure", "right", "alright" or "noted" is cut from the reply's first sentence
     when words follow it there ("Got it, Thursday it is." is said as "Thursday it is."). A first
     sentence of only that is held: it is dropped if another sentence follows, and said if the
     reply ends there. After a `THINKS` clip or no clip, nothing is trimmed ("Sure." answering
     "can you send it?" is said). The prompt alone (`ACKED`) failed 8 times.
4. **Bug: a cut-off reply never leaves.** `_leave_after` (:2242) leaves only if the turn's reply
   played out uncut (`not t.reply.dropped`). `INSTRUCTIONS` (:696): `leave` only on a goodbye or
   an ask to leave in the person's last line. A challenge, a pause, or Valor's own sense that the
   call is done is no goodbye. Committed alone first, as a bug fix with its test.

## Tests (`tests/test_call.py`, fake mind and voice, the case's moments)

- **03:55 replay**, twice:
  - **Cut after the text is done:** a challenge line; the mind writes `settle`, `leave` and a
    6.6 s reply; "Hold on, hold on" at 6.57 s. The call stays, the decision is recorded, and
    "Hold on" is answered.
  - **Cut mid-generation:** the fake mind is still streaming when the cut lands. The "Hold on"
    answer's first sound is not later than its own mind and voice allow; the old round's
    `settle` is still recorded and its later sentences are not said.
  - An uncut goodbye still leaves (the existing test holds).
- **Settle after the words:**
  - recorded with the first sound before it;
  - cut off mid-reply: recorded once, and no further round runs;
  - the mind writes the read-back and forgets `settle`: the update's `Decided: #n` line puts it
    in `decided`.
- **Lead:**
  - 1:1 settle, then 2 s quiet: one `NOW_LEAD` turn that answers the person, with no clip;
  - read-back, then "great": that turn carries `LEAD_NOTE` and opens the next item with one ask;
  - read-back, then a new question: answered, and `LEAD_NOTE` is still there;
  - the read-back is cut off: no lead turn;
  - a group, or no settle: no lead.
- **Ack by line:**
  - "what's that sheet?" and "I thought we already have this…": a `THINKS` line;
  - a bare "Um.": none;
  - "No, Thursday." and "Do it Friday.": an `ACKS` line;
  - a statement: an `ACKS` line;
  - each set's rotation never repeats a line back to back.
- **Trim:**
  - after `ACKS`, "Got it. Thursday it is." is said as "Thursday it is.";
  - after `ACKS`, a lone "Got it." is said;
  - after `THINKS`, a lone "Sure." is said;
  - with no clip, "Got it." is said.
- **Prompts:** `INSTRUCTIONS`, `UPDATE`, `READ_UP`, the persona and `docs/persona.md` carry the
  new wording; :3883's assertion follows it.
- **Existing tests:** any that assume settle-first, "One sec.", or the same-reply lead are
  updated.

## Live run and rollout

`tests/test_live_meet.py`'s 1:1 scenario, on a test Meet with Valor's second device, never a
real call. Made-up lines: two questions, a challenge, a bare "um", two decisions, a statement.
It reports:
- first-sound median and p90;
- each `THINKS` clip's transcript (only its words) and its closing pitch;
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
