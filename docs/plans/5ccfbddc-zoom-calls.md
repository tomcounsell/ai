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
  not the Meet payload. `Page.join` passes each screen by name: name field
  ("Valor Engels"), passcode screen (from the link's `pwd`; none: ends
  "the link has no passcode"), "Join", then "Join Audio by Computer" and
  unmute; then the mic fix step 1 found.
- **People.** Keyed by Zoom's own participant id (the web client's
  participant list and active-speaker tile carry a `userId` in its store or
  DOM; the build confirms which on day 1); only if neither has one, by name
  plus its order in the list. Valor's own entry is `me`.
- **Hearing.** The `zoomAudioWorklet` mix (Zoom never sends Valor his own
  voice) goes out as `PER_PARTICIPANT_AUDIO` under the person Zoom shows
  talking, through a delay line of the lag measured on day 1, so a new
  speaker's first words are tagged with their name, not the last one's.
  Loud mix while Zoom shows Valor or no one talking: under the one other
  person when there is one, else under the last other person shown
  talking (never dropped), so a person cutting in on Valor is heard and
  `BARGE_S` stops him as on Meet. Silence is not sent.
- **Deaf detection carried over.** `valorState().heard` keeps Meet's shape:
  `frames` (worklet blocks read), `unknown` (loud blocks with no one to put
  them under), `sent` per id, `packets` (audio messages on Zoom's data
  channel/WebSocket, if countable; else held equal to `frames` so only
  `unknown` drives it). `Call._deaf`, rejoin through `reopen` and
  `joined()`, and the deaf lines then work unchanged.
- **Chat, status.** Chat read from Zoom's chat panel (MutationObserver,
  sender's id) and posted by typing into it. `status`: in, lobby (waiting
  room, or "waiting for the host to start"), removed, ended, and
  `browser-off`, `encrypted`.
- **Join path.** `meet.join` (one tool, `tools/meet.py`) also takes Zoom
  links: `https://[sub.]zoom.us/j/<id>`, `/wc/join/<id>` and personal rooms
  `/my/<name>`, passcode kept; `new` stays Meet. `MeetJoin._open` skips the
  Google profile check for a Zoom link, and `Call.joined()` skips Google
  sign-in. The call opens the web-client URL; chat id and `code` are the
  meeting number (or personal-room name). `__main__._call` picks the page
  by the link. Text that names the platform says which one (`Call.kind`,
  "Meet"/"Zoom"): the decision `source`, the summary's header and facts'
  `via`, the log lines at `_deaf`/`_rejoin`/`joined`, `begin`'s and
  `entered`'s reports, and the usage text. The rest of `Call` is
  unchanged: ears, mind, voice, state, decisions, recording, summary,
  `JOIN_LINE` once, leave `EMPTY_S` after the others leave (`ALONE_S` if
  none came).
- **Plain words in the thread.** Waiting room: "I'm in the Zoom waiting
  room; the host needs to admit me," once; waiting for the host to start:
  "The Zoom meeting hasn't started yet; I'll join when the host starts it,"
  once. Either still so after `LOBBY_S` (+ `early`): ends "no one let Valor
  in". Browser join off: ends "the host has turned off joining Zoom from a
  browser, so Valor can't join". Encrypted: ends "the meeting is end-to-end
  encrypted, which Zoom doesn't allow from a browser". Each reaches the
  thread as the end reason does today.
- **Invites.** `routines/invites`: one `_link(event)` (the `hangoutLink`,
  else a Zoom link in conference data, location or description, passcode
  kept) used by both `_counts` and `_wake_text`'s "Link:" line.

## Step 3: live test (meetings Valor hosts, his own devices only)

Two or more devices, each joined under its own made-up display name (never
"Valor Engels"): a named question answered aloud, chat both ways, a
decision recorded, summary made, the leave after the others go. Interrupt
Valor mid-answer: he stops. Two people talk over each other: record which
name the words got. A speaker switch: the first second goes to the new name.

## Step 4: docs, merge, rollout

`docs/bridges/zoom.md` (what differs from Meet, the overlap behaviour, host
settings that keep Valor out); `docs/bridges/meet.md`, `core/README.md`
pointers; rollout to the four Macs per `docs/rollout.md`, checking a
headed Chrome opens from the call process on each if step 1 needs one.

## Tests (made-up names and meeting numbers)

- Link: each accepted form (us05web, vanity subdomain, `/wc/join/`,
  `/my/<name>`, passcode) maps to the web-client URL and code;
  `zoom.us.evil.com`, `http://`, a webinar link refused; Meet links and
  `new` unchanged. `MeetJoin._open` with a Zoom link and no signed-in
  Google profile opens the call.
- `page.js` in Playwright against static fixtures of Zoom's DOM and a
  fake worklet: each status (incl. host-not-started); the join screens
  (name, passcode, Join Audio by Computer); audio goes under the talking
  id, and after a switch the first second (within the delay) under the
  new one; loud mix with Valor or no one shown talking goes under the
  other person; two people with the same name stay two ids; `heard`
  counts `frames`, `unknown`, `sent`; chat in and out; people with `me`.
- `Call` with the Zoom page faked: no Google sign-in; waiting-room and
  host-not-started lines once each and the `LOBBY_S` end; `browser-off`
  and `encrypted` end reasons; join line once; leaves after the last
  other person; loud unattributed audio for `DEAF_S` rejoins through
  `reopen` and `joined()`; a decision's source says "Zoom call".
- Invites: a Zoom link in conference data, location, description each
  counts, and a Zoom-only event's wake text names that link; an event
  with neither does not count.
- Existing Meet and call suites pass unchanged.

## Out of scope / no-gos

Creating Zoom meetings for calls (`new`), Zoom's Meeting SDK or RTMS, a
paid plan or bot service, signing in to Zoom as a participant, per-person
audio. No second call stack. No client names in code, commits or docs.
This adds no check, gate or refusal: the link pattern widens an existing
target check.

## Risks and cuts

Overlap goes to whoever Zoom shows talking; one mix means two at once are one turn under one name. Hosts can block browser joins
or encrypt. Zoom may change its DOM; the fixture test pins what we read.
If 12-11 won't fit, cut in this order and say so: invites (paste the link),
chat reading (posting kept), the specific `encrypted` wording.
