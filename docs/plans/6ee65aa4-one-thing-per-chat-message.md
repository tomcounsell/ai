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

One question rule, the persona's existing one: `persona/conduct.md:190`
"A live chat asks one at a time, most load-bearing first". A chat with a
client is a live chat; chat.md and ops.md point at that rule instead of
stating a third. It avoids Tom's 2026-12-04 drip because a person's held
questions are all asked in one sitting, the next as soon as the last is
answered, never spread across days or briefs. `conduct.md` itself is
unchanged (it is at its word cap and already says this).

**yudame/skills, by PR from valorengels (as PR #10 and #18), merged first:**
- `chat.md` **Length** becomes **One thing per message**: a few lines,
  readable on a phone in 30 seconds, about one thing the reader can answer or
  act on in a line, with at most one ask. When several things are happening,
  send the one that matters most; the rest go in an attached file (or its
  thread, once asked for), or as their own short messages later, as each
  comes up. Never one message holding them all, and never a burst of them.
- `chat.md` **Questions** (one line beside it): one per message, with your
  default, asked one at a time, most load-bearing first, the next once the
  last is answered, so a one-word answer always matches its question, with or
  without threads. A numbered list of questions belongs in an email or a
  document.
- `tests/check_writing.py` asserts both; `plans/` gets the repo's usual note.

**This repo, merged by the kernel after the skills PR is merged:**
- `ops.md` morning brief becomes one short message, readable on a phone in
  30 seconds. It keeps "Give before asking: lead with something made for
  them": the thing made for them (or, on a day with none, the one thing that
  matters most today), then at most one question. Done since last, today's
  plan, waiting-on-whom, Monday's week ahead and the monthly review go in the
  Sheet or an attached page the brief names in a phrase, and in its thread
  only when asked (as today). The same holds in a chat without threads: no
  further messages at 06:30.
- `ops.md` "Fewer questions": keeps "only when one blocks work, then all of
  that person's at once" and "No drip of batches" (Tom, 2026-12-04);
  "numbered, each with its default" becomes: in one sitting, one at a time as
  your persona's live-chat rule says, each with its default; a numbered batch
  only in an email or a document. The brief's "At most one held batch"
  becomes "at most one question; the rest of that person's follow it one at
  a time once it is answered".
- `voice.md`: "One thought per message" is no longer scoped to chitchat; it
  covers updates and briefs too, with the rest in a made thing or asked for.
- `tests/test_kernel.py`: the voice test and the ops-rhythm test assert the
  new wording, that "numbered, each with its default" and "At most one held
  batch" are gone, and that "Give before asking" stays.

## Out of scope

Any hook, check, gate, review layer or length counter (governance, no grant).
Any change to `persona/conduct.md` (reused as it is). Calls. Sending anything to the client room. No client names in
either public repo (tests use made-up names).

## Tests that show it works

- `python3 tests/check_writing.py` and `check_skills.py` pass in yudame/skills.
- Here: the two updated kernel tests; full suite under 5 minutes.
- Cases beyond the obvious, each an assertion on the wording: a chat without
  threads (iMessage) asks one question at a time and its brief sends no
  further messages; an email or document keeps a numbered batch; the brief's
  Monday and month-start additions go to the Sheet or page, not the lead or
  the thread; held questions stay in one sitting (no drip); the rendered
  persona (chat session and every task stage) carries the voice sentence.
- Report: two of the dense client messages rewritten under the new wording,
  in the report only, never sent.
