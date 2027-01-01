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
  software sink on a timer thread, which CPU load starves. The tests measure audio progress
  against the wall clock.
- The branch's stated reach (11c9b42e4's own message): `SimLoop` run flat out saturated the
  cores and starved the real-Chrome Zoom tests beside it, so it was changed to wait for real.
  `test_call.py` still runs 29–58 s instead of 69–91 s: run time and CPU concentration are the
  suspect. Its direct reach, `run` and the autouse `listened`/`converted` imported into
  `test_zoom.py`, touches no Playwright path.

## Build

1. **Measure first.** Two worktrees outside `~/src/ai`, at 42e878f7f and 11c9b42e4, with the same
   uncommitted probe: each `wait_for` and the `:431` wait log test id, wall elapsed, audio-clock
   elapsed (`zoomNode.context.currentTime`), `heard.frames`, and which other test files were
   running on other workers at the time (the pytest-xdist log). 8 loaded full suites per side,
   alternating, with 091a6361's `loaded.sh` (12 CPU burners), the merge check's pytest command,
   and uptime per run. **The audio-clock rate decides** (audio s / wall s per wait, and whether
   its lows line up with `test_call.py` running): the branch affects them if its median is below
   base's with non-overlapping quartiles, or its lows line up with `test_call.py` and base's do
   not. Failure counts are reported, but at 8 per side only about 0/8 against 5/8 reaches p<0.05
   (091a6361's rate gives about 0/8 against 3/8, p≈0.2), so a count that is not significant is
   not read as "no effect". If the branch affects them, find the commit in branch order
   (eb370b51d, 92c795502, 0416b1784, 4bb609057, 11c9b42e4; 7d86ef809 is the plan only), fix it
   there, and still do step 2. If the probe shows the audio clock ran at speed while chunks
   still did not arrive, the cause is the page's main thread or the socket: step 2 is
   re-planned on that evidence, not built as written.
2. **The page tests wait on the audio clock: a new helper**, not a copy of 627181cdc. That
   commit, which is on ae60af4f's unmerged branch and reaches this one as 92c795502, reads the
   audio-clock ends inside one evaluate and has no bounded wait. `wait_for` returns true as soon
   as the check holds. It returns false only when **both** 10 s of wall and 2 s of audio clock
   have passed (about 95 chunks against the 3–6 asked), or when the audio clock has not moved in
   10 s of wall. 10 s of wall stays the floor, as today. The bound stretches only while the clock
   lags: a starved main thread or socket on a clock at full speed still has its 10 s. `:431`
   uses the helper in place of `wait_for_function(…, timeout=10_000)`. The wall sleeps that stand
   for "this much sound has played" (`:296`, `:298`, `:379`) become waits of that much audio
   clock, then `DELAY_MS` of wall for the page's queue. The chat test (`:478`) is untouched: it
   has no audio.
3. **Branch and merge.** Rebase this branch's plan commits (b627cf397 and this revision) onto
   11c9b42e4, fetched from 091a6361's workspace, so `valor/a80aadae` is 091a6361's commits, then
   the plans, then step 2 (and any step-1 fix). Add a `tests/README.md` line if the helper
   earns one. The kernel's normal merge; nothing committed in `~/src/ai`.

No retries, skips, or shorter or longer wall timeouts. The 10 s floor stays and stretches only
in audio time while Chrome's clock lags. No guard is added. The repository is public, so tests
keep made-up names.

## Tests

- The helper, unit-tested with a stand-in clock reader:
  - clock at full speed, check met at 5 s of wall: passes (the floor holds);
  - clock at 1/20 speed, check met after 1 s of audio (20 s of wall): passes;
  - never met at full speed: fails at 10 s of wall;
  - never met at 1/20 speed: fails at 2 s of audio;
  - clock standing still: fails at 10 s of wall;
  - check already true: returns at once.
- The failure reproduced: the module's Chrome started under `taskpolicy -b` (background QoS, a
  local uncommitted patch) plus the burners. The four tests fail at 11c9b42e4 and pass with
  step 2. If `taskpolicy` does not slow the clock enough, the report says so.
- After: 5 loaded full suites and 5 loaded runs of `test_zoom.py`'s page tests, failures named;
  the unloaded full suite stays under 5 minutes.

## Out of scope

The call's Chrome flags (production); `test_meet.py`'s page tests (no failure seen); other
files' wall-clock flakes (`test_serve`, `test_steering`, `test_voice` failed once each in
091a6361's runs), named in the report, not fixed.

Rounds: critique 1, review 1.
