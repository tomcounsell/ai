# Bug fix: tests sweep this Mac's real Chrome copies

**Red.** `tests/test_rollout.py::test_a_failed_update_fetch_waits_for_the_tick_and_tells_the_room[error0]`,
`assert 2 == 1` under `-n auto` at 019b2d48c35a: the failed update fetch was
tried again on the second tick.

**Cause (observed, 2027-01-01, this Mac).** A kernel's first `tick` ends in
`reclaim` (`reclaimed_at` starts at `-inf`), which calls
`workspace.chrome_clones()` with no root: the real
`…/X/com.google.Chrome.code_sign_clone`. Here it holds 65 GB of copies and
load average was 32; `lsof +D` over it took 1.7 s alone and the profiled test
spent 2.2 of its 2.4 s there, and under a parallel run each worker's kernel
also `rmtree`s the old ~730 MB copies. Once the first tick runs past
`serve_tick_s` (60 s) since the kernel was built, the second tick clears
`waiting` and fetches again. Every test that ticks a `serve.Kernel` does this,
so the suite also deletes the Mac's own Chrome copies: a test side effect on
the host, the kind `conftest.py`'s `no_launch_agents` and `no_chrome_files`
already keep out.

**Fix.** One autouse fixture in `tests/conftest.py`, beside `no_chrome_files`:
`workspace.chrome_clones` called with no root sweeps an empty per-session
folder instead of the Mac's; a call with a root (`tests/test_chrome_clones.py`)
is unchanged. No production code changes; nothing is added to the kernel.

**Out of scope.** `chrome_clones` and `reclaim` themselves; the separate red
`tests/test_serve.py::test_a_chat_session_whose_turn_fails_waits_for_its_backoff`
(task 6941a1f6, a 0.2 s tick).

**Tests.** A test that `chrome_clones()` with no root leaves a copy at the
Mac's real path alone is not possible without touching it; instead a test in
`tests/test_chrome_clones.py` asserts that a no-root call under the suite
reads the fixture's folder (an old copy placed there is removed). The red
test then passes 20 of 20 under `-n auto` with the file and `test_serve.py`,
and the full suite runs green.

**Governance.** None: test isolation, no check or gate added.
Per rule 9 the builder removes this file in the fix commit.
