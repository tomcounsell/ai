# Zoom join: "in" only with sound, a join without sound waits and says what Zoom shows (task 768c2d2b)

Bug fix (a commit with tests; this file is removed in the fix's commit). No new check or guard.

## What happened (observed, 2026-12-15)

Try 1 (call 3dd97f17e7ba, Tom's free-plan meeting on us05web.zoom.us), Cowboy `meet.log` and
the session's ledger: the join finished at 08:37:46; `_let_in` read `in` at once (page.js
`status()`: Zoom's store `meetingJoinStatus === "joined"`, not `bHold`), so `run()` wrote
`entered()` (the record's "Valor (joined)") and posted "I'm in" at 08:37:56, *before*
`page.ready()`. `ready()` looked for Zoom's audio worklet node 60 rounds of a heap-wide
`Runtime.queryObjects` (~1.9 s each) and raised at 08:39:40 (114 s). Tom, 08:39:58: "I can't
join. You have to join mine." Nothing recorded what Zoom's page showed. Leading reading
(assumed): the store says joined while the page waits on a host who never came, and no
`not-started` wording matched. Try 2 (host present, waiting room) worked.

Join timeline (UTC):

| | posted | heard | chat turn | turn ends | meet.join | join done | in / heard |
|---|---|---|---|---|---|---|---|
| 1 | 08:35:53 | :56 (3 s) | 08:36:42 (46 s) | :57 | 08:37:31 (34 s) | :46 (15 s) | "in" :56, audio never |
| 2 | 08:52:53 | 08:54:28 (95 s) | 08:58:45 (4 m 17 s) | :58 | 08:59:38 (40 s) | :54 (16 s, lobby) | admitted 09:00:25, heard :30 |

Try 2's time was before any turn: the link reached the ledger 95 s late, at a Slack gap-fill
tick (`slack.log` 15:54:41 local), not by the socket as try 1's did in 3 s; "What's taking so
long?" too (08:56:31, heard 08:58:12, gap-fill tick 15:58:07). Then no turn for the 08:54 steer
until the next message woke one. Our join path (meet.join to Zoom's screen) took 15-16 s.

## Build

1. **Find the screen, live, as Tom's host has it.** Host: a free-plan Zoom account with Zoom's
   default meeting settings, as Tom's us05web link was (Valor's own; if that account is paid,
   its settings set to the free plan's defaults, read from Tom's link's behaviour: waiting room
   on, join-before-host off). Cases: the host has not started the meeting; started; join before
   host on. Joined by `zoom.Page` from the call profile. Recorded per case: the store
   (`meetingJoinStatus`, `currentUser`, `bHold`), the visible dialog text, a screenshot, and
   whether the audio node appears. These become `status()` fixtures.
   **If the node appears with no host** (premise wrong): the cause of try 1 is reported as not
   found, the failure path below still ships (it records the store fields, the dialog text and
   a screenshot path in `meet.log` when audio does not come), and the report does not call
   Wednesday safe on that point.
2. **`page.js` `status()`**: the host-not-started states step 1 saw read `not-started`.
3. **The audio wait is part of `_let_in`** (`core/call.py`), not an end. `ready()` becomes one
   try (`zoom.Page.audio()`: click Zoom's audio buttons, look for the node, True/False; Meet's
   `ready()` keeps its own meaning). `_let_in` returns None only once status is `in` *and* the
   audio is found. While status reads `in` with no audio for 30 s by the clock, it says once in
   the thread what Zoom shows (`WAITING["no-audio"]`: "I'm in Zoom but its audio hasn't
   started; Zoom shows: <dialog text, or 'nothing'>"), logs the store fields and a screenshot
   path, and keeps trying inside the same `LOBBY_S + self.early` budget as the waiting room.
   Only a recognised end (`ENDS`) or that budget ends it, in plain words. No `RuntimeError`.
4. **`run()`**: `entered()` and "I'm in" come after `_let_in` returns None, so both mean heard.
5. **`_rejoin()`**: goes through the same `joined()`/`_let_in`, so a rejoin landing in the
   waiting room, not-started or no audio waits and says so, or ends with its plain reason.

## Join delay: owner and record

Ours, not the call's: Slack's socket not delivering two of Tom's messages (gap fill took
them), and the chat session not stepped for the 08:54 steer. The build reads the ledger for
every message this week (sent vs heard, socket vs gap fill) and the kernel's scheduling of the
08:54 steer, and files a GitHub issue on the ai repo with those times; owner Valor, as a
kernel task of its own. Not fixed here: Wednesday's call comes from the `invites` wake 12
minutes before its start, which reads no chat message.

## Tests

- `test_zoom.py`, from step 1's captures: each host-not-started state reads `not-started`;
  "in" still `in`; the waiting room still `lobby`.
- Fake-page call tests: an invited call whose status stays `in` with no audio node until the
  host starts, then gets audio: one thread line naming what Zoom shows, no "I'm in" (invited),
  no early `entered()`, stays in the call; an asked call with no audio for the whole budget
  ends in plain words with no "I'm in"; an asked call whose audio comes posts "I'm in" after
  it; a deaf rejoin into `not-started` and into `lobby` waits and says so; a rejoin past the
  budget ends in plain words, not a `Refused` repr.
- Meet's call tests unchanged and passing. Full suite.
- Live, Valor's own meetings only: host not started then starting (Valor waits, says so, is
  heard), and a normal join, on the Cowboy and on the Captain after its update job.

## Rollout

Merge; each Mac's own update job (`core update --wait` in the kernel job's launchctl
environment, detached); the Captain's head confirmed. Never interrupt a running call.
