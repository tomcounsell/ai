# Group-call bugs from the 2026-11-30 call (P-049)

Case: call session 601475057f23, Meet 2026-11-30 03:59-04:49 UTC; findings task
dd307c071048 has the line ids. Built on task 15a6d17efafe's commits, which already
fix "Vala" (bug 1, 3d2e6e0d2) and ask again after an ok with nothing written
(`AFTER_ACK`, 1252122ab): take those, rebased, and fix neither twice. Line numbers
move with that rebase, so the builder finds each place by name. Each fix is one
commit with its test. No new check or guard.

Answers on the plan (2026-11-30, the session's defaults, told to Tom): he never
starts over someone, a turn answering nobody stops for anyone, and mid-answer only
the person answered cuts him off (Tom, 2026-11-19: hold for the next chance). A
notetaker is never a person. A failed chat post is retold in his own words.

| # | Cause | Fix | Test (tests/test_call.py, fake Gemini, unless live) |
|---|---|---|---|
| 1 | `MISHEARD` had no `vala` | 15a6d17efafe | its replay; live |
| 2 | `_say` plays a reply's first sound while someone talks. Barge-in hears only `answering`, which is `None` for an unposted turn | the first sound waits for `ACK_AFTER_S` of quiet from everyone *other than* `t.answering` (the answered person talking already drops the turn, "they went on"), so a 1:1 reply is not delayed. Answering `None`, anyone voiced cuts it. A reply with no such quiet within `QUIET_WAIT_S` (10 s; `HOLD_S` is taken) is dropped, "the moment passed". Quiet is `SPEAKING` (0.01 RMS): an open mic above it would hold every reply to the drop; not seen, so no guard, the live devices checked for it and named in the delivery | replay 04:01:16: held while another talks, starts after. Two others talking 12 s: dropped, never said. Answered person talks in hold: dropped early. 1:1, reply ready 0.5 s after the person stops: starts with no 2 s wait. Unposted turn cut by anyone |
| 3 | Chat posts fail with "chat box was not there" (`sendChatMessage`, vendor payload). **Reproduce first** on a test Meet shaped like the call (3 others, one a notetaker); fix the selector or panel path found. `UNPOSTED` then reads a failed worker answer out whole. `_send` copies to the thread only the parts that posted | fix the cause found. A failed worker answer goes to the mind as `say_next` does, retold in one to three sentences, never "as it is". The existing thread copy is sent whole when the Meet post failed: the same `_copy` path, no second copy | live: posts land. Unit: a failed answer post makes a turn told the answer, not `UNPOSTED`, and the copy carries the whole text |
| 4 | `follows` counts any last Valor line (the join line, unposted text) | follows only a spoken reply whose turn answered someone, or `went_on` | replay 03:59:33: "He's back" after the join line starts no turn; Tom's "Hey Valor" gets the one reply |
| 5 | The ok is scheduled on any name match, before the mind decides | the ok plays only when the mind's first part is a tool call (words are the answer itself) and after `ACK_AFTER_S` quiet. Combined with `AFTER_ACK`: named in a hypothetical, tool call, then nothing written gives one re-asked line, its "thought I was asked, I'll leave it to you". With no tool call there is no ok and no re-ask. `NOW_GROUP`: a name inside what one person tells another is not being addressed | replay 04:40:21, mind writes nothing: no ok, nothing said. Named, tool, then nothing: ok, then the re-ask's one line. Named question with a tool: ok then answer |
| 6 | 0 tool calls all call. The mind ran 12 times, only on turns naming him (tools work: the stuck session called `leave` at 05:12). Tom's decisions (#164696, #164706) were said to the room. The one turn after them (04:02:59, on "Valar, back to you") is told to settle only what "the person you answer decides just now", so it restated the decision as a condition and settled nothing | (a) INSTRUCTIONS: a decision anyone made in the lines since your last reply is settled before you answer. (b) Decisions said without his name: the update (7) is given the heard lines numbered (`#n`) and writes each new one as `Decided: #n, who: read-back`. A `Decided:` line is a decision only when its `#n` is a heard line by that person (not Valor's): its source is that line, cited in the fact, so a line citing no heard words is no decision and stays out, as the invented 8-letter rule would. Recorded through `settle`'s own path (`_do`: decided, `_record`, read-back post), the update a second caller of it. Twice: the update is given the decided list and writes only decisions not in it; a heard line already cited by a decision is not recorded again. Overtaken: when a settle lands while an update runs, the update's result (topics and `Decided:` lines) is dropped as today, and the settle's own `prepare` runs the next update over the same lines (from the last update that was kept), which names the unnamed decision again | replay 04:02: a fake mind's settle after #164706 records it (prompt asserted). A fake update `Decided: #k, Tom: not sending it` after unnamed lines records it, cited, and posts the read-back. A `Decided:` citing no heard line, or a Valor line, records nothing. Mind settles a decision, next update names it too: recorded once. A settle during an update: that update records nothing, the next records the unnamed decision. Live: an unnamed decision recorded |
| 7 | The state updates only after a turn that spoke and reads `lines[-40:]`. `UPDATE` lets the worker write "Decided" in prose (the invented 8-letter rule) | `prepare` also after every 20 heard lines. The update reads every line since the last kept update, numbered (bounded by `CALL_SO_FAR`). Topics never say decided: decided comes only from the decided list and cited `Decided:` lines (6b) | 25 unnamed lines ask an update holding all 25; prompt text asserted |
| 8 | `watch` counts every other participant, so the notetaker kept the room from ever being empty (stayed until steered out at 05:12) | a name with "notetaker", Fathom, Otter, Fireflies, Read.ai or tl;dv is not a person: not in `present`, so not for leaving and not for 1:1 against group. One name tuple, so a missed bot is a one-line change | only "Fathom Notetaker" left: leaves after `EMPTY_S`. Tom plus a notetaker gets `_here`'s 1:1 line and an ok on every line. Live |
| 9 | A worker answer posts as `On "{question}": …`, and a steer's `look up:` text is an internal note | an answer to a steer's lookup posts the answer alone | `look up:` steer: post text has no note |
| 10 | The first state said "02:15" and "audio was disconnected" | trace in build. If the reader gets no times for earlier sessions, give it each one's join, end and reason from the ledger. The "disconnected" line was the double reply 4 removes | a test only if a code cause is found; else named in the delivery |

**Live test** (tests/test_live_meet.py, Valor plus his second device and extra
devices, one named "Fathom Notetaker"):
- a "Vala" question is answered
- no Valor sound while a device talks
- chat posts land
- one reply to a greeting after the join line
- no ok without an answer
- a decision said to another device, without Valor's name, is recorded
- the call leaves once only the notetaker remains

**Out of scope:** two speakers in one heard turn (P-043), the deaf session
(15a6d17efafe), and answer length beyond what 3 removes.

**Rounds:** critique 1 (the item-6 revision), review 1 (ten interacting fixes in
the live call path, on another task's work).
