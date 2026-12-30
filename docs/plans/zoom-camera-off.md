# Zoom: Valor joins with no camera (task f2d4807e)

**Bug.** On Zoom, Valor's video tile shows Chrome's fake-camera test pattern
(Tom, #valor-dev, 2026-12-30 03:06 UTC, with a screenshot). Cause:
`bridges/zoom/__init__.py` `ARGS` launches Chrome with a bare
`--use-fake-device-for-media-stream`, which gives Chrome a fake camera
(`fake_device_0`) as well as the fake microphone, and Zoom's join sends video.
Meet's call does not have the flag, and it clicks "Turn off camera" before it joins.

**Fix at the cause.** `--use-fake-device-for-media-stream=device-count=0`:
Chrome's fake devices with no video device. Observed here, 2026-12-30, in
headless Chrome: with the bare flag, `getUserMedia({video})` gives
`fake_device_0`; with `device-count=0` it rejects with `NotFoundError`, the
fake audio input ("Fake Default Audio Input") is still listed and returned,
and the silence file still plays. Valor then has no camera to send. Zoom shows
his name tile, as it does for any guest with no camera, and nothing in the call
can turn video back on. One flag value changes, and no click or check is added.
Clicking "Stop Video" was rejected: it depends on Zoom's labels, and the fake
camera would still be there for Zoom to switch back on.

**Out of scope.** Meet (no fake device, camera already turned off). Any
virtual camera or avatar.

**Tests.**
- `tests/test_zoom.py`, new, in the module's real Chrome launched with
  `zoom.Page.ARGS`: `enumerateDevices` lists no `videoinput`,
  `getUserMedia({video: true})` rejects, and `getUserMedia({audio: true})` still
  gives the fake input. All existing Zoom page tests still pass on the same
  Chrome: join, hearing, speaking into Zoom's node, chat.
- `tests/test_live_zoom.py` (opt-in, live): from the host's page, Valor's
  participant in Zoom's store has video off. The existing live checks stay
  as they are: a named question answered aloud, chat both ways, the leave.
- The full suite, under 5 minutes.

**Proof, live, before the call.** A test meeting hosted by Valor's Zoom
account, with his second device in the meeting. Valor's tile shows his name
with the camera off (a screenshot from the second device), and he hears,
speaks and chats as before.

**Docs.** `docs/bridges/zoom.md`: the flag's description is corrected, and the
morning checklist gets one line saying that in the test Zoom, Valor's tile
shows his name with the camera off, never the green test pattern.

**Rollout.** Merge. Then roll out to the Captain with `core update`, never
while a call is running there, and confirm that its head is the merge.
