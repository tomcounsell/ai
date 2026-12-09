# Plan: call fixes 1–4 from the 8 Dec 1:1 review

Tom, #valor-dev 2026-12-09 (1796781377.231839): fixes 1–4 of task 6ad1e7938cd9's review, then he
runs a 1:1. Case: call 329141fe28bd, 23 answers, first sound median 5.8 s, p90 8.2 s. 5–7 are out.

## Build (`core/call.py`, `persona/conduct.md`, `docs/persona.md`; one voice path, no flag)

1. **One ask per reply.** `INSTRUCTIONS` (:677): the read-back stands alone, and each reply asks one
   thing. `UPDATE` (:788–802) and `READ_UP`: the next *one* open topic, one ask per topic, an item
   with several asks split in asking order. Persona "Lead a 1:1" (:308) and "Context first",
   `docs/persona.md` :538-540 and the assertion at `tests/test_call.py` :3883 follow.
   **The 1:1 lead (P-038), its own turn.** A `settle` in a 1:1 sets `Call.lead`. While it is set:
   - after any 1:1 reply that played out uncut and `ACK_AFTER_S` of quiet, a turn
     `_answer(NOW_LEAD, who, ack=False)`, `who` the 1:1 person. `NOW_LEAD`: open the next open topic,
     explained, at most one question (none open: ask what to take next); if your last reply already
     opened it, write nothing. That turn clears `Call.lead`, spoken or silent;
   - a turn answering the person carries `LEAD_NOTE`: if their line only acknowledges the read-back
     ("great", "ok"), open the next topic as `NOW_LEAD` says; else answer it.
   A newer settle sets it again; a second person joining clears it. Groups: no lead.
2. **Answer first, settle after.** `INSTRUCTIONS` (:673): write the read-back, then call `settle` in
   the same answer. A `settle` after the first sound is already done (`_turn`'s `t.committed`
   branch). `_cut_off` no longer cancels a spoken turn: it marks it cut, and the turn ends its round
   unsaid (no more audio, no further round, no `AFTER_ACK`), doing its held `settle`, `ask`, `post`
   but not `leave`. `_commit` and `_short` stop waiting on `t.after` once its reply was cut, so the
   next turn's clip and answer are not held behind it. A mind that forgets `settle` is still recorded
   by the update's `Decided: #n` lines.
3. **The acknowledgement fitted to the line.** The heard line is kept on the turn; `_short` picks a
   set by `_ack_kind`:
   - filler only ("um", "uh", "hmm", "er"): no clip;
   - question or challenge: ends in "?", opens with a wh-word, or opens "but", "I thought", "wait",
     "hold on", "actually", "isn't"; "no" or an auxiliary only with a "?". It gets
     `THINKS = ("Hmm, let me think…", "Hmm…", "Let me think about that…")`;
   - else `ACKS = ("Ok.", "Got it.", "Right.", "Sure.")`. "One sec." and "Let me see." go (8 said,
     1 lookup). `HOLDS`, timing, skips, per-set rotation and the group path are unchanged.

   As built: no style argument. Made three times each, a spoken style ("Say thoughtfully:") was read
   aloud in 6 of 10 clips and ran 3-10 s; plain "Hmm, let me think…" and "Hmm, so…" ended no lower than
   their middle, so `THINKS` is those two. **No second ack, after an `ACKS` clip only:** a
   leading "ok/okay/got it/understood/sure/right/alright/noted" is cut when words follow it in the
   first sentence; a first sentence of only that is dropped if another sentence follows, else said.
4. **Bug: a cut-off reply never leaves.** `_leave_after` (:2242) leaves only when the reply played
   out uncut. `INSTRUCTIONS` (:696): `leave` only on a goodbye or an ask to leave in the last line.
   Its own commit, with its test.

## Tests (`tests/test_call.py`, fake mind and voice)

- **03:55 replay:** `settle` + `leave` + a 6.6 s reply, "Hold on, hold on" at 6.57 s, once with the
  text done and once mid-generation. The call stays, the decision is recorded once, the old round's
  later sentences are unsaid, and the "Hold on" turn gets a `THINKS` clip and its answer without
  waiting on the old round. An uncut goodbye still leaves.
- **Settle:** after the words, recorded; forgotten, recorded from `Decided: #n`.
- **Lead:** settle then quiet: one `NOW_LEAD` turn, no clip. Settle, "great": `LEAD_NOTE`. Settle, a
  question, its answer, quiet: one `NOW_LEAD` turn. Read-back cut, a group, or no settle: none.
- **Ack:** "what's that sheet?", "I thought we already have this…": `THINKS`. "Um.": none. "No,
  Thursday.", "Do it Friday.", a statement: `ACKS`. No line twice running in a set.
- **Trim:** after `ACKS`, "Got it. Thursday it is." says "Thursday it is."; a lone "Got it." is said.
  After `THINKS` or no clip, nothing is cut.
- Prompt and persona wording; existing tests assuming settle-first, "One sec." or the same-reply lead.

## Live run and rollout

`tests/test_live_meet.py`'s 1:1 scenario on a test Meet with Valor's second device, made-up lines
(questions, a challenge, a bare "um", two decisions, a statement), on main then on the branch:
first-sound median and p90, clips by set, replies with more than one "?", each `THINKS` clip's
transcript and closing pitch. Merge, each Mac's own update job on the four Macs, each head confirmed.

## Stakes and governance

Valor's live voice on four Macs, client calls included; a revert undoes it. No check, gate or guard
is added (the line rule picks words, the trim fixes output, the leave fix is a bug fix); no grant
needed. Public repo: times and counts only, no client names or call content.
