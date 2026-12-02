# Zoom calls (task 5ccfbddc)

**Ask.** Tom, #valor-dev, 2026-12-02: a client asked to switch to Zoom.
Valor joins a Zoom meeting from a link or invite as a guest "Valor Engels"
and does what he does on Meet. Value high, appetite 5 days, test call with
Tom by **2026-12-11** (client call ~12-16). Nothing client-specific in code.

**Spike (task 4b47fc2b0069).** Zoom's web client joins signed out; its audio
is one mix decoded in the page (`zoomAudioWorklet`); names come from its
talking indicator; every page-made mic was heard as silent.

## Step 1, day 1: go or no-go, before building

On a meeting Valor hosts, with his second device. **In:** try `deviceId`
exact `"default"` answered by the virtual mic, a UA without `HeadlessChrome`,
headed Chrome, the shared payload's `BotOutputManager` mic; measure the
second device hearing a sentence and Zoom's mic meter. **Out:** worklet mix
named from the talking indicator; measure the indicator's lag, the right
name on a transcribed sentence, and the total time from someone cutting in
to Valor's voice stopping (lag + `BARGE_S`). Go: `.valor/question.md` with
the numbers (default "proceeding"); no-go: `.valor/stop.md` and stop (a paid
bot service is Tom's call, not built or signed up for).

## Step 2: build — a second page under the one `Call`

- **`bridges/zoom/`**: `Page` with Meet's interface, reusing Meet's Chrome
  and `Socket`, no vendor payload. `join` passes the name field, passcode
  (link's `pwd`), "Join", "Join Audio by Computer", unmute; a screen the
  call handles (`PAST`) ends it, name field or not.
- **`page.js`** (run after load; day 1 found Zoom's Redux store, so the
  DOM is not read). People by `userId`, Valor's own `me`. Mix sent 150 ms
  after it is read (the measured lag), under `video.activeNodeId`; with
  Valor or no one shown, under the only other person, else `UNSHOWN`. `heard` keeps Meet's shape; `packets` =
  `frames`; `unknown` +1 per read where Zoom showed another person talking
  and no loud block went out under anyone since the last read (catches a
  stuck worklet and a silent mix); `UNSHOWN` sound counts as no one's.
  Chat from the store's `newChat` and typing. `status`: in, lobby,
  `not-started`, removed, ended, `browser-off`, `encrypted`; once joined,
  ended and removed only from Zoom's modal, never the chat.
- **`core/call.py`.** `hear` maps `UNSHOWN` to `self.answering` while Valor
  speaks (so any cut-in stops him), else drops it. A join Zoom takes for a
  bot's is tried once more, then ends in plain words (Valor's decision on the day-1 report,
  2026-12-02).
  `joined()` and `watch()` handle every status: `not-started` waits like
  lobby (`LOBBY_S` + `early`); `browser-off` and `encrypted` end at once,
  "the host has turned off joining Zoom from a browser, so Valor can't
  join" / "the meeting is end-to-end encrypted, which Zoom doesn't allow
  from a browser". Waiting room and not-started each post one plain line in
  the thread once. Platform-named text uses `Call.kind` ("Meet"/"Zoom"):
  JOIN_S's end, decision `source`, summary header, `via`, log lines,
  `begin`/`entered` reports. Google sign-in skipped for Zoom.
- **Join path.** `meet.join` accepts `https://[sub.]zoom.us/j/<id>`,
  `/wc/join/<id>`, passcode kept (`/my/<name>` cut: never joined in a test); `new` stays Meet; `_open`
  skips the Google profile check for Zoom; `__main__._call` picks the page.
- **Invites.** One `_link(event)` (`hangoutLink`, else a Zoom link in
  conference data, location or description) for `_counts` and the wake's
  "Link:".

## Tests (made-up names)

Link forms accepted/refused (`zoom.us.evil.com`, `http://`, webinar) and
Meet unchanged; `_open` with a Zoom link and no Google profile. `page.js`
on Zoom DOM fixtures and a fake worklet: join screens, every status,
delayed tagging (first second after a switch to the new id), `UNSHOWN`,
same-name people as two ids, `heard` counts incl. indicator-without-audio.
Fake-page `Call`: each status in `joined()` and `watch()`, lines once,
`UNSHOWN` to `answering` stops Valor, stuck frames and silent frames with a
speaker shown each rejoin through `reopen` and `joined()`, "Zoom call" in a
decision source. Invites: Zoom link in each place counts and is the wake's
link. Existing suites pass.

## Step 3: live test (Valor-hosted, own devices, distinct made-up names)

Named question answered aloud, chat both ways, a decision, summary, the
leave; interrupt Valor mid-answer; two overlapping: which name the words got.

## Step 4: `docs/bridges/zoom.md`, merge, rollout to the four Macs
(headed Chrome from the call process on each, if step 1 needs it).

**No-gos.** No `new` Zoom meetings, SDK, RTMS, paid service, Zoom sign-in,
per-person audio, or second call stack. Adds no check or gate.
**Cuts if late, in order:** invites, chat reading, the encrypted wording.
