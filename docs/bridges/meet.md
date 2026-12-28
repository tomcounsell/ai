# Google Meet

Valor in a Google Meet call as itself (docs/plans/meet.md): asked for in a
group chat, it joins first and reads up on the topic while it joins, posts
the link in that thread once it is in,
speaks from one mind (Gemini's transcriber hears, one text model writes
every word, Gemini's voice says it; P-042) when it is addressed, says a worker's answer to a question asked
aloud, posts in the call's chat only what is typed there or asked to be
there, copies each answer to the thread, and when the call ends Gemini summarises the recording and the
asking chat sends that summary there as a file.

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
| `meet.join` offered to group chats only; the call has the asking chat's project, room and ceiling | Tom's scope (2026-10-27): anyone in a chat group, never a DM, with that chat's access |
| Every word said or posted is a `meet.say` or `meet.send_message` effect on the call's session; each written answer's thread copy is the chat's own send | Constraint "Bounded authority, metered spending"; Tom (2026-10-31): written answers in the call and in the thread |
| The call's end written once, by its process or by the kernel's sweep | Constraint "Reliable stop, recovery, and correction" |
| Tom's read-backs answer his decisions through the asking chat's session, with no 👍 in chat, 1:1 or group | Tom, 2026-11-25: "Meets display name is trustworthy enough for our purposes" (after a 1:1 call's 👍 held a build 28 minutes) |

## The pieces

- **`meet.join`** (`act`), a group chat session's: target a Meet link, a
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
  `run:<session>`. Valor speaks from one mind (P-042; Tom, 2026-11-25:
  "Ideally the voice always comes from a single speaker"): Gemini's live
  transcriber hears, one text model writes every word, and Gemini's voice
  says it. Everyone's audio is mixed to 16 kHz and streamed to the
  transcriber (`settings.call_ears_model`, English, told the names "Valor"
  and "Yudame", its own end of turn at high end-of-speech sensitivity; the
  key in `google-key`). Each person's
  sound reaches it only while they speak (`call.mixed`: from a frame over
  `SPEAKING` until `HOLD_S` after their last): faint talk under it from the
  others, summed in, kept an end of turn from ever coming (2026-11-18).
  Measured before the switch on Tom's recorded calls and a scripted Meet
  (2026-11-25): it never ended a turn inside a pause of 1.5 s or less that
  the person went on from before Valor could have spoken, Live did 5 times
  in 92; it ends a turn 1.3 to 1.4 s after the last word (median), and in
  about one pause in eight under 1.5 s, two in five between 1 and 1.5 s,
  it ends one the person goes on from. Its stream lasts ten minutes, so it
  is reopened at a quiet moment in its ninth minute (`EARS_S`), the next
  one open before the last is let go, which hears out what it was hearing
  for `EARS_HANDOVER_S` (an utterance begun as one was closed was never
  heard, the live Meet test, 2026-11-25); one that drops is opened again,
  and what is said while none is open is sent to the next. Two failed
  opens in a row post one line and leave. Google refusing the key
  (`call.key_refused`: a 402, its spending cap, or a day's or month's
  quota) is not a drop: an open, a mind round or the voice refused posts
  `REFUSED_LINE` once (no summary can be made; the cap is raised at
  ai.studio/spend) and leaves with `REFUSED_REASON`, which the ended
  report gives (call 963b41414886 promised a summary that could not come,
  2026-11-30).
  Each turn it ends is one `call.heard` row, said by whoever spoke most in
  it. A turn that is Valor's starts a turn of the mind
  (`settings.call_mind_model`, `gemini-3.8-flash` by default; Flash-Lite
  recorded a decision no one made in the live Meet test, 2026-11-25): with
  one other person here, all they say, except what they plainly say to
  someone else (the mind, told it was all his, argued that aloud for two
  minutes, call bc875b01ad8e, 2026-12-02); in a group, what names him (as
  transcripts write it too, one family of spellings, `MISHEARD`: "Val",
  "Vala", "Valla", "Valer", "Valar", "Valour", and with a B, one l and an
  ending: "Bala", "Balah", "Baler", "Balor"; never "value", "valid",
  "Valerie", "ball", "balance", "Balla", "Baller"; "Vala" went unanswered
  three times in a group call, 2026-11-30, "Bala" once, 2026-12-02), what follows straight on from his
  spoken answer to someone (the join line or a failed post said aloud
  answers no one: "He's back" after it was answered, then the greeting
  that named him too, call 601475057f23, 2026-11-30), or the rest of a
  turn its person went on from; words the
  transcriber did not catch from the only person here are asked for again,
  unless Valor is speaking (a 0.2 s sound under his answer came back
  empty, and the ask stopped the answer, call 5acb588089e0, 2026-12-09).
  The mind is told, each turn, who is here, the call's one live state
  (P-041; Tom, 2026-11-25: "I'd rather the interaction be slow than have to
  repeat myself"), the notes kept for it (the worker's answers and the
  call's steers, a quarter of `CALL_SO_FAR`), the call so far in the rest,
  and what to answer; its standing instruction is `call.system` with the
  persona's "In a call", "Live audio" and "How product decisions are
  made". The state
  is what the call decided, each decision the moment it is settled, then
  the topics and when they were written (what the call said after is
  newer): each once under the label the call uses, open, decided or
  parked, what it touches and what a decision changed, the reading's cases
  kept as they are, one question to a topic with Valor's recommendation
  as its default, marked once asked, and no line scripted for Valor to say
  (`Call.state`); the mind speaks on a topic from it,
  in any order, and never asks a decided one again. For a call asked for
  in a chat, the worker's reading is the state's first topics, never added
  to the notes before the call (until it is in, each turn is told Valor is
  still reading up); until the state has topics it carries those notes,
  and a reading that fails keeps them. The call's own model
  (`settings.call_mind_model`, `Gemini.update`, metered as a turn) updates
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
  The mind settles every decision made since its last reply, not only
  the answered person's (Tom decided to the room, then asked Valor by
  name, and nothing was recorded, the same call). The mind's tools ask the worker (a fresh `call` turn in the session's
  checkout, on the call's gateway), post, read the open decisions, record
  each decision as it is made (`settle`: the read-back, `by` who decided,
  in a 1:1 the other person when left out, and its ids as
  `open_decisions` gives them, or a bare question id, or a task id with
  one open question; an id that matches none is said back to the mind;
  the decision is written at once as a dated `decision` fact of the
  project citing the open decisions it settles, about who decided, and one
  whose write fails is written at the end, with the same source), read the
  backlog Sheet where the project's spec names one in its rooms
  (`backlog`), look a person up (`person`, docs/memory.md, People), and
  leave. Lookups run as they are called; a question the call has settled
  is left out of `open_decisions` (it is answered only once the call
  ends, and the list raised one Tom had settled, the live tests,
  2026-11-25). The mind writes its reply in the same answer as `settle`,
  `ask`, `post` or `leave`, and then needs no round more; a lookup's
  answer comes back to it first (each round is a model call of 2 to 4 s).
  Each round is asked twice at once and the first copy to answer is
  taken (`call.first_of`; one copy's first sentence came in 5.7 s median,
  9.5 s p90, two's in 4.0 and 6.4; through Meet the delay per reply went
  from 8.1 s median to 7.0, three copies the same as two, 2026-11-25), the
  other charged its
  input; a round Google refuses (429, 5xx: four turns of one live run
  ended in silence on "503 high demand", 2026-11-25) is asked again after
  1 s and 3 s; a refused key (`call.key_refused`) is not asked again
  (a per-minute 429 is). Tried and not kept (2026-11-25): caching the instruction
  (Google already caches about half of it on its own), thinking off,
  speaking the first clause (the first sentence comes whole), and starting
  the mind on the transcriber's words so far (they lack the turn's last
  word until its end). What a turn does in the world
  (`settle`, `ask`, `post`, `leave`) is acknowledged at once and done when
  the turn commits: at its first sound, a decision first; or, saying
  nothing, when the mind is done; one called in the round whose words began
  the reply, at once (held for a commit that had passed, it was never
  done). The mind reads a decision back first and calls `settle` after
  the words: settling first took a median 6.2 s to the first sentence
  against 3.4 s without (call 329141fe28bd, 2026-12-08); a decision turn's
  first sound went from 5.1 s to 4.1 s median over 12 live turns each
  (2026-12-09). A round that only calls `leave`, or in a 1:1 only
  `settle` with each read-back recorded, and writes no words, says the
  goodbye ("Goodbye, Tom.") or the read-back as written at once, with no
  round more: 13 s from Tom's "Okay, bye" to Valor's goodbye, and three
  read-backs at 4.8-6.1 s (call 5acb588089e0, 2026-12-09). A `settle` the mind forgets is still recorded from the
  state's update (`Decided: #n`). The read-back ends its reply; with one
  other person, the next topic comes as a turn of its own (`NOW_LEAD`,
  P-038) once they are quiet `ACK_AFTER_S` after a reply of Valor's said
  out, or, when their next line only acknowledges the read-back, in the
  reply to it (`LEAD_NOTE`, that line only): read-backs that opened the
  next item ran questions together. The call's notes hold one ask per
  topic.
  The person it answers speaking `BARGE_S` before then drops the turn and
  all it held, and their next words start another, so a turn ended in a
  pause costs a model call, never a second decision, post or question
  (2026-11-25). A reply the person cuts off is not said further, but its
  round is written to its end, so a `settle` after the words is done; the
  next turn waits on none of it. Cut by a sound they do not go on from, it
  goes on from what it had not said (`NOW_RESUME`) once they are quiet
  `RESUME_S` (3 s), or at once when their turn comes back empty or only a
  backchannel ("mm-hmm", "go on"); any other line is answered instead
  (0.4 s of sound cut a 16 s answer, no turn came, and Tom: "Hello? You
  just cut yourself off.", call session 4ebe21f0d523, 2026-12-10). One call twice in a turn is done once, and the last of a
  turn's `MIND_ROUNDS` writes words only (Flash-Lite called `settle` round
  after round and said nothing, the live tests, 2026-11-25). A `leave`
  waits for the goodbye to be said, and a goodbye the person cut off does
  not leave (Valor left on "hold on, hold on", call 329141fe28bd,
  2026-12-08). A newer turn drops one not yet said,
  and waits out whatever of Valor's is playing, whatever turn came
  between: one voice plays one reply at a time (a "didn't catch that"
  after a dropped turn did not wait, and stopped an 18 s answer Tom was
  listening to, call 5acb588089e0, 2026-12-09); its quiet wait counts from
  then. A line heard while a reply is being said is written once that
  reply is over, the whole of it in the call so far, told it was heard
  under him (`UNDER`): written beside the answer, its reply said the
  answer again the moment it ended, four times in that call. It gets no
  clip unless its words are coming, `ACK_AFTER_S` after the answer ended,
  and in a 1:1 it is answered before the next topic opens. A bare sound, a
  backchannel or his name alone heard there starts no turn. At most
  `SPOKEN_MOST` (3) sentences of a reply are said, the rest kept for the
  next turn (`UNSAID`), unless the line asked for more; a read-back said as
  it is is never cut (replies of 16-33 s in that call). Only a clip for a
  turn since dropped is stopped for it. A fresh
  turn on the page keeps what is still queued, so a stop reaches all of
  it. An empty reply is silence.
  A turn Valor answers is acknowledged while the mind writes (Tom,
  2026-11-27: "During the 7s of “thinking time” can we get a spoken “ok”
  at least?"), picked by what was said (`call.ack_kind`): a question or a
  challenge whose answer's words are already coming gets one of `THINKS`
  ("Hmm, let me think…", "Hmm, so…"), which runs on into it, and with none
  yet one of `ACKS` ("Hmm, so…" then 6 s of silence drew Tom in, and his
  words cut the answer, 2026-12-10), a
  bare filler ("Um."), a greeting, a goodbye or a wait ("hold on") none
  ("Ok." to hello, "Right." to a bye, "Hmm, so…" to "hold on", call
  5acb588089e0, 2026-12-09), the rest one of `ACKS` ("Ok.", "Got it.",
  "Right.", "Sure."); a blind rotation said "Ok." to two questions and
  "One sec." to a bare "Um." (call 329141fe28bd, 2026-12-08). Each set is
  taken in turn so the same one never comes twice running, all made at once in his voice as the call starts (a hello in
  its first seconds is acknowledged too), and said as a reply of its own
  on the same path (its `meet.say`, playback and cut-off). In a 1:1 every
  turn gets one, with no wait for a tool (10 of 36 turns had no sound for
  a median 6.3 s, call e83c4ef76ce2, 2026-12-02). In a group a turn that
  names him or follows straight on from his answer gets one once the
  `call.addressed` judgement (`core/judgement_tasks.py`, asked through the
  judgement port as the mind starts) says it is said to him, or once the
  mind calls a tool before writing a word (Tom, 2026-12-03: "I'd expect
  they get the same speed improvements"); never on his name alone: that
  said "One sec." to Tom being asked about Valor, and then nothing (call
  601475057f23, 2026-11-30). The judgement is back about 0.5 s after the
  turn's end (0.48 s median, 0.54 s p90 through the port, 2026-12-03); a
  later answer says it then, under the same skips. It waits until `ACK_AFTER_S` (2 s) has
  passed since anyone last spoke and is not said if anyone spoke since,
  Valor is speaking, the turn before is still playing, or the answer's
  first sentence is written ("Yes." needs no "Sure." before it; said
  1.6 s after the last word it sounded inside a 1.4 s mid-thought pause
  the transcriber had ended a turn in, the live Meet test, 2026-11-28;
  the longest pause inside Tom's turns in call e83c4ef76ce2 was 1.26 s).
  When the answer has still not begun `HOLD_AFTER_S` (6 s) after the
  acknowledgement was over, one of `HOLDS` ("Still on it.", "Nearly
  there.", "Bear with me.") is said, once a turn, under the same skips, not
  once any of the answer's words are written ("Still on it." 0.2 s before
  "Yes, they did.", 2026-12-10), and
  only with no one having spoken for `ACK_AFTER_S` (four waits of
  10-24.5 s after the "ok", call e83c4ef76ce2). Neither is said once the
  mind is done with nothing to say (a failed round said "Ok.", "Still on
  it." and then nothing, the review, 2026-12-03). The mind is told one may
  have been said, so it answers and says none again; after a clip, a
  thinking lead-in too, an answer opening "Got it," "Understood.", "That
  makes sense," or "That's really helpful context." has it cut (8 answers
  opened with a second one, 2026-12-08; 4 more, 2026-12-09), and one that
  is only that is said. The
  answer's first sound waits for one playing. Cut by the person going on, it drops the
  turn. Neither is kept in the call so far the mind reads, only in the
  call's transcript: taken there as an answer of his, the next words to
  someone else counted as following on from it, and the mind spoke its
  reasoning for 72 s (the live Meet test, 2026-11-28). When the mind
  writes nothing after one was said, it is asked once more, in words
  only, for a line (`AFTER_ACK`, quoting the acknowledgement): "One sec."
  and then silence, when Tom named Valor to someone else (2026-11-30).
  Each turn that is spoken logs, at its first sound, the seconds from the
  person's last sound to the turn's end, the judgement (a group's), the
  acknowledgement, the mind's
  first sentence, the voice's first audio and the answer's first sound.
  Each whole sentence goes to the voice as it is written
  (`settings.call_voice_model`, voice `settings.call_voice`), with only
  the names it says wrong respelled in what it is sent (`call.SAYS`:
  Yudame as "Yoodah May", Tom, 2026-11-30, respelled 2026-12-17; the present skill's `tts.py`
  has the same table, still "Yoo-dah-may" until yudame/skills PR 17
  merges); a turn is
  one `meet.say`, requested at its first sound, its audio held until
  released and settled with what played; the answer to a typed line is
  posted, never said, once (not again when the mind posted it itself).
  A reply's first sound waits until no one but the person it answers has
  spoken for `ACK_AFTER_S` (Tom, 2026-11-19: hold for the next chance to
  talk; it began over Tom and over a teammate, call 601475057f23, 2026-11-30),
  and is dropped unsaid after `QUIET_WAIT_S` (10 s) with no such quiet. The call cuts Valor off when the person he answers
  speaks over him, and stops the rest of the turn; side talk does not. A
  reply answering no one (a failed post said aloud) stops for anyone.
  A worker's answer to an `ask` made aloud is said, never posted in the
  call's chat, and the mind is never told it is there (Tom, call session
  72084548bbab, 2026-12-11: "I don't want it in the chat. I want you to just
  tell me because we're talking right now"); the thread the call was asked
  from gets a copy. In a 1:1 it is a turn of its own at the next quiet moment
  (`NOW_ANSWER`, or `NOW_VIEW` for a view), unless Valor's own last question
  is unanswered (said at a pause, it spoke over Tom answering it,
  2026-11-19). Otherwise the next reply has it where it fits (`SAY_ANSWER`):
  in a sentence or two within the reply's three, after the reply's own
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
  is given the mind to retell in one to three sentences, once, never read
  out whole (37.6 s in a group call, call 601475057f23, 2026-11-30). A steer of the call is posted in its chat and
  kept for every turn; one opening `look up:` goes to the call's worker
  instead, unposted, its answer given as an `ask` made aloud and copied
  to the thread alone, never under the steer's words, the chat session's note to Valor
  (the chat session's hand-off, on its stated default after five minutes with no
  objection from Tom, 2026-11-18). A post the chat fails (its
  `meet.send_message` `failed`; the thread copy still goes, whole) is one turn said aloud
  once Valor is quiet (every post of a call on a Mac failed,
  2026-11-18). Each model call is charged by modality (`spending.gemini_cost`).
  The step-1 test of hearing is the task's own (P-042); the time from a
  turn's end to Valor's first sound is in `tests/test_live_call_voice.py`
  and, through Meet, `tests/test_live_meet.py`. Nothing ends a call at a
  set time: Valor stays while anyone else is in it. A notetaker bot, told
  by its name (`call.NOTETAKER`: Fathom, Otter, Fireflies, Read.ai, tl;dv,
  any "notetaker"), is no one: alone with one, Valor leaves as when
  everyone has left, and one with Tom is his 1:1 (Fathom's kept Valor in a
  call 23 minutes after the goodbyes, call 601475057f23, 2026-11-30). "Valor, leave" from Tom
  is matched in what was heard; anyone else asking, or everyone saying
  goodbye, is the mind's `leave`, whose reason says which ("Valor was
  asked to leave" or "everyone wrapped up and said goodbye"). A greeting,
  or a "bye" as someone arrives or before anything was discussed, is no
  goodbye: it may be the name misheard, and the transcriber is told the
  name (`Gemini.hear`) since "Hey, Valor" came back "Hey, bye." and ended a
  call (call 6e20beed4f17, 2026-12-09). A call that
  fails, or any of its lanes (the mixer, the transcriber, the posts), ends
  and writes its traceback to `meet.log`. A restart of the database is not
  a failure (the main Mac, 2026-11-13): the call's connections wait up to
  `DB_WAIT_S` (180 s) for it, its stop listener listens again, its two
  locks are taken again (`db.Held`), and a stop or steer written meanwhile
  is caught up; if another process took the locks, or the kernel's sweep
  ended the call meanwhile, the call leaves and writes no second end.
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
  none, the seconds sent to the transcriber and the sends that failed,
  and the characters, speech starts and ends that came back), with which
  join button let Valor in: a group call heard no one for 52 minutes and
  its log said nothing of which link was empty (2026-11-30). A call that
  is deaf (someone else is in it, Meet's audio keeps arriving, with no
  sign of it for `DEAF_S` ending it, and none of it goes out as anyone's) tells every turn of its mind so (`DEAF_NOTE`), and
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
- **After the call**, the recording (two channels, Valor and the others)
  goes to Gemini (`settings.summary_model`, through the Files API) with
  the transcript; the call is moved whole into Yudame Tools' meetings
  (`settings.meetings_store`) in the app's own files, which the app backs
  up to Drive, and Gemini's summary beside them. The call's title is its
  topic (Gemini's, from the prep and what was said) and the first names
  of those in it, Valor's last: the folder, the files' headings, and the
  summary, `<date> <title>.md`, which names the Meet code under its
  heading. PR and issue numbers in the summary link to the project's
  GitHub repository, and its spec's `links` prefixes to theirs. The
  asking session sends that file unchanged in the thread with at most two
  lines beside it. The summary's actions (each task given or taken in the
  call, with the one to do it) are listed in the call's report as tasks
  for the asking session to take, hand on or decline; with no summary, the
  report asks the session to say so, and why the call ended, in one line
  (a summary Google refused the key for says that, with ai.studio/spend),
  and points at the transcript for them (P-034). `valor-record call <code>` reads the transcript; `valor-record call --search "<words>"` finds a line or summary across the project's calls. Gemini is told the decisions the call recorded as it went and lists only others (one that restates a recorded one gives its number, `restates`, and is left out, as is one in a recorded one's words: it copied 9 of a call's 11 word for word, call 5acb588089e0, 2026-12-09; a recorded one a later decision reversed or corrected is named in `superseded` and left out of the notes, its fact kept); the recorded ones and the others are the decisions in `notes.md`, `summary.json` and the report, each a `decision` fact of the project citing the call, written once. With no summary, the report still lists what the call recorded.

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

- Joining from the calendar unasked; calls from DMs; Teams (Zoom: [zoom.md](zoom.md));
  video; two calls at once on one Mac.
