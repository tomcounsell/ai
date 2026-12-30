# Call fixes from the 30 Dec Zoom test call (task 7b51abc2)

Four bug fixes from task 36b5f8ab037b's review of call bec971ea354c (2026-12-30 03:02-03:24 UTC).
All in `core/call.py` prompt text and tool results, each with a test in `tests/test_call.py`.
They must be live on the Captain before the 13:18 UTC client Zoom call.

## Build

1. **A settle with an unknown id says nothing aloud** (`core/call.py` ~1993-1998). The `unmatched`
   result tells Live to say "noted and not yet recorded against an open decision". At 13:53 Live said
   it and cut off its own read-back. The new result is
   `recorded the read-back; <ids> named no open decision, so it settles none. Say nothing more about it.`
   The read-back is still recorded, as it is now.
   Test: replay a settle with id `zz`. The tool result has no line to say, and Live's next turn adds no
   spoken line. Update `test_a_settle_resolves_bare_ids...` (it asserts the old text).
2. **No ids, codes or acronyms in notes** (`READ_UP` ~831, `UPDATE` ~850). Each gets one sentence:
   "Name each thing by what it is, in words, never by its id, code or acronym." In the call, "P-198"
   and "UTPB" were said aloud and a list of item ids was posted. In `INSTRUCTIONS`, the `post` line
   gets the same rule for what is posted. Test: the sentence is in both prompts and in the post line.
3. **Never claim done what no tool did** (`INSTRUCTIONS`, beside the settle/ask lines). The new line:
   "Never say something is done unless a tool did it in this call; otherwise say it will be done after
   the call." Test: the line is in the rendered instructions.
4. **open_decisions gives one item** (~1967-1974). The tool returns only the first open decision that
   is neither settled nor already returned in this call, in the form
   `Say this one, by what it is: <question> (for settle: <task>/<question>)`, or `Nothing else is open.`
   The call keeps a set of the items it has returned. The board canvas no longer goes to Live from
   this tool: the canvas is the whole list Live read out (7 items in 18.6 s). The tool description and
   the "walk through the items" line say one item per call. Tests: two calls return two different items
   and a third says nothing else is open; a settled item is skipped. Update
   `test_a_question_settled_in_the_call_is_never_offered_as_open_again` and the 4174 wording assertion.

The order is 1, 2, 3, 4. If item 4 puts the 13:18 deadline at risk, it is left out and named in the
delivery.

## Out of scope

The Zoom camera (task f2d4807ee905's work; files of the Zoom join path are not touched). Read-backs
in the Zoom chat vs. the thread only (Tom's decision). Gaps, the mishearing, stale lookup answers and
guessing: the other five ranked fixes. No new check, gate or guard: these are prompt and result
changes.

## Verify

Full suite under 5 minutes. Merge, then roll out to the Captain with
`ssh valor-the-captain 'launchctl kickstart gui/$(id -u)/com.valor.routine.update'`, not while
`pgrep -f meet-chrome` shows a call there, and confirm its head is the merge. Then hold a short test
Zoom on Valor's own accounts and devices: make one decision and listen for a spoken read-back, ask
"what's open?" and hear one item named in words with no id, and check that the Zoom chat holds no
ids. The repo is public, so no client names appear in commits or tests.
