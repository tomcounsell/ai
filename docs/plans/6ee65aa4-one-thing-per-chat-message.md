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

**yudame/skills, by PR from valorengels (as PR #10 and #18), merged first:**
- `chat.md` **Length** becomes **One thing per message**: a few lines,
  readable on a phone in 30 seconds, about one thing the reader can answer or
  act on in a line, at most one ask. Several things at once go as several
  short messages over time, most pressing first, or a short lead with the rest
  in its thread or an attached file; never one message holding them all.
- `chat.md` gains one line under it on questions: one per message with its
  default; several for one person at once go as a short lead saying how many,
  then each as its own message (in the lead's thread where the chat has one);
  a numbered list of questions belongs in an email or a document.
- `tests/check_writing.py` asserts both; `plans/` gets the repo's usual note.

**This repo, merged by the kernel after the skills PR is merged:**
- `ops.md` morning brief: the brief itself is one short message, readable on
  a phone in 30 seconds: the one thing that matters most today and at most one
  question. Done, plan, waiting-on-whom, Monday's week and the monthly review
  go in its thread as short replies, or in the Sheet or an attached page.
- `ops.md` "Fewer questions": keeps "only when one blocks work, then all of
  that person's at once" and "No drip of batches" (Tom, 2026-12-04); "numbered"
  becomes: in a chat each question is its own short message, per the chat
  addendum; a numbered list in one message only in an email or a document.
- `voice.md`: the "One thought per message" sentence extends to updates and
  briefs, pointing at the same split (several messages, or a lead plus thread
  or made thing).
- `tests/test_kernel.py`: the voice test and the ops-rhythm test assert the
  new wording and that "numbered, each with its default" is gone.

## Out of scope

Any hook, check, gate, review layer or length counter (governance, no grant).
`persona/conduct.md`'s "one batch from a task" (task to session, not to a
client). Calls. Sending anything to the client room. No client names in
either public repo (tests use made-up names).

## Tests that show it works

- `python3 tests/check_writing.py` and `check_skills.py` pass in yudame/skills.
- Here: the two updated kernel tests; full suite under 5 minutes.
- Cases beyond the obvious: a chat without threads (iMessage) still gets
  separate short messages; an email or document keeps a numbered batch; the
  brief's Monday and month-start additions land in the thread, not the lead;
  the rendered persona (chat session and every task stage) carries the voice
  sentence.
- Report: two of the dense client messages rewritten under the new wording,
  in the report only, never sent.
