# Zoom

Valor in a Zoom meeting as itself, a guest named by the persona ("Valor
Engels"), from a link or a calendar invite (docs/plans/5ccfbddc-zoom-calls.md;
Tom, #valor-dev, 2026-12-02). It is the Meet call (docs/bridges/meet.md)
with Zoom's page in place of Meet's: the same `meet.join`, call session and
process, Live session, state, decisions, recording and summary.
Only what differs is here. Which channels carry live audio is Tom's rule
in `persona/conduct.md` "Live audio" (Tom, 2026-12-14).

**Status.** Built and live-checked on the main Mac on 2026-12-02 against a
meeting Valor's own Zoom account hosted, with two guest devices
(`tests/test_live_zoom.py`); live-checked again on the Live voice on the
Captain on 2026-12-29 (below), after Zoom's web client changed and left
Valor deaf and unable to post on Zoom.

## What it serves

| Mechanism | Serves |
|---|---|
| `meet.join` takes Zoom links; one call stack, Zoom's page beside Meet's | Tom, 2026-12-02: a client asked to move to Zoom; one mechanism per concern |
| Joined from the account's call profile; a join Zoom takes for a bot's tried once more, then said plainly | Valor's decision on the day-1 report (2026-12-02), after 3 of about 25 test joins were refused |
| Waiting room, host not started, browser joins off, end-to-end encryption said in plain words in the thread | the plan's step 2 |

## How it works

- **Links.** `bridges.zoom.ZOOM_URL`: `https://<any>.zoom.us/j/<number>`,
  `/wc/join/<number>`, `/wc/<number>/join`; the passcode (`pwd`) kept.
  Webinars (`/w/`) and personal links by name (`/my/<name>`, which Valor's
  free account has none of to test) are refused. The call opens
  `https://app.zoom.us/wc/<number>/join?pwd=...`; its code is the number.
  No Google sign-in is checked or done. Calendar invites count a Zoom link in the event's conference data, location or
  description (`routines/invites`, `_link`), over the Meet link Google adds
  to every event made in its calendar.
- **Chrome.** The account's call profile (`Account.profile`), headless, as
  Meet's, plus Chrome's fake microphone playing silence
  (`--use-fake-device-for-media-stream=device-count=0`: no fake camera, so
  Valor's tile is his initials with the camera off; the bare flag's camera
  sent Chrome's green test pattern as his video, 2026-12-30). No script runs before Zoom's own:
  the spike's broke Zoom's audio both ways (2026-12-02).
- **Join.** "Join from browser" on a launch page, the name, "Join"; a
  screen the call handles (in, waiting room, not started, browser joins off,
  encrypted) ends the join whether the name field came or not. Zoom's
  "Automated bots aren't allowed to join this meeting" is tried once more
  from the start, then the call ends saying so (`zoom.BOT_REASON`). A
  passcode screen with none in the link ends naming it.
- **The page** (`bridges/zoom/page.js`, run after load) reads Zoom's Redux
  store, found through React's fiber on `#root`: who is here (`userId`,
  `displayName`, `bHold`; in `attendeesList.attendeesMap`, a Map, since
  Zoom's late-December 2026 web client, the `attendeesList` array before), the active speaker (`video.activeNodeId`, never
  Valor himself), the chat (`newChat.meetingChat`; Valor's own,
  `isMyMessage`, skipped) and the join state. Status: `in`, `lobby` (the
  waiting room), `not-started`, `removed`, `ended`, `browser-off`,
  `encrypted`, `bot`, `joining`. Before the join it is read from the
  screen's words; once joined, ended and removed only from Zoom's own modal
  (`.ReactModal__Content`), since the page then holds the chat, where
  anyone can type those words (a chat line ended the call, the review,
  2026-12-02). Ending a meeting for all leaves the store saying joined and
  shows "This meeting has been ended by host" in that modal; live
  (2026-12-02), Valor's page said `ended` within a second of the host ending
  it, and stayed `in` while the host typed each of those screens' words in
  the chat.
- **Sound.** Zoom decodes every person's audio into one mix in its
  `zoomAudioWorklet` node; the page finds it after the join (DevTools
  `Runtime.queryObjects`), taps its output, and sums Valor's voice into its
  input. Each chunk goes to the call's socket 150 ms after it is read,
  under the person Zoom then shows speaking (Zoom names a new speaker
  0.10 to 0.15 s after their sound, day 1); under the only other person
  when Zoom shows no one else; else under `call.UNSHOWN`, which the call
  puts under the person Valor answers while he speaks (so they can cut him
  off) and drops otherwise; it counts as no one's sound for the deaf rule.
  Zoom never sends Valor his own voice.
- **Deaf.** `heard.unknown` rises at each read where Zoom says someone
  else spoke and no loud sound went out: the call's deaf rule
  (`Call._deaf`) then rejoins once through Zoom's join, as on Meet.
- **Chat.** Posted by typing into Zoom's chat box (`zoom.CHAT_BOX`: its
  `zmkit` editor since late December 2026, ProseMirror before; its panel opened by its
  button's label, `open the chat panel...`, since a headless window hides
  Zoom's toolbar).
- **In means heard.** The call is in once Zoom says joined *and* its audio
  node is found (`zoom.Page.audio`, looked for at each read of `_let_in`);
  only then are `call.joined` written and "I'm in" posted, and `page.js`
  hears the node (`zoom.Page.ready`). Joined with no audio for `AUDIO_S`,
  the thread is told once what Zoom shows (its shown dialogs' words,
  `page.js` `shown`), and the store's join fields and a screenshot path go
  to `meet.log`; it waits as the waiting room does. On 2026-12-15 (call
  3dd97f17e7ba) Zoom's store said joined at once, "I'm in" went out, and
  the audio never came; the call then failed with an error after 114 s.
- **Waits and ends.** The waiting room, "waiting for the host to start"
  (or "the host has another meeting in progress", a free plan's host in
  another meeting) and joined with no audio
  each post one line in the thread once per join, a rejoin's again (`call.WAITING`), and last
  `LOBBY_S`, after which the call ends "no one let Valor in" (with no
  audio, `call.NO_AUDIO`: Zoom's audio never started); the join
  screen's `JOIN_S` counts from the last such wait. `browser-off` and
  `encrypted` end the call at once with their reason (`call.ENDS`), and a
  meeting already ended (an old link) or a removal shown before the join
  ends it as at a join; the end report says "could not join the Zoom".
- **Naming the platform.** Live is told it is in a live Zoom call, the
  summariser that the recording is of one, the meeting store's `meta.json`
  says "Zoom" (its notes come as the Meet call's do, a shared Google Doc
  through Yudame Tools, docs/bridges/meet.md), and the call's report gives
  settled answers `--via "zoom call"` (`call.app`, from `Call.kind`).

## Measured (2026-12-02, the main Mac, Zoom web client 7.2.10)

- Waiting room (live, 2026-12-02, through `zoom.Page`): with the host's
  waiting room on, Valor's join finished in 4.8 s on `lobby` (Zoom's store:
  joined, `currentUser.bHold`); admitted by the host, the page read
  `joining` for a second, then `in`, and Zoom's audio was ready a second
  later. The thread's line and the `LOBBY_S` end are tested on a fake page,
  not live.
- Day 1: Valor's voice reached a guest 0.40 to 0.46 s after he began, and
  a guest's reached Valor 0.31 to 0.57 s after; both transcribed whole.
  Headless the same.
- Live test, two runs (on the one mind, P-042, before the Live session): a named question answered aloud 7.1 and 7.5 s after
  it ended, a decision 8.5 and 4.8 s; the join line and a decision's read-back reached the
  guests' chat, a typed question was answered in the chat; the decision was
  recorded as a project fact; a cut-in stopped Valor mid-sentence; the
  summary was made; the call left on its own once everyone had gone.
- **Two people at once.** One mix, one name: their words are one turn
  under whoever Zoom shows speaking. In both live runs Logan asked Valor a
  question while Sam asked Logan something else, and the transcriber kept
  only Sam's words: once under Sam (Logan's question was lost), once under
  Logan (Valor answered Sam's request as Logan's).
- Bot refusals: on day 1, 3 of about 25 guest joins from fresh profiles;
  in the two live runs, none of Valor's 2 joins from the call profile and
  1 of 5 guest joins from fresh profiles. Each refused join got in on its
  next try.
- Leaving: the host closing its browser stayed in Zoom's list about three
  minutes; a person who clicks Leave is gone at once.

- Free-plan host (2026-12-15, Valor's own Basic account, us05web): the
  host's personal meeting not yet started read `not-started` from its
  words ("Waiting for the host to start the meeting"), store `init`, no
  audio; started, it was the waiting room, then in with audio 2 s after
  admitted. A scheduled meeting with "join anytime" on and no host: in,
  with audio, 3 s after the join. A link to a meeting while its host had
  another in progress: "The host has another meeting in progress", the
  page refreshing every few seconds, now read as `not-started`. None of
  these reproduced call 3dd97f17e7ba's joined-without-audio; its cause is
  not known.

## Measured on the Live voice (2026-12-29, the Captain)

Valor's Zoom account hosted on the Cowboy (silent, shown to the call as
Valor's other device); the call ran on the Captain's call profile as the
kernel runs it; two guests on fresh profiles on the Captain spoke Kokoro
voices (`VALOR_ZOOM_URL`). Four runs:

- **Run 1, before the fix: deaf and mute in chat.** Zoom's web client now
  keeps people in a Map; `page.js` read the old array, found no one, and
  put every sound under no one, so the call heard nothing for 10 minutes
  (`heard ... no one's audio`). Every chat post failed (the box is no longer
  ProseMirror), and Live was told to say the join line aloud instead.
  Fixed in `page.js` `people` and `zoom.CHAT_BOX`, with fake-page tests of
  both shapes.
- **Runs 2 to 4, after the fix; run 4 passed whole.** First sound at the
  asker after a named question: 8 of 8 answered in each, median 3.27 s and
  p90 3.44 s (run 2), median 3.12 s and p90 3.18 s (run 4); every
  heard line was put under the right guest; the join line, a typed
  question answered in the chat, and the decision's read-back reached the
  guests' chat; the decision was recorded as a project fact; the summary
  was made. Cut off by the person he answered (runs 3 and 4). Zoom refused
  1 of 7 guest joins as a bot, none of Valor's 3; the retry got in.
- **Two people at once.** Run 2: Logan's question and Sam's aside became
  one line under Logan, "who covers the invoices after this?". Run 3: only
  Sam's words, under Sam. Run 4: "Valor, could you send me the invoice
  after this?" under Sam, Logan's "Valor" joined to Sam's aside. As on the
  one mind (above): one mix, one name.
- **Someone else talking over him** cut him off as if it were the person he
  answered in run 3 (Zoom still showed that person as speaking), and did
  not in run 4.
- **The goodbye** was heard and he left on it in runs 2 and 4; in run 3
  Live returned no words for it, and he stayed while anyone was left.

## The morning of a client call on Zoom

On the Mac the project's spec names (`machine`), in this order:

1. **The code.** `ssh valor-the-captain 'cd ~/src/ai && git log --oneline -1 &&
   grep -q attendeesMap bridges/zoom/page.js && grep -q device-count=0 bridges/zoom/__init__.py && echo has-fix &&
   launchctl print gui/$(id -u)/com.valor.kernel | grep state'`: main's
   head, holding this fix, and the kernel running.
2. **The link.** The event's link as the invites routine reads it:
   `cd ~/src/ai && gws calendar events list --params '{"calendarId":"primary","timeMin":"<day>T00:00:00Z","timeMax":"<day>T23:59:00Z","singleEvents":true}' | .venv/bin/python -c 'import json,sys; from routines.invites.runner import _link; t=sys.stdin.read(); [print(e["start"], e.get("summary"), _link(e)) for e in json.loads(t[t.index("{"):])["items"]]'`.
   A Zoom link there is joined 12 minutes before the start (`WAKE`); a Meet
   link means the invite carries no Zoom link.
3. **A test Zoom on that Mac** (about six minutes, before the call's wake,
   never during it): the live test, hosted by Valor's Zoom account from the
   signed-in profile `~/Library/Application Support/valor/zoom-host`, run in
   the Mac's own session so Chrome can show its windows and `op` can read
   the Gemini key: a `launchctl bootstrap gui/$(id -u)` job running
   `cd ~/src/ai && VALOR_LIVE=1 VALOR_ZOOM_LIVE=1 VALOR_PGPORT=5433
   VALOR_TEST_DB=valor_zoomtest VALOR_ZOOM_HOST_PROFILE="$HOME/Library/Application Support/valor/zoom-host"
   .venv/bin/python -m pytest -s -p no:cacheprovider tests/test_live_zoom.py`
   (the Captain's Postgres 18 is on 5433). It passes with its `live zoom:`
   lines printed; then `dropdb -p 5433 valor_zoomtest`. Its `"video"` line
   is all `[false, false]`, and the screenshot it prints shows Valor's tile
   as his initials with the camera off, never a green test pattern.
4. **The call profile's Google sign-in** (a Meet link still needs it):
   `cd ~/src/ai && .venv/bin/python -m core meet-sign-in` says signed in.
5. **If the Zoom link comes late** (by chat or mail after the wake, or the
   call was woken with the Meet link): one call at a time per Mac, so
   `meet.join` is refused while the Meet call is open (`tools/meet.py`,
   "already in the call"), and an empty Meet is left only after `ALONE_S`
   (10 minutes) past its start. The chat's session first stops the Meet
   call's session (`valor-record act stop <call session>`; a stopped one no
   longer counts, `call.in_progress`), then asks `meet.join` with the Zoom
   link, posted in the thread where Valor said he is joining.

## Not verified live

- The `browser-off` and `encrypted` screens: their wording is assumed,
  not seen; tested on a fixture, with no name field shown too. The
  `not-started` screen was seen on a free-plan host (2026-12-15, above).
- A passcode-less link, a calendar invite with a Zoom link (the routine's
  choice is tested, not a live invite), a meeting hosted by another
  company's paid account, and a call longer than about fifteen minutes on Zoom.
- Real people on separate machines: the guests were Kokoro voices on the
  Captain itself, the host silent on the Cowboy.
- The late-link fallback (step 5): stopping a woken Meet call and joining
  the Zoom link from the chat was not run live; the refusal and the stop
  are read from the code.
- The morning test hosted on the Captain itself (step 3 above): the host
  profile was signed in there and checked, but every run here was hosted
  from the Cowboy.
- Being removed by the host: its modal's wording is assumed.
- Sound Zoom puts under no one while two or more others are here and
  Valor is silent is dropped; whether Zoom ever shows no speaker while
  someone talks to Valor in a group is not seen.
- **The call profile's Google sign-in.** After the first live run on the
  main Mac (2026-12-02) the profile had no Google cookies left, only Zoom's.
  The cause is not known: a one-minute Zoom join on a copy of the profile
  kept all 40 of Google's, and the second live run kept the sign-in (the
  live test now checks it). Google has signed this account out on other
  Macs before (2026-11-13, 2026-12-02). Signed in again with `python -m
  core meet-sign-in`; if it recurs after a Zoom call, a Meet call on that
  Mac signs in again first.
