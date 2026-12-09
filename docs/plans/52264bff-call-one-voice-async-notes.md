# Plan: call fixes 1–5 from the 9 Dec 1:1 review, with Tom's three points

Tom, #valor-dev thread 1796743546.072789, 2026-12-09 06:23 UTC: build 1–5 of task c5885763963d's
review, plus (A) check whether two Valor voices can overlap, (B) a thought-out opinion, not an improvised
one, (C) call notes that never hold up the talk. Case: call 5acb588089e0 (Captain, head 9c048d7f6). Fixes
6–7 are out. Builds on b62c8ba05.

## What the case shows

- **A, two voices.** The Meet page plays Valor through one Web Audio queue: each chunk starts at the end
  of the last (`bridges/meet/page.js:150-172`; Zoom's copy, `bridges/zoom/page.js:194-226`). So two
  sounds can't play at once, but two replies' chunks could alternate. Checked for that on the recording's
  Valor channel (the call process's copy of what it sent):
  - 05:08:01 and 05:08:24–29: no piece of a cut reply between a later reply's words.
  - 05:09:30–53 and 05:10:04–27: the same.
  - 05:10:44–05:11:50: the same.
  In each case the cut reply's mind had finished writing before the cut (meet.log 69, 82, 100), so no
  late audio was left to interleave. What Tom heard was replies running into each other:
  - 05:08:26: a new reply cut the 18 s answer mid-word ("would run very | I didn't quite catch that").
  - 05:09:48: "Sorry, carrying on" straight after Valor's own question.
  - The same question four times in 76 s.

  Two holes could still interleave or mix:
  - `_say` (`core/call.py:2453`) stops the playing reply without marking it dropped. A reply whose voice
    is still streaming keeps queueing chunks between the new reply's.
  - `valorStream(fresh)` forgets queued sources without stopping them, on both pages, so `valorStop`
    cannot reach them.
- **C, notes.** 24 updates ran 11.7–92.6 s (median 21.9 s) and were running 71% of the call. They never
  held up the talk: first sound was a median 4.3 s during an update (n=25) and 4.5 s outside one (n=7).
  They lagged. Each update is a Claude turn on the worker's one lane, an `ask` cancels it (:2682), and the
  voice followed a stale scripted "Ask Tom: …" for 32 s after "what do you think?". The lane change is
  for staleness and for lookups cancelling updates, not for blocking, and the report says so.

## Build (`core/call.py`, `core/__main__.py`, both `page.js`, `persona/conduct.md`, docs)

1. **One reply at a time (A and fix 1, bug commit).**
   - `_commit` waits until nothing of Valor's is playing (`self.out` over), not only `t.after`, which a
     dropped turn breaks (:1931).
   - `_quiet` counts from that moment, so the wait behind a long reply never drops the turn as "the
     moment passed". Held `settle`/`ask`/`post`/`leave` run when it commits, as now.
   - `_say` never stops Valor's own reply. A stale clip (`ack`) is dropped instead.
   - Only the person speaking cuts Valor (`_cut_off`), and a cut reply is marked dropped, so nothing more
     of it reaches the page.
   - An empty line heard while Valor speaks gets no "didn't catch that" (:1776).
   - Both pages: `fresh` keeps the earlier sources, so `valorStop` stops all queued audio.
2. **A thought-out opinion (B, fix 2).**
   - Persona "In a call" and `INSTRUCTIONS`: every question names Valor's recommendation as its default,
     and is asked once.
   - Left unanswered or talked past, Valor goes ahead on the default and says so in a line. That is
     status: no `settle`, no decision recorded, since nobody decided. A one-way door is not carried out
     on a default: it waits for its answer, as the persona's waiting rule says.
   - Asked "what do you think" or for a view: a short holding line and `ask` with `view: true`. One
     mechanism: the worker prompt (`__main__.worker`) adds, for a view, "think it through from the
     project's record, the notes and the call so far; one recommendation with its reason and case, never
     options without a pick".
   - **Only a view's answer** comes back at the next pause as a turn of its own, in a 1:1 only. It waits
     until Valor is quiet, no turn is pending, and `ACK_AFTER_S` has passed. It is not said when Valor's
     last line asked something unanswered, and the person speaking drops it before its first sound.
   - In a group, and for every other lookup, the answer opens the next reply (`say_next`). That keeps
     Tom's 2026-11-19 correction, and the comment above `SAY_ANSWER` says the view case, asked for by Tom
     on 2026-12-09, is the one exception.
   - This generalises `_lead_when_quiet`, the 1:1 pause turn, rather than adding a second one.
3. **Notes off the worker's lane (C, fix 8).**
   - `_update` runs on the call's Gemini (`call_mind_model`, metered as a turn) as its own lane: one
     running, one pending. It is asked for by `prepare()` as today and on each person's line.
   - Its prompt gets the worker's reading. `UPDATE` keeps each topic's state, one question with
     Valor's recommendation as its default, "asked" once Valor asked it, and `Decided: #n` lines.
   - It drops the case, numbers and follow-ups, and writes no line for Valor to say.
   - `STATE` gives the time it was written. `INSTRUCTIONS`: what the call said after that is newer and wins.
   - `PREP`, `prep_queued`, `_update_unless_asked` and `preparer` go, so the worker only answers questions.
   - **The loss, plainly:** mid-call notes no longer look anything up. The depth comes from the reading
     before the call (written by the worker with the workspace) and from `ask`, a view included.
   - **Before switching:** replay, outside the repo, the 9 Dec call's 24 update windows through the new
     `UPDATE` on `call_mind_model`. Count false and missed `Decided:` lines against the worker's on the same
     windows. If Gemini makes more false ones, try `summary_model`. If that is worse too, stop and ask.
4. **Words before the act (fix 3).** A round with no words, all of whose calls are `settle` or `leave`
   (:2085–2109), says the read-back as written or "Goodbye, <first name>." (or "everyone") at once. It
   takes no second model round.
5. **Filler, round two (fix 4).**
   - `ack_kind`: no clip for a greeting (adding good evening/afternoon), a goodbye (bye, goodbye, see you,
     talk soon) or a wait (hold on, hang on, one sec, wait). "hold on" leaves `ASKING`.
   - The trim also runs after `THINKS`. `ACK_LEAD` also cuts "(that) makes (complete/perfect) sense",
     "that's (really) helpful (context)" and "good point/question", with a following "and"/"so".
6. **Notes keep no repeat or superseded decision (fix 5, bug commit).** `SUMMARY_SCHEMA` requires
   `restates` (0 when new) and adds `superseded`, the recorded numbers a later recorded one corrected. The
   notes and report drop both (:3204).

## Tests (`tests/test_call.py`, fake mind and voice; the pages in real Chrome)

- **05:08:22–26 replay:** a long reply, a 0.2 s sound giving an empty line, a dropped turn between. The
  answer plays out whole and no "didn't catch that" follows.
- **The next turn:** it starts only after the reply, it survives a wait past `QUIET_WAIT_S`, and its
  held `settle` and `leave` run then.
- **Interleaving:** reply A still streaming when B is released, or cut by the person. No chunk of A
  reaches the page after B's first, or after the cut.
- **Both pages:** stream A, `fresh` B, `valorStop`: every source stops.
- **05:09:48:** a queued turn never cuts a reply ending in a question.
- **Opinion:** "what do you think?" gives a holding line and one view `ask`. Its answer comes back at a
  1:1 pause, but not after an unanswered question, while the person talks, or in a group (next reply
  then). A plain lookup's answer still opens the next reply. A question talked past records no decision.
- **Notes:**
  - an update and a worker `ask` run at once;
  - a heard line asks for an update, and requests coalesce;
  - the state shows its time;
  - the prompt has no case or follow-ups and no scripted line.
- **Words before the act:** settle-only speaks the read-back in one round. Leave-only says goodbye and
  leaves. A cut goodbye stays.
- **Filler:** the 6 misfits get no clip, questions still get `THINKS`, and the 4 second acks are trimmed.
- **Decisions:** 11 recorded, 9 restating and 1 superseded give 10 in the notes.
- Existing tests that assume `preparer`/`PREP`, `_say` cutting, or a greeting clip are updated.

## Live run and rollout

`tests/test_live_meet.py`'s 1:1 between Valor's own devices, with made-up lines: a long answer with a
short noise under it, an agreement mid-answer, a decision, "what do you think?", a goodbye. Measure:
- first-sound median and p90;
- interleaving or overlap of two replies, from the page's per-chunk schedule (must be 0);
- replies repeating a question;
- the view back as a recommendation with its reason;
- time from a decision heard to the state holding it, and the update median.

Then merge, run each Mac's own update job on the four Macs, and confirm each head.

## Out of scope

Fix 6 (an agreement or "go on" derailing an answer), fix 7 (read-backs in Tom's words), the mid-pause
lead-in, superseding a corrected decision's fact in the record, and misheard short lines (bbb3d3b7).

## Stakes and governance

This is Valor's live voice on four Macs, client calls included, and a revert undoes it. No check, gate or
guard is added: playback, the notes lane and the filler rules fix behaviour at its cause, so no grant is
needed. The repo is public, so it gets times and counts only, with no call content, and the replay stays
outside the repo.
