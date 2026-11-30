# Group-call bugs from the 2026-11-30 call (P-049)

Case: call session 601475057f23, Meet 2026-11-30 03:59-04:49 UTC, findings task
dd307c071048 (line ids there). Builds on task 15a6d17efafe's branch, which already
has the name family (`Vala`, bug 1) and the re-ask after an "ok" with nothing
written (`AFTER_ACK`): rebase onto it, or onto main once it merges; do not redo them.
Each fix is its own commit with its test; no new check or guard.

| # | Cause (core/call.py on 1252122ab unless named) | Fix | Test (tests/test_call.py, fake Gemini) |
|---|---|---|---|
| 1 | `MISHEARD` lacked `vala` | done in 15a6d17efafe (3d2e6e0d2) | its replay; the live test below |
| 2 | A reply's first sound plays whoever is talking (`_say` releases at once); barge-in hears only `self.answering`, and a turn answering no one (`who=None`, `_say_unposted`) has none | the first sound of a reply waits until no one has voiced for `ACK`-style quiet; a turn answering no one is cut by anyone; mid-answer, only the person answered cuts him off (side talk does not; answered 2026-11-30: hold for the next chance to talk, Tom 2026-11-19) | replay 04:01:16 (answer held while another person talks, starts after); unposted turn cut by any speaker |
| 3 | Chat post fails "chat box was not there": `sendChatMessage` selectors (vendor payload :131) vs the live Meet DOM. **Reproduce first** on a test Meet with the real call's shape (host plus 3, a notetaker-like extra device); fix the selector or panel-open path found | the selector/open fix in the payload; when the chat still fails, a worker's answer goes to the mind as an answer to give in its own words (one to three sentences, like `say_next`), never `UNPOSTED` "as it is", and the full text is copied to the thread the call was asked from (answered 2026-11-30); the join notice is said only into quiet (2) | live: posts land; unit: a failed post of a worker answer yields a mind turn told the answer, not the text verbatim |
| 4 | `follows` (:1596) counts any last Valor line, the join notice and unposted text included | follows only a spoken reply that answered someone (its turn had `answering`), or `went_on` | replay 03:59:33: "He's back" after the join line starts no turn; Tom's "Hey Valor" gets the one reply |
| 5 | The ok is scheduled on any name match (:1608) before the mind decides | the ok waits for the mind's first part (a tool call or words) as well as `ACK_AFTER_S` of quiet; a turn the mind leaves empty says nothing. `NOW_GROUP` says a name inside what someone tells another person (a suggestion, a question about Valor) is not being addressed | replay 04:40:21: no "One sec."; a named question with a tool round still gets its ok; prompt text asserted |
| 6 | No `settle` all call: the mind is only run when addressed, and "noted" (INSTRUCTIONS' task line) records nothing | task line: a task given is recorded with `settle` (read-back, by) then "noted"; a decision Tom made in the lines since Valor last spoke is settled in the next turn that speaks | fake mind calling settle on a "noted" task records a decision row; live: a decision recorded |
| 7 | State updates only after a turn that spoke (`prepare`, "never on a timer") and reads `lines[-40:]` (:2403); `UPDATE` lets the worker write "Decided" | `prepare` also after every `UPDATE_LINES` (20) heard lines; the update reads every line since the last update (bounded by `CALL_SO_FAR`); `UPDATE` says decided comes only from the "Decided in this call" list, which is what `settle` wrote | 25 heard lines with no Valor turn ask an update; the update prompt holds lines 1-25; prompt text asserted |
| 8 | `watch` (:2472) counts every non-me participant, so a notetaker keeps the room "not empty" (stays; the session sat there until steered out at 05:12) | a participant named as a notetaker (`Notetaker`, `Otter`, `Fireflies`, `Read.ai`, `tl;dv`, `Fathom`, any name with "notetaker") is not a person anywhere: not in `present`, so not for leaving and not for 1:1 against group (answered 2026-11-30); matched by name, so a missed bot is a one-line change, said in the report | page state with only "Fathom Notetaker" left leaves after `EMPTY_S`; Tom plus a notetaker is a 1:1 (`_here`, ack on every line); live |
| 9 | A worker answer is posted `On "{question}": {answer}` (:2290); a steer's `look up:` text is an internal note | an answer to a steer's lookup is posted as the answer alone | steer `look up:` → post payload has no note text |
| 10 | Minor: the first state's "02:15" and "audio was disconnected" | trace in build: if the reader is given no times of the earlier sessions, give it each earlier session's join/end times and reason from the ledger; the "disconnected" line was the double reply removed by 4 | test only if a code cause is found; else named in the delivery |

**Live test** (tests/test_live_meet.py, Valor plus his second device and extra
devices, one named "Fathom Notetaker"): a "Vala" question answered; no Valor
sound while a device talks; chat posts land; one reply to a greeting after the join
line; no ok without an answer; "Valor, we've decided X" recorded as a decision; the
call leaves once only the notetaker device remains.

**Out of scope:** separating two speakers in one heard turn (P-043); the deaf
session (15a6d17efafe); answer length beyond what 3 removes.

**Tests run:** `tests/test_call.py`, `tests/test_meet*.py`, the full suite under
5 minutes; the live test once on the Cowboy.
