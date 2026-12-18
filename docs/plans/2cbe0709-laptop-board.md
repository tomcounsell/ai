# At my laptop: Tom's decisions on the "At the office" Sheet

Tom, #valor-product, 2026-12-18 03:34 UTC: "I need a decision and action board
for when I'm at my laptop... at the desktop I can't find all the threads to act
on unless the list is in one place"; 03:37: "same as the at the office action
board with tabs for filtering based on whether I'm at the office or just at my
laptop"; 03:38: "Make it very flexible so that I can copy a terminal command or
see all the context without listing naked id numbers." Mission: rule 2
(capability on Tom's ask). Nothing blocks, refuses or approves anything: no
governance is added. It extends the one mechanism already listing what waits
on Tom (`core/record.py` `waits`) and the one putting rows on this Sheet (the
watch's `office.reconcile`).

## What is built

1. **Two tabs.** At rollout, by hand: the Sheet's tab `To do` is renamed `At
   the office`; a tab `At my laptop` is added; each tab's Key column hidden.
   `core/office.py` names each range by its tab.
2. **Office tab: a Command cell.** `HEADER` gains `Command` after `Step`: the
   first backticked span of the step (`sudo visudo -f ...`), ready to copy;
   blank when the step is not a command. `read` maps columns by the header
   row's names, so today's 8-column rows (and a column Tom moves) carry over;
   `office add` takes `--command`.
3. **This Mac's asks** (`office.asks(conn)`): for each spec placed here,
   `record.waits` over its reach, kept when it waits on Tom:
   - a task's open question, unless a post relaying it waits on someone else;
   - a post's pending wake in Tom's own chat (operator chat, his DMs), or whose
     note names Tom; a `gone` post and named wakes are left out.
   Each is one row: **Needed** (the note's first line; for a question "Decide:
   <the task's request>"), **Context** (the rest of the note, or the full
   question text with the request), **Recommendation** (the note's
   `Recommend:` line; for a question its stated defaults, else "in the
   thread"), **Command** (the note's `Command:` line), **Project**, **Waiting
   since** (Bangkok time), **Answer here** (a link: Slack
   `https://slack.com/archives/<C>/p<ts>`, with `?thread_ts=<root>&cid=<C>` in
   a thread; Telegram `https://t.me/c/<id>/<msg>` in a group; else the chat's
   room name, e.g. "Tom's DM on Telegram"), **Key** (`<Mac>:q:<task>:<qid>` or
   `<Mac>:post:<chat>:<ts>`). A relayed question takes its post's note and
   link. Task ids and message ts are stripped from text cells; ids appear only
   in links, commands and the hidden Key. `record.waits`' post entry gains the
   sent part's thread root, which the link needs.
4. **The watch, on every Mac**, first in each run: writes this Mac's asks to
   `~/Desktop/Valor/asks/<Mac>.json` (iCloud, which every Mac syncs: specs are
   unreadable over ssh, checked 2026-12-18 on all four), only when they
   changed. **On the main Mac**, with the office reconcile:
   `office.reconcile_laptop(files)` reads every Mac's file and the laptop tab,
   adds a row per new ask, rewrites a changed one, **deletes** a row of a
   read Mac whose ask is gone (answered anywhere: the question answered, the
   wake dropped by a reply or not set again); rows of a Mac with no file are
   kept. Oldest first. One read, at most one write.
5. **Sessions fill the row.** `skills/sdlc/converse.md`'s wake paragraph: on a
   wait on Tom, the note's first line says in plain words what he needs to
   decide or do and what it holds up, then `Recommend: ...`, and `Command:
   ...` when his action is a command; these become his laptop row. No change
   to `persona/conduct.md` (at its word cap).
6. **Docs**: `core/office.py` and `routines/watch/runner.py` docstrings,
   `docs/machine.md`'s Sheet entry, `python -m core` help.

## Out of scope

No message to anyone; the restart event's description keeps only office rows;
no laptop rows a session adds by hand (the wake is the one way); `question`
facts a lead holds unasked (no thread to answer in); no change to who answers
or how; no cleanup of a retired Mac's asks file.

## Tests (fake Google, fixture ledgers; no live spend)

- asks: open question → row with its request, full text, chat link; answered,
  stopped, or not waiting → none; relayed by a post naming Tom → one row with
  that post's link, Recommend and Command lines, no task id in any text cell;
  relayed to someone else → none; post in Tom's DM → row; team-chat post whose
  note does not name Tom → none; named wake, gone post, post replied to → none.
- links: Slack top level and in a thread, Telegram group, a DM with none.
- reconcile_laptop: new ask added; unchanged writes nothing; changed text
  rewritten in place; gone ask's row deleted; a Mac with no file keeps rows;
  rows sorted oldest first.
- office tab: old 8-column rows read by header into the new header; Command
  from a backticked step, blank without one; `add --command`; existing tests
  updated for the new column.
- watch: a Mac with no targets still writes its file; only the main Mac
  reconciles the laptop tab; the file is not rewritten when unchanged.

## Rollout and done

Merge; each Mac's own update job; the tabs set up by hand; after a watch run on
each Mac, compare the laptop tab with `valor-record waits` of each project and
open three links in the browser. Done when Tom opens it at his laptop and finds
today's open asks with working links (rule 5), recorded with the date.
