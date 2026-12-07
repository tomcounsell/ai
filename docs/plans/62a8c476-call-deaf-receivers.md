# A call that hears no one: find where the page loses who is speaking, fix it there, and the call knows when it is deaf

Task 62a8c47662a8. Case: one Mac, call fac6be4f62db, 2026-12-02 11:29-11:35 UTC, a 1:1.
Revision 2, after the second critique.

## What is known (observed unless marked)

- The page had 3 live audio tracks, 0 receivers and **0 known audio streams** from 11:30:13 to 11:32,
  while Tom was in the 1:1. After his second device joined, it had 1 known stream and still 0 receivers.
- The vendored payload sends a person's audio only when both of these are filled:
  - **The receiver map:** a receiver enters it when Meet's own code calls
    `RTCRtpReceiver.getContributingSources` (the `RTCRtpReceiverInterceptor`).
  - **The stream map:** `userManager.deviceOutputMap`, filled from the collections data channel's
    `deviceOutputInfoList`, maps each contributing source to a person (`getUserByStreamId`).

  Either one empty is enough to send nothing. Both were empty, so both are causes in this case until the
  evidence shows one leads to the other. One reading (assumed): Meet polls contributing sources only for
  streams it has mapped to someone, so an empty stream map also leaves the receiver map empty.
- "media connection 2" is normal: all 8 joins in the main Mac's meet.log say connection 2. "Join now" is the
  signed-in path, as on calls that heard. Both are ruled out.
- The call did not know it was deaf. Tom typed "I hear nothing", and the mind answered in the chat "I
  can hear you fine, Tom".
- Nothing was spoken aloud except the three prepared acknowledgements. The speaking side is untested, not
  shown broken.
- The rejoin at 11:35 ran from plain ssh. Chrome there cannot read the locked keychain, so it dropped the
  profile's cookies (docs/rollout.md, 2026-11-03). That Mac's call profile is signed out until
  someone signs in at that Mac.

## What will be built

1. **The evidence first** (`tests/test_live_meet.py` capture, on the main Mac with Valor's second device).
   page.js records a timeline in the page, and the test reads it with `page.evaluate`. It runs at the
   current head on a call that hears, and on one joined the way fac6be4f62db was (Valor joins first,
   the other device after, silent then talking). The timeline holds:
   - every call Meet makes to `getContributingSources`, with its first time;
   - each collections message, and whether it carried `deviceOutputInfoList`;
   - when the stream map gains each stream;
   - the `track` events and their streams.

   If it does not reproduce on the main Mac, it runs on the call's Mac once that Mac is signed in again.
   If neither can run it in this task, what ships is the receiver read, the deaf call and the rejoin.
   The empty stream map is then reported as an open cause, with its evidence.
2. **The fix, where the timeline points.** Both maps get filled from the page's own media, not from what
   Meet's UI happens to request, and on every call, with no condition and no second path:
   - **The receiver map:** page.js reads every live audio receiver's contributing sources itself every
     50 ms, whatever Meet calls. The payload keeps only the latest read per receiver, so a slower or
     one-off read would go stale as soon as the speaker changed. Reading through the payload's own
     interceptor puts each receiver in its map.
   - **The stream map:** if the timeline shows Meet sending the device outputs some other way (an RPC
     response, a resync request the payload misses), page.js reads that source into
     `userManager.updateDeviceOutputs`.

   The vendor payload stays unmodified. If the timeline shows one gap causing the other, only that one
   is fixed. The delivery says which.
3. **The call knows it is deaf** (Tom, 11:35 UTC).
   - **The reading:** `valorState()` also returns `arriving` and `sent`. The call's `watch` lane already
     reads it every `STATE_S` (2 s).
     - `arriving`: whether audio at or above 0.01 is on the live tracks, read with
       `getSynchronizationSources`.
     - `sent`: a running total of the samples sent per person since the page loaded. It is a second
       counter that is never reset, not the minute report's `samples`, which that report empties. The
       call keeps the last total it read and takes the difference.

     `Page.state` passes both through, with no new socket message. The minute's log line is unchanged.
   - **Deaf** means someone besides Valor is in the call, audio is arriving, and nothing has been sent for
     a person for `DEAF_S` (30 s).
   - **Telling the mind:** a note goes into `self.told`, the notes every turn of the mind gets: "you
     cannot hear anyone's voice; only typed chat reaches you". It is removed once audio is sent for
     someone.
   - **Rejoin once:** the call posts "I can't hear anyone, so I'm rejoining". The `watch` lane itself
     then does the rejoin, inside its own loop, so it cannot read the page's "You left the meeting" as
     the call ending, and its `SOCKET_S` clock cannot run out. The steps are `page.leave()`, opening the
     link, the existing `joined()` (with its lobby, denied and `LOBBY_S` handling), then `ready()`. After
     that the lane resets its `inside` time and its deaf clock.
     - The new document opens a new socket, which `Socket` already counts (`documents`, `up`).
     - The transcriber keeps its stream and is sent silence while the page reloads.
     - `self.leaving` is not set during a rejoin, so `joined()` runs to its end.
   - **Not let back in:** the call ends with `joined()`'s reason ("no one let Valor in" or "Valor was not
     let in"). The call's report to the asking thread carries that reason, so the thread hears it even
     though the call's chat cannot.
   - **Still deaf:** if the call is still deaf `DEAF_S` after rejoining, it posts "I still can't hear
     anyone, so I'm leaving; type in the thread if you need me". It then ends with "Valor could not hear
     anyone in the call", which its report says.

## Out of scope

Modifying the vendored payload. A second hearing path or a flag keeping the old one. The speaking side,
unless the test call shows it broken. Re-signing the call's Mac, which needs someone at that Mac; the
delivery names it.

## Tests

- **The acceptance proof is live** (`tests/test_live_meet.py`). On a test Meet, Valor joins first and the
  second device joins and speaks after it, as in the case. The page sends audio for that device, and the
  call writes a `call.heard` line from speech within 60 s. The test passes only on that device's audio
  actually sent, so a fix to the receivers alone cannot pass it while the stream map is empty. It fails at the current head if the case
  reproduces; the timeline from item 1 goes in the delivery.
- **Headless replay** (`tests/test_call.py`, real Chrome, like the existing page.js test). Loopback
  RTCPeerConnections carry an audio track. `getContributingSources` is stubbed on the prototype, before
  the payload wraps it, to return one source, and nothing in the page calls it, as in fac6be4f62db. The
  stream map is filled as the fix fills it. The test asserts that `sendPerParticipantAudio` gets samples
  for that person within 1 s. Then the stub switches to a second person's source, and within 1 s the
  samples go to the new person. Red at the current head.
- **Deaf call** (stub page states):
  - Deaf for `DEAF_S`: the rejoin line, one rejoin, and the mind's note.
  - Still deaf: the leaving line and that end reason.
  - Rejoin left in the lobby past `LOBBY_S`: it ends with "no one let Valor in".
  - During the rejoin, "You left the meeting" and the time out of the call do not end it.
  - The `sent` totals are diffed across reads, and the minute report's counts are unchanged.
  - A rejoin that hears clears the note.
  - Not deaf: Valor alone; a silent call; one person heard while another is silent; deaf for less
    than `DEAF_S`.
- The full suite runs with `-n auto` in under 5 minutes.

## Rollout and report

Merge. Run `core update --wait` on each of the four Macs, in its own GUI session's environment, never
plain ssh for anything that starts Chrome. Then report in plain lines for thread 1796211109.165389:
- what was wrong
- what changed
- what the test call proved
- whether it explains 30 Nov: that call had no page line, so the answer is "likely" or "unproven",
  never "proven"

No governance added: items 1 and 2 are the hearing path itself, item 3 is call behaviour Tom asked for,
and the timeline is test instrumentation.

## Found in the build (2026-12-02, the main Mac, test Meets)

The timeline pointed past both maps. Meet's page now takes every audio frame before the browser decodes
it (`createEncodedStreams`) and never hands it back: 0 samples decoded while about 100 KB of speech
arrived. That held headed, without `--mute-audio`, and with no Valor scripts at all. Meet never called
`getContributingSources`, and the payload's tracks carried no sources, so the 50 ms receiver read found
nothing and was dropped. The stream map filled normally once a speaking device joined. The fix:
`page.js` decodes a copy of each Opus frame with WebCodecs and sends it as the person whose stream the
frame names. The payload's per-person audio is off, so it is one path, not two.
