# A call that hears no one: the page reads its own receivers, and the call knows when it is deaf

Task 62a8c47662a8. Case: the Captain, call fac6be4f62db, 2026-12-02 11:29-11:35 UTC, a 1:1.

## What is known (observed unless marked)

- The page had 3 live audio tracks and 0 receivers for 5 minutes, so it sent no one's audio. In the
  vendored payload, a receiver enters `receiverManager.receiverMap` only when Meet's own code calls
  `RTCRtpReceiver.getContributingSources` (vendor payload, `RTCRtpReceiverInterceptor`). Meet's 3 audio
  tracks are mixed slots, and the speaker on each is named only by those contributing sources. In this
  page Meet never made that call. Why it did not is unknown: Meet's page changed, or Meet only polls for
  the tiles it draws (assumed).
- "media connection 2" is normal: all 8 joins in the Cowboy's meet.log say connection 2. That rules out
  receivers read from a dead first connection. "Join now" is the signed-in path, as on calls that heard.
- The map from audio streams to people came through the collections channel: 0 known, then 1 after
  Tom's second device joined at 11:32. The same channel carried his typed "I hear nothing", and the
  mind answered it in the chat with "I can hear you fine, Tom". The call did not know it was deaf.
- Nothing was said aloud. The only spoken audio was the three prepared acknowledgements; the join line is
  posted. So the speaking side is untested, not proven broken.
- Rejoin, 11:35: I stopped the call and started a new one from plain ssh. Chrome over ssh cannot read the
  locked login keychain, so it dropped the call profile's cookies (the documented failure, docs/rollout.md,
  2026-11-03). The rejoin ended at Google's sign-in, and the Captain's call profile now has 0 cookies.
  A plain Chrome for the sign-in has been open on it since 11:37:47 (not mine). Someone has to sign in at
  that Mac.

## What will be built

1. **The cause: the page reads its receivers itself** (`bridges/meet/page.js`). page.js reads the audio
   receiver of every `track` event on every media connection itself, every 50 ms, through
   `getContributingSources()` while the track is live. That puts each receiver in the payload's map
   through its own interceptor, whatever Meet's UI does. This is how hearing works from now on, on every
   call, with no condition, so it is not a guard beside the old path. The vendor payload stays unmodified.
   The minute's page line keeps its counts.
2. **Reproduce and confirm on a test Meet first**, with Valor's second device, on the Cowboy (on the
   Captain if it does not reproduce and the Captain is signed in again). Run it at the current head, and
   capture whether Meet calls `getContributingSources`, the receivers, the tracks and the outputs, by
   evaluating in the test's page. Then run it with item 1 and show audio sent per person and a heard line.
   If outputs stay at 0 while receivers are now known, the stream map is the second cause. Fix it there
   too, at the same altitude, and say so.
3. **The call knows it is deaf** (Tom, 11:35 UTC; `core/call.py`, page.js). The page's report adds the
   audio arriving on its tracks (`getSynchronizationSources` levels at or above the payload's 0.01). The
   call is deaf when someone besides Valor is in it, audio is arriving, and none has reached a person for
   `DEAF_S` (30 s). A deaf call does two things:
   - It tells the mind, so a typed "can you hear me" gets the truth.
   - It posts "I can't hear anyone; rejoining", then leaves and rejoins once in the same process (leave,
     open the link, `joined`, `ready`). If the rejoined call is still deaf after `DEAF_S`, it posts "I
     still can't hear anyone, so I'm leaving; type here if you need me before I'm back", leaves, and its
     report to the thread says why.

   My choice is to rejoin once, then leave. Staying in for typed chat would keep a participant who seems
   to listen and does not. This is the call's behaviour on Tom's ask, not a gate on anything.

## Out of scope

Modifying the vendored payload. A second hearing path. Any flag keeping the old one. The speaking side,
unless the test call shows it broken. Re-signing the Captain, which needs someone at that Mac; the
delivery names it.

## Tests

- **Replay of the case** (`tests/test_call.py`, real headless Chrome, as the existing page.js test does).
  Two loopback RTCPeerConnections carry an audio track. The payload and page.js are loaded, and nothing
  calls `getContributingSources`, as in fac6be4f62db. The receiver reaches `receiverMap` within 1 s.
  It fails at the current head.
- **Deaf call:** with a stub page reporting audio arriving and none sent for a person, and someone in the
  call, the call posts the rejoin line, rejoins once, and the mind's state says it hears no one. Still
  deaf, it posts the leaving line and ends with that reason.
- **Boundaries:**
  - A call with Valor alone is not deaf.
  - A silent call, with no audio arriving, is not deaf.
  - A call that hears one person is not deaf while another is silent.
  - A call deaf for less than `DEAF_S` stays.
  - A rejoin that hears clears the deaf state.
- **Live:** the existing live Meet test, plus a run on a test Meet joined while the second device talks.
  It asserts audio for that device and a heard line within a minute.
- The full suite runs with `-n auto` in under 5 minutes.

## Rollout and report

Merge. Run `core update --wait` on each of the four Macs, each in its own GUI session's environment, never
plain ssh for anything that starts Chrome. Then report in plain lines for thread 1796211109.165389:
- what was wrong
- what changed
- what the test call proved
- whether it explains 30 Nov. That case had no page line, so the answer is likely or unproven, never
  proven.

No governance added: item 1 is the hearing path itself, item 3 is call behaviour Tom asked for, and the
page line is a log.
