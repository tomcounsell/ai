# A call's notes arrive as a Google Doc (task be09f74c9c4c)

Tom, #valor-dev, 2026-12-29: "Notes from a call should come in as a meeting
notes in a Google doc, same as everyone who is using yudame tools for meeting
recording." Observed 29 Dec (call qoz-gbrp-mvq): the chat session attached
Gemini's `<date> <title>.md` to the thread, as the ended report and
`skills/sdlc/converse.md` (**Calls**) tell it to.

## What Yudame Tools already does (read in yudame/yudame-tools, origin/main)

- After a meeting, the app's worker uploads `notes.md` to the account's
  Meetings folder in Drive **converted to a Google Doc**
  (`MeetingWorker.upload`, `GoogleDrive.upload(convert: true)`), rewriting it
  first from `summary.json` with links to the transcript and recording Docs.
  It writes the Doc's link to `meta.json` `links` (a flat array:
  `["notes", url, ...]`).
- It already does this for Valor's calls: the 29 Dec folder's `meta.json` has
  `links.notes` = docs.google.com/document/d/1dt3xZ3i…/edit. That Doc is owned
  by valor@yuda.me and **shared with no one** (Drive permissions read with gws).
- **Share** is the app's one sharing path: it writes `share.json` in the
  meeting's folder (`{"wanted": [...], "shared": [], "problems": {}}`, files
  `notes`, `transcript`, `recording`); the worker's pass then shares each file
  with anyone at yuda.me who has the link (`ShareRule`, `settleShares`) and
  marks it in `shared`. The installed app (0.4.0, the Cowboy) has it.
- The worker passes on launch, network changes and every 15 minutes; nothing
  else wakes it (the `meetings` CLI only reads). The 29 Dec notes went up ~3
  minutes after the call; it can be up to ~15.

So nothing new is written to make or share the Doc: Valor's call asks for the
app's Share and waits for the app.

## What changes (core/call.py, converse.md, docs)

1. `summarise` writes `share.json` (all three wanted, none shared) with the
   other files in staging, so the app's first pass on the folder uploads and
   shares it. It stops writing Gemini's separate `<date> <title>.md` and drops
   `markdown` from the summary schema and prompt: nothing else reads them, and
   the Doc is the app's notes, as every Yudame Tools user gets them.
   `summarise` returns the kept `folder` instead of `path`.
2. The **ended report** goes at once, as now, with the tasks, decisions and
   read-backs, and one notes line: the notes go to Drive as a Google Doc when
   Yudame Tools backs the call up; a `notes` report brings its link; post
   nothing about the notes before it. No text says to attach a file.
3. After `end`, the call process waits for the app: it reads the folder's
   `meta.json` and `share.json` every 10 s until `links.notes` is there and
   `notes` is in `shared`, up to 20 minutes (one app pass plus the upload).
   Then a `notes` report: "The call's notes are a Google Doc, shared with
   anyone at yuda.me who has the link: <link>. Post that link in the thread it
   was asked in (reply_to …) with at most one short line; attach no file and
   paste no notes." Past 20 minutes: the report says the notes are not in
   Drive yet (Yudame Tools on <machine> has not backed them up), to say so in
   one line; `valor-record call <code>` has the summary.
4. `skills/sdlc/converse.md` **Calls**: the one rule, rewritten to match (no
   file, the Doc link with at most one short line, from the `notes` report).
   `docs/bridges/meet.md`'s after-the-call paragraph says the same.
5. The 29 Dec call: write its folder's `share.json` the same way; once the
   app's pass shares it, confirm with gws that the Doc reads "anyone at
   yuda.me with the link", and hand its link to the session.

Out of scope: changing Yudame Tools (a folder watcher would make the wait
seconds; a product note for Tom, not built); Zoom/Meet bridges; the summary's
content beyond dropping the unused document; old calls other than 29 Dec.

## Tests (documented behaviour)

- `summarise` (fake Gemini, temp store): the kept folder has `share.json`
  decoding as the app's `MeetingShare` (wanted = notes, transcript, recording;
  shared and problems empty), and no `<date> <title>.md`.
- `end` with a summary: the report has no "files"/"attach" instruction and
  says the notes Doc comes in its own report.
- The wait: given a folder whose `meta.json` (shaped as the real one, flat
  `links` array) has a notes link and `share.json` shares notes, the `notes`
  report carries that link and the one-short-line rule; with the link but not
  yet shared it keeps waiting; with nothing by the bound (fake clock) it gives
  the one-line "not in Drive yet" report; once per call.
- The live session test in `tests/test_live_meet.py`: given a `notes` report,
  the session posts one message with the Doc link, no `files`, at most one
  line besides the link; the old attach test is replaced.

## Rollout and what to check

Merge; `core update --wait` on the four Macs through each Mac's update job.
At build, check on each Mac that Yudame Tools is running and signed in to
Google as Valor (a recent call folder's `meta.json` has `links.notes`), and
that a call process living 20 minutes past its end holds nothing a new call
needs. No new check, gate or guard.
