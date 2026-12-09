# Plan: call fixes 1–5 from the 9 Dec 1:1 review, with Tom's three points

Tom, #valor-dev thread 1796743546.072789, 2026-12-09 06:23 UTC: build 1–5 of task c5885763963d's
review, plus (A) check whether two Valor voices can overlap, (B) a thought-out opinion, not an improvised
one, (C) call notes that never hold up the talk. Case: call 5acb588089e0 (Captain, head 9c048d7f6). Fixes
6–7 are out. Builds on b62c8ba05.

## What the case shows (evidence for A and C)

- **A, two voices.** The page plays Valor through one Web Audio queue. Each chunk starts at the end of the
  last one (`bridges/meet/page.js:150-172`), so no two sounds start at once. The recording's Valor channel
  shows sequential speech at every moment checked: 05:08:01, 05:08:26, 05:09:30–48 and 05:10:04–27. What
  Tom heard was Valor's replies running into each other. At 05:08:26 a new reply stopped the 18 s answer
  mid-word ("would run very | I didn't quite catch that"). At 05:09:48 a queued "Sorry, carrying on"
  restated the point right after Valor's own question. Then the question was asked four times. Two holes
  could still mix two replies:
  - `_say` (`core/call.py:2453`) stops the playing reply without marking it dropped, so any audio its
    voice still sends plays between the new reply's chunks.
  - `valorStream(fresh)` forgets the queued sources without stopping them (`page.js:152-155`), so a later
    `valorStop` cannot reach them.
- **C, notes.** 24 updates ran 11.7–92.6 s, median 21.9 s, and were running 71% of the call. They do not
  hold up talk: first sound was a median 4.3 s during an update (n=25) and 4.5 s outside one (n=7). They
  lag, though. Each update is a Claude turn on the worker's one lane, an `ask` cancels it
  (`_update_unless_asked`, :2682), and the voice followed a stale scripted "Ask Tom: …" for 32 s after
  "what do you think?".

## Build (`core/call.py`, `core/__main__.py`, `bridges/meet/page.js`, `persona/conduct.md`, docs)

1. **One voice path, one reply at a time (A and fix 1, bug commit).**
   - `_commit` waits until nothing of Valor's is playing (`self.out` over), not only `t.after`, which a
     dropped turn breaks (:1931).
   - `_say` never stops Valor's own reply. A newer answer waits for it, and a clip (`ack`) whose moment
     has passed is dropped as stale.
   - Only the person speaking cuts Valor off (`_cut_off`), and a cut reply is marked dropped, so no
     late audio from it plays.
   - An empty line heard while Valor speaks gets no "didn't catch that" (:1776).
   - `page.js`: `fresh` keeps the earlier sources in the list (it counts the new turn's played seconds
     from its own first source), so `valorStop` stops everything queued.
2. **A thought-out opinion (B, fix 2).**
   - Persona "In a call": every question names Valor's recommendation as its default. It is asked once;
     left unanswered or talked past, Valor goes ahead on the default and says so in a line.
   - Asked "what do you think" or for a view, Valor says a short holding line and calls `ask` with the
     question as a view to work out. One mechanism: the worker's prompt (`__main__.worker`) gains one
     line: for a view, think it through from the project's record, the notes and the call so far, and give
     one recommendation with its reason and case, never options without a pick.
   - A worker answer asked aloud comes back at the next pause as a turn of its own. It waits until Valor
     is quiet, no turn is pending, and `ACK_AFTER_S` has passed with no one speaking. It is not said when
     Valor's last spoken line asked something not yet answered, or when the person starts talking (their
     speech drops the turn before its first sound). Either way it stays in `say_next` for the next reply,
     as today (the 2026-11-19 correction).
   - `SAY_ANSWER`: one to three spoken sentences, the recommendation and its reason, the detail in the
     chat. Same path as `_lead_when_quiet`, generalised.
3. **Notes off the worker's lane (C, fix 8).**
   - `_update` runs on the call's own Gemini (`settings.call_mind_model`, metered like a turn) as an
     independent lane: one update running, one pending, requested by `prepare()` as today and also on
     each line heard from a person.
   - The prompt also gets the worker's reading. `UPDATE` notes a topic's question once with its default
     as Valor's recommendation, marks it asked once Valor asked it, and writes no line for Valor to say
     ("Ask Tom:", "Say:").
   - `STATE` says when it was written, and `INSTRUCTIONS` say that what the call said after that is newer
     and wins.
   - Decisions still reach the state at once through `settle`.
   - `PREP`, `prep_queued` and `_update_unless_asked` go, so the worker only answers questions.
   - `preparer` leaves `Call` and `__main__`.
4. **Words before the act (fix 3).** A round with no words, all of whose calls are `settle` or `leave`
   (:2085–2109), says the read-back (`settle`'s `readback`, as written) and, for `leave`, "Goodbye,
   <first name>." (or "everyone"). It does not take a second model round.
5. **Filler, round two (fix 4).**
   - `ack_kind` returns no clip for a greeting (adding "good evening/afternoon"), a goodbye ("bye",
     "goodbye", "see you", "talk soon") or a wait ("hold on", "hang on", "one sec", "wait"); "hold on"
     leaves `ASKING`.
   - The trim also runs after a `THINKS` clip, and `ACK_LEAD` also cuts "that makes (complete/perfect)
     sense", "makes sense", "that's (really) helpful (context)" and "good point/question", with a
     following "and"/"so".
6. **Notes keep no repeat or superseded decision (fix 5, bug commit).** `SUMMARY_SCHEMA` requires
   `restates` (0 for a new decision) and adds `superseded`, the recorded numbers that a later recorded
   decision corrected. The notes and report keep the recorded decisions minus the superseded ones, plus
   the new ones (:3204).

## Tests (`tests/test_call.py`, fake mind and voice; the page in real Chrome)

- **05:08:22–26 replay.** A long reply plays, a 0.2 s sound becomes an empty line, and a dropped turn
  sits between them. The answer plays out uncut (`played_s` whole) and no "didn't catch that" follows.
  A newer turn's answer starts only after it.
- **No mixing.** A reply stopped by the person sends no more chunks. On the page: stream A, `fresh` B,
  then `valorStop`, and every source stops. Chunks never overlap in time.
- **05:09:48.** A turn queued behind a reply that ends in a question waits for it and does not cut it.
- **Opinion.** "what do you think?" gives a holding line and one `ask`. The answer comes back at a pause as
  a turn of its own, and not when the last line asked a question or the person is talking (then it opens
  the next reply). The worker prompt carries the view line.
- **Notes.** An update runs while a worker `ask` is in flight, and neither waits on the other. A heard line
  asks for an update, and repeated requests coalesce into one pending. The state shows its time. The 9 Dec
  "Ask Tom" sequence gives a state with no scripted line (prompt wording).
- **Words before the act.** A round with only `settle` speaks the read-back with no second round; only
  `leave` speaks a goodbye and then leaves; a cut goodbye stays.
- **Filler.** Each of the 6 misfit lines (hello, "Good evening.", "Okay, bye.", "Bye.", "Hold on. Hold
  on a second.") gets no clip, and questions still get `THINKS`. The 4 second acks are trimmed, after a
  lead-in too.
- **Decisions.** 11 recorded plus 9 restating plus 1 superseded gives 10 in the notes.
- Existing tests that assume `preparer`/`PREP`, `_say` cutting, or a greeting clip are updated.

## Live run and rollout

Run `tests/test_live_meet.py`'s 1:1 on a test Meet between Valor's own devices with made-up lines: a long
answer with a short noise under it, an agreement during an answer, a decision, "what do you think?", a
goodbye. Measure:
- first-sound median and p90;
- overlap of two replies, from each reply's scheduled page intervals logged by the harness (must be 0);
- replies repeating a question;
- the opinion back as a recommendation with its reason;
- update time median.

Then merge, run each Mac's own update job on the four Macs, and confirm each head.

## Out of scope

Fix 6 (an agreement or "go on" derailing an answer: the "Sorry, carrying on" moment), fix 7 (read-backs
in Tom's words), the mid-thought-pause lead-in, superseding a corrected decision's fact in the record, and
misheard short lines (bbb3d3b7's family).

## Stakes and governance

This is Valor's live voice on four Macs, client calls included. A revert undoes it. No check, gate or guard
is added: the playback, the notes lane and the filler rules fix behaviour at its cause, so no grant is
needed. The repo is public, so it gets times and counts only, with no client names or call content.
