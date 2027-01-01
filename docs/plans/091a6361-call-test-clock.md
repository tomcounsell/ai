# Call tests on a simulated clock

Task 091a636156d5. A test bug that refuses unrelated kernel merges: `tests/test_call.py`
fails at random under load, a different test each run (task ae60af4f, 2027-01-01, 1 to 6
failures a run, on base 6b8668d too).

## Cause (observed)

- The call tests run `core/call.py` on the real event-loop clock. `says`/`talk` play a
  person speaking in real time; under load the gap between their audio's end and its
  transcript passes the call's 0.3 s `QUIET_S`, so the call speaks early (ae60af4f's last
  round: `test_a_view_asked_for_…[the person goes on]`). The same holds for every
  `until`/`settle`/`sleep` a test races against the call's timers.
- The call's end runs the real `afconvert`; under load its exit sometimes never arrives
  and `finish` times out. Seen again here on main at load 6.9 (2027-01-01):
  `test_a_view_asked_for_…[a pause]` failed in `base_subprocess._wait`.

## Fix

1. **`tests/simloop.py`**: `SimLoop(asyncio.SelectorEventLoop)` whose `time()` is simulated.
   Time moves only when the loop has nothing to run and nothing outstanding; it then jumps
   to the next timer. Outstanding means: a registered fd other than the loop's self-pipe
   and open `db.listen` connections (a query in flight), an executor job, a live
   subprocess, the executor's shutdown. While anything is outstanding it blocks on real
   I/O and the clock stands still, so a slow Postgres or a starved process moves no
   simulated time. A real wait past 60 s with nothing arriving raises, naming the fds, so
   a hang fails instead of freezing. An autouse fixture wraps `db.listen` so the loop
   knows its listening connections.
   Why not the `looptime` library (rule 10): it jumps the clock after 42 idle cycles even
   with a query in flight, so a loaded Postgres would move time: the same race.
2. **The call's clock**: the tests pass `Call` its loop's clock through the `clock` parameter it
   already has, read at each call (critique: simpler than changing `core/call.py`, and a `Call`
   used after its loop closes, as `test_what_counts_as_deaf` does, sets its own). No production change.
3. **`tests/test_call.py`**: `run` runs on `SimLoop`; the three Playwright tests keep
   `asyncio.run` (a real browser is wall time). Carry ae60af4f's two test commits
   (e0ee6d3fc: the `afconvert` stand-in and the playback test on the audio clock;
   627181cdc: the fresh-turn playback test in one evaluate, the judgement wait), credited;
   if ae60af4f merges first, rebase and drop them.
4. **`tests/test_zoom.py`**: its call-driven tests (which use `talk`/`says`/`finish`) run
   on `SimLoop`; its browser tests (`chrome` fixture) stay on `asyncio.run`.

No retry, skip or longer timeout. No guard: nothing here checks, gates or refuses.

## Spike

On main plus the two carried commits: the whole file 221 passed in 47 s (load 7), and
221 passed with `-n 4` under 12 CPU burners at load 59.

## Tests

- `tests/test_simloop.py`: a wait moves the clock by what it asked, however late the wake; a blocking
  `time.sleep(0.5)` in a coroutine moves no simulated time (load moves no clock); a timer
  due during a pending socket read fires after the read, not before; an open
  `db.listen` does not stop time; a real subprocess's exit is waited for under
  `wait_for(…, 1)` however long it really takes; a wait with nothing outstanding past
  60 s real raises.
- The race as it happened: `test_a_view_asked_for_…[the person goes on]` gains a case whose
  `says` blocks the thread 0.5 s between the audio's end and the transcript; it passes.
- Proof runs, before (main) and after, each under 12 CPU burners: `tests/test_call.py`
  5 times with `-n 4`, and 3 times serially; then `tests/test_zoom.py` 3 times; then the
  full suite once (stays under 5 minutes). Before: failures counted and named; after: none.

## Out of scope

`tests/test_live_*.py` (real Gemini, real time by nature); other files' wall-clock waits;
the call's log-only `time.monotonic` durations; the gateway timing flake ae60af4f named.

Rounds: critique 1, review 1.
