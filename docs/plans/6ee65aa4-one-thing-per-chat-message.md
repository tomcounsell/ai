# One thing per chat message: the editor pass's chat wording

Tom, Telegram DM, 2026-12-25 11:40 UTC (message 12329): improve "the message
edit review hook"; ops Valor writes large dense messages when many things
happen at once, so a client owner's messages "are often too dense" to answer
in a chat. The "hook" is the editor pass, which is wording only
(`docs/plans/editor-pass.md`). This changes that wording; it adds no hook,
check or review step, so no grant is needed.

Done when Tom has seen ops briefs and questions to a client written this way.

## Evidence (observed 2026-12-25; detail with names in the private folder, `projects/valor/dense-chat/evidence.md`)

- A client owner's ops room, 12-11 to 12-23: none of nine morning briefs got
  a reply. The densest five ran 71-125 words, each holding 4-6 separate items
  with one to five asks, the ask last or buried. One question was answered two
  days later in another thread; the rest never. The owner wrote on 12-15 that
  they had "dropped the ball on responding" and would "review all unread
  messages tomorrow". They answer, in a line, in threads they start.
- The owner's iMessage 1:1 and Slack DM: no sends from Valor in the two weeks
  (the machine's ledger holds 139 Slack sends and no iMessage send; the Slack
  DM is empty), so the two rewrites come from the ops room.
- Tom's own rhythm room: briefs of 41-147 words in four bullet sections, two
  numbered asks with a default. General, not one client.

## Where the density comes from

1. Chat addendum (yudame/skills `writing/references/chat.md`): "a chat
   message should be a few lines" is the only length rule and its only number
   is the 600-word file threshold, so a 120-word, six-item message passes. It
   says nothing about items or asks per message.
2. `skills/sdlc/roles/ops.md` morning brief: done since last, today's plan,
   waiting on whom, plus "at most one held batch", Monday's week ahead and
   the monthly review, all in one post.
3. `ops.md` "Fewer questions": "then all of that person's at once, numbered,
   each with its default", which in a chat is one numbered message.
4. `persona/voice.md` "Writing in a team chat or a DM": "One thought per
   message" sits beside "in chitchat", so briefs and updates read as exempt.

## What will be built (change existing text; no new rule beside it)

**Questions, one rule in two cases.** Live (the person is answering now):
the persona's existing `persona/conduct.md:190`, "A live chat asks one at a
time, most load-bearing first", reused, not restated. Not live (a brief, a
sweep, or a question left unanswered past the sitting) with more than one
blocking question for that person: one short chat line saying how many, and
every question numbered with its default in an attached page or an email,
the "numbered batch only in an email or a document" case. So nothing waits
behind an unanswered question 1 and nothing drips across briefs (Tom,
2026-12-04). `conduct.md` is unchanged.

**yudame/skills, by PR from valorengels (as PR #10 and #18), merged first:**
- `chat.md` **Length** becomes **One thing per message**: a few lines,
  readable on a phone in 30 seconds, one thing the reader can answer or act
  on in a line, at most one ask. When several things are happening, send the
  one that matters most; the rest go in an attached file (or its thread, once
  asked for), or as their own short message later as each comes up. Never one
  message holding them all, never a burst.
- `chat.md` **Questions**: the two cases above, in one line; a numbered list
  of questions goes only in an email or a document.
- `tests/check_writing.py` asserts both; `plans/` gets the repo's usual note.

**This repo, merged by the kernel after the skills PR is merged:**
- `ops.md` morning brief: one short message, readable on a phone in 30
  seconds; keeps "Give before asking": the thing made for them (or the one
  thing that matters most today), then at most one ask: a single question, or
  the line naming how many with the numbered page. Done, plan,
  waiting-on-whom, Monday's week and the monthly review go in the Sheet or an
  attached page, in its thread only when asked; in a chat without threads,
  no further messages. "At most one held batch" goes.
- `ops.md` end-of-day sweep: its "No surprises" post, when it posts, holds
  the slip that matters most; any others go in the Sheet or a page it names.
- `ops.md` "Fewer questions": keeps "only when one blocks work, then all of
  that person's at once" and "No drip of batches"; "numbered, each with its
  default" becomes the two cases above.
- `voice.md`: "One thought per message" is no longer scoped to chitchat; it
  covers updates and briefs, the rest in a made thing or asked for.
- `tests/test_kernel.py`: the voice and ops-rhythm tests assert the new
  wording, that "numbered, each with its default", "At most one held batch"
  and "in chitchat" scoping are gone, and that "Give before asking" stays.

## Out of scope

Any hook, check, gate, review layer or length counter (governance, no grant).
Any change to `persona/conduct.md` (reused as it is). Calls. Sending anything to the client room. No client names in
either public repo (tests use made-up names).

## Tests that show it works

- `python3 tests/check_writing.py` and `check_skills.py` pass in yudame/skills.
- Here: the two updated kernel tests; full suite under 5 minutes.
- Cases, each an assertion on the wording: live questions one at a time;
  several blocking questions outside a live exchange go as one line plus a
  numbered page or email; a threadless chat gets no burst after the brief;
  the brief's extras and the sweep's further slips go to the Sheet or page;
  the rendered persona (chat session and every task stage) carries the
  voice sentence.
- Report: two of the dense client messages rewritten under the new wording,
  in the report only, never sent.
