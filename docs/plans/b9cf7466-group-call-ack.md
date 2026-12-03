# Plan: the fast acknowledgement in a group call, on turns judged to Valor

Tom, #valor-dev 2026-12-03 (1796258346.869729), on task b27c29b76bfb's 1:1 acknowledgement: "Group
calls are unchanged? I'd expect they get the same speed improvements". The constraint is P-049's
defect 5 (call 601475057f23, 2026-11-30): "One sec." on Valor's name said about him, then nothing.
So a group turn gets the 1:1's acknowledgement only once something fast says it is said to him.

## The measurement this rests on (observed, 2026-12-03, from this workspace)

`gemini-decision-1`, one PICK question ("is the last line said to Valor, so he should answer it
now?"; the misheard spellings named; quoting or imagining words to him counts as not), inputs the
line and the few lines before it, 16 made-up lines shaped as the recorded cases (P-049's, the
2026-12-02 "Bala" turn and its three about-him lines) plus 8 held-out ones, twice each:
latency 0.48 s median, 0.61 s p90, 0.70 s max (48 calls, the Gemini leg's `ask` called
directly, not through `JudgementPort.judge`: the port's per-leg open, the Jev fallback on an
abstain and `_record` are not in it; build step 0 measures through the port); 48 of 48 right by top label; the
highest "to him" score on a line not to him was 0.47 (and that line names no one, so it is never
asked). At a 0.7 floor about 2 of 26 lines to him fall short; they get no fast line (below).
Turn end comes about 1.4 s after the last word (call e83c4ef76ce2), so the answer is in at about
1.9 s, before the 2.0 s `ACK_AFTER_S`: the line can sound at about 2.0-2.2 s, as in a 1:1.
The other candidate, "straight on from his own answer", is not sound alone: "Logan, lunch after?"
follows his answer and is not to him (P-049's tests); the judge scored it 0.001.

## Build (`core/call.py`, the judgement port, one acknowledgement path, no flag)

0. **Measure through the port first.** The live judgement test (Tests, last item) runs before
   the wiring: its median and p90 through `JudgementPort.judge`, on a real dsn. Should the port's
   p90 exceed about 1.0 s, the plan still stands (a late answer arms late, under the same
   skips), but the live group run decides: no landing unless its first-sound median is near 2 s.
1. **A judgement task `call.addressed`** in `core/judgement_tasks.py`, beside `intake.addressed`:
   one PICK question, labels `to_valor` / `not_to_valor` (the wording measured above, as in the
   probe), inputs `line` (`name: text`) and `before` (the six lines of `Call.lines` before this turn's own
   line, which `_heard` has already appended: `self.lines[-7:-1]`), primary
   `gemini` (as `intake.addressed`, for the same reason: it answered better), floor 0.7 on both
   legs, abstain and failure `caution`. It is a label that adds a short spoken line, no gate:
   nothing that happens today is refused by it, so it is not governance (`guard: "none: a label
   that adds an acknowledgement, no gate"`). Asked through `JudgementPort.judge`, the one way the
   kernel asks a closed question, so it is metered and recorded like every other judgement.
2. **The call holds a port.** `Call` gains an optional keyword `judge=None`; `core/__main__.py`'s
   call composition passes `port()` (the existing builder). `task_id` is the call's session, `ref`
   the turn id. With no port (the existing test constructions) nothing is asked: the same as an
   abstain, only the tool-call path remains.
3. **`_turn_end`, group branch.** A turn that names him or follows straight on from his answer is
   made with `ack=True` (today only when named): `_acknowledge` at `_answer` time puts `ACKED` in
   the prompt before `_turn` builds it and sets `t.ok`. The judgement starts at the same moment
   (`_spawn`). When it comes back `to_valor`, only `_ok(t)` is called, as the 1:1 branch does after
   `_answer`, so `_ack_when_quiet` and `_short` apply
   unchanged: 2.0 s from the last audio, the same `ACKS` in turn, nothing if anyone spoke since,
   Valor is speaking, the turn before is not over, the answer's first sentence is written, the
   mind is done, or the turn was dropped; then `HOLDS` once after 6 s. A judgement that comes back
   late arms it late, under the same skips. `not_to_valor`, an abstain, a failure, or
   `TaskStopped`: no line from the judgement. The mind decides whether to answer, as today.
4. **The tool-call arming stays** (`_write` calls `_ok` on a tool call): a turn the judge missed
   but the mind takes with a lookup is acknowledged as today. A change from today: with `t.ok`
   now set on follows-only turns too, a follows-only turn whose mind calls a tool first is
   acknowledged on that call (today it gets nothing). One path, two ways in; no flag.
5. **Logs.** The per-turn timing line gains `judged` (seconds from the last audio to the answer)
   and the label; no call content.

## Out of scope

Turn-end timing, the 1:1 path, the mind's prompt and its decision to answer, turns that do not
name him or follow on (no judgement, no line), the Live session, the transcriber.

## Tests (`tests/test_call.py`, a stub port with set labels and a set delay)

- The "Bala, can you hear us?" turn (made-up words, as the existing test): judged to him, its
  acknowledgement at 2.0 s with no tool called, then the answer.
- Its three about-him lines: judged not to him: no line, and the mind still asked.
- P-049's cases: "do I message Valer and tell him...", "hey Valor, do the other thing" (to Tom),
  "Logan, lunch after?" straight on from his answer: judged not: no line. "And the paid ones?"
  straight on: judged to him: a line.
- "Logan, lunch after?" straight on from his answer, judged not to him, the mind calling no
  tool: no line. The same with the mind calling a tool first: a line (the change in step 4).
- `before` holds the lines before the turn, not the turn's own line. A `Call` with no `judge`:
  no judgement, the tool path only.
- A judgement back at 3.0 s: the line at 3.0 s; back after the answer's first sentence: none.
- Abstain, failure, a stopped task: no line from it; a tool call still arms it (P-049's test).
- Someone else talking at 2 s, the named person going on, a reply under way: no line (the
  existing skips, now with the judge).
- The holding line after a judged acknowledgement; none over others (the existing group test,
  armed by the judge instead of the lookup).
- `call.addressed` is in `TASKS`, routed gemini-first, and `ACK_AFTER_S` and `ACKS` are shared.
- **Live judgement** (`tests/test_live_call_addressed.py`, skipped unless `VALOR_LIVE=1`, spend
  marked): the real task through `JudgementPort.judge` on a real dsn, on made-up versions of the
  "Bala" turn, its three about-him lines, P-049's cases and the held-out lines of the probe.
  Asserts each label (to him at or above the floor; not to him below it) and prints the median
  and p90 latency, so the figure is reproducible when the wording changes.

## Live run, merge, rollout

`tests/test_live_meet.py` gains a group scenario: Valor's two other devices, about eight turns
to him (half with a lookup), four about him, four side talk. Printed: first sound for the turns
to him, median and p90, from the device's own audio; acknowledgements on turns not to him (must
be 0); acknowledgements begun while a device spoke. Run on `main` (before) and on the branch
(after). If either count is not 0, or the median is not near 2 s, it does not land: report with
the numbers. Then merge, roll out to the four Macs by each one's own update job
(`docs/rollout.md`), and confirm each runs the merge commit. Times and counts only, no call
content, in the repo, commits or report.
