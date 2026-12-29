# A call's notes arrive as a Google Doc (task be09f74c9c4c)

Tom, #valor-dev, 2026-12-29: "Notes from a call should come in as a meeting
notes in a Google doc, same as everyone who is using yudame tools for meeting
recording." Observed 29 Dec (call qoz-gbrp-mvq): the chat session attached
Gemini's `<date> <title>.md` to the thread, as the ended report and
`skills/sdlc/converse.md` (**Calls**) tell it to.

## What Yudame Tools does (yudame/yudame-tools origin/main 92dfc35)

- The worker uploads a meeting's `notes.md` to the Meetings folder in Drive
  **as a Google Doc** (`MeetingWorker.upload`, `GoogleDrive.upload(convert:
  true)`), first rewriting it from `summary.json` by `NoteFormat.markdown`
  with links to the transcript and recording. It puts the Doc's link in
  `meta.json` `links` (flat: `["notes", url, ...]`); it re-sends the notes
  when `meta.notesChanged` is true (`Rules.needsUpload`).
- Users' notes are `MeetingSummary` in its current shape: `sections:
  [{heading, points: [{text, details}]}]`, `decisions`, `actions: [{task,
  owner, detail}]`, rendered as a `##` per section, `## Decisions`, `## Next
  steps` (Notes.swift). Valor's calls write the legacy shape (one `summary`
  paragraph), which renders as "Notes from before the sections": thinner.
- **Share** is the app's one sharing path: `share.json` in the folder
  (`MeetingShare {wanted, shared, problems}`); each worker pass (launch,
  network change, every 15 minutes) shares each wanted file with anyone at
  yuda.me who has the link and adds it to `shared` (`ShareRule`,
  `settleShares`). The 29 Dec Doc exists and is shared with no one (gws).

Nothing new makes or shares the Doc: Valor writes the app's files in the
app's current shape, asks for the app's Share, and reads back its link.

## What changes

1. **The summary in the app's shape** (`core/call.py`). `SUMMARY` and
   `SUMMARY_SCHEMA` ask for `sections` (topic headings, points with the
   specifics, what Valor answered and promised, what is still open as
   sections) and action `detail`, replacing `summary` (the paragraph) and
   `markdown`. `summary.json` is written as `MeetingSummary` (title,
   sections, decisions, actions), links applied to the points (`linked`);
   `notes_md` renders it as `NoteFormat.markdown` does. The separate
   `<date> <title>.md` is no longer written; `_unescaped` and its test go.
   `call.ended`'s `notes` (read by `valor-record call --search`) becomes the
   section points and decisions. The Meet code stays findable in `meta.json`
   and the record.
2. **Share asked for**: `summarise` writes `share.json` (all three wanted,
   none shared) with the other files in staging, before `keep`.
3. **`path` becomes `folder`** in `summarise`'s return. Its readers move with
   it: `end`'s branch (call.py:413) and docstring, and `run`'s fallback
   (call.py:2958-2961), which now tests `folder`, so a call with no summary
   still reports its recorded decisions once, and one with a summary does
   not write them twice. `call.ended` carries `folder` and `machine`.
4. **The ended report** goes at once, as now, with tasks, decisions and
   read-backs, and one line: the notes go to Drive as a Google Doc when Yudame
   Tools backs the call up, a `notes` report brings the link, attach no file.
   No text says to attach or send a summary file.
5. **The notes report, by the kernel's call sweep** (`core/call.py` `sweep`,
   already run each `serve` tick on every Mac), not by a call process left
   waiting, so a restart or an update mid-wait loses nothing. For each call
   ended on this Mac in the last 60 minutes with a `folder` and no notes
   report yet: once `meta.json` has the notes link and `share.json` has
   `notes` in `shared`, a `notes` report (once per call: its `about_key`):
   "The call's notes are a Google Doc, open to anyone at yuda.me with the
   link: <link>. Post that link in the thread it was asked in (reply_to …)
   with at most one short line; attach no file and paste no notes." Past 30
   minutes with neither: the report says Yudame Tools on <machine> has not
   backed the notes up yet, to say so in one line, and that `valor-record
   call <code>` has the decisions and transcript.
6. **Guidance**: `skills/sdlc/converse.md` **Calls** (the one session rule)
   and `docs/bridges/meet.md`'s after-the-call paragraph say the same. The
   persona has no call-summary text (persona/README.md).
7. **The 29 Dec call** (on the Cowboy): re-summarise it with the new prompt
   from its kept transcript and its recording fetched back from Drive (the
   local audio was deleted), write `summary.json` and `notes.md` in the
   sections shape, set `notesChanged` in `meta.json`, write `share.json`.
   Once the app's pass has re-sent and shared it, confirm with gws that the
   Doc's text has the sections and its permission is the yuda.me link one,
   then hand its link to the session.

Out of scope: changing Yudame Tools (it wakes only every 15 minutes; a
folder watcher would make it seconds: a product note, not built); the
bridges; old calls other than 29 Dec.

## Tests (documented behaviour), and the tests that move

- `summarise` (fake Gemini, temp store): `summary.json` has the
  `MeetingSummary` keys with non-empty `sections` and no `summary`/`markdown`;
  `notes_md` gives `NoteFormat.markdown`'s text for it (headings, points and
  details, Decisions, Next steps with detail); `share.json` is
  `{wanted: [notes, transcript, recording], shared: [], problems: {}}`; no
  `<date> <title>.md`; a PR number in a point becomes a link (moves
  test_call.py:192 off `markdown`).
- `end`: the report has no "files"/attach instruction and names the notes
  report; `run` with no summary but recorded decisions reports them once.
- `sweep`: shaped like the real `meta.json`; link and shared → one `notes`
  report with the link and the one-short-line rule, not repeated next tick;
  link but not shared → nothing yet; neither after 30 minutes → the "not
  backed up yet" report; another Mac's call → untouched.
- Fake Gemini notes carrying `markdown`/`summary` move to the new shape:
  test_call.py 2032, 2052, 2137, 2198, 2265, 2540, 2577/2592; the
  `_unescaped` test (3280) goes. tests/test_live_meet.py:284 asserts the
  notes line instead of "Gemini's summary of the call is"; the attach test
  (:785) becomes: given a `notes` report, the session posts one message with
  the Doc link, no `files`, at most one short line beside it.

## Rollout

Merge; `core update --wait` on the four Macs through each Mac's update job,
when no call is live there (`call.in_progress`). Before it, on each Mac:
Yudame Tools running and signed in as Valor (a recent call folder's
`meta.json` has `links.notes`). No new check, gate or guard.
