# Desk answer test: an answer changed after an undo (task 4af54f7d)

A red at main 1420a70cb: `tests.test_desk_answer::test_an_answer_changed_after_an_undo_never_shows_the_first_and_keeps_its_undo`.
Rule 9 applies: it is a bug fix, so this page only records it for the stages.

**Cause (observed, reproduced 2026-12-31).** The test taps "no" 0.2 s into a 0.4 s undo window. Before that tap
takes the card lock, `Cards._known` opens a fresh database connection. Under `-n auto` that can outlast the window.
The first tap's wake then finds the card reopened and, correctly, leaves it alone. Delaying only the second tap's
`_known` by 0.3 s reproduces the routine's exact assertion. `bridges/slack/cards.py` behaves as designed.

**Built (commit f2a0ef6c9, `tests/test_desk_answer.py` only).** The undo window is 1.0 s. The test waits until the
"no" card shows Undo before awaiting the first tap, then asserts the first tap is still pending. It still
exercises its named case: the first wait ends while the second answer can still be taken back.

**Out of scope.** No change to the cards or `desk_answer` code; no guard.

**Tests.** The case passes with the 0.3 s delay injected; `tests/test_desk_answer.py` and `tests/test_desk.py`
pass (109); the full suite passes (1704 passed, 16 skipped, 2:01).
