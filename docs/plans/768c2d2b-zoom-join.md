# Zoom join: "I'm in" only with sound, a stuck join says what Zoom shows (task 768c2d2b)

Bug fix (a commit with tests; this file is removed in the fix's commit). No new check or guard.

## What happened (observed, 2026-12-15)

Try 1 (call 3dd97f17e7ba, Tom's meeting 85210344372), Cowboy `meet.log`, the session's ledger:
the join finished at 08:37:46; `_let_in` read `in` at once (page.js `status()`: Zoom's store
`meetingJoinStatus === "joined"`, not `bHold`), so `run()` posted "I'm in" at 08:37:56,
*before* `page.ready()`. `ready()` then looked for Zoom's audio worklet node 60 times, each
round a heap-wide `Runtime.queryObjects` (~1.9 s), and raised at 08:39:40 (114 s, not 30 s).
Tom at 08:39:58: "I can't join. You have to join mine": his own meeting had no host in it.
Nothing recorded what Zoom's page showed. Leading reading (assumed): Zoom's store says joined
while the page waits on the host (not started, or join-before-host with no audio until the
host comes), and the `not-started` wording (docs/bridges/zoom.md "Not verified live") never
matched. Try 2 (host present, waiting room) worked.

Join timeline (UTC; link post, kernel hears it, chat turn starts/ends, `meet.join` effect,
Zoom join done, in, audio):

| | posted | heard | turn | turn ends | meet.join | join done | in / audio |
|---|---|---|---|---|---|---|---|
| 1 | 08:35:53 | :56 (3 s) | 08:36:42 (46 s) | :57 | 08:37:31 (34 s) | :46 (15 s) | "in" :56, audio never |
| 2 | 08:52:53 | 08:54:28 (95 s) | 08:58:45 (4 m 17 s) | :58 | 08:59:38 (40 s) | :54 (16 s, lobby) | 09:00:25 admitted, heard 09:00:30 |

Try 2's time went to the kernel before the chat turn: the link waited 95 s to be heard and
then 4 m 17 s for a turn, which came only after "What's taking so long?" arrived. Both waits
sit exactly on another task's two suite runs (08:50-08:54 base, 08:54-08:58 head). Our join
path itself (meet.join to Zoom's screen) took 15-16 s.

## Build

1. **Find the screen, live.** On Valor's own Zoom account (`VALOR_ZOOM_HOST_PROFILE`, the live
   test's host), never a client's: a meeting whose host has not started it, join-before-host
   off and on, joined by `zoom.Page` from the call profile. Record per case Zoom's store
   (`meetingJoinStatus`, `currentUser`, `bHold`), the page's words and whether the audio node
   appears. These become the fixtures for `status()`.
2. **`page.js` `status()`**: the host-not-started states read as `not-started` from what step 1
   saw (store or words), so `_let_in` waits and says `WAITING["not-started"]` in the thread.
3. **`core/call.py` `run()`**: "I'm in" is posted after `page.ready()`, so it means heard.
4. **`zoom.Page.ready()`**: looks for audio for 30 s by the clock, not 60 rounds; on failure
   it raises `Refused` naming what Zoom shows in plain words: a known status's line (waiting on
   the host, waiting room), else Zoom's visible dialog text; `run()` ends the call with that
   message (`leave(str(exc))`), so the thread line says what Zoom is waiting on instead of a
   `RuntimeError` repr; the same text goes to `meet.log`.
   A status that turns to `lobby`/`not-started` during `ready()` goes back to `_let_in`.

## Out of scope (named in the report, not fixed here)

The kernel's 95 s / 4 m 17 s wait during another task's suite, and ~35-45 s of kernel work
on each side of a chat turn. The build measures where the post-turn 34-40 s goes (memory
ingest runs inside `runs.run_turn` before effects are collected: suspected, unverified) and
reports it; the fix is its own kernel task. Wednesday's call comes through the `invites`
wake 12 minutes before the start, so these waits delay prep, not the join.

## Tests

- `test_zoom.py`, fixture pages from step 1's captures: each host-not-started state reads
  `not-started`; a real "in" still reads `in`; the waiting room still `lobby`.
- Fake-page call tests: a join whose audio never comes posts no "I'm in" and ends with Zoom's
  shown text in the thread line; a join whose audio comes posts "I'm in" after `ready()`;
  status turning `not-started` during `ready()` posts the waiting line once and joins when the
  host starts; an invited call (`starts`) posts nothing, as today; `ready()` gives up by
  clock, not by round count.
- Meet's `run()` path unchanged: its existing link test still passes with the move.
- Full suite; then live, Valor's own meetings only: host not started then starting (Valor
  waits, says so, gets audio), and a normal join with Valor heard, on the Cowboy and on the
  Captain after its update job.

## Rollout

Merge; each Mac's own update job (`core update --wait` in the kernel job's launchctl
environment, detached); confirm the Captain's head. Never interrupt a running call.
