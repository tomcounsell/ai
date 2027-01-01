# Google Meet

Valor in a Google Meet call as itself (docs/plans/meet.md): asked for in a
project's chat, a group or a DM, it joins first and reads up on the topic while it joins, posts
the link in that thread once it is in,
speaks from one Gemini Live session (`gemini-live-1`: it hears, answers and
speaks; task f65b0b74) when it is addressed, says a worker's answer to a question asked
aloud, posts in the call's chat only what is typed there or asked to be
there, copies each answer to the thread, and when the call ends Gemini summarises the recording, Yudame Tools puts
the notes in Drive as a shared Google Doc, and the asking chat posts its link there.

A Zoom meeting is the same call on Zoom's page: [zoom.md](zoom.md).

Which channels carry live audio, and what a phone line would take, is
Tom's rule in `persona/conduct.md` "Live audio" (Tom, 2026-12-14).

**Status.** Built: `meet.join` (`tools/meet.py`), the call session and its
end (`core/call.py`), the call's process (`python -m core call SESSION`),
and the page (`bridges/meet/`). Live-checked on the main Mac on 2026-10-31
against a new Meet with a second device of Valor's account
(`tests/test_live_meet.py`).

## What it serves

| Mechanism | Serves |
|---|---|
| `meet.join` offered to group chats and to DMs a project spec takes; the call has the asking chat's project, room and ceiling | Tom's scope (2026-10-27): with that chat's access; 2026-12-31: "To the extent a DM chat is tied to a project, users should be able to have a call same as if it was requested in the respective projects Ops group channel" |
| Every word said or posted is a `meet.say` or `meet.send_message` effect on the call's session; each written answer's thread copy is the chat's own send | Constraint "Bounded authority, metered spending"; Tom (2026-10-31): written answers in the call and in the thread |
| The call's end written once, by its process or by the kernel's sweep | Constraint "Reliable stop, recovery, and correction" |
| Tom's read-backs answer his decisions through the asking chat's session, with no 👍 in chat, 1:1 or group | Tom, 2026-11-25: "Meets display name is trustworthy enough for our purposes" (after a 1:1 call's 👍 held a build 28 minutes) |

## The pieces

- **`meet.join`** (`act`), a group chat session's or a project DM's: target a Meet link, a
  Zoom meeting link ([zoom.md](zoom.md)), or
  `new` (`gws meet spaces create`, open to anyone with the link), payload
  the thread asked in (`reply_to`, `topic_id`), `prep`, the session's
  notes on the topic, and optionally `account`, the Google account to join
  as (else the project's `google`, else Valor's own). The asking session first answers the ask in its
  thread with one line, "Starting a call, link in a moment", and requests
  `meet.join` in the same turn, its notes from what it already holds; the
  call's worker reads up while Valor joins, and its reading becomes the
  first topics of the call's state (`Call._read_up`; Tom, 2026-11-16, P-033;
  `skills/sdlc/converse.md` **Calls.**). It opens the call session (channel `meet`, chat id
  the meeting code), reports to the asking session that Valor is joining
  (naming the call session, so the chat can stop or steer it, with no
  link) and starts the call's process. Neither that report nor the
  request's result carries the link: once Valor is in (`call.entered`,
  with `call.joined`) the call's process posts "I'm in: <link>" in the
  asking thread itself (an invited call's own post already has it) and
  writes the `link` report saying so, and a call Valor never got into
  ends saying why and not to post the link (Tom, 2026-11-13: "don't share
  a meet link if it doesn't work!").
- **The call's process** holds `meet:call:<session>` and
  `run:<session>`. One Gemini Live session (`settings.call_model`,
  `gemini-live-1`, task f65b0b74; Tom, 2026-12-29: "rebuild it on Google's
  latest live models") hears, decides when to answer and speaks in Valor's
  voice (`settings.call_voice`, Alnilam), replacing the one mind (P-042:
  Gemini's transcriber, a text model and Gemini's voice). On the 2026-11-25
  client call replayed into each (`tests/test_live_replay.py`), it answered
  about 1.1 s after the last word where the one mind took about 4.3 s, and
  re-asked fewer decided items; `gemini-live-duplex-1` spoke over the person
  more (3 to 5 times a run, against 0 to 2). At Live's default end of turn
  it began answering inside mid-thought pauses of 1.0 and 1.4 s, so a turn
  ends after `END_SILENCE_MS` (1.8 s) of quiet: none of those pauses cut,
  about 2 s from the last word to the reply.
  Everyone's audio is mixed to 16 kHz and streamed to it (`live_config`:
  its transcripts both ways, what it hears hinted English and told the
  names "Valor" and "Yudame", compression so it outlasts its 15 minutes,
  resumption from its handle; the key in `google-key`). Each person's
  sound reaches it only while they speak (`call.mixed`: from a frame over
  `SPEAKING` until `HOLD_S` after their last): faint talk under it from the
  others, summed in, kept an end of turn from ever coming (2026-11-18).
  When Live says it is going away, or the connection drops, the session is
  resumed with its handle; a handle it refuses opens a fresh session told
  the call so far (`FRESH`). Two failed opens in a row post one line and
  leave. Google refusing the key (`call.key_refused`: a 402, its spending
  cap, or a day's or month's quota) is not a drop: it posts
  `REFUSED_LINE` once (no summary can be made; the cap is raised at
  ai.studio/spend) and leaves with `REFUSED_REASON`, which the ended
  report gives (call 963b41414886 promised a summary that could not come,
  2026-11-30).
  What Live heard is one `call.heard` row once it begins a reply, at a
  change of speaker (`CHANGE_S`, once Live's transcript has caught up,
  `LAG_S`: three people talking back to back were one line under one of
  them, the live group test, 2026-12-29), or once everyone has been quiet
  `STRETCH_S` (3 s) with none, said by whoever spoke most in it; the reply
  answers the last line's speaker. A worker's answer that comes while a
  reply is under way is said at the next pause: only a reply begun after
  Live was told it counts as giving it. Live decides when to answer, told: with
  one other person here, all they say, except what they plainly say to
  someone else (told it was all his, the mind argued that aloud for two
  minutes, call bc875b01ad8e, 2026-12-02); in a group, what names him or
  follows straight on from his answer (`Call._here`); a single participant who
  is a room (`Call.group`) is told it is several people, a group. Whether a reply it
  began sounds is the call's (`Call._gate`), from the words, never from who
  spoke, as a room around one microphone is one participant (Tom,
  2026-12-30): Live answered four lines of a group call none of which were
  to him, its instruction unheeded, and he was asked to leave (call
  a2d4eca19d19, 2026-12-30). In a group a line naming him (misheard too) or
  the answered person's first line straight after his answer is judged
  (`call.addressed`, `Call._judge`); any other is dropped. With one
  participant every line is judged. Judged not to him, the reply is
  dropped before a sound; unsure, failed or later than `JUDGE_S` (2 s), it
  sounds in a 1:1 or when the line named him, and is dropped in a group
  (`Call.group`): two or more others, or one participant with two lines
  judged not to him, whenever each judgement finished (a room: the team
  around Tom's microphone ran as a 1:1, and three restatements no one
  asked for sounded, one unsure and two late, call 336ed64467f1,
  2026-12-31; one aside leaves a 1:1 one). In a group a worker's answer
  waits to be asked for, never said at a pause. A reply begun with nothing
  said since Valor last spoke (his own post in the chat is not speaking)
  waits `LAG_S` for the words Live's transcript has not yet brought, and is
  gated on them: a named question was dropped as said to no one (the live
  room test, 2026-12-31). A turn the call asked for (a failed post said aloud, a worker's
  answer at a 1:1's pause) with nothing said since, and a typed line's, are
  not judged. A dropped reply has no `meet.say`, its tool calls do nothing
  (`NOT_DONE`; but `leave` when the words name him: "Valor, you can leave"
  with talk after it was judged not to him in that call replayed), its
  answers stay to say, what is said meanwhile is sent
  again once Live's turn ends, and Live is told (`NOT_SAID`). A reply that
  may sound waits for `GAP_S` (0.5 s) of quiet from everyone for its first
  sound; the person it answers going on drops it, and talk going on
  `HOLD_S` (8 s) drops it with its answer kept for them (`UNHEARD`). Its instruction
  (`Call._context`, replaced whenever it changes, `send_context_update`) is
  `call.system` in its cut for the call (`CUTS`, Tom, 2026-12-31: a 1:1
  reads decisions back and leads, a group never restates and answers
  forward), with the persona's "In a call" and "In a 1:1 call" or "In a
  group call", "Live audio" and "How product decisions are made", both
  cuts rendered as the call starts and the one for `Call.group` sent
  whenever it changes (who is here, read every `STATE_S`, or a room's
  second aside at once), who is here (with each known person's
  page, sealed `<confidential>`, read off the participant loop as they
  join; docs/memory.md, People), the call's one live state
  (P-041; Tom, 2026-11-25: "I'd rather the interaction be slow than have to
  repeat myself") and the notes kept for it (the worker's answers and the
  call's steers, a quarter of `CALL_SO_FAR`). The state
  is what the call decided, each decision the moment it is settled, then
  the topics and when they were written (what the call said after is
  newer): each once under the label the call uses, open, decided or
  parked, what it touches and what a decision changed, the reading's cases
  kept as they are, one question to a topic with Valor's recommendation
  as its default, marked once asked, and no line scripted for Valor to say
  (`Call.state`); Live speaks on a topic from it,
  in any order, and never asks a decided one again. For a call asked for
  in a chat, the worker's reading is the state's first topics, never added
  to the notes before the call (until it is in, each turn is told Valor is
  still reading up); until the state has topics it carries those notes,
  and a reading that fails keeps them. The call's own model
  (`settings.call_notes_model`, `Gemini.update`, metered as a turn) updates
  the topics (`UPDATE`) on a lane of its own beside the worker, which only
  answers questions: on the worker's lane updates took a median 22 s, up
  to 93 s, a lookup stopped them, and the voice asked a question 32 s
  after "what do you think?" from a note scripting it (call 5acb588089e0,
  2026-12-09); replayed on that call's 24 updates, 4.3 s median with no
  suggestion written as a decision, and 2.0 s median live. It adds no case
  of its own: the depth is the worker's reading and its answers. It runs
  after the reading (or as an invited call starts), after each
  turn Valor spoke, after each `settle`, `backlog` or
  `open_decisions`, and once `UPDATE_LINES` (20) lines have been heard
  since the last update kept or begun (31 minutes of talk went into none while
  Valor was silent, call 601475057f23, 2026-11-30), never on a timer,
  coalesced (`Call.prepare`; P-038). An update reads every line since the
  last one kept, numbered, and writes each decision someone made in them
  as `Decided: #n: read-back`; one citing a person's line no decision came
  from is recorded as `settle` records one, by that line's speaker, and
  its prose decides nothing (it listed as decided a rule nobody had
  decided, the same call);
  one under way when a decision is settled is dropped for the one that
  settle queues (2026-11-25: notes written before Tom's no relisted the
  item, and Valor asked it three more times); a question asked while one
  runs is answered beside it. Updates are not asked for on each line: one
  written before Valor answered recorded a decision his `settle` then
  recorded again.
  Live's tools ask the worker (a fresh `call` turn in the session's
  checkout, on the call's gateway), post, read the open decisions, record
  each decision as it is made (`settle`: the read-back, `by` who decided,
  in a 1:1 the other person when left out, and its ids as
  `open_decisions` gives them, or a bare question id, or a task id with
  one open question; an id that matches none is reported to Live as
  settling none, with nothing to say about it (one such line, said aloud,
  cut Valor's own read-back mid-word, call bec971ea354c, 2026-12-30);
  the decision is in the state and Live's instruction before Live is
  answered, and written at once as a dated `decision` fact of the
  project citing the open decisions it settles, about who decided, its
  claim the pair as transcribed (Valor's lines before the decider's, then
  theirs, `ledger.heard`), never the read-back; a read-back with no line of
  the decider's is no fact and answers no question; one whose write fails
  is written at the end, with the same source), read the
  backlog Sheet where the project's spec names one in its rooms
  (`backlog`), look a person up (`person`, docs/memory.md, People), and
  leave. Each is done as Live calls it; an `ask` made twice is one worker
  turn; `open_decisions` first gives only how many are open, for Live to
  say with whether to start with the most important (the meeting now's
  first open topic) or where they would start, never the list (Tom,
  2026-12-30), then one open decision per call, the first neither settled
  in the call nor given before, its id for `settle` only
  (the whole list was read out, 7 items in 18.6 s, and a discussed item
  raised again, call bec971ea354c, 2026-12-30; a settled question is
  answered only once the call ends, 2026-11-25). A `settle` Live forgets is still
  recorded from the state's update (`Decided: #n`). A `leave` waits for the
  goodbye to be said, and a goodbye the person cut off does not leave
  (Valor left on "hold on, hold on", call 329141fe28bd, 2026-12-08).
  A reply is one `meet.say`, requested at its first sound, its audio held
  until released and settled with what played (its words as Live's
  transcript has them); the answer to a typed line is posted, never said,
  once (not again when Live posted it itself). The call cuts Valor off
  when the person he answers speaks over him for `BARGE_S`, drops the rest
  of what Live sends of that reply and tells Live what was heard of it;
  Live's own barge-in is off, so side talk does not stop him. Live hears
  nothing sent while its own turn runs (`NO_INTERRUPTION`: "we decided the
  launch is Thursday", said 2 s into a reply, reached no transcript, probe,
  2026-12-29), so what the person says from the `BARGE_S` that cut him
  until that turn is over is sent to Live again once it is (`Call.kept`). A reply
  answering no one (a failed post said aloud) stops for anyone.
  Live's usage is metered as it comes, at `gemini-live-1`'s rates by
  modality. What the one mind did as code is Live's own now, or its
  instruction's: a spoken "ok" while it thinks (`ACKS`, `THINKS`, `HOLDS`),
  the group-call judgement of whether a line was to him
  (`call.addressed`), one reply at a time and three sentences at most,
  going on after a sound cut him off, and the next topic as a turn of its own
  after a 1:1's read-back (a group gets none). Yudame is no longer respelled for the call's voice:
  Live speaks its own audio, so the text cannot be changed before it is
  said.
  A worker's answer to an `ask` made aloud is said, never posted in the
  call's chat, and Live is never told it is there (Tom, call session
  72084548bbab, 2026-12-11: "I don't want it in the chat. I want you to just
  tell me because we're talking right now"); the thread the call was asked
  from gets a copy. In a 1:1 it is a turn of its own at the next quiet moment
  (`NOW_ANSWER`, or `NOW_VIEW` for a view), unless Valor's own last question
  is unanswered (said at a pause, it spoke over Tom answering it,
  2026-11-19). A reply whose `meet.say` is not yet released is under way,
  so no moment is quiet before it is said (the verify red at 1420a70cb: a
  view cut in ahead of Valor's question). Otherwise the next reply has it
  where it fits (`SAY_ANSWER`): in a sentence or two within the reply's
  three, after the reply's own
  answer when the new line asks about something else, or not at all once
  the call has moved past it (told to open every reply with it, one opened
  the answer to a new question with an answer from minutes before,
  2026-12-11). In a group, an answer no reply finds room for stays in the
  thread only. Asked what he thinks, Valor says a holding
  line and calls `ask` with `view` (Tom, 2026-12-09: "an opinion should be
  thought out, not improvised"; "what do you think?" got the same question
  back, call 5acb588089e0), the worker thinks it through (`VIEW`: one
  recommendation, its reason and its case). After that reply it is kept as
  given, not as said (unmarked, it opened four replies
  in the live Meet test, 2026-11-25); one asked in the chat is posted and kept; one the chat fails
  is given Live to retell in one to three sentences, once, never read
  out whole (37.6 s in a group call, call 601475057f23, 2026-11-30). A steer of the call is posted in its chat and
  kept for every turn; one opening `look up:` goes to the call's worker
  instead, unposted, its answer given as an `ask` made aloud and copied
  to the thread alone, never under the steer's words, the chat session's note to Valor
  (the chat session's hand-off, on its stated default after five minutes with no
  objection from Tom, 2026-11-18). A post the chat fails (its
  `meet.send_message` `failed`; the thread copy still goes, whole) is one turn said aloud
  once Valor is quiet (every post of a call on a Mac failed,
  2026-11-18). Each model call is charged by modality (`spending.gemini_cost`).
  The time from the end of speech to Valor's first sound is measured on a
  recorded call by `tests/test_live_replay.py` and, through Meet, by
  `tests/test_live_meet.py`. Nothing ends a call at a
  set time: Valor stays while anyone else is in it. An invited call whose
  inviter the invites routine recorded (the organizer, unless Valor or a
  project's own account organized it) waits for them: until a participant's
  name is the inviter's (whole, by first and last word, or by first word when
  the inviter's name is one word; any case) and while
  they are away, Valor hears, says, posts and asks nothing, and leaves when
  they never came after `ALONE_S` ("the person who invited Valor did not
  come") or have been gone `EMPTY_S` ("the person who invited Valor left";
  guard `invite.inviter_present`,
  [d88aebc6](../plans/d88aebc6-listed-inviters-and-threads.md)). A notetaker bot, told
  by its name (`call.NOTETAKER`: Fathom, Otter, Fireflies, Read.ai, tl;dv,
  any "notetaker"), is no one: alone with one, Valor leaves as when
  everyone has left, and one with Tom is his 1:1 (Fathom's kept Valor in a
  call 23 minutes after the goodbyes, call 601475057f23, 2026-11-30). "Valor, leave" from Tom
  is matched in what was heard; anyone else asking, or everyone saying
  goodbye, is Live's `leave`, whose reason says which ("Valor was
  asked to leave" or "everyone wrapped up and said goodbye"). A greeting,
  or a "bye" as someone arrives or before anything was discussed, is no
  goodbye: it may be the name misheard, and Live is told the
  name (`live_config`) since "Hey, Valor" came back "Hey, bye." and ended a
  call (call 6e20beed4f17, 2026-12-09). A call that
  fails, or any of its lanes (the mixer, the Live session, the posts), ends
  and writes its traceback to `meet.log`. A restart of the database is not
  a failure (the main Mac, 2026-11-13): the call's connections wait up to
  `DB_WAIT_S` (180 s) for it, its stop listener listens again, its two
  locks are taken again (`db.Held`), and a stop or steer written meanwhile
  is caught up; if another process took the locks, or the kernel's sweep
  ended the call meanwhile, the call leaves and writes no second end.
  Meanwhile the Live lane stalls on writing what was heard; Live's usage is
  written beside it, so a slow write never holds Live's next reply unread,
  and a usage write lost past `DB_WAIT_S` is logged; the lane's own write
  ends the call. Usage still being written as the call ends is waited for.
- **The page** (`bridges/meet/`): headless Chrome on the call profile
  (a plain Chrome left open on it is quit first; another call's ends this
  one, naming its pid), muted,
  with Attendee's payloads (vendored, ELv2) and `page.js`. Chrome
  runs with its local network checks off, since the payloads' socket to
  `127.0.0.1` is refused from Meet's page otherwise. The socket opens
  once the page's document has loaded: opened while Meet was still
  loading, it aborted the load and left the page blank (a Mac's
  calls, 2026-11-17), so the payload connects on `DOMContentLoaded` (a
  local edit to the vendored payload) and `page.js` says hello then. Each of Meet's media
  connections writes its state to `meet.log` ("media connection 2:
  connected"): audio, the call's chat and who sends which stream come
  over them; who is in the call does not. Each person's audio is
  `page.js`'s own: Meet's page takes every audio frame it receives before
  the browser decodes it (`createEncodedStreams`) and plays it itself, so
  the tracks the payload reads stay silent and name no one (a Mac's
  call fac6be4f62db and the main Mac's test calls, 2026-12-02). `page.js`
  decodes a copy of each frame (Opus, WebCodecs, one decoder per stream)
  and sends it as the audio of the person Meet maps its stream to; the
  payload's own per-person audio is off. Once a minute the page writes
  what it heard ("the page in the last minute: media sending on, 3 live
  audio tracks, 741 audio frames read, 0 loud from no one known, 1
  people's audio streams known; audio sent for ..."), a document Meet
  loads again says so, and
  the call writes its own line (`HEARING_S`: each person's seconds of
  audio from the page, the loudest and the seconds at `SPEAKING`, who sent
  none, the seconds sent to Live and the sends that failed,
  and the characters of its transcript that came back), with which
  join button let Valor in: a group call heard no one for 52 minutes and
  its log said nothing of which link was empty (2026-11-30). A call that
  is deaf (someone else is in it, Meet's audio keeps arriving, with no
  sign of it for `DEAF_S` ending it, and none of it goes out as anyone's) tells Live so in its instruction (`DEAF_NOTE`), and
  after `DEAF_S` (30 s) says in the call's chat and the thread that it
  can't hear, leaves and joins again through the join screen and lobby;
  deaf again, it says so and leaves (`DEAF_REASON`). Call fac6be4f62db
  heard no one for five minutes and answered Tom's typed "I hear nothing"
  with "I can hear you fine, Tom" (2026-12-02). Valor's speech is streamed into
  the virtual microphone a chunk at a time (`valorStream`) and stopped at
  once (`valorStop`, which says how much played). Meet may have Valor's
  microphone off (it mutes a joiner of a large call, and a profile last
  left muted joins muted: a Mac, 2026-11-18), so the payload's
  `ensureMicOn()` clicks "Turn on microphone" once in the call
  (`Page.ready()`) and again at the first chunk of each turn Valor speaks;
  with the microphone on, nothing is clicked. Meet adds the chat box to the page
  only once its panel has opened, and the payload's open of it at join can
  lose that race (a Mac, 2026-11-18), so a post with no box clicks
  "Chat with everyone" while it shows the panel shut (`aria-expanded`
  "false"), again if a pop-up ate the click, never while it shows it open,
  and waits up to 10 s for the box (a local edit to the vendored payload);
  a hidden box takes the post as it is. A calendar event's call chats in
  the Google Chat Meet embeds as a frame (`EMBEDDED_CHAT`), whose box
  ("History is on") is not in Meet's page: `Page.post` types into the
  frame's box when the frame is there (every post of call 601475057f23
  and the two before it failed "the call's chat box was not there",
  2026-11-30). That chat names a post by its account, under any
  of its devices, so text Valor posted is never read as a typed line,
  whoever the chat names (his own post came back as another device's
  line and was answered, the live test, 2026-11-30).
- **After the call**, unless no one else came (no notes, no Doc and no
  `notes` report: Tom, 2026-12-31, "No need to even create any notes if
  there was no meeting"), the recording (two channels, Valor and the others)
  goes to Gemini (`settings.summary_model`, through the Files API) with
  the transcript; the call is moved whole into Yudame Tools' meetings
  (`settings.meetings_store`) in the app's own files, its notes in the
  app's `MeetingSummary` shape (topic sections, each point with its
  details, then decisions and next steps), as its users' meetings are,
  with `share.json` asking for the app's Share. The app backs the call up
  to Drive, its notes as a Google Doc, and shares each file with anyone at
  yuda.me who has the link (it passes every 15 minutes). The kernel's
  call sweep (`call.notes_due`, on the Mac the call was on) then gives the
  asking session a `notes` report with the Doc's link, posted in the
  thread with at most one short line and no file (Tom, 2026-12-29); with
  the Doc not in Drive and shared 30 minutes after the end, a
  `notes-late` report says so. The call's title is its topic (Gemini's,
  from the prep and what was said) and the first names of those in it,
  Valor's last: the folder and the notes' heading. PR and issue numbers in
  the notes are followed by their URL on the project's GitHub repository,
  and its spec's `links` prefixes by theirs, which the Doc makes links
  (the app escapes a Markdown link's brackets). The summary's actions
  (each task given or taken in the call, with the one to do it) are
  listed in the call's report as tasks for the asking session to take,
  hand on or decline; with no summary, the report asks the session to say
  so, and why the call ended, in one line (a summary Google refused the
  key for says that, with ai.studio/spend), and points at the transcript for them (P-034). `valor-record call <code>` reads the transcript; `valor-record call --search "<words>"` finds a line or summary across the project's calls. Gemini is told the decisions the call recorded as it went and lists only others (one that restates a recorded one gives its number, `restates`, and is left out, as is one in a recorded one's words: it copied 9 of a call's 11 word for word, call 5acb588089e0, 2026-12-09; a recorded one a later decision reversed or corrected is named in `superseded` and left out of the notes, its fact kept); the recorded ones and the others are the decisions in `summary.json`, the notes Doc and the report; only a recorded one, with its transcribed pair, is a `decision` fact, written once, and one only the summary names is listed in the report as not recorded, to ask again if it matters (Tom, 2026-12-30: "only what a human read and said can be entered in the decision log"). With no summary, the report still lists what the call recorded.

## Setup per Mac

The call profile is signed in as valor@yuda.me, by Valor itself when its
login is in 1Password: the item "Google valor@yuda.me" in the `m-valor`
vault, with its password and the authenticator's one-time password
(`bridges/meet/google.py`, read by name with `op item get`, since an `op://`
reference cannot hold the `@`; 1Password computes the code, so the
authenticator's setup key never leaves the vault). With it, Valor walks
Google's sign-in on the call's own page: "Verify it's you" (Next), the
account or the email, "Try another way" from a passkey, the password, then
the authenticator's code. A call does that before opening the meeting on a
profile with no account (a signed-out Chrome gets Meet's guest screen,
never Google's sign-in), and once more when its join meets Google's
sign-in: a join page that stays on Google's sign-in for three seconds, or
Meet's "You can't join this video call" whose Google sign-in for the
meeting stays put (a signed-out profile, a Mac, 2026-11-13). The
join is then tried once more; without the login, or when Google keeps it
out, the call ends at once saying why, naming the Mac and `meet-sign-in`. Meet's "You
can't join" for a profile Google lets through ends the call as "Meet would
not let Valor in".

Without the item, Tom signs it in at the Mac, in Terminal:
`cd ~/src/ai && .venv/bin/python -m core meet-sign-in`. It first asks where
Meet settles for a call's own headless Chrome (`meet.settled`, which signs
in from 1Password itself when it can): on Meet, it says "signed in" and
opens nothing. Otherwise it opens Chrome on the profile at Meet, where Tom
signs in, or clicks Next and verifies when Google wants the sign-in
verified again ("Verify it's you", the main Mac, 2026-11-13), then quits that
Chrome with ⌘Q once Meet shows (Ctrl-C gives up). It never ends Chrome
itself: Google writes its cookies before its passkey step is done (a
Mac, 2026-11-13). A sign-in window may be left open, however it was opened: a call
quits a plain Chrome holding the profile before starting its own ([rollout.md](../rollout.md), step 9; the nightly update tells Tom
once a week while it is not signed in and the item is not in 1Password, per
account: `meet-profile:<machine>[:<address>]:<week>`, own's key without the address).
To `call.account` and that notice, signed in means
the account in the profile's preferences and Google's session cookie in its
cookies, which a pending "Verify it's you" leaves in place; `meet-sign-in`
also needs Meet to settle on Meet. `meet.join` refuses a Mac whose profile
is not signed in only while the item is not in 1Password.
A project whose spec names `google` (another account of Valor's, a
client's) joins as it, on that account's own call profile beside own's,
`<meet profile>-<address>`, renewed from its own item, `Google <address>`
in `m-valor`; `meet-sign-in --account <address>` signs it in. An invited
call joins as the address that was invited (the invites routine's "Join
as", `meet.join`'s `account`). For either account, ready means signed in
as that address, not just any
([plans/9f4967d9-google-per-project.md](../plans/9f4967d9-google-per-project.md)).
Chrome on a call profile seals its cookies with Chrome's own fixed key
(`--use-mock-keychain`, Playwright's default, kept; and on `meet-sign-in`'s
window), not the login keychain: over plain ssh that keychain is locked,
and a Chrome that used it dropped the profile's sign-in (a Mac,
2026-11-03 and 2026-12-02). Anyone who can read the profile folder can read
its cookies, as they can the 1Password token in the vault `.env`.
Over plain ssh the vault `.env` on the Desktop cannot be read, so neither
can the login: a renewal there fails, and the call or `meet-sign-in` says
so ("its Google login could not be read from 1Password on <Mac>"), as it
names the Google page a renewal stopped on (a prompt on a phone, say).
`meet-sign-in` renews in the Mac's own session: at the Mac, or a
`launchctl bootstrap gui/$(id -u)` job. A call
whose profile another call's Chrome holds (Playwright's
`--remote-debugging-pipe` on its command line) ends saying so, and leaves
it running.

Also per Mac: `google-key` (`python -m core google-key`); `gws` signed in
as Valor; and Yudame Tools signed in to Google, which backs the calls up.

## Not here

- Joining from the calendar unasked; calls from a DM no project spec takes; Teams (Zoom: [zoom.md](zoom.md));
  video; two calls at once on one Mac.
