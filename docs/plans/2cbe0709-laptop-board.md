# At my laptop: Tom's decisions beside "At Valor's Macs"

Tom, #valor-product, 2026-12-18: 03:34 "I need a decision and action board for
when I'm at my laptop... I can't find all the threads to act on unless the list
is in one place"; 03:37 "same as the at the office action board with tabs";
03:38 "copy a terminal command or see all the context without listing naked id
numbers"; 03:43 "change at the office to at-valors-macs because that's actually
the distinction for todo items". Mission: rule 2 (capability on Tom's ask).
Nothing blocks, refuses or approves: no governance added. It extends the one
list of what waits on Tom (`core/record.py` `waits`) and the one writer of this
Sheet (the watch's reconcile).

## What is built

1. **Rename.** "At the office" becomes "At Valor's Macs" everywhere: the Sheet's
   title and first tab, `core/office.py` → `core/todo.py` (the Sheet, both tabs),
   `python -m core office add|done` → `todo add|done`, the restart event's
   `MARK`, the persona's "At the office, not in chat" (same word count), the
   watch, `core/health.py`, docs and tests.
2. **Tabs.** "At Valor's Macs" (today's rows) and "At my laptop", each range
   named by its tab; each tab's Key column hidden by hand after the merge.
3. **Macs tab: a Command cell** after Step: the step's first backticked span,
   ready to copy; blank when none. `read` maps columns by the header row's
   names, so today's 8-column rows carry over (a write puts them in `HEADER`
   order). `todo add` takes `--command`.
4. **Writes clear what they drop.** `write` pads with blank rows to the length
   it read, so a deleted row leaves no cells behind (today's `update` from A1
   would leave old trailing rows).
5. **This Mac's asks** (`todo.asks(conn)`): for each spec placed here,
   `record.waits` over its reach, kept when it waits on Tom, de-duplicated by
   Key (a task in two specs' reach is one row):
   - a task's open question, unless a post relaying it waits on someone else;
   - a post's pending wake in Tom's own chat (operator chat, his DMs) or whose
     note names Tom; `gone` posts and named wakes left out. A post row leaves
     with its wake: a reply to the post or in its thread, or a turn spending
     it; a reply in his DM that does not reply to it leaves the row until the
     wake is due (critique: clearing on any message from Tom would hide asks
     still open). Stated in `core/todo.py`.
   Columns: **Needed** (the note's first line; for a question "Decide: <the
   task's request>"), **Context** (rest of the note, or the question's full
   text), **Recommendation** (the note's `Recommend:` line; for a question its
   stated defaults), **Command** (the note's `Command:` line), **Project**,
   **Waiting since** (Bangkok), **Answer here**, **Key**. The link is the board
   post Tom reacts to when there is one (`board._posts`' `question:<id>`), else
   the relaying post, else the chat. Slack: `https://slack.com/archives/<C>/p<ts
   without dot>`, plus `?thread_ts=<root>&cid=<C>` in a thread. Telegram group:
   the stored `-100<n>` id loses `-100`, `https://t.me/c/<n>/<msg>`. Else the
   room's name ("Tom's DM on Telegram"). Task ids and message ts are stripped
   from text cells; ids live only in links, commands and the hidden Key
   (`<Mac>:q:<task>:<qid>`, `<Mac>:post:<chat>:<ts>`). `waits`' post entry gains
   the sent part's thread root.
6. **The watch, on every Mac**, writes this Mac's asks to
   `~/Desktop/Valor/asks/<Mac>.json` when they changed (iCloud; specs are
   unreadable over ssh, checked on all four Macs 2026-12-18). **On the main
   Mac**, after the Macs reconcile and its publish, so a laptop failure never
   holds up those: `todo.reconcile_laptop(files)` reads every Mac's file and the
   tab; adds new asks, rewrites changed ones, deletes a read Mac's rows whose
   ask is gone; a Mac with no file keeps its rows; oldest first; one read, at
   most one write.
7. **Sessions fill the row.** `skills/sdlc/converse.md`'s wake paragraph: on a
   wait on Tom, the note's first line says in plain words what he must decide
   or do and what it holds up, then `Recommend: ...`, and `Command: ...` when
   his action is a command.

## Out of scope

No message to anyone; the restart event keeps only Macs rows; no laptop rows
added by hand; held `question` facts (no thread to answer in); no cleanup of a
retired Mac's asks file.

## Tests (fake Google, fixture ledgers; no live spend)

- asks: open question → row; answered, stopped, not waiting → none; relayed by
  a post naming Tom → one row with that post's link, Recommend and Command, no
  task id in text cells; relayed to someone else → none; DM post → row; post
  then a later message from Tom in that chat (and in its thread) → none; a
  message from someone else, or Tom's before `set_at` → row stays; team-chat
  post not naming Tom, named wake, gone post → none; a task in two specs → one
  row; a board question with a board post links that post.
- links: Slack top level and in a thread; Telegram `-1001234567890` →
  `t.me/c/1234567890/<msg>`; a DM with no link.
- reconcile_laptop: add; unchanged writes nothing; changed rewritten; gone
  ask's row deleted and its cells blank on the fake Sheet; a Mac with no file
  keeps rows; oldest first; a laptop write that fails leaves the Macs tab and
  event written.
- Macs tab: 8-column rows read by header; Command from a backticked step,
  blank without; `todo add --command`; renamed `MARK`; existing tests updated.
- watch: a Mac with no targets writes its file; only the main Mac reconciles
  the laptop tab; an unchanged file is not rewritten.

## Rollout and done

Before merge, safe under the old code (which reads the first tab unnamed): by
hand rename the Sheet and its first tab, add "At my laptop", and replace the
old `MARK` block in the restart event. Then merge; each Mac's own update job;
after a watch run on each Mac, compare the tab with each project's `valor-record
waits` and open three links. Done when Tom opens it at his laptop and finds
today's open asks with working links (rule 5), recorded with the date.

As built after review (2026-12-18): sessions wrote `post: <file>` on the line under a wake's delay,
which was read as note, so the wake watched no post and the next one replaced it: the long-page,
history-purge and key-roll asks never showed. `session.posted` reads that line as the post, a post
file an earlier turn sent is found by name, and a wake is spent by the name its turn gave it then.
The watch's `Ran` carries the wording run, so its spend is counted.
