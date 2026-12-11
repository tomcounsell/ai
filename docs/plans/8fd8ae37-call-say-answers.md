# Calls: a worker's answer is said, not sent to the chat (task 8fd8ae37)

A bug fix (hard rule 9): one commit with its tests. This page exists only because the task's stage
asks for one. Evidence is task d4e572217cae's delivery (call session 72084548bbab, 2026-12-11, rows
293980-293989, 294022-294030) and the 12-10 line "Don't post them in the chat. No, just tell me once
you get them" (row 288198). Commits cite rows and times, no call content. No guard is added.

**Cause** (`core/call.py`): an `ask` made aloud is answered by a Meet chat post (`work` :2927 →
`_send`), and the mind is told so everywhere: `ASKED` (:873), the `ask` tool, the "your worker
answers in the call's chat" rule (:683), `ANSWERED`/`SAID` (:938), and `SAY_ANSWER` (:946), which
says "open this reply with it, whatever the reply answers ... saying the chat has the detail". That
gave 6:09 ("I posted the details in the chat"), 7:36 (an answer from 04:21:46 opened the reply to a
new question) and 8:00.

## Build

1. **Aloud answers are not posted in the Meet chat.** In `_send`, a `Post` whose answer was asked
   aloud (`aloud`, steered `look up:` included) skips `meet.send_message`, goes straight to
   `say_next`, and is still copied whole to the thread the call was asked from (the chat session's
   record; the call's report is unchanged). An answer to a question *typed* in the chat is posted
   there as now, and its failed-post retell (`RETOLD`) stays.
2. **The mind is never told "it's in the chat".** `ASKED`, the `ask` tool, the rule at :683,
   `ANSWERED`, `SAID` and `SAY_ANSWER` drop the chat; the mind is told the answer comes to it to
   say. The `post` rule becomes: only what someone asks to have in the chat (a link, a list, detail
   they asked to read), never a read-back or an answer it can say.
3. **Said short, where it fits.** `SAY_ANSWER` becomes: say it in your own words in one or two
   sentences, within the reply's three; first when the reply is to the same thing or to nothing
   new; after the reply's own answer when they asked about something else and it still matters;
   not at all when the call has moved past it. It is still dropped from `say_next` after that reply
   and kept as said (no second push).
4. **In a 1:1, said at the next quiet moment.** "Just tell me once you get them" (12-10): every
   aloud answer, not only a view, is a turn of its own at the next quiet moment
   (`_view_when_quiet` → `_answer_when_quiet`, same `_quiet_moment` and the same "not while Valor's
   own question is unanswered" rule, which kept the 11-19 talk-over away). A lookup gets
   `NOW_ANSWER` (say it in one or two sentences; if the call has moved past it, write nothing); a
   view keeps `NOW_VIEW`. In a group, or once the person speaks first, the next reply carries it
   by item 3.
5. `docs/bridges/meet.md` (the paragraph at :298) says what changed.

**Out of scope:** the same question asked twice (`_key`, :2442) and prep listing a done blocker
(backlog items 3-4 of the review); the transcriber reversing meaning (P-059).

## Tests (`tests/test_call.py`, existing ones updated where they assert the old behaviour)

- Aloud ask: the answer is not in the Meet chat's posts, is copied to the thread, and the next
  prompt holds `SAY_ANSWER` with no "chat" in it; nothing the mind is told says "posted in the chat".
- 1:1 pause: a lookup answer is a turn of its own with `NOW_ANSWER`, once; after Valor's own
  unanswered question, once the person speaks first, and in a group: no own turn, the next reply
  carries it (the 11-19 parametrised test, re-pointed).
- A new question while an answer waits: the reply's prompt answers the new line (`NOW_SPOKEN`) and
  holds the fits-rule, not "open this reply with it"; after that reply it is not pushed again.
- Typed ask: still posted in the chat and kept (`ANSWERED`); a failed post is still retold.
- Steered `look up:` answer: not posted in the chat, given as asked aloud.
- Views: unchanged (`NOW_VIEW` at a pause in a 1:1).
- Live scenario (`tests/test_live_call_*`, run once by hand with the keys): an answer waiting while
  Tom asks something else; the reply's first sentence answers the new question and no reply
  mentions the chat.

Full suite under 5 minutes; merge, then `update` on the four Macs without restarting a call in
progress.
