# No notes for a call no one else came to (bug fix, task 00078769)

A bug fix (hard rule 9): this file exists for the plan stage only and the
fix commit deletes it, so the merged diff is one commit with its test.

## The defect

Tom, 2026-12-31 11:50 UTC: "No need to even create any notes if there was no
meeting". Observed 2026-12-31, call ec61411344a2: it ended "no one else came"
and still made a meeting-notes Google Doc and a `notes` report.

`Call.summarise` (`core/call.py`) skips the summary only when the call was
stopped hard or `self.lines` is empty. A call no one came to still has lines
(Valor's own join line), so it is summarised, kept in the Yudame Tools store
with `notes.md` and `share.json`; the app backs it up to Drive as a shared Doc,
`end()` gets a `folder`, and `notes_due` sends the `notes` report.

## The fix

- `Call.watch` keeps who came on the call (`self.came`, today the local
  `came` set: everyone but Valor and notetakers ever present) instead of a local.
- `summarise` returns None, removing the staging folder, when `self.came` is
  empty, exactly as for no lines: no Gemini call, nothing kept in the store, so
  no Doc. `end()` then has no `folder`, so `notes_due` (which selects
  `call.ended` rows with a folder) sends no `notes` or `notes-late` report.
- The ended report keeps the reason ("no one else came") in its first line;
  its no-summary line is unchanged.

No new check or gate: the existing "nothing to summarise" exit covers one more
case it was meant to.

## Tests (`tests/test_call.py`)

1. A call no one else comes to (`ALONE_S` short, only Valor and a notetaker
   present, a line of Valor's own in `lines`): it ends "no one else came", the
   store has no folder, Gemini summarised nothing, `call.ended` has no
   `folder`, the ended report says "no one else came", and `notes_due` sends
   no `notes` report. Fails on today's code, passes after.
2. A call with one other person is unchanged: the existing
   `test_after_the_call_gemini_summarises_the_recording_and_the_folder_appears_in_the_store_whole`
   (Logan speaks; folder with `notes.md` and `share.json`) stays green.

Full `tests/test_call.py` and the full suite before merge. Rollout through each
Mac's update job after merge.
