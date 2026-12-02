# Zoom calls (task 5ccfbddc)

**Ask.** Tom, #valor-dev, 2026-12-02: a client asked to switch to Zoom; Valor
needs Zoom support, tested before their next call (about 2026-12-16).
**Reading:** Valor joins a Zoom meeting from a link or an invite, as a guest
named "Valor Engels", and does there what he does on Meet: hears people by
name, speaks, reads and posts in the meeting chat, records for the summary,
leaves at the end. Nothing client-specific in the code (the repo is public).

**Job.** Tom, or a client on Zoom, has Valor on the call as project manager
without moving the call to Meet. Doing nothing: that client's calls go on
without Valor. Value high, appetite medium (5 working days), ready for a test
call with Tom by **2026-12-11**.

**Spike (task 4b47fc2b0069).** Zoom's web client in Chrome joins signed out,
reCAPTCHA passed on every join of more than a dozen. Its audio comes over
its own WebSockets/data channel, decoded in the page, one mixed stream
(`zoomAudioWorklet`), not per person. Speaker names are in its "is talking"
/ active-speaker display. Zoom heard every page-made mic as silent.

## Step 1, day 1: go or no-go (before anything else is built)

On a meeting Valor hosts (his free account, `spike/zoom/host-profile`) with
his second device:
- **In (Valor heard):** test, one at a time, (a) `getUserMedia` answered
  for `deviceId: {exact: "default"}` and every constraint shape Zoom asks,
  with `enumerateDevices` listing the virtual mic as `default`; (b) the user
  agent without `HeadlessChrome`; (c) headed Chrome; (d) the shared
  payload's `BotOutputManager` mic Meet speaks through. Measure: the second
  device hears a spoken sentence, and Zoom's own mic meter moves.
- **Out (Valor hears):** read the mix from `zoomAudioWorklet`, name it from
  the active-speaker display; measure a sentence from the second device
  transcribed with the right name, and the lag of the name change.

The build stage reports what it measured in `.valor/question.md` (go, with
default "proceeding") or, on no-go, `.valor/stop.md` and stops. The
fallback (a paid meeting-bot service) is Tom's and is not built or signed up for.

## Step 2: the build (one call stack; the page is the only new part)

- **`bridges/zoom/`**: a `Page` with Meet's `Page` interface (`open`,
  `reopen`, `join`, `ready`, `state`, `post`, `stream`, `stop`, `leave`,
  `close`, `profile`) and `page.js`. It reuses Meet's `Socket` and the
  vendored `shared_chromedriver_payload.js` (socket client, virtual mic),
  not the Meet payload. `page.js`: the mic fix step 1 found; the worklet's
  mix sent as `PER_PARTICIPANT_AUDIO` under the person Zoom shows talking
  (silence or nobody shown: not sent); chat read from Zoom's chat panel
  (a MutationObserver) and posted by typing into it; people from the
  participants list (id = name, Valor's own marked `me`); `status`
  in/lobby/removed/ended, plus `browser-off` and `encrypted`.
- **Join path.** `meet.join` (one tool, `tools/meet.py`) also takes Zoom
  links: `https://[sub.]zoom.us/j/<id>` and `/wc/join/<id>`, passcode kept;
  `new` stays Meet. The call opens the web-client URL; chat id is the
  meeting number. `core/call.py` picks the page by the link
  (`__main__._call`) and skips Google sign-in for Zoom in `joined()`; its
  usage text names Zoom. The rest of `Call` is unchanged: ears, mind,
  voice, state, decisions, recording, summary, `JOIN_LINE` once, leave
  `EMPTY_S` after the others leave (and `ALONE_S` if none came).
- **Plain words in the thread.** Waiting room: one line, "I'm in the
  Zoom waiting room; the host needs to admit me," posted once; still there
  after `LOBBY_S`, the call ends "no one let Valor in". Browser join off:
  ends "the host has turned off joining Zoom from a browser, so Valor can't
  join". Encrypted: ends "the meeting is end-to-end encrypted, which Zoom
  doesn't allow from a browser". Each reaches the thread as the end reason
  does today.
- **Invites.** `routines/invites` counts an event whose Zoom link is in its
  conference data, location or description, as it counts a `hangoutLink`.

## Step 3: live test (meetings Valor hosts, his own devices only)

Two or more devices: a named question answered aloud, chat both ways, a
decision recorded, summary made, the leave after the others go. Two people
talk over each other: record which name the words got.

## Step 4: docs, merge, rollout

`docs/bridges/zoom.md` (what differs from Meet, the overlap behaviour, host
settings that keep Valor out); `docs/bridges/meet.md`, `core/README.md`
pointers; rollout to the four Macs per `docs/rollout.md`, checking a
headed Chrome opens from the call process on each if step 1 needs one.

## Tests (made-up names and meeting numbers)

- Link: each accepted form (us05web, vanity subdomain, `/wc/join/`,
  passcode) maps to the web-client URL and meeting number; `zoom.us.evil.com`,
  `http://`, a webinar link refused; Meet links and `new` unchanged.
- `page.js` in Playwright against a static fixture of Zoom's DOM: each
  status string; the talking name switches the id audio goes out under;
  no one shown talking sends nothing; a chat message arrives as `chat`; a
  post lands in the box; people list with `me`.
- `Call` with the Zoom page faked: no Google sign-in; waiting-room line
  posted once and the `LOBBY_S` end; `browser-off` and `encrypted` end
  reasons; join line once; leaves after the last other person.
- Invites: Zoom link in conference data, location, description each count;
  an event with neither does not.
- Existing Meet and call suites pass unchanged.

## Out of scope / no-gos

Creating Zoom meetings for calls (`new`), Zoom's Meeting SDK or RTMS, a
paid plan or bot service, signing in to Zoom as a participant, per-person
audio. No second call stack. No client names in code, commits or docs.
This adds no check, gate or refusal: the link pattern widens an existing
target check.

## Risks and cuts

Overlap goes to whoever Zoom shows talking. Hosts can block browser joins
or encrypt. Zoom may change its DOM; the fixture test pins what we read.
If 12-11 won't fit, cut in this order and say so: invites (paste the link),
chat reading (posting kept), the specific `encrypted` wording.
