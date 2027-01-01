# Zoom page tests on Chrome's audio clock, and the call-test clock merged

Task a80aadaea084, follow-up to 091a6361 (ended unmerged 2027-01-01). Tests only.

## What is known (observed, 091a6361's `.valor/runs/`, 2027-01-01/02)

- Branch `valor/091a6361` (head 11c9b42e4, base 42e878f7f = main here) puts the call tests on
  `tests/simloop.py`. Loaded full suites: branch 2 of 9 local runs plus the merge check failed
  on Zoom page tests; base 0 of 5. Fisher on 3/10 vs 0/5 is p≈0.5: not settled.
- The failing tests, all on `asyncio.run` in `tests/test_zoom.py`'s "Zoom's page in a real
  Chrome" section: `…hears_zooms_mix…` (:286), `…people_are_read…[True/False]` (:336),
  `…shown_speaking_with_no_sound…` (:381), `…valors_voice…` (:431). Three time out in
  `wait_for` (10 s wall) waiting for 3–6 chunks of ~21 ms audio each; `…valors_voice…` timed
  out in `wait_for_function(currentTime >= began + 0.3, timeout=10_000)`: Chrome's audio clock
  moved under 0.3 s in 10 s of wall.
- Their Chrome runs `--headless=new --mute-audio` (`meet.CHROME_ARGS`), so its audio clock is a
  software sink on a timer thread, which CPU load starves. The tests then measure audio
  progress against the wall clock, the same race 627181cdc removed from the Meet audio tests.
- The branch's only direct reach into those tests: `run` and two autouse fixtures
  (`listened`, `converted`) now imported into `test_zoom.py`. Neither touches Playwright's
  path (its driver is not `afconvert`). Its indirect reach: `test_call.py` now runs 29–58 s
  instead of 69–91 s, concentrating CPU while the Zoom workers' Chrome runs.

## Build

1. **Settle step 1 (measure before any fix).** Two worktrees outside `~/src/ai`, one at
   42e878f7f, one at 11c9b42e4, each with the same uncommitted probe: `wait_for` and the
   `:431` wait log test id, wall elapsed, audio-clock elapsed (`zoomNode.context.currentTime`)
   and `heard.frames` to a file. 8 full-suite runs each, alternating base/branch, each under
   091a6361's `loaded.sh` (12 CPU burners) with the merge check's own pytest command; uptime
   logged per run. Counted: runs with a Zoom page-test failure, and the audio-clock rate
   (audio s / wall s) per wait. The branch "affects them" if failures differ at p<0.05 or its
   median audio rate is below base's with non-overlapping quartiles. If it does, find the reach
   by running the branch's commits one at a time (0416b1784, 92c795502, eb370b51d, 11c9b42e4)
   and fix that in the branch, then still do step 2. If the probe shows the audio clock ran
   while chunks still did not arrive, the cause is the page or socket, not the audio clock:
   step 2 is re-planned on that evidence, not built as written.
2. **Move the page tests onto the audio clock.** `wait_for` becomes a wait on the page's audio
   clock: true as soon as the check holds; false once the audio clock has run 2 s past the
   start without it (≈95 chunks against the 3–6 asked), or once it has not moved at all in
   10 s of wall (a dead audio thread fails in today's 10 s, no later). `:431` uses it in place
   of `wait_for_function(…, timeout=10_000)`. The wall sleeps that stand for "this much sound
   has played" (`:296`, `:298`, `:379`) become waits of that much audio clock, plus
   `DELAY_MS` for the page's queue. The chat test's waits (`:478`) are untouched: no audio.
3. **Branch and merge.** Fast-forward `valor/a80aadae` to 11c9b42e4 (fetched from
   091a6361's workspace), commit step 2 (and any step-1 fix) on top, `tests/README.md`
   line if the helper is worth a line. The kernel's normal merge; nothing in `~/src/ai`.

No retries, skips, or longer timeouts: the 10 s wall bound stays, now counted only while the
audio clock stands still; a slow clock is waited out in audio time, as 627181cdc did. No guard
is added. The repository is public; tests keep made-up names.

## Tests

- The helper, unit-tested on `SimLoop` with a stand-in clock reader: an audio clock at 1/20
  of wall speed still passes a check met after 1 s of audio (30+ s of wall); a check never met
  fails after 2 s of audio; a clock that stands still fails after 10 s of wall; a check
  already true returns at once.
- The failure reproduced: the four tests with the module's Chrome started under
  `taskpolicy -b` (background QoS, a local uncommitted patch) plus the burners fail at
  11c9b42e4 and pass with step 2. If `taskpolicy` does not slow the clock enough, said so.
- After: 5 loaded full-suite runs and 5 loaded runs of `test_zoom.py`'s page tests, with
  failures named; the unloaded full suite stays under 5 minutes.

## Out of scope

The call's Chrome flags (production); `test_meet.py`'s page tests (no failure seen); other
files' wall-clock flakes (`test_serve`, `test_steering`, `test_voice` failed once each in
091a6361's runs), named in the report, not fixed.

Rounds: critique 1, review 1.
